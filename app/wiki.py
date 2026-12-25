"""Offline Wikipedia: downloads one of Kiwix's ready-made copies (a .zim file) and finds the articles a question is about.
Gizmo reads them and hands the text over, so any AI model can use it. Copies come from https://download.kiwix.org"""
import hashlib
import json
import os
import re
import shutil
import threading
import time
import urllib.error
import urllib.parse
import xml.etree.ElementTree as ET
from pathlib import Path

CATALOG = "https://opds.library.kiwix.org/catalog/v2/entries?count=-1&lang=eng&category=wikipedia"
FILES = re.compile(r"https://([\w-]+\.)*kiwix\.org/([\w.-]+/)*[\w.-]+\.zim")  # only Kiwix's own addresses, always encrypted
CHOICES = {  # what the window offers: (Kiwix's name, its flavour)
    "simple": ("wikipedia_en_simple_all", "nopic"),
    "popular": ("wikipedia_en_top", "nopic"),
    "short": ("wikipedia_en_all", "mini"),
    "full": ("wikipedia_en_all", "nopic")}
SPARE = 2 * 10**9  # disk space always left free
MONTHS = "January February March April May June July August September October November December".split()

job = {"stage": "", "got": 0, "size": 0, "error": ""}  # the download, for the window: stage is "", downloading or checking
_stop = threading.Event()
_starting = threading.Lock()


def folder():
    """Outside Gizmo's own folder, so a new version of Gizmo keeps it."""
    try:
        chosen = json.loads((Path(__file__).with_name("settings.json")).read_text(encoding="utf-8-sig")).get("wiki_folder")
    except (OSError, ValueError):
        chosen = None
    return Path(os.environ.get("GIZMO_WIKI") or chosen or Path.home() / "Gizmo Wikipedia")


def installed():
    """The biggest copy in the folder, or None. Any .zim put there by hand works too."""
    try:
        return max(folder().glob("*.zim"), key=lambda f: f.stat().st_size, default=None)
    except OSError:  # an unplugged drive
        return None


def dated(name):
    m = re.search(r"_(\d{4})-(\d\d)", name)
    return f"{MONTHS[int(m[2]) - 1]} {m[1]}" if m and 1 <= int(m[2]) <= 12 else ""


def reader():
    try:
        import libzim  # noqa: F401
        return True
    except ImportError:
        return False


def state():
    file, where = installed(), folder()
    drive = next((p for p in (where, *where.parents) if p.exists()), Path.home())
    return {**job, "folder": str(where), "file": file.name if file else "", "bytes": file.stat().st_size if file else 0,
            "date": dated(file.name) if file else "", "free": shutil.disk_usage(drive).free, "reader": reader(),
            "part": any(where.glob("wikipedia_en*.zim.part")) if where.is_dir() else False}


# ---------- the download ----------
def newest(choice):
    """(address, size) of the newest copy Kiwix has of a choice."""
    import skills
    name, flavour = CHOICES[choice]
    found = []
    for entry in ET.fromstring(skills.web(CATALOG, timeout=30)).findall(".//{*}entry"):
        # Kiwix has renamed wikipedia_en_simple_all to wikipedia_en-simple_all before
        if (entry.findtext("{*}name") or "").replace("-", "_") != name or entry.findtext("{*}flavour") != flavour:
            continue
        for link in entry.findall("{*}link"):
            url = link.get("href", "").removesuffix(".meta4")
            if link.get("type") == "application/x-zim" and FILES.fullmatch(url):
                found.append((url, int(link.get("length", 0))))
    if not found:
        raise ValueError("Kiwix doesn't list that copy just now. Try again later.")
    return max(found, key=lambda f: f[0].rsplit("/", 1)[1])  # the names end in the year and month


def fetch(url, size, digest, where):
    """Download into where/<name>.part, carrying on from what is already there; it only becomes a .zim once its checksum fits."""
    import skills
    where.mkdir(parents=True, exist_ok=True)
    final = where / url.rsplit("/", 1)[1]
    part = final.with_name(final.name + ".part")
    for old in where.glob("wikipedia_en*.zim.part"):
        if old != part:
            old.unlink()  # half of another copy, no use to this one
    have = part.stat().st_size if part.exists() else 0
    if shutil.disk_usage(where).free < size - have + SPARE:
        raise ValueError(f"Not enough free space there: it needs {(size - have + SPARE) / 1e9:.0f} GB.")
    job.update(stage="downloading", got=have, size=size, error="")
    failures = 0
    while have < size:
        before = have
        try:
            headers = {"User-Agent": "Gizmo", **({"Range": f"bytes={have}-"} if have else {})}
            with skills.OPENER.open(skills.urllib.request.Request(url, headers=headers), timeout=60) as r:
                if have and r.status != 206:
                    have = 0  # this server can't carry on, so start over
                with open(part, "ab" if have else "wb") as f:
                    while block := r.read(1 << 20):
                        if _stop.is_set():
                            return None
                        f.write(block)
                        have += len(block)
                        job["got"] = have
        except (urllib.error.URLError, OSError, EOFError) as error:
            if getattr(error, "errno", None) in (27, 28):  # file too big for this kind of drive, or the drive is full
                raise
            print("Wikipedia:", error)
        except Exception as error:  # http.client's own errors, when a connection breaks off
            print("Wikipedia:", error)
        have = part.stat().st_size if part.exists() else 0
        failures = 0 if have > before else failures + 1
        if failures > 6:
            raise ValueError("The download keeps stopping. Check the internet and press Download again; it carries on from here.")
        if have < size and _stop.wait(min(60, 2 ** failures)):
            return None
    job["stage"] = "checking"
    seen = hashlib.sha256()
    with open(part, "rb") as f:
        while block := f.read(1 << 22):
            if _stop.is_set():
                return None
            seen.update(block)
    if seen.hexdigest() != digest:
        part.unlink()
        raise ValueError("The file arrived damaged, so it was removed. Press Download to try again.")
    part.replace(final)
    return final


