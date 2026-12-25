"""Gizmo's lessons: what it learned from mistakes, kept so none are silently dropped and only the useful ones are used.

lessons/RULES.md      permanent rules, sent with every message (lessons promoted after recurring)
lessons/<topic>.md    detailed lessons, one file per topic
lessons/INDEX.md      a short index of the topics, rebuilt on every change (under 200 lines and 25 KB)

Each lesson line keeps its score: "- Give temperatures in Fahrenheit <!-- seen 2, helped 5, harmed 0 -->".
Per message only the lessons that fit it are sent: at most 15 and 3,200 bytes. Consolidation merges near-duplicates,
retires lessons that harmed more than helped, and promotes lessons learned 3 times into permanent rules.
"""
import difflib
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
FOLDER = HERE / "lessons"
RULES = "RULES"
ANY_TASK = "any-task"  # lessons that help with every task (Harness²'s "invariant" edits): the best few go with each task
ANY_TASK_MAX = 5
MAX_LESSONS = 150  # in all topics together; the worst-scoring go first
PER_MESSAGE, PER_MESSAGE_BYTES = 15, 3200
PROMOTE_AT = 3  # learned this many times: a permanent rule
RETIRE_AT = 3  # harmed at least this often, and more than it helped: retired
INDEX_LINES, INDEX_BYTES = 200, 25_000
LINE = re.compile(r"^- (.*?)(?:\s*<!-- seen (\d+), helped (\d+), harmed (\d+) -->)?\s*$")


# "Don't use get_news, it returns a 404": a site was down once. Kept, it would turn off a tool that works again.
OUTAGE = re.compile(r"(?=.*\b(don'?t|do not|never|avoid|stop|instead of|rather than)\b)"
                    r"(?=.*\b(get_stock_news|get_news|get_stocks|get_weather|web_search|read_webpage|firecrawl\w*|apify\w*)\b)"
                    r".*\b([45]\d\d|errors?|fail\w*|not found|no results|unavailable|timed? ?out|broken|not working|doesn'?t work)\b", re.I)


def _slug(text):
    return re.sub(r"[^a-z0-9]+", "-", str(text).lower()).strip("-")[:40] or "general"


def _words(text):
    return {w for w in re.findall(r"[a-z0-9']+", text.lower()) if len(w) > 2}


def load():
    """{topic: [lesson dicts]}; RULES holds the permanent rules."""
    found = {}
    if not FOLDER.exists():
        old = HERE / "lessons.md"  # lessons saved before topics existed become "general"
        if old.exists():
            found["general"] = [_parse(x) for x in old.read_text(encoding="utf-8").splitlines() if _parse(x)]
        return found
    for f in sorted(FOLDER.glob("*.md")):
        if f.stem != "INDEX":
            found[f.stem] = [_parse(x) for x in f.read_text(encoding="utf-8").splitlines() if _parse(x)]
    return found


def _parse(line):
    m = LINE.match(line.strip())
    if not m or not m[1].strip() or OUTAGE.match(m[1]):
        return None
    return {"text": m[1].strip(), "seen": int(m[2] or 1), "helped": int(m[3] or 0), "harmed": int(m[4] or 0)}


def save(found):
    FOLDER.mkdir(exist_ok=True)
    for f in FOLDER.glob("*.md"):
        if f.stem != "INDEX" and not found.get(f.stem):
            f.unlink()
    for topic, items in found.items():
        if items:
            (FOLDER / f"{topic}.md").write_text("".join(
                f"- {x['text']} <!-- seen {x['seen']}, helped {x['helped']}, harmed {x['harmed']} -->\n" for x in items),
                encoding="utf-8")
    lines = ["# Gizmo's lessons", "", f"- [Permanent rules](RULES.md): {len(found.get(RULES, []))}"]
    lines += [f"- [{t}]({t}.md): {len(v)} lessons, such as: {v[-1]['text'][:80]}"
              for t, v in sorted(found.items()) if t != RULES and v]
    index = "\n".join(lines[:INDEX_LINES]) + "\n"
    (FOLDER / "INDEX.md").write_text(index.encode("utf-8")[:INDEX_BYTES].decode("utf-8", "ignore"), encoding="utf-8")
    old = HERE / "lessons.md"
    if old.exists():
        old.unlink()


def _same(a, b):
    """The same lesson in slightly different words. Different numbers make different lessons."""
    a, b = (" ".join(re.sub(r"[^a-z0-9 ]", " ", x.lower()).split()) for x in (a, b))
    if a == b:
        return True
    if re.findall(r"\d+", a) != re.findall(r"\d+", b):
        return False
    return difflib.SequenceMatcher(None, a, b).ratio() >= 0.9


def learn(text, topic="general"):
    """Save a lesson. Learning one again counts as a recurrence; enough recurrences make it a permanent rule."""
    text = " ".join(str(text).split())[:300]
    if not text:
        return "There was no lesson to save."
    if OUTAGE.match(text):
        return "Not saved: a site or service that fails today may work tomorrow. Try another tool instead."
    found = load()
    for t, items in found.items():
        for x in items:
            if _same(x["text"], text):
                x["seen"] += 1
                consolidate(found)
                return ("Already a permanent rule: " if t == RULES or _is_rule(found, x) else "Learned again: ") + x["text"]
    found.setdefault(_slug(topic), []).append({"text": text, "seen": 1, "helped": 0, "harmed": 0})
    consolidate(found)
    return f"Learned: {text}"


