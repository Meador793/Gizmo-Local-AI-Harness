"""References for facts, in APA style (7th edition). Gizmo opens real web pages and looks up real books before it answers,
and this code writes the list from what those pages say about themselves. The AI model never writes a reference: small
models make up convincing ones."""
import json
import re
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor, as_completed, wait

WAIT = 7  # the most seconds to spend looking things up before answering without
READ = 700  # letters of each source the model reads: every extra page of text makes it slower to start
# said to Gizmo, not part of the question: "hey, whats the schedule" once found an email service called HEY
HELLO = re.compile(r"^\W*((hey|hi|hello|yo|ok|okay|so|and|but|um|well|please|thanks|gizmo|good (morning|afternoon|evening))\b\W*)+", re.I)
FACT = re.compile(r"^\W*(who|whom|whose|what|when|where|why|how|which|is|are|was|were|does|do|did|can|could|has|have|will|"
                  r"should)('?s|'?re)?\b|\?\s*$|\b(explain|tell me (about|why|how)|facts?|history|define|meaning of|"
                  r"differences? between|compare|is it true|true that|fact.?check|how to|causes? of|evidence|research|studies)\b", re.I)
NOT_FACT = re.compile(r"\b(gizmo|remember|weather|forecast|stocks?|dash ?board|my (schedule|calendar|appointments?|day))\b|"
                      r"^\W*(please )?(write|draw|make|create|build|edit|fix|change|translate|rewrite|save|run|add|put|set|remind|call|send|email|read|"
                      r"rename|move|copy|paste|convert|summari[sz]e|shorten|proofread|use|keep|say|repeat|continue|stop|start|let|go|help me (with|write|fix|make)|"
                      r"open|delete|turn|play)\b|\bjokes?\b|^(?!\W*(who|what|which|when|where|why|how)).*\b(poem|story|song)\b", re.I)
ASIDE = re.compile(r"^\W*(do you know|(can|could|would|will) you (please )?(tell me|find out|look up|explain))\b\W*(me )?|"
                   r"^\W*(can|could|would|will) you (please )?(?=(recommend|suggest|give|show|list|name|describe|help me (find|choose|pick|plan|learn|understand))\b)|"
                   r"^\W*(let me know|help me (find|choose|pick|learn|understand)|google|look up|find out|((use|do|run) (the |a )?)?(web |online )?search( tool| online| the web)?( for| to find)?)\b", re.I)
# answered without the web: the clock, what was said, the user's own things, and things to make
OWN = re.compile(r"\bwhat('?s| is| are) (my (?!rights|options|chances)|the date|today'?s date)\b|\bwhat (time|day|date|year) is (it|today)\b|\b(did|do|have|am) i (just )?(say|said|tell|ask|mention)|\b(when|where|who|how old) (is|are|was) my\b|\b(is it|will it|it'?s) (going to |gonna )?(rain|snow)|"
                 r"\bwhat (does|do|is|are) (this|that|it|these|those)( \w+)?\W*$|\bmy (files?|notes?|documents?|pdfs?|pictures?|photos?|folders?|workspace|sales|data)\b|"
                 r"^\W*(show|give|draw) me .*\b(charts?|graphs?|diagrams?|tables?|pictures?|images?|drawings?|files?|poem|story)\b", re.I)
SUMS = re.compile(r"\b(what|whats|is|are|of|times|plus|minus|divided|multiplied|by|percent|squared|cubed|the|square|root|calculate|equals?|x|s)\b", re.I)
# a statement, not something to look up; "I want to know about black holes" and "I need a chili recipe" are requests
REMARK = re.compile(r"^\W*(?!i (want|need|'?d like|would like|wonder|heard|read)\b)(i|i'?m|i'?ve|i'?ll|my|we|you|you'?re|it|it'?s|that|that'?s|this|yes|yeah|yep|no(?! idea)|nope|never ?mind|"
                    r"sounds|lol|haha|wow|(good|nice|great|cool|awesome|perfect)( (job|one|work|idea|question|answer|day|to|thanks|now|that|it|i|you)\b|\W*$)|sorry|thank\w*|just|actually|not)\b", re.I)# what's left of a question to Gizmo about itself: "what do you like", "why did you say that"
CHAT = set("you your yourself yours we our us like think feel want need help work made make name old come go say said tell told mean "
           "talk answer search use favorite favourite wrong right doing today yesterday earlier just file files".split())
