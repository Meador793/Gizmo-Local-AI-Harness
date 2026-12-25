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
            "part": next((c for c, kind in CHOICES.items() for f in where.glob("wikipedia_en*.zim.part")
                          if f.name.replace("-", "_").startswith("_".join(kind) + "_")), "")}  # which copy is half downloaded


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
NOT_ARTICLES = re.compile(r"(Category|Portal|Help|Template|File|Wikipedia|Draft|Module):|.*\(disambiguation\)$")
ROMAN = {"1": "i", "2": "ii", "3": "iii", "4": "iv", "5": "v"}


def _article(html):
    """(opening, the rest) of an article, without its notes and tables; the fact box is kept, as part of the rest."""
    import skills
    html = re.sub(r"<style\b.*?</style>|<sup[^>]*reference.*?</sup>", "", html, flags=re.S)
    box = (re.search(r"<table[^>]*infobox.*?</table>", html, re.S) or [""])[0]
    clean = lambda part: re.sub(r" ([,.;:)])", r"\1", skills._text(part))
    pieces = [(tag, t) for tag, part in re.findall(r"<(p|li|dd|h2|h3)\b(.*?)</\1>", re.sub(r"<table\b.*?</table>", "", html, flags=re.S), re.S)
              if (t := clean(f"<{tag}{part}"))]
    # the first real paragraph; menus of related articles often come before it
    first = next((i for i, (tag, t) in enumerate(pieces) if tag == "p" and len(t) > 60), 0)
    text = " ".join(t for _, t in pieces[first:]) or clean(html)
    return text[:500], f"{clean(box)} {text[500:]}".strip()


def _stems(text):
    import refs
    return [refs._stem(w) for w in re.findall(r"[a-z0-9]+", refs._plain(text))]


def _titles(asked):
    """(how many main words, address, its place in the question) for every run of words in the question that could be an article's name, longest first.
    Wikipedia redirects common wordings, so "capital of australia" is the address of Canberra."""
    import refs
    import skills
    said = re.findall(r"[\w'’.-]*\w", asked)
    for size in range(min(len(said), 9), 0, -1):
        for start in range(len(said) - size + 1):
            run = said[start:start + size]
            main = [w for w in run if w.lower() not in refs.SMALL]
            if not main or size == 1 and main[0].lower() in skills.VAGUE or size > 1 and run[-1].lower() in refs.SMALL:
                continue
            sentence = " ".join(run)
            for name in dict.fromkeys((sentence[0].upper() + sentence[1:], sentence.lower().capitalize(),
                                       " ".join(w.lower() if i and w.lower() in refs.SMALL else w[0].upper() + w[1:] for i, w in enumerate(run)))):
                yield len(main), name.replace(" ", "_"), range(start, start + size)


def find(question, many=3):
    """The articles a question is about, as sources for refs.py; [] when there is no copy, no match, or it's about right now."""
    import refs
    import skills
    file = installed()
    asked = re.sub(r"\b((what )?does (the )?wikipedia say( about)?|offline|(on|in|from|using|check|search)?\s*(the )?wikipedia)\b", " ",
                   refs.core(question), flags=re.I).strip()
    if not file or skills.TIMELY.search(asked) or skills.NEWS.search(asked):
        return []
    words = list(dict.fromkeys(w for w in re.findall(r"[a-z0-9]+", refs._plain(asked)) if w not in refs.SMALL and (len(w) > 1 or w.isdigit())))[:9]
    main = [w for w in words if w not in skills.VAGUE] or words
    if not main:
        return []
    pairs = {(refs._stem(a), refs._stem(b)) for a, b in zip(words, words[1:])}
    try:
        from libzim.reader import Archive
        from libzim.search import Query, Searcher
        from libzim.suggestion import SuggestionSearcher
        zim = Archive(str(file))  # opened for each question and let go, so the file can be deleted or replaced
        paths = {}  # address: main words of the question that are exactly this article's name
        taken = []
        for count, path, place in _titles(asked):
            if any(place[0] in t and place[-1] in t and place != t for t in taken):
                continue  # part of a longer name already found: not "Independence" beside "Declaration of independence"
            if zim.has_entry_by_path(path):
                taken.append(place)
                real = zim.get_entry_by_path(path).get_item().path
                paths[real] = max(count, paths.get(real, 0))
        for path in SuggestionSearcher(zim).suggest(" ".join(main)).get_results(0, 5):
            paths.setdefault(path, 0)
        if zim.has_fulltext_index:  # articles that talk about it: with every word first, then without one of them
            search = Searcher(zim)
            for tries in (words, main, *([w for w in main if w != out] for out in main if len(main) > 2)):
                got = [r.path for r in search.search(Query().set_query(" ".join(tries))).get_results(0, 12)]
                for path in got:
                    paths.setdefault(path, 0)
                if len(got) >= 5:
                    break
        ranked = []
        for path, exact in list(paths.items())[:40]:
            item = zim.get_entry_by_path(path).get_item()
            if NOT_ARTICLES.match(item.title) or not item.mimetype.startswith("text/html"):
                continue
            opening, rest = _article(bytes(item.content).decode("utf-8", "replace"))
            if len(opening) < 60 or re.search(r"\b(may|can|could) (also )?(refer to|mean)\b", opening[:200]):
                continue
            text = f"{opening} … {refs.passage(rest, words, 1000)}"
            has, name, start = _stems(f"{item.title} {text}"), set(_stems(item.title)) - refs.SMALL, set(_stems(f"{item.title} {opening}"))
            count = lambda wanted, there: sum(refs._stem(w) in there or ROMAN.get(w) in there for w in wanted)
            if exact < 2 and count(main, set(has)) < (len(main) if not exact and len(main) < 4 else max(1, round(len(main) * .7))):
                continue  # mentions a word or two of it, but isn't about it: a wrong article is worse than none
            named = count(words, name)
            score = ((3 * exact if exact > 1 else 2 * exact) + 2 * named * named / max(1, len(name)) + count(main, start) + 1.5 * count(words, set(has))
                     + 1.5 * len(pairs & set(zip(has, has[1:]))))
            ranked.append((score, item.title, text))
        ranked.sort(key=lambda r: -r[0])
        month = re.search(r"_(\d{4}-\d\d)", file.name)
        out = {}
        for _, title, text in ranked:
            if title not in out and len(out) < many:
                source = refs.finish({"title": title, "site": "Wikipedia", "date": month[1] if month else "",
                                      "url": "https://en.wikipedia.org/wiki/" + urllib.parse.quote(title.replace(" ", "_"))})
                out[title] = {**source, "text": text, "trusted": False, "offline": True}
        return list(out.values())
    except Exception as error:
        print("Offline Wikipedia:", error or type(error).__name__)
        return []