def _is_rule(found, x):
    return any(r["text"] == x["text"] for r in found.get(RULES, []))


def consolidate(found=None):
    """Merge near-duplicates, promote recurring lessons, retire harmful ones, keep at most MAX_LESSONS. Returns a note."""
    found = load() if found is None else found
    merged = promoted = retired = 0
    for t in list(found):
        kept = []
        for x in found[t]:
            twin = next((k for k in kept if _same(k["text"], x["text"])), None)
            if twin:
                for key in ("seen", "helped", "harmed"):
                    twin[key] += x[key]
                merged += 1
            else:
                kept.append(x)
        found[t] = kept
    rules = found.setdefault(RULES, [])
    for t in [t for t in found if t != RULES]:
        stay = []
        for x in found[t]:
            if x["harmed"] >= RETIRE_AT and x["harmed"] > x["helped"]:
                retired += 1
            elif x["seen"] >= PROMOTE_AT:
                if not any(_same(r["text"], x["text"]) for r in rules):
                    rules.append(x)
                promoted += 1
            else:
                stay.append(x)
        found[t] = stay
    every = [(t, x) for t in found if t != RULES for x in found[t]]
    if len(every) > MAX_LESSONS:  # the worst-scoring, then the oldest, go
        order = sorted(range(len(every)), key=lambda i: (every[i][1]["helped"] - every[i][1]["harmed"], i))
        drop = {id(every[i][1]) for i in order[:len(every) - MAX_LESSONS]}
        for t in found:
            if t != RULES:
                found[t] = [x for x in found[t] if id(x) not in drop]
        retired += len(drop)
    save(found)
    return f"Merged {merged}, promoted {promoted} to permanent rules, retired {retired}."


def for_message(text):
    """The permanent rules, plus the lessons that fit this message: at most 15 and 3,200 bytes. Returns (prompt, used)."""
    found = load()
    words = _words(text)
    scored = []
    for t, items in found.items():
        if t == RULES:
            continue
        for n, x in enumerate(items):
            overlap = len(words & _words(f"{t} {x['text']}"))
            if overlap:
                scored.append((overlap, x["helped"] - x["harmed"], n, t, x))
    scored.sort(key=lambda s: s[:3], reverse=True)
    if found.get(ANY_TASK) and len(words) >= 3:  # a real request, best record first; small talk gets none
        best = sorted(enumerate(found[ANY_TASK]), key=lambda nx: (nx[1]["helped"] - nx[1]["harmed"], nx[0]), reverse=True)
        chosen = [x for _, x in best[:ANY_TASK_MAX]]
        scored = [(99, 0, 0, ANY_TASK, x) for x in chosen] + [s for s in scored if s[4] not in chosen]
    used, size = [], 0
    for *_, t, x in scored:
        line = f"- {x['text']}"
        if len(used) >= PER_MESSAGE or size + len(line.encode()) > PER_MESSAGE_BYTES:
            break
        used.append((t, x["text"]))
        size += len(line.encode()) + 1
    rules = [f"- {x['text']}" for x in found.get(RULES, [])]
    prompt = ""
    if rules:
        prompt += "\nRules you always follow:\n" + "\n".join(rules)
    if used:
        prompt += "\nLessons you learned that fit this message. Follow them:\n" + "\n".join(f"- {x}" for _, x in used)
    return prompt, used


def score(used, reply_to_it):
    """After Gizmo used some lessons, the user's next message tells how they did: a correction about the same thing
    counts as harmed, anything else as helped."""
    if not used:
        return
    correction = re.search(r"\b(no|wrong|incorrect|not what|don'?t|stop|mistake|forgot|actually|that's not)\b",
                           reply_to_it, re.I)
    words = _words(reply_to_it)
    found = load()
    for t, text in used:
        for x in found.get(t, []):
            if x["text"] == text:
                x["harmed" if correction and words & _words(f"{t} {text}") else "helped"] += 1
    save(found)


def as_text():
    """Every lesson as one editable page, for Settings."""
    found = load()
    parts = []
    for t in [RULES] + sorted(t for t in found if t != RULES):
        if found.get(t):
            parts.append(f"## {'Permanent rules' if t == RULES else t}\n" + "\n".join(f"- {x['text']}" for x in found[t]))
    return "\n\n".join(parts)


def from_text(page):
    """Save the page edited in Settings, keeping the scores of lessons that are still there."""
    old = {x["text"]: x for items in load().values() for x in items}
    found, topic = {}, "general"
    for line in page.splitlines():
        line = line.strip()
        if line.startswith("## "):
            topic = RULES if line[3:].strip().lower() == "permanent rules" else _slug(line[3:])
        elif line.startswith("- ") and line[2:].strip():
            text = " ".join(line[2:].split())[:300]
            found.setdefault(topic, []).append(dict(old.get(text, {"text": text, "seen": 1, "helped": 0, "harmed": 0})))
    save(found)