FORUMS = re.compile(r"(^|\.)(reddit|quora|pinterest|facebook|instagram|tiktok|x|twitter|youtube|linkedin|amazon|ebay)\.com$")
SMALL = set("a an the of to in on at by for from with and or is are was were be been do does did can could should would will has "
            "have had what when where why how which who whom whose that this these those it its their there about explain tell me "
            "please between difference differences much many long true fact facts check my i s re not no yes than then so if as "
            "come comes came go went out you your he she him her his they them hey hi hello whats whos wheres whens hows gizmo know find look way ways book books read reading good best into over under more most".split())
GROUP = re.compile(r"\b(inc|llc|ltd|staff|team|editors?|editorial|university|institute|association|society|foundation|center|"
                   r"centre|department|agency|news|press|contributors|organization|council|clinic|museum|library|"
                   r"administration|bureau|commission|service|committee|board|authority|college|school|hospital|office|group|company|"
                   r"federation|union|network|magazine|times|post|journal|government|national|international|american|world|health|the|of)\b", re.I)


LEAD = re.compile(r"^\W*(i (want|need|'?d like|would like|wonder|heard|read)( to)?( (know|learn|find|see|hear|read|get))?( more)?( about| out| that)?|"
                  r"(tell|show|give) me( more)?( about)?|(help me )?(find|choose|pick|understand|learn)( me)?( about)?|should i|list)\b( (a|an|the|some)\b)?", re.I)


def core(question):
    """A question without its way of asking: "i want to know about black holes" is about black holes. A search engine that
    takes words literally found the dictionary entry for "want"."""
    short = LEAD.sub("", ASIDE.sub("", ASIDE.sub("", HELLO.sub("", question)))).strip()
    return re.sub(r"^(a|an|the|some) ", "", short, flags=re.I) or question


def about_gizmo(text):
    """Whether "you" is Gizmo ("where do you come from"), not people in general ("how do you boil eggs") or a line from
    a song ("where did you come from cotton eyed joe")."""
    if not re.search(r"\b(you|your|yourself|we|our)\b", text, re.I):
        return False
    if re.match(r"\W*(do|did|are|were|can|could|will|would|have|should) (you|we)\b", text, re.I):
        return True
    told = [w for w in keywords(text) if w not in CHAT]
    return len(told) < (3 if re.search(r"\b(did|were|have|are) (you|we)\b", text, re.I) else 2)


def is_factual(text):
    """Whether to look a message up. Most are, however they're worded ("recipe for chili"); not small talk, sums, a task,
    or something about Gizmo or the user's own things."""
    said = HELLO.sub("", text)
    text = ASIDE.sub("", ASIDE.sub("", said))  # "can you", then "help me find"
    if len(said.split()) < 3 or about_gizmo(text) or NOT_FACT.search(text) or OWN.search(text) or not re.search("[a-z]", SUMS.sub("", text), re.I):
        return False
    return bool(FACT.search(text)) or (
        (not REMARK.match(text) or bool(re.search(r"\b(what should i|how (do|can|should) i)\b", text, re.I)))
        and len(set(keywords(text)) - CHAT) > (text == said))  # one word is enough when asked to find it


def _plain(text):
    return re.sub(r"['’]", "", text.lower())


def _stem(word):
    """The part shared by "prune", "pruning" and "prunes"."""
    return re.sub(r"(?<=\w{3})(ing|ed|es|e|s|d)$", "", word)  # d: "eyed" and "eye"


def shared(words, text):
    """How many of the words a text has."""
    text = _plain(text)
    return sum(_stem(w) in text for w in set(words))


def keywords(text):
    return [w for w in re.findall(r"[a-z0-9]+", _plain(text)) if w not in SMALL and len(w) > 1]


