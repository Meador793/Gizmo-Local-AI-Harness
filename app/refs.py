"""References for facts, in APA style (7th edition). Gizmo opens real web pages and looks up real books before it answers,
and this code writes the list from what those pages say about themselves. The AI model never writes a reference: small
models make up convincing ones."""
import json
import re
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor, wait

WAIT = 9  # seconds to spend looking things up before answering without
FACT = re.compile(r"^\W*(who|whom|whose|what|when|where|why|how|which|is|are|was|were|does|do|did|can|could|has|have|will|"
                  r"should)('s|'re)?\b|\?\s*$|\b(explain|tell me (about|why|how)|facts?|history|define|meaning of|"
                  r"differences? between|compare|is it true|true that|fact.?check|how to|causes? of|evidence|research|studies)\b", re.I)
NOT_FACT = re.compile(r"\b(you|your|yourself|gizmo|we|remember|weather|forecast|stocks?|dash ?board)\b|"
                      r"^\W*(please )?(write|draw|make|create|build|edit|fix|change|translate|rewrite|show me|give me a|save|run|"
                      r"open|delete|turn|play)\b|\b(joke|poem|story|song)\b", re.I)
FORUMS = re.compile(r"(^|\.)(reddit|quora|pinterest|facebook|instagram|tiktok|x|twitter|youtube|linkedin|amazon|ebay)\.com$")
SMALL = set("a an the of to in on at by for from with and or is are was were be been do does did can could should would will has "
            "have had what when where why how which who whom whose that this these those it its their there about explain tell me "
            "please between difference differences much many long true fact facts check my i s re not no yes than then so if as "
            "book books read reading good best into over under more most".split())
GROUP = re.compile(r"\b(inc|llc|ltd|staff|team|editors?|editorial|university|institute|association|society|foundation|center|"
                   r"centre|department|agency|news|press|contributors|organization|council|clinic|museum|library|the|of)\b", re.I)


def is_factual(text):
    """A question about the world, so worth checking; not small talk, a task, or something about Gizmo or the user's files."""
    return len(text.split()) >= 3 and bool(FACT.search(text)) and not NOT_FACT.search(text) and not re.fullmatch(r"[^a-z]*", text, re.I)


def keywords(text):
    return [w for w in re.findall(r"[a-z0-9']+", text.lower()) if w not in SMALL and len(w) > 1]