def download(choice):
    """Start a download in the background. False when one is already running, or there is a copy: one at a time."""
    with _starting:
        if job["stage"] or installed():
            return False
        job.update(stage="downloading", got=0, size=0, error="")
        _stop.clear()

    def work():
        import skills
        try:
            url, size = newest(choice)
            digest = skills.web(url + ".sha256", timeout=30).decode().split()[0].lower()
            fetch(url, size, digest, folder())
        except Exception as error:
            print("Wikipedia:", error)
            job["error"] = str(error) if isinstance(error, ValueError) else f"The download stopped: {error}"
        finally:
            job["stage"] = ""
    threading.Thread(target=work, daemon=True).start()
    return True


def stop():
    _stop.set()


def delete():
    """Delete the copy and any half download. Not to the Recycle Bin: it would go on filling the disk, and it can be downloaded again."""
    stop()
    for _ in range(50):  # the download lets go of its file within a moment
        if not job["stage"]:
            break
        time.sleep(.1)
    file = installed()
    for f in ([file] if file else []) + list(folder().glob("wikipedia_en*.zim.part")):
        f.unlink()


# ---------- finding articles ----------
def _article(html):
    """(opening, the rest) of an article, without its notes and tables; the fact box is kept, as part of the rest."""
    import skills
    box = (re.search(r"<table[^>]*infobox.*?</table>", html, re.S) or [""])[0]
    clean = lambda s: skills._text(re.sub(r"<(sup|style)\b.*?</\1>", "", s, flags=re.S))
    paragraphs = [t for p in re.findall(r"<(?:p|li|dd|h2|h3)\b.*?</(?:p|li|dd|h2|h3)>", re.sub(r"<table\b.*?</table>", "", html, flags=re.S), re.S)
                  if (t := clean(p))]
    text = " ".join(paragraphs) or clean(html)
    return text[:600], f"{clean(box)} {text[600:]}".strip()


def find(question, many=2):
    """The articles a question is about, as sources for refs.py; [] when there is no copy, no match, or it's about right now."""
    import refs
    import skills
    file = installed()
    asked = re.sub(r"\b((what )?does (the )?wikipedia say( about)?|offline|(on|in|from|using|check|search)?\s*(the )?wikipedia)\b", " ", refs.core(question), flags=re.I)
    if not file or skills.TIMELY.search(asked) or skills.NEWS.search(asked):
        return []
    words = list(dict.fromkeys(refs.keywords(asked)))[:8]
    main = [w for w in words if w not in skills.VAGUE] or words
    if not main:
        return []
    try:
        from libzim.reader import Archive
        from libzim.search import Query, Searcher
        from libzim.suggestion import SuggestionSearcher
        zim = Archive(str(file))  # opened for each question and let go, so the file can be deleted or replaced
        paths = {}
        titles = SuggestionSearcher(zim)
        for tries in (main, *([w] for w in main if len(main) > 1)):  # articles named after it
            paths.update(dict.fromkeys(titles.suggest(" ".join(tries)).get_results(0, 5)))
        if zim.has_fulltext_index:  # articles that talk about it; with every word first, then without one of them
            search = Searcher(zim)
            for tries in (words, main, *([w for w in main if w != out] for out in main if len(main) > 2)):
                got = [r.path for r in search.search(Query().set_query(" ".join(tries))).get_results(0, 8)]
                paths.update(dict.fromkeys(got))
                if len(got) >= 5:
                    break
        ranked = []
        for path in list(paths)[:40]:
            item = zim.get_entry_by_path(path).get_item()
            if not item.mimetype.startswith("text/html"):
                continue
            opening, rest = _article(bytes(item.content).decode("utf-8", "replace"))
            if "may refer to" in opening[:200] or not refs.about(main, item.title, f"{opening} {rest}"):
                continue
            named = refs.keywords(item.title)
            # its name is what was asked about, with nothing else in the name; then how much its opening says about it
            score = 3 * refs.shared(main, item.title) - .7 * sum(refs.shared([n], " ".join(words)) == 0 for n in named) + refs.shared(main, opening) + refs.shared(words, f"{opening} {rest}")
            ranked.append((score, item.title, item.path, opening, rest))
        ranked.sort(key=lambda r: -r[0])
        month = re.search(r"_(\d{4}-\d\d)", file.name)
        out, seen = [], set()
        for _, title, path, opening, rest in ranked:
            if title in seen or len(out) == many:
                continue
            seen.add(title)
            source = refs.finish({"title": title, "site": "Wikipedia", "date": month[1] if month else "",
                                  "url": "https://en.wikipedia.org/wiki/" + urllib.parse.quote(title.replace(" ", "_"))})
            out.append({**source, "text": f"{opening} … {refs.passage(rest, words)}", "trusted": False, "offline": True})
        return out
    except Exception as error:
        print("Offline Wikipedia:", error or type(error).__name__)
        return []