def passage(text, words, size=READ):
    """The part of a page that is about the question, so a small model reads little and reads the right thing."""
    pieces = [text[i:i + size // 2] for i in range(0, min(len(text), 60000), size // 2)] or [""]
    best = sorted(range(len(pieces)), key=lambda i: -sum(_stem(w) in _plain(pieces[i]) for w in set(words)))[:2]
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
    if len(names) > 20:  # APA: the first 19, then the last
        return ", ".join(names[:19]) + ", . . . " + names[-1]
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + ", & " + names[-1] if names else ""


def finish(source):
    """Add the parts a reference is made of: who, when, the title without the site's name, and the short form for the text."""
    s = dict(source)
    site = (s.get("site") or "").strip()
    raw = [] if s.get("names") or re.search(r"https?:|@|^\W*$", s.get("author") or "") else re.split(r"\s*(?:;|&|\band\b|,(?!\s*(?:Jr|Sr)))\s*", s["author"])
    # names from an official service are final; names from a page still need putting in order
    names = s.get("names") or [person(n) for n in raw if n and n.lower() != site.lower()]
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
    surnames = [n.split(",")[0] for n in names]
    s["short"] = (surnames[0] + (" et al." if len(surnames) > 2 else f" & {surnames[1]}" if len(surnames) == 2 else "")
                  if surnames else s["who"] or '"' + " ".join(s["title"].split()[:4]) + '"') + f", {s['year']}"
    return s


def apa(s):
    """One line of the list. *Stars* are italics."""
    end = lambda x: x if x.endswith((".", "?", "!")) else x + "."
    site = "" if s.get("site") in ("", None, s["who"]) else f" {end(s['site'])}"
    url = s["url"] if s["year"] != "n.d." else f"Retrieved {time.strftime('%B')} {time.localtime().tm_mday}, {time.localtime().tm_year}, from {s['url']}"
    title = s["title"].replace("*", "")
    if s.get("journal"):
        issue = f"({s['issue']})" if s["issue"] else ""
        volume = f", *{s['volume']}*{issue}" if s["volume"] else ""
        return (f"{end(s['who'] or 'Anonymous')} ({s['when']}). {end(title)} *{s['journal']}*{volume}"
                + (f", {s['pages'].replace('-', '–')}" if s["pages"] else "") + f". {url}")
    if s.get("note"):
        return f"{end(s['who'])} ({s['when']}). *{title}*{s['note']}.{site} {url}"
    title = f"*{title}*" + ("" if title.endswith(("?", "!", ".")) else ".")
    return (f"{end(s['who'])} ({s['when']}). {title}" if s["who"] else f"{title} ({s['when']}).") + f"{site} {url}"


# Where to look first, by what a question is about: (words that show the topic, its sites with primary sources first)
TRUSTED = {
    "health": (r"health|medic\w*|disease|virus|vaccin\w*|cancer|drug|dose|symptom|treat\w*|diet|vitamin|sleep|heart|brain|blood|pain|"
               r"pregnan\w*|infect\w*|diabet\w*|exercise|nutrition|calori\w*|therapy|depress\w*|anxiety",
               ["pubmed.ncbi.nlm.nih.gov", "who.int", "cdc.gov", "nih.gov"]),
    "tech": (r"software|programming|code|javascript|python|html|css|browser|api|server|linux|windows|encrypt\w*|cyber\w*|password|"
             r"security|algorithm|machine learning|neural|llm|artificial intelligence|ai|github|open.source|standard",
             ["developer.mozilla.org", "nist.gov", "github.com", "arxiv.org"]),
    "science": (r"scien\w*|physics|quantum|math\w*|theorem|planet|star|galaxy|space|atom|molecul\w*|chemi\w*|biolog\w*|evolution|dna|"
                r"gravity|energy|climate|species|experiment|sky|light|ocean|earth", ["arxiv.org", "pubmed.ncbi.nlm.nih.gov", "nist.gov", "nasa.gov"]),
    "money": (r"econom\w*|inflation|gdp|interest rates?|fed|federal reserve|earnings|revenue|10-?k|filing|company|compan\w*|market|bank|"
              r"mortgage|debt|trade|tariff\w*|recession", ["sec.gov", "fred.stlouisfed.org", "bls.gov", "data.worldbank.org", "ft.com"]),
    "people": (r"population|census|household|housing|unemploy\w*|employ\w*|jobs?|wages?|salar\w*|income|poverty|statistic\w*|how many people|"
               r"demographic\w*", ["census.gov", "bls.gov", "data.gov", "data.worldbank.org"]),
    "law": (r"law|laws|legal|bill|congress|senat\w*|act|regulation\w*|rule|rules|executive order|federal|agency|constitution\w*|court",
            ["congress.gov", "federalregister.gov", "data.gov"]),
    "news": (r"news|today|yesterday|this (week|month|year)|latest|recent\w*|current|happen\w*|president|minister|war|election|20[2-9]\d",
             ["apnews.com", "reuters.com", "bbc.com", "propublica.org"]),
}


def topics(question):
    return [name for name, (pattern, _) in TRUSTED.items() if re.search(rf"\b({pattern})\b", question, re.I)]


def rank(host, sites):
    """0 for the best source; None for a site that is on no trusted list."""
    everywhere = [site for _, listed in TRUSTED.values() for site in listed]
    for order, group in ((0, sites), (100, everywhere)):
        for i, site in enumerate(group):
            if host == site or host.endswith("." + site):
                return order + i
    return 50 if re.search(r"\.(gov|edu|mil|int)$|\.(gov|ac|edu)\.[a-z]{2}$", host) else None


def pages(question, words):
    """Up to 3 pages about the question, really opened and read: trusted ones, or the open web only when none can be."""
    import skills
    every, words = words, [w for w in words if w not in skills.VAGUE] or words  # "who directed jaws" is about jaws
    how = READ * (2 if re.match(r"\W*(how|recipe|best way)\b", question, re.I) else 1)  # steps take more room
    sites = list(dict.fromkeys(site for t in topics(question) for site in TRUSTED[t][1]))
    scope = " OR ".join(f"site:{site}" for site in sites[:6])
    pool = ThreadPoolExecutor(10)
    timely = bool(skills.TIMELY.search(question))  # who's on when: known to the organizer's own site, seldom to a .gov one
    when = skills.dated(question)
    place = skills.place_in(when).split()[:1] if timely else []  # a concert in another city is no answer
    searches = [pool.submit(skills.search_results, q) for q in ([when] if timely else [f"{question} ({scope})", question] if sites else [question])]  # each one uses up a free allowance
    wait(searches, timeout=4.5)
    links, hosts, listed = [], set(), {}
    for title, snippet, url in (r for s in searches if s.done() and not s.exception() for r in s.result()):
        host = (urllib.parse.urlparse(url).hostname or "").removeprefix("www.")
        if host and host not in hosts and not FORUMS.search(host):
            hosts.add(host)
            links.append((rank(host, sites), url))
            listed[url] = (title, snippet, host)
    if all(s.done() and s.exception() for s in searches):
        print("References:", searches[0].exception())
    trusted = sorted((x for x in links if x[0] is not None), key=lambda x: x[0])[:5]
    chosen = links[:6] if timely else trusted + [x for x in links if x[0] is None][:3]

    def fits(p):
        if not about(words, p["title"], p["text"]) or shared(place, p["title"] + p["text"]) < len(place):
            return False
        # a shop's page has "open", "new" and "day" somewhere: for a schedule, its title and summary must be about it too
        return not timely or 2 * shared(words, p["title"] + " " + " ".join(listed.get(p["url"], ("", ""))[:2])) > len(set(words))

    jobs = [(r, pool.submit(skills.page, url)) for r, url in chosen]

    def first(r, p):
        """Whether a page goes before the others: a trusted site, if its title is about the question. Court records and
        old speeches on .gov sites mention nearly everything once."""
        return timely or (r is not None and 2 * shared(words, p["title"]) >= len(set(words)))

    good, ranks = 0, {j: r for r, j in jobs}
    try:
        for job in as_completed(ranks, timeout=WAIT - 3.5):
            good += not job.exception() and first(ranks[job], job.result()) and fits(job.result())
            if good == 2:  # enough to answer from: don't wait for the slowest site
                break
    except TimeoutError:
        pass
    pool.shutdown(wait=False, cancel_futures=True)
    found = {True: [], False: []}
    for r, job in jobs:
        if job.done() and not job.exception() and len(job.result()["text"]) > 200 and job.result()["title"]:
            p = job.result()
            if fits(p):  # one shared word isn't enough
                text = passage(p["text"], keywords(when), READ * 2) if timely else passage(p["text"], every, how)
                if listed.get(p["url"], ("", ""))[1]:
                    text = f"{listed[p['url']][1]}\n{text}"  # the search engine's own pick first: pages often start with menus
                if timely and p.get("times"):  # the dates that match the question first
                    text = "\n".join(sorted(p["times"], key=lambda x: not _on(x, question))[:12]) + "\n" + text
                found[first(r, p)].append({**finish(p), "text": text, "trusted": r is not None})
    if len(found[True]) < 2 and (timely or not (found[True] or found[False])):  # many sites refuse programs: what the search says about them
        opened = {s["url"] for s in found[True]}
        found[True] += [{**finish({"title": listed[url][0], "site": listed[url][2], "url": url}), "trusted": r is not None,
                         "text": "(Only the search result's summary; the page itself wasn't read.) " + listed[url][1]}
                        for r, url in links[:6] if url not in opened and about(words, *listed[url][:2])
                        and shared(place, " ".join(listed[url][:2])) == len(place)]
    found[False].sort(key=lambda s: -shared(every, s["title"]))
    best = found[True][:3] or found[False][:3]
    if best:  # what most pages agree on, in case the opened ones miss the point
        best[0]["others"] = "\n".join(f"- {t}: {s[:160]}" for u, (t, s, _) in listed.items() if u not in {b["url"] for b in best})[:900]
    return best


def _on(line, question):
    """Whether an event's line is on one of the days the question means."""
    import skills
    from datetime import date
    return any(d.isoformat() in line for d in skills.days_meant(question, date.today()))


def about(words, title, text):
    """Whether a page or paper is really about the question: most of its main words are there, or both when it has two."""
    if len(set(words)) == 2:
        return shared(words, f"{title} {text}") == 2
    return shared(words, f"{title} {text}") >= max(1, round(len(set(words)) * .7))


def _words_in(node):
    return " ".join("".join(node.itertext()).split()) if node is not None else ""


def pubmed(words):
    """Medical papers, from the U.S. National Library of Medicine's own service."""
    import skills
    from xml.etree import ElementTree
    base = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/"
    ids = json.loads(skills.web(base + "esearch.fcgi?" + urllib.parse.urlencode(
        {"db": "pubmed", "term": " ".join(words[:6]), "retmode": "json", "retmax": 5, "sort": "relevance"})))["esearchresult"]["idlist"]
    if not ids:
        return []
    out = []
    for a in ElementTree.fromstring(skills.web(base + f"efetch.fcgi?db=pubmed&retmode=xml&id={','.join(ids)}")).iter("PubmedArticle"):
        title, text = _words_in(a.find(".//ArticleTitle")).rstrip("."), " ".join(_words_in(x) for x in a.iter("AbstractText"))
        names = [f"{x.findtext('LastName')}, {' '.join(c + '.' for c in x.findtext('Initials') or '')}" if x.findtext("LastName")
                 else x.findtext("CollectiveName") or "" for x in a.findall(".//AuthorList/Author")]
        year = a.findtext(".//JournalIssue/PubDate/Year") or (a.findtext(".//JournalIssue/PubDate/MedlineDate") or "")[:4]
        doi, number = a.findtext(".//ArticleIdList/ArticleId[@IdType='doi']"), a.findtext(".//PMID")
        if title and text and about(words, title, text) and a.find(".//RetractionNotice") is None and "Retracted" not in " ".join(
                x.text or "" for x in a.iter("PublicationType")):
            out.append({**finish({"title": title, "names": [n for n in names if n], "date": year, "site": "", "journal": a.findtext(".//Journal/Title") or "",
                                  "volume": a.findtext(".//JournalIssue/Volume") or "", "issue": a.findtext(".//JournalIssue/Issue") or "",
                                  "pages": a.findtext(".//MedlinePgn") or "",
                                  "url": f"https://doi.org/{doi}" if doi else f"https://pubmed.ncbi.nlm.nih.gov/{number}/"}),
                        "text": text[:READ], "trusted": True})
    return out[:2]


def arxiv(words):
    """Papers in physics, math and computing, from arXiv's own service. They're preprints, and the model is told so."""
    import skills
    from xml.etree import ElementTree
    at = "{http://www.w3.org/2005/Atom}"
    feed = ElementTree.fromstring(skills.web("https://export.arxiv.org/api/query?" + urllib.parse.urlencode(
        {"search_query": " AND ".join(f"all:{w}" for w in words[:5]), "max_results": 5, "sortBy": "relevance"})))
    out = []
    for e in feed.iter(at + "entry"):
        title, text = _words_in(e.find(at + "title")), _words_in(e.find(at + "summary"))
        number = re.sub(r"v\d+$", "", (e.findtext(at + "id") or "").split("/abs/")[-1])
        if number and about(words, title, text):
            out.append({**finish({"title": title, "names": [person(x.text or "") for x in e.iter(at + "name")], "date": (e.findtext(at + "published") or "")[:4],
                                  "site": "arXiv", "note": f" (arXiv:{number})", "url": f"https://arxiv.org/abs/{number}"}),
                        "text": "(A preprint: other scientists may not have checked it yet.) " + text[:READ], "trusted": True})
    return out[:1]


def federal_register(words):
    """U.S. rules, proposed rules and executive orders, from the Federal Register's own service."""
    import skills
    found = json.loads(skills.web("https://www.federalregister.gov/api/v1/documents.json?" + urllib.parse.urlencode(
        [("conditions[term]", " ".join(words[:6])), ("per_page", 5), ("order", "relevance")]
        + [("fields[]", f) for f in ("title", "abstract", "publication_date", "html_url", "agencies")])))
    return [{**finish({"title": d["title"], "names": [(d.get("agencies") or [{}])[-1].get("name") or ""], "date": d["publication_date"],
                       "site": "Federal Register", "url": d["html_url"]}), "text": d["abstract"][:READ], "trusted": True}
            for d in found.get("results") or [] if d.get("abstract") and about(words, d["title"], d["abstract"])][:1]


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
    """(pages and papers read, a function giving the books found) for a question; both empty when offline or nothing fits.
    Books are only listed under the answer, so the answer doesn't wait for that search."""
    import skills
    import wiki
    question = core(question)
    if re.search(r"\bwikipedia\b", question, re.I) and (found := wiki.find(question)):  # asked for by name
        return found, list
    if name := skills.league(question):  # who plays when: a real schedule, not whatever page a search turns up
        try:
            text = skills.get_games(question)
            return [{**finish({"title": f"{name} scoreboard", "author": "ESPN", "site": "ESPN", "url": text.rsplit(" ", 1)[1].rstrip(")")}),
                     "text": text, "trusted": True}], list
        except Exception as error:
            print("Games:", error)
    words, kinds = keywords(skills.timeless(question)), topics(question)
    pool = ThreadPoolExecutor(5)
    services = [f for f, wanted in ((pubmed, {"health"}), (arxiv, {"science", "tech"}), (federal_register, {"law"})) if words and wanted & set(kinds)]
    shelf = pool.submit(books, words)
    jobs = [pool.submit(pages, question[:200], words), *(pool.submit(f, words) for f in services)]
    wait(jobs, timeout=WAIT)
    pool.shutdown(wait=False)
    for job in jobs:
        if job.done() and job.exception():
            print("References:", job.exception())
    def library():
        try:
            return shelf.result(timeout=2)
        except Exception as error:
            print("References: books:", error or "too slow")
            return []

    read, *papers = [job.result() if job.done() and not job.exception() else [] for job in jobs]
    papers = [s for group in papers for s in group]
    if papers:  # primary sources first; an ordinary web page isn't needed beside them
        read = [s for s in read if s["trusted"]]
    # offline, or nothing found: the downloaded Wikipedia, if there is one. Never beside or before a real source
    return list({s["url"]: s for s in papers + read}.values())[:3] or wiki.find(question), library


def notes(sources):
    """What the model gets to answer from."""
    return ("[Sources Gizmo just opened. Answer from them, not from memory. After each fact, cite its source exactly as shown in "
            "the brackets. " + ("These come from an offline copy of Wikipedia, so they may be out of date. " if any(s.get("offline") for s in sources) else "")
            + "Take numbers from the first source that has them. If they don't answer the question, use web_search if you have it; otherwise say so. Don't write a reference list; the app adds it.\n\n"
            + "\n\n".join(f"({s['short']}) {s['title']}\n{s['text']}" for s in sources)
            + ("\n\nOther search results, to compare with:\n" + sources[0]["others"] if sources and sources[0].get("others") else "") + "]")


def listing(answer, sources, library, own_list=False):
    """The reference list that goes under an answer."""
    if sources and all(s.get("offline") for s in sources):
        out = ["## From your offline Wikipedia (anyone can edit it, so check anything important)\n" + "\n".join("- " + apa(s) for s in sources)]
        return "\n\n".join(out + (["## Nonfiction books on this (not read by Gizmo)\n" + "\n".join("- " + apa(b) for b in library)] if library else []))
    cited = [s for s in sources if s["short"].rsplit(", ", 1)[0].strip('"').lower() in answer.lower()]
    heading = "Sources Gizmo opened" if own_list else "References" if cited else "References to check this against"
    if sources and not any(s.get("trusted", True) for s in cited or sources):
        heading += " (ordinary websites: no trusted source was found)"
    out = []
    if cited or sources:
        out.append(f"## {heading}\n" + "\n".join("- " + apa(s) for s in sorted(cited or sources, key=lambda s: (s["who"] or s["title"]).lower())))
    if library:
        out.append("## Nonfiction books on this (not read by Gizmo)\n" + "\n".join("- " + apa(b) for b in library))
    return "\n\n".join(out) or "No sources could be found for this just now, so treat it as unchecked."