def passage(text, words, size=1400):
    """The part of a page that is about the question, so a small model reads little and reads the right thing."""
    pieces = [text[i:i + size // 2] for i in range(0, min(len(text), 60000), size // 2)] or [""]
    best = sorted(range(len(pieces)), key=lambda i: -sum(pieces[i].lower().count(w) > 0 for w in words))[:2]
    return " … ".join(pieces[i].strip() for i in sorted(best))


def person(name):
    """"Jane Q. Smith" as "Smith, J. Q."; a group's name stays as it is."""
    name = re.sub(r"^\s*by\s+", "", name, flags=re.I).strip(" .,")
    parts = name.split()
    if "," in name or not 2 <= len(parts) <= 4 or GROUP.search(name) or not all(p[0].isalpha() and p[0].isupper() for p in (parts[0], parts[-1])):
        return name
    ending = parts.pop() if re.fullmatch(r"(jr|sr|ii|iii|iv)\.?", parts[-1], re.I) and len(parts) > 2 else ""
    return f"{parts[-1]}, {' '.join(p[0].upper() + '.' for p in parts[:-1])}" + (f", {ending}" if ending else "")


def authors(names):
    names = [person(n) for n in names][:20]
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + ", & " + names[-1] if names else ""


def finish(source):
    """Add the parts a reference is made of: who, when, the title without the site's name, and the short form for the text."""
    s = dict(source)
    site = (s.get("site") or "").strip()
    raw = [] if re.search(r"https?:|@|^\W*$", s.get("author") or "") else re.split(r"\s*(?:;|&|\band\b|,(?!\s*(?:Jr|Sr)))\s*", s["author"])
    names = [n for n in raw if n and n.lower() != site.lower()]
    title = " ".join((s.get("title") or "").split())
    if site:
        title = re.sub(rf"\s*[-–—|·:]\s*{re.escape(site)}\s*$", "", title, flags=re.I) or title
    s["title"] = title or s["url"]
    m = re.match(r"(\d{4})(?:-(\d{2})(?:-(\d{2}))?)?", s.get("date") or "")
    s["year"] = m[1] if m else "n.d."
    s["when"] = s["year"]
    if m and m[2] and 1 <= int(m[2]) <= 12 and s.get("kind") != "book":
        s["when"] += ", " + time.strftime("%B", (2000, int(m[2]), 1, 0, 0, 0, 0, 1, 0)) + (f" {int(m[3])}" if m[3] else "")
    s["who"] = authors(names) or (site if not re.fullmatch(r"[\w.-]+\.[a-z]{2,}", site) else "")  # the site itself, as a group author
    surnames = [person(n).split(",")[0] for n in names]
    s["short"] = (surnames[0] + (" et al." if len(surnames) > 2 else f" & {surnames[1]}" if len(surnames) == 2 else "")
                  if surnames else s["who"] or '"' + " ".join(s["title"].split()[:4]) + '"') + f", {s['year']}"
    return s


def apa(s):
    """One line of the list. *Stars* are italics."""
    end = lambda x: x if x.endswith((".", "?", "!")) else x + "."
    site = "" if s.get("site") in ("", None, s["who"]) else f" {end(s['site'])}"
    url = s["url"] if s["year"] != "n.d." else f"Retrieved {time.strftime('%B')} {time.localtime().tm_mday}, {time.localtime().tm_year}, from {s['url']}"
    title = s["title"].replace("*", "")
    title = f"*{title}*" + ("" if title.endswith(("?", "!", ".")) else ".")
    return (f"{end(s['who'])} ({s['when']}). {title}" if s["who"] else f"{title} ({s['when']}).") + f"{site} {url}"


def pages(question, words):
    """Up to 3 pages about the question, really opened and read."""
    import skills
    links, hosts = [], set()
    for title, snippet, url in skills.search_results(question):
        host = (urllib.parse.urlparse(url).hostname or "").removeprefix("www.")
        if host and host not in hosts and not FORUMS.search(host):
            hosts.add(host)
            links.append(url)
    pool = ThreadPoolExecutor(5)
    jobs = [pool.submit(skills.page, url) for url in links[:5]]
    wait(jobs, timeout=WAIT - 3)
    pool.shutdown(wait=False, cancel_futures=True)
    found = []
    for job in jobs:
        if job.done() and not job.exception() and len(job.result()["text"]) > 200 and job.result()["title"]:
            p = job.result()
            if any(w in (p["title"] + p["text"]).lower() for w in words):
                found.append({**finish(p), "text": passage(p["text"], words)})
    return found[:3]


def books(words):
    """Nonfiction books on the subject, from Open Library's catalog. Gizmo knows they exist; it hasn't read them."""
    import skills
    if not words:
        return []
    found = json.loads(skills.web("https://openlibrary.org/search.json?" + urllib.parse.urlencode(
        {"q": " ".join(words[:6]), "limit": 20, "lang": "en", "fields": "key,title,author_name,first_publish_year,subject,language"})))
    out = []
    for b in found.get("docs", []):
        subjects = " ; ".join(b.get("subject") or []).lower()
        fits = sum(w in f"{b.get('title', '')} {subjects}".lower() for w in set(words))
        if (not subjects or re.search(r"(?<!non)(?<!non-)(?<!non )\bfiction|\bnovels?\b|juvenile|comic", subjects)  # can't be sure: leave it out
                or not b.get("author_name") or not b.get("first_publish_year") or "eng" not in (b.get("language") or ["eng"])
                or fits < min(2, len(set(words)))):
            continue
        out.append(finish({"kind": "book", "title": b["title"], "author": " and ".join(b["author_name"][:3]), "site": "Open Library",
                           "date": str(b["first_publish_year"]), "url": f"https://openlibrary.org{b['key']}"}))
    return out[:2]


def lookup(question):
    """(pages read, books found) for a question; empty lists when offline or nothing fits."""
    words = keywords(question)
    pool = ThreadPoolExecutor(2)
    jobs = pool.submit(pages, question[:200], words), pool.submit(books, words)
    wait(jobs, timeout=WAIT)
    pool.shutdown(wait=False, cancel_futures=True)
    for job in jobs:
        if job.done() and job.exception():
            print("References:", job.exception())
    return tuple(job.result() if job.done() and not job.exception() else [] for job in jobs)


def notes(sources):
    """What the model gets to answer from."""
    return ("[Sources Gizmo just opened. Answer from them, not from memory. After each fact, cite its source exactly as shown in "
            "the brackets. If they don't answer the question, say so. Don't write a reference list; the app adds it.\n\n"
            + "\n\n".join(f"({s['short']}) {s['title']}\n{s['text']}" for s in sources) + "]")


def listing(answer, sources, library, own_list=False):
    """The reference list that goes under an answer."""
    cited = [s for s in sources if s["short"].rsplit(", ", 1)[0].strip('"').lower() in answer.lower()]
    heading = "Sources Gizmo opened" if own_list else "References" if cited else "References to check this against"
    out = []
    if cited or sources:
        out.append(f"## {heading}\n" + "\n".join("- " + apa(s) for s in sorted(cited or sources, key=lambda s: (s["who"] or s["title"]).lower())))
    if library:
        out.append("## Nonfiction books on this (not read by Gizmo)\n" + "\n".join("- " + apa(b) for b in library))
    return "\n\n".join(out) or "No sources could be found for this just now, so treat it as unchecked."
