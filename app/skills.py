"""Things Gizmo can do: weather (Open-Meteo), stocks, web search and pages, your files and skills."""
import functools
import importlib.util
import json
import os
import queue
import random
import re
import sys
import threading
import time
import ssl
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
_file = HERE / "settings.json"
SETTINGS = json.loads(_file.read_text(encoding="utf-8-sig")) if _file.exists() else {}
moves = []  # drive commands that wait until the robot stops talking
_car = None
PINS = {"left": (17, 27), "right": (23, 24)}  # GPIO numbers: (forward, backward)


# Everything Gizmo fetches from the internet: TLS 1.3 when the site offers it and never below TLS 1.2,
# only forward-secret AES-GCM or ChaCha20 ciphers, and certificates always checked.
TLS = ssl.create_default_context()
TLS.minimum_version = ssl.TLSVersion.TLSv1_2
TLS.set_ciphers("ECDHE+AESGCM:ECDHE+CHACHA20")  # TLS 1.2 only; TLS 1.3's ciphers are all of this kind


class _NoDowngrade(urllib.request.HTTPRedirectHandler):
    """An encrypted page may not send Gizmo on to an unencrypted one."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if req.full_url.startswith("https:") and not newurl.startswith("https:"):
            raise urllib.error.URLError("refused a redirect from an encrypted page to an unencrypted one")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


OPENER = urllib.request.build_opener(urllib.request.HTTPSHandler(context=TLS), _NoDowngrade)


def fetch(url, **params):
    with OPENER.open(f"{url}?{urllib.parse.urlencode(params)}", timeout=10) as r:
        return json.load(r)


def sky(code):
    for top, words in [(0, "clear"), (3, "partly cloudy or overcast"), (48, "foggy"), (67, "rainy"),
                       (77, "snowy"), (82, "rain showers"), (86, "snow showers"), (99, "thunderstorms")]:
        if code <= top:
            return words
    return "unknown"


def get_weather(city: str = "") -> str:
    """Get today's and tomorrow's weather.

    Args:
        city: City name, optionally followed by a comma and state. Empty means the user's home city.
    """
    city = city or SETTINGS.get("city", "")
    if not city:
        return "No city given. Ask the user which city."
    name, _, region = (part.strip() for part in city.partition(","))
    found = fetch("https://geocoding-api.open-meteo.com/v1/search", name=name, count=10).get("results")
    if not found:
        return f"No place called {city}."
    place = next((p for p in found if region and p.get("admin1", "").lower() == region.lower()), found[0])
    w = fetch("https://api.open-meteo.com/v1/forecast",
              latitude=place["latitude"], longitude=place["longitude"],
              current="temperature_2m,weather_code",
              daily="weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max",
              temperature_unit="fahrenheit", forecast_days=2, timezone="auto")
    now, day = w["current"], w["daily"]
    lines = [f"{place['name']}, {place.get('admin1', '')}. Now {now['temperature_2m']} F, {sky(now['weather_code'])}."]
    for i, label in enumerate(["Today", "Tomorrow"]):
        lines.append(f"{label}: {sky(day['weather_code'][i])}, high {day['temperature_2m_max'][i]} F, "
                     f"low {day['temperature_2m_min'][i]} F, "
                     f"{day['precipitation_probability_max'][i]}% chance of precipitation.")
    return " ".join(lines)


INDEXES = {"^GSPC": "S&P 500", "^DJI": "Dow Jones", "^IXIC": "Nasdaq", "^RUT": "Russell 2000"}


def web(url, data=None, timeout=10, **headers):
    request = urllib.request.Request(url, data, {"User-Agent": "Mozilla/5.0", **headers})  # Yahoo refuses requests without one
    with OPENER.open(request, timeout=timeout) as r:
        return r.read()


def get_stocks(symbols: str = "") -> str:
    """Get stock market prices: the top indexes, or the stocks named.

    Args:
        symbols: Ticker symbols separated by commas, like "AAPL, TSLA". Empty means the top indexes.
    """
    # shortcut: Yahoo's free, unofficial feed; switch to a paid quote service if it stops answering
    wanted = {s.strip().upper(): s.strip().upper() for s in symbols.split(",") if s.strip()} or INDEXES
    lines = []
    for symbol, name in wanted.items():
        try:
            meta = json.loads(web("https://query1.finance.yahoo.com/v8/finance/chart/"
                                  f"{urllib.parse.quote(symbol)}?range=1d&interval=1d"))["chart"]["result"][0]["meta"]
            now, before = meta["regularMarketPrice"], meta["chartPreviousClose"]
            lines.append(f"{name} {now:,.2f}, {'up' if now >= before else 'down'} {abs(now - before) / before:.1%} today.")
        except Exception as error:
            print("Stocks:", symbol, error)
            lines.append(f"No price found for {name}.")
    return " ".join(lines)


def _text(html):
    """The readable words of a web page."""
    from html.parser import HTMLParser

    class Words(HTMLParser):
        skip, out = 0, []

        def handle_starttag(self, tag, attrs):
            self.skip += tag in ("script", "style", "noscript", "svg", "head")

        def handle_endtag(self, tag):
            self.skip -= tag in ("script", "style", "noscript", "svg", "head") and self.skip > 0

        def handle_data(self, data):
            if not self.skip:
                self.out.append(data)

    w = Words()
    w.out = []
    w.feed(html)
    return " ".join(" ".join(w.out).split())


# Wikipedia, its sister sites, and sites that republish its articles: never a source
NOT_SOURCES = re.compile(r"(^|\.)(wikipedia|wikimedia|wiktionary|wikiquote|wikibooks|wikiversity|wikidata|wikiwand|dbpedia|alchetron|"
                         r"infogalactic|everybodywiki|wikizero|kiddle|fandom)\.\w+$", re.I)


NEWS = re.compile(r"\b(news|headlines?|latest|newest|breaking|recent(ly)?|today|this (week|month)|happening)\b", re.I)
ASKED = ""  # what the user asked, so a search can be checked against it


def current(query):
    """A search for something current, without an old year the model made up: it was trained years ago and thinks it still is."""
    if not (NEWS.search(query) or re.search(rf"{NEWS.pattern}|\b(current(ly)?|right now)\b", ASKED, re.I)):
        return query
    months = "Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec"
    clean = re.sub(rf"\b(?:(?:{months})[a-z]*\.?\s+(?:\d{{1,2}},?\s+)?)?(20\d\d)\b",
                   lambda m: "" if int(m[1]) < time.localtime().tm_year and m[1] not in ASKED else m[0], query, flags=re.I)
    return " ".join(clean.split()) or query


def feed(url):
    """The entries of a news or search feed: {title, text, link, site, when}."""
    from email.utils import parsedate_to_datetime
    from xml.etree import ElementTree
    found = []
    for item in ElementTree.fromstring(web(url)).iter("item"):
        got = {child.tag.split("}")[-1].lower(): child.text or "" for child in item}
        link = got.get("link", "").strip()
        if "bing.com/news/apiclick" in link:  # Bing's wrapper around the real address
            link = urllib.parse.parse_qs(urllib.parse.urlparse(link).query).get("url", [link])[0]
        try:
            when = parsedate_to_datetime(got.get("pubdate", "")).astimezone()
        except ValueError:
            when = None
        site = got.get("source", "").strip()
        title = _text(got.get("title", "")).removesuffix(f" - {site}")  # Google adds the site to each title
        host = urllib.parse.urlparse(link).hostname or ""
        if title and link.startswith("http") and not NOT_SOURCES.search(host):
            found.append({"title": title, "text": _text(got.get("description", "")), "link": link, "when": when,
                          "site": site.removesuffix(" on MSN") or host.removeprefix("www.")})
    return found


_resting = {}  # {engine: when to try it again}: one that asks "are you a robot?" is left alone for a while


def first_that_answers(engines):
    """The results of the first (name, search) that has any. An error only when none could be reached."""
    problems, failed = [], []
    for name, search in engines:
        if _resting.get(name, 0) > time.time():
            problems.append(f"{name} is not answering")
            continue
        try:
            if found := search():
                for silent in failed:  # others didn't answer while this one did: not our connection, so skip them for a while
                    _resting[silent] = time.time() + 600
                return found
        except Exception as error:
            print(f"Search: {name}: {error}")
            problems.append(f"{name}: {error}")
            failed.append(name)
            if isinstance(error, (PermissionError, urllib.error.HTTPError)):  # it refused, unlike being offline
                _resting[name] = time.time() + 600
    if len(problems) == len(engines):
        _resting.clear()
        raise OSError("no search service could be reached (" + "; ".join(problems) + ")")
    return []


def _duckduckgo(query):
    html = web("https://html.duckduckgo.com/html/?" + urllib.parse.urlencode(
        {"q": query, **({"df": "m"} if NEWS.search(query) else {})}), timeout=2).decode("utf-8", "replace")  # df=m: the past month
    if "anomaly" in html and "result__a" not in html:
        raise PermissionError("it asked whether Gizmo is a robot")
    found = re.findall(r'class="result__a"[^>]*href="([^"]+)"[^>]*>(.*?)</a>.*?class="result__snippet"[^>]*>(.*?)</a>', html, re.S)
    return [(_text(title), _text(snippet), urllib.parse.unquote(re.search(r"uddg=([^&]+)", link)[1]) if "uddg=" in link else link)
            for link, title, snippet in found if "duckduckgo.com/y.js" not in link]  # y.js links are ads


def _tavily(query):
    """Tavily: a search service for AI assistants, free without a key up to a limit it doesn't publish (then it answers 429)."""
    found = json.loads(web("https://api.tavily.com/search", json.dumps({"query": query, "max_results": 8}).encode(), timeout=3,
                           **{"Content-Type": "application/json", **({"Authorization": "Bearer " + SETTINGS["tavily_key"]} if SETTINGS.get("tavily_key")
                                                                     else {"X-Tavily-Access-Mode": "keyless"})}))["results"]
    return [(r.get("title") or r["url"], " ".join((r.get("content") or "").split())[:400], r["url"]) for r in found]


def place_in(question):
    """The place in "concerts in chicago this weekend": "chicago"."""
    m = re.search(r"\bin ((?!the\b|a\b|an\b|my\b|theat|store|stock|town\b|(?:19|20)\d\d|" + MONTHS + r")[a-z]{3,}(?: (?!this|next|on|tonight|tomorrow|today|for|and|or|"
                  + MONTHS + r")[a-z]+)?)", question.lower())
    return m[1] if m else ""


MONTHS = "january|february|march|april|may|june|july|august|september|october|november|december"


def timeless(question):
    """What a question is about, without the words for when: "what time does target close tonight" is about target, close."""
    return re.sub(rf"\bwhat time\b|\b(this|next|last) (week|weekend|month)\b|\b(tonight|tomorrow|today|yesterday|({MONTHS})( \d{{1,2}})?( 20\d\d)?)\b",
                  "", question, flags=re.I)


# words that say little about the subject: "who made the song cotton eye joe" is about cotton eye joe
VAGUE = set("buy get find recipe recipes sing sings sang sung song songs first last next best new old good invented wrote write written writer made make makes create created maker play plays played actor band artist singer author movie movies film show book direct directed director built build builds founded found founder discovered painted painter designed sold started starring star starred fix repair replace remove clean cook bake grow choose use used work works working happen happens happened called name named cost costs live lives lived stand stands mean means meaning kind type types thing things people person good bad safe really actually world".split())


def _bing(query):
    """Bing's feed takes a question's first words literally ("whats the best way" finds WhatsApp and Best Buy). So: ask it
    the question and its main words, and put the pages that mention most of them first."""
    import refs
    plain = refs.core(re.sub(r"\(site:.*\)", "", query))
    words = refs.keywords(timeless(plain))
    place = place_in(plain).split()
    vague = [w for w in words if w in VAGUE]
    main = place + [w for w in words if w not in place and w not in vague]
    asked = re.sub(r"^\W*what'?s\b", "what is", plain.strip(), flags=re.I)
    # "how does a car engine work" finds the word "does": also without its opening
    bare = re.sub(r"^\W*(who|what|when|where|why|how|which|is|are|do|does|did|can|should)\b( (is|are|was|were|do|does|did|can|should|the|a|an|i|you|we|to|best way|way))*\b", "", asked, flags=re.I).strip()
    asks = dict.fromkeys(q for q in (asked, bare, " ".join(main), " ".join(main + vague)) if q.strip())
    found = {}
    with ThreadPoolExecutor(4) as pool:
        for results in pool.map(lambda q: feed("https://www.bing.com/search?" + urllib.parse.urlencode({"q": q, "format": "rss"})), asks):
            for r in results:
                found.setdefault(r["link"], (r["title"], r["text"], r["link"]))
    return sorted(found.values(), key=lambda r: -refs.shared(words, f"{r[0]} {r[1]}"))


def search_results(query):
    """[(title, snippet, link)] for a web search, without Wikipedia."""
    # shortcut: free, no key needed; switch to a paid search API if all start refusing
    results = first_that_answers([
        ("DuckDuckGo", lambda: _duckduckgo(query)),
        ("Tavily", lambda: _tavily(query)), ("Bing", lambda: _bing(query))])
    import refs
    main = set(refs.keywords(NEWS.sub("", timeless(refs.core(re.sub(r"\(site:.*\)", "", query)))))) - VAGUE
    # at least half of what it's about: a film called "Made" is no answer to who made a song
    return [r for r in results if not NOT_SOURCES.search(urllib.parse.urlparse(r[2]).hostname or "")
            and 2 * refs.shared(main, f"{r[0]} {r[1]}") >= len(main)][:8]


def headlines(topic):
    """News from the past week about a topic; empty means the top stories."""
    bing = "https://www.bing.com/news/search?" + urllib.parse.urlencode({"q": topic, "format": "rss"})
    google = "https://news.google.com/rss" + ("/search" if topic else "") + "?" + urllib.parse.urlencode(
        {**({"q": f"{topic} when:7d"} if topic else {}), "hl": "en-US", "gl": "US", "ceid": "US:en"})
    engines = [("Bing News", lambda: feed(bing + "&qft=interval%3d%228%22")), ("Google News", lambda: feed(google))]
    return first_that_answers(engines if topic else engines[1:])


def _news_lines(found):
    lines = []
    for r in found:
        date = f"{r['when']:%Y, %B} {r['when'].day}" if r["when"] else "n.d."
        about = f"\n   {r['text'][:220]}" if r["text"] and not r["text"].startswith(r["title"][:40]) else ""
        lines.append(f"- {r['title']} ({r['site']}){about}\n   Reference: {r['title'].rstrip('.')}. ({date}). {r['site']}. {r['link']}")
    return "\n".join(lines)


def web_search(query: str) -> str:
    """Search the internet. Use it for anything current or that you don't know.

    Args:
        query: What to search for, in a few words.
    """
    import refs
    import wiki
    found = []
    try:
        results = search_results(query)[:6]
    except OSError:  # offline: the downloaded Wikipedia, if there is one
        results = []
        if not wiki.installed():
            raise
    if not results and (articles := wiki.find(query)):
        FOUND.extend(articles)
        return "From the offline copy of Wikipedia (it may be out of date):\n" + "\n".join(f"- ({s['short']}) {s['title']}: {s['text']}" for s in articles)
    for title, snippet, link in results:
        source = {**refs.finish({"title": title, "site": (urllib.parse.urlparse(link).hostname or "").removeprefix("www."), "url": link}), "trusted": True}
        FOUND.append(source)  # for the reference list, which code writes
        found.append(f"- ({source['short']}) {title}: {snippet} {link}")
    if NEWS.search(query):  # search pages for "latest news" are mostly front pages; the stories are in the news feeds
        try:
            found.append("From the news this week:\n" + _news_lines(headlines(NEWS.sub("", query).strip())[:5]))
        except OSError as error:
            print("News:", error)
    return "\n".join(found) or "Nothing about this was found. Tell the user you couldn't find it. Don't guess, and don't name any source."


def _times(html):
    """Event dates and opening hours a page gives to search engines, as short lines."""
    lines = []

    def walk(node):
        if isinstance(node, list):
            for x in node:
                walk(x)
        elif isinstance(node, dict):
            if node.get("startDate") and node.get("name"):
                place = node.get("location")
                place = place[0] if isinstance(place, list) and place else place
                place = place.get("name") if isinstance(place, dict) else place
                lines.append(_text(f"{node['name']}: {str(node['startDate'])[:16].replace('T', ' ')}" + (f", {place}" if isinstance(place, str) else "")))
            for h in node.get("openingHoursSpecification") or [] if isinstance(node.get("openingHoursSpecification"), list) else []:
                if isinstance(h, dict) and h.get("opens"):
                    day = h.get("dayOfWeek") or h.get("validFrom") or ""
                    day = ", ".join(str(d).split("/")[-1] for d in (day if isinstance(day, list) else [day]))
                    lines.append(f"Open {day} {h['opens']} to {h.get('closes', '')}")
            for x in node.values():
                walk(x)

    for data in re.findall(r"<script[^>]*ld\+json[^>]*>(.*?)</script>", html, re.I | re.S):
        try:
            walk(json.loads(data, strict=False))
        except (ValueError, RecursionError):
            continue
    return list(dict.fromkeys(lines))


def page(url):
    """A web page's words and what a reference needs: title, author, date, site and address."""
    import ipaddress
    import socket
    parts = urllib.parse.urlparse(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ValueError("that is not a web address")
    for info in socket.getaddrinfo(parts.hostname, None):  # public sites only: never this computer or the home network
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
            raise ValueError("Gizmo only reads public web pages")
    plain = ""
    if parts.scheme == "http":  # the encrypted version of the page first
        try:
            html = web("https" + url[4:]).decode("utf-8", "replace")
            url = "https" + url[4:]
        except Exception:
            html = web(url).decode("utf-8", "replace")
            plain = "Note: this site has no encrypted (HTTPS) version, so it was read unencrypted.\n"
    else:
        html = web(url).decode("utf-8", "replace")

    if html.startswith("%PDF"):
        raise ValueError("that is a PDF, not a web page")
    tags = {}  # what a reference needs, when the page says it
    for tag in re.findall(r"<meta\b[^>]*>", html, re.I):
        parts_of = {k.lower(): a or b for k, a, b in re.findall(r"""([\w:-]+)\s*=\s*(?:"([^"]*)"|'([^']*)')""", tag)}
        if key := (parts_of.get("name") or parts_of.get("property") or "").lower():
            tags.setdefault(key, []).append(_text(parts_of.get("content", "")))

    def meta(*names):
        return next((" and ".join(tags[n]) if "author" in n else tags[n][0] for n in names if any(tags.get(n, []))), "")

    def article(*patterns):  # many sites say it only in the data they give search engines
        data = " ".join(re.findall(r"<script[^>]*ld\+json[^>]*>(.*?)</script>", html, re.I | re.S))
        found = next((m[1] for x in patterns if (m := re.search(x, data, re.S))), "")
        return _text(json.loads(f'"{found}"')) if found and "\n" not in found else ""

    title = meta("og:title", "citation_title") or _text((re.search(r"<title[^>]*>(.*?)</title>", html, re.I | re.S) or [None, ""])[1])
    author = meta("citation_author", "author", "article:author") or article(
        r'"author"\s*:\s*[\[{][^\]}]*?"name"\s*:\s*"((?:[^"\\]|\\.)+)"', r'"author"\s*:\s*"((?:[^"\\]|\\.)+)"')
    date = (meta("article:published_time", "citation_publication_date", "citation_date", "date", "pubdate")
            or article(r'"datePublished"\s*:\s*"([^"]+)"')).replace("/", "-")
    return {"title": title, "author": author, "url": url, "plain": plain, "times": _times(html), "text": _text(html), "date": date,
            "site": meta("og:site_name") or parts.hostname.removeprefix("www.")}


def read_webpage(url: str) -> str:
    """Read the words on a web page.

    Args:
        url: The page's full address, starting with http:// or https://.
    """
    p = page(url)
    about = "\n".join(f"{name}: {p[key]}" for name, key in (("Title", "title"), ("Author", "author"), ("Published", "date"),
                                                            ("Site", "site"), ("URL", "url")) if p[key])
    # shortcut: the first 6,000 characters, so a small model isn't overrun
    return p["plain"] + about + "\n\n" + (p["text"][:6000] or "The page had no readable text.")


def get_news(topic: str = "") -> str:
    """Get this week's news headlines about any topic, with dates, sources and links.

    Args:
        topic: What the news should be about, in a few words, such as "AI and tech stocks" or "Indiana weather".
            Empty means the top stories.
    """
    if re.search(r"\bstocks?\b|\bmarkets?\b", ASKED, re.I) and not re.search(r"stock|market", topic, re.I):
        topic = f"{topic} stock market".strip()
    return _news_lines(headlines(NEWS.sub("", topic).strip())[:8]) or f"No news about {topic} this week."


# league: (its words in a question, its address at ESPN). Team names lead to the league most people mean by them.
LEAGUES = {
    "College football": (r"college football|ncaa football|\bcfp\b|bowl games?", "football/college-football"),
    "College basketball": (r"college basketball|ncaa basketball|march madness", "basketball/mens-college-basketball"),
    "WNBA": (r"\bwnba\b", "basketball/wnba"),
    "NFL": (r"\bnfl\b|super bowl|\b(49ers|bears|bengals|bills|broncos|browns|buccaneers|cardinals|chargers|chiefs|colts|commanders|"
            r"cowboys|dolphins|eagles|falcons|giants|jaguars|jets|lions|packers|panthers|patriots|raiders|rams|ravens|saints|"
            r"seahawks|steelers|texans|titans|vikings)\b", "football/nfl"),
    "NBA": (r"\bnba\b|\b(76ers|bucks|bulls|cavaliers|celtics|clippers|grizzlies|hawks|heat|hornets|jazz|kings|knicks|lakers|magic|"
            r"mavericks|nets|nuggets|pacers|pelicans|pistons|raptors|rockets|spurs|suns|thunder|timberwolves|trail blazers|warriors|"
            r"wizards)\b", "basketball/nba"),
    "MLB": (r"\bmlb\b|world series|major league baseball", "baseball/mlb"),
    "NHL": (r"\bnhl\b|stanley cup", "hockey/nhl"),
    "Premier League": (r"premier league|\bepl\b", "soccer/eng.1"),
    "Champions League": (r"champions league", "soccer/uefa.champions"),
    "MLS": (r"\bmls\b", "soccer/usa.1"),
}
WHEN = re.compile(r"\b(schedules?|scores?|tonight|today|tomorrow|yesterday|last night|week(end)?|next|playing|what time|right now|live|"
                  r"when('?s| is| are| do| does)|who('?s| is) playing|(mon|tues|wednes|thurs|fri|satur|sun)day)\b", re.I)


# anything that happens at a time: shows, concerts, opening hours, releases, deadlines, holidays
TIMETABLE = r"schedules?|timetables?|line-?ups?|show ?times?|(opening|business|store|holiday) hours|events?|concerts?|release dates?|on tv"
TIMELY = re.compile(rf"\b({TIMETABLE}|what time|tonight|tomorrow|(this|next) (week|weekend|month)|premieres?|deadlines?|"
                    r"(is|are|be) .*\b(open|closed)\b|when('?s| is| are| do| does| will)\b.*\b(next|open|close|start|begin|end|air|"
                    r"com(e|es|ing)|releas\w+|premiere|play|due|sale|season|this|20\d\d))\b", re.I)


def dated(question):
    """The question as a search: "this weekend" becomes real dates, and "near me" the user's city."""
    from datetime import date
    if days := days_meant(question, date.today()):
        question += " " + " ".join(f"{d:%B} {d.day}" for d in days) + f" {days[-1].year}"
    if city := SETTINGS.get("city"):
        question = re.sub(r"\b(near me|nearby|around here|in town)\b", f"in {city}", question, flags=re.I)
    return question


def league(question):
    """The league a question about games now or soon is about, or None. History ("who won in 1998") is for a web search."""
    this = time.localtime().tm_year
    if not WHEN.search(question) or any(int(y) not in (this, this + 1) for y in re.findall(r"\b(?:19|20)\d\d\b", question)):
        return None
    # a team's name can be an ordinary word: "any jazz concerts tonight" isn't about Utah
    team = (re.search(r"\b(games?|play(s|ing|offs?)?|scores?|vs|versus|against|win(ning)?|kick ?off|tip ?off|season|schedules?)\b", question, re.I)
            and not re.search(r"\b(concerts?|festivals?|music|bands?|songs?|albums?|movies?|films?|shows?|zoo|theat(er|re)s?|club)\b", question, re.I))
    return next((name for name, (words, _) in LEAGUES.items() if (m := re.search(words, question, re.I))
                 and (team or re.search(r"nfl|nba|super bowl", m[0], re.I) or name not in ("NFL", "NBA"))), None)


def days_meant(question, today):
    """The days a question is about; empty means the league's current week or day."""
    from datetime import timedelta
    q = question.lower()
    for words, days in (("yesterday|last night", [-1]), ("tomorrow", [1]), ("today|tonight|right now", [0])):
        if re.search(rf"\b({words})\b", q):
            return [today + timedelta(d) for d in days]
    if re.search(r"\blast weekend\b", q):
        return [today - timedelta(today.weekday() + 2 - i) for i in (0, 1)]
    if re.search(r"\bweekend\b", q):
        saturday = today + timedelta(5 - today.weekday())
        return [d for d in (saturday, saturday + timedelta(1)) if d >= today]
    for n, name in enumerate(("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")):
        if name in q:
            return [today + timedelta((n - today.weekday()) % 7)]
    return []


def get_games(question: str) -> str:
    """Get real game schedules, start times, TV channels and scores: NFL, NBA, WNBA, MLB, NHL, college football and
    basketball, Premier League, Champions League and MLS.

    Args:
        question: The league or team and the day, such as "NFL this weekend" or "Bulls tomorrow".
    """
    from datetime import datetime
    name = next((n for n, (words, _) in LEAGUES.items() if re.search(words, question, re.I)), None)
    if not name:
        return "Name a league: " + ", ".join(LEAGUES) + "."
    now = datetime.now().astimezone()
    days = days_meant(question, now.date())
    if name == "NFL" and "weekend" in question.lower() and "last" not in question.lower():
        days = []  # an NFL weekend runs from Thursday to Monday: the whole week
    # shortcut: ESPN's free, unofficial feed; switch to a paid sports service if it stops answering
    address = f"https://site.api.espn.com/apis/site/v2/sports/{LEAGUES[name][1]}/scoreboard"
    answers = [json.loads(web(address + (f"?dates={d:%Y%m%d}" if d else ""))) for d in days or [None]]
    info = (answers[0].get("leagues") or [{}])[0]
    kind = ((info.get("season") or {}).get("type") or {}).get("name", "")
    week = (answers[0].get("week") or {}).get("number") if name == "NFL" else None
    lines, games = [f"{name}, {kind}" + (f", Week {week}" if week else "") + "."], []
    later = [f"{e['label']} {e['detail']}" for part in info.get("calendar") or [] if isinstance(part, dict) and part.get("label") == "Postseason"
             for e in part.get("entries") or [] if e.get("endDate", "") > now.strftime("%Y-%m-%d")]
    if later and kind != "Postseason":
        lines.append("The playoffs have NOT started, so there are no playoff games yet. Playoff dates: " + "; ".join(later) + ".")
    for event in {e["id"]: e for a in answers for e in a.get("events") or []}.values():
        match, status = event["competitions"][0], event["status"]["type"]
        start = datetime.fromisoformat(event["date"].replace("Z", "+00:00")).astimezone()
        unset = "TBD" in status.get("shortDetail", "")
        when = f"{start:%A, %B} {start.day}" + ("" if unset else f", {start:%I:%M %p}".replace(", 0", ", "))
        tv = ", ".join(n for b in match.get("broadcasts") or [] for n in b.get("names") or [])
        if status["state"] != "pre":  # started or over: the score, home team last as in the name
            sides = sorted(match["competitors"], key=lambda c: c["homeAway"] == "home")
            when += ": " + ", ".join(f"{c['team']['displayName']} {c.get('score', '')}" for c in sides) + f" ({status.get('shortDetail', '')})"
        games.append((start, event["name"], f"- {event['name']}: {when}" + (f" on {tv}" if tv and status["state"] == "pre" else "")))
    games.sort(key=lambda g: g[0])
    team = re.search(LEAGUES[name][0], question, re.I)[0].lower()
    if mine := [g for g in games if team in g[1].lower()]:
        games = mine
    elif len(games) > 16:
        games = [g for g in games if (now - g[0]).total_seconds() < 86400][:16]
    lines += [g[2] for g in games] or ["No games then."]
    return "\n".join(lines) + f"\n(Times are this computer's own. Source: ESPN, https://www.espn.com/{ESPN_PAGES.get(name, name.lower())}/scoreboard)"


ESPN_PAGES = {"College football": "college-football", "College basketball": "mens-college-basketball",
              **dict.fromkeys(("Premier League", "Champions League", "MLS"), "soccer")}


APP = False  # True when the Gizmo app runs us: it sends typed messages and shows streamed replies
_typed = queue.Queue()  # messages typed in the app
_answers = queue.Queue()  # the user's answers to "may Gizmo use this tool?"
_listening = False


def _read_app():
    """Each line from the app is JSON: a reply, or {"typed": text, "files": [names sent with it]}."""
    for line in sys.stdin:
        try:
            msg = json.loads(line)
        except ValueError:
            continue
        if isinstance(msg, dict) and "typed" in msg:
            _typed.put((str(msg["typed"]), [str(n) for n in msg.get("files", [])][:15]))
        elif isinstance(msg, dict) and isinstance(msg.get("answer"), dict):
            _answers.put(msg["answer"])


def listen_to_app():
    global _listening
    if APP and not _listening:
        _listening = True
        threading.Thread(target=_read_app, daemon=True).start()


def _take(item):
    """A typed message's text; the files sent with it become ATTACHED, for this message only."""
    text, files = item if isinstance(item, tuple) else (item, [])
    ATTACHED[:] = files
    return text


def wait_typed(timeout=None):
    """Wait for a message typed in the app ("" after the timeout)."""
    try:
        return _take(_typed.get(timeout=timeout))
    except queue.Empty:
        return ""


def typed():
    """A message typed in the app, or None."""
    try:
        return _take(_typed.get_nowait())
    except queue.Empty:
        return None


KNOWLEDGE = HERE / "knowledge"  # files and pictures the user added
READ = KNOWLEDGE / ".read"  # text taken from PDFs and pictures, so each is read only once
SKILLS = HERE / "skills"  # one folder per skill, each with a SKILL.md
TEXT = {".txt", ".md", ".csv", ".tsv", ".json"}
SEEN = {".png", ".jpg", ".jpeg", ".webp"}  # what models take as they are
PICTURES = SEEN | {".gif", ".bmp", ".tif", ".tiff"}
SHEETS = {".xlsx", ".xls", ".xlsm", ".ods", ".numbers"}
OFFICE = SHEETS | {".docx", ".doc", ".docm", ".odt", ".rtf", ".pages", ".pptx", ".ppt", ".pptm", ".odp", ".key"}
COMMON = {"the", "and", "for", "are", "was", "what", "with", "that", "this", "you", "your", "have", "from",
          "how", "can", "does", "about", "tell", "my", "is", "of", "to", "in", "on", "it", "do", "me"}


def office_program():
    """LibreOffice, which opens Office files for Gizmo, or None. LiteParse looks for it on the PATH, so its folder goes there."""
    import shutil
    if not (found := shutil.which("soffice")):
        places = [Path(os.environ.get(v, "")) / "LibreOffice/program/soffice.exe" for v in ("ProgramFiles", "ProgramFiles(x86)") if os.environ.get(v)] \
            + [Path(a) / "LibreOffice.app/Contents/MacOS/soffice" for a in ("/Applications", Path.home() / "Applications")]
        found = next((str(p) for p in places if p.exists()), None)
        if found:
            os.environ["PATH"] += os.pathsep + str(Path(found).parent)
    return found


def read_sheets(path):
    """Every sheet's cells as CSV. (LiteParse reads the printed pages, which cuts wide tables apart.)"""
    import subprocess
    import tempfile
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        tmp = Path(tmp)
        copy = tmp / ("book" + path.suffix.lower())
        copy.write_bytes(path.read_bytes())
        # its own profile, so it works while the user has LibreOffice open; -1 at the end means every sheet
        subprocess.run([office_program(), "-env:UserInstallation=" + (tmp / "profile").as_uri(), "--headless", "--convert-to",
                        "csv:Text - txt - csv (StarCalc):44,34,76,1,,0,false,true,false,false,false,-1", "--outdir", str(tmp / "out"), str(copy)],
                       timeout=300, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        sheets = sorted((tmp / "out").glob("*.csv"), key=lambda f: f.stat().st_mtime_ns)  # in the workbook's order
        return "\n\n".join(f"## Sheet: {f.stem.removeprefix('book-')}\n{f.read_text(encoding='utf-8', errors='replace').strip()}" for f in sheets)


def read_office(path):
    if not office_program():
        import office
        return office.read(path)
    if path.suffix.lower() in SHEETS:
        return read_sheets(path)
    from liteparse import LiteParse
    return LiteParse(output_format="markdown", image_mode="off", keep_headers_footers=True, max_pages=10000, quiet=True,
                     ocr_enabled=(HERE / "ocr/eng.traineddata").exists(), tessdata_path=str(HERE / "ocr"), dpi=150).parse(str(path)).text


def read_picture_words(path):
    """The words in a picture, without an AI model."""
    try:
        from liteparse import LiteParse
        return LiteParse(output_format="text", quiet=True, ocr_enabled=(HERE / "ocr/eng.traineddata").exists(),
                         tessdata_path=str(HERE / "ocr"), dpi=150).parse(str(path)).text.strip()
    except Exception as error:
        print("LiteParse:", error)
        return ""


def read_pdf(path):
    """A PDF's text, with its tables as tables; scanned pages are read too (OCR, English). All on this computer."""
    try:
        from liteparse import LiteParse
        eyes = HERE / "ocr"  # shipped with Gizmo: without it LiteParse tries to download it, and fails offline
        sees = (eyes / "eng.traineddata").exists()

        def read(form, ocr):
            return LiteParse(output_format=form, image_mode="off", keep_headers_footers=True, max_pages=10000, quiet=True,
                             ocr_enabled=ocr, tessdata_path=str(eyes), dpi=150).parse(str(path)).text
        text = read("markdown", False)
        if sees and text.strip():
            text = read("markdown", True)  # its pictures too
        elif sees:  # all scanned: a page scanned slightly tilted keeps its table rows together only as "text", at 150 dpi
            text = re.sub(r" {2,}", lambda gap: " " if len(gap[0]) == 2 else "   ", read("text", True))
        if text.strip():
            return text
    except Exception as error:  # not installed yet, or a file it can't open
        print("LiteParse:", error)
    from pypdf import PdfReader
    return "\n".join(page.extract_text() or "" for page in PdfReader(path).pages)


def prepare_knowledge(describe, pictures=True, only=None):
    """Turn new PDFs and pictures into text. describe(path) returns a picture's text, or None to skip it.
    pictures=False skips pictures: reading one takes the model a while, so they're read only when sent.
    only: just these file names (the ones sent with a message)."""
    if not KNOWLEDGE.exists():
        return
    READ.mkdir(exist_ok=True)
    better = READ / "liteparse"
    if not better.exists() and importlib.util.find_spec("liteparse"):  # PDFs read by the older reader are read again, once
        for old in READ.glob("*.pdf.txt"):
            old.unlink(missing_ok=True)
        better.touch()
    for f in sorted(KNOWLEDGE.iterdir()):
        out, kind = READ / (f.name + ".txt"), f.suffix.lower()
        if not f.is_file() or kind in TEXT or out.exists() or (only is not None and f.name not in only):
            continue
        try:
            if kind == ".pdf":
                text = read_pdf(f)
            elif kind in OFFICE:
                text = read_office(f)
            elif kind == ".svg":
                text = read_picture_words(f)
            elif kind in PICTURES and pictures:
                print("Reading picture:", f.name)
                text = describe(f) or read_picture_words(f)
            else:
                continue
        except Exception as error:  # one bad file shouldn't stop Gizmo
            print("Couldn't read", f.name, error)
            continue
        if text:
            out.write_text(text, encoding="utf-8")


def _words(text):
    return set(re.findall(r"[a-z0-9]{2,}", text.lower())) - COMMON


def _chunks():
    for f in sorted(KNOWLEDGE.glob("*")):
        source = f if f.suffix.lower() in TEXT else READ / (f.name + ".txt")
        if f.is_file() and source.exists():
            words = source.read_text(encoding="utf-8", errors="replace").split()
            for i in range(0, max(len(words), 1), 150):  # overlapping pieces of 200 words
                yield f.name, " ".join(words[i:i + 200])


def search_knowledge(query: str) -> str:
    """Search the files and pictures the user added to your knowledge.

    Args:
        query: What to look for, in a few words.
    """
    # shortcut: word matching, not embeddings; fine for a few hundred pages, use an embedding model past that
    want = _words(query)
    scored = sorted(((len(want & _words(text)), i, name, text) for i, (name, text) in enumerate(_chunks())), reverse=True)
    hits = [f"From {name}: {text}" for score, _, name, text in scored[:3] if score]
    return "\n\n".join(hits) or "Nothing in the user's files matches that."


ATTACHED = []  # the files and pictures sent with the message being answered


def attached_text(limit=24000):
    """The full text of the knowledge files the user attached."""
    parts = []
    for name in ATTACHED:
        f = KNOWLEDGE / Path(name).name  # names come from the app: never leave the folder
        source = f if f.suffix.lower() in TEXT else READ / (f.name + ".txt")
        if f.suffix.lower() in (".xlsx", ".xlsm") and f.is_file():  # with its row numbers and column letters, so cells can be changed
            import office
            try:
                parts.append(f"### {f.name}\n{office.grid(f)}")
                continue
            except Exception as error:
                print("Couldn't read", f.name, error)
        body = (source.read_text(encoding="utf-8", errors="replace") if source.exists()
                else "(Gizmo couldn't read this kind of file. Ask the user to save it as Word (.docx), Excel (.xlsx), PowerPoint (.pptx) or PDF "
                     "and send that instead.)" if f.suffix.lower() in OFFICE
                else "(Gizmo could not read this file.)")
        parts.append(f"### {f.name}\n{body}")
    return "\n\n".join(parts)[:limit]


def smaller(path, most=1536):
    """A copy of a big picture, at most 1536 pixels across, for the model: a full screenshot takes it far longer to read."""
    try:
        from PIL import Image, ImageOps
        with Image.open(path) as opened:
            if max(opened.size) <= most and path.suffix.lower() in SEEN:
                return path
            copy = READ / f"{path.name}.{path.stat().st_mtime_ns}.jpg"
            if not copy.exists():
                READ.mkdir(parents=True, exist_ok=True)
                image = ImageOps.exif_transpose(opened).convert("RGB")
                image.thumbnail((most, most))
                image.save(copy, quality=90)
        return copy
    except Exception:  # not a picture Pillow knows: the model gets it as it is
        return path


_skill_list = (None, [])


def skill_list():
    """(name, description) of each skill folder that has a SKILL.md. Read again only when a skill is added or removed."""
    global _skill_list
    stamp = SKILLS.stat().st_mtime_ns if SKILLS.exists() else 0
    if _skill_list[0] != stamp:
        found = []
        for md in sorted(SKILLS.glob("*/SKILL.md")):
            with md.open(encoding="utf-8", errors="replace") as f:
                desc = re.search(r"^description:\s*(.+)$", f.read(3000), re.M)
            found.append((md.parent.name, desc[1].strip().strip("\"'") if desc else ""))
        _skill_list = (stamp, found)
        _skill_words.cache_clear()
    return _skill_list[1]


@functools.lru_cache(maxsize=1)
def _skill_words():
    """What tells each skill apart: ({name: (words of its name, words of its description, its quoted requests)}, {word: rarity})."""
    import math
    import refs
    stems = lambda text: {refs._stem(w) for w in refs.keywords(text)} - GENERIC
    about = {n: (stems(n.replace("-", " ")), stems(d), [(" ".join(re.findall(r"[a-z0-9]+", p.lower())), stems(p)) for p in re.findall(r'"([^"]+)"', d)])
             for n, d in skill_list()}
    count = {}
    for name, desc, _ in about.values():
        for w in name | desc:
            count[w] = count.get(w, 0) + 1
    return about, {w: math.log(1 + 40 * (len(about) + 9) / (n * (len(about) + 40))) for w, n in count.items()}


# words that many requests and many skills share, so they never point to one
GENERIC = set("us user skill work task job new set create creat build mak writ run giv get help start updat chang add show project fil page "
              "app thing want need best good today week day tim nam plan review check list short simpl about me sam full step tool data".split())


def skills_for(text):
    """[(name, description)] of the skills a message really asks for, best first, at most 2: named with the word "skill",
    asked for in the description's own quoted words, or a task that shares telling words with the skill and its name.
    Questions about the world never bring one. A song question once got a skill for sharing the word "where"."""
    import refs
    listed = dict(skill_list())
    if not listed:
        return []
    said = f" {' '.join(re.findall(r'[a-z0-9]+', text.lower()))} "
    named = [n for n in listed if re.search(rf" (skill {re.escape(n.replace('-', ' '))}|{re.escape(n.replace('-', ' '))} skill) ", said)]
    if named:
        return [(n, listed[n]) for n in sorted(named, key=len, reverse=True)[:1]]
    about, rarity = _skill_words()
    words, scores = {refs._stem(w) for w in refs.keywords(text)}, {}
    every = {refs._stem(w) for w in said.split()}
    question = bool(refs.FACT.search(refs.HELLO.sub("", text))) and not re.match(r"\W*do (a|an|the|my|some)\b", text, re.I)
    for name, (title, desc, phrases) in about.items():
        asked = max((sum(rarity.get(w, 3) for w in told) for p, told in phrases if len(p.split()) > 1 and told and f" {p} " in said), default=0)
        both, task = words & (title | desc), words & title
        score = 5 + asked if asked > 2 else 0
        if not question and task and len(both) > 1:
            score = max(score, sum(rarity[w] for w in both) + (3 if task == title and len(title) > 1 else 0))
        if not question and task:  # its whole name is in the request: "review this contract" and review-contract
            whole = {refs._stem(w) for w in name.split("-")}
            if len(whole) > 1 and len(whole - every) <= len(whole) // 3:
                score = max(score, 5 + sum(rarity[w] for w in both))
        if not question and len(both) > 3:  # or it shares so much that the name doesn't matter
            score = max(score, sum(rarity[w] for w in both) - 3)
        if score > 4.5:
            scores[name] = score
    best = sorted(scores, key=lambda n: -scores[n])[:2]
    return [(n, listed[n]) for n in best if scores[n] > 0.7 * scores[best[0]]]


def use_skill(name: str, file: str = "") -> str:
    """Read one of the user's skills before doing a task it covers.

    Args:
        name: The skill's name, from the list in your instructions.
        file: Optional. Another file inside that skill, if its SKILL.md mentions one.
    """
    folder = (SKILLS / name).resolve()
    target = (folder / (file or "SKILL.md")).resolve()
    if folder.parent != SKILLS.resolve() or folder not in target.parents or not target.is_file():
        return f"There is no skill file {name}/{file or 'SKILL.md'}."
    text = target.read_text(encoding="utf-8", errors="replace")
    if len(text) > 16000:  # more than a small model can follow, and slow to read
        text = text[:16000] + "\n\n(Cut here: the rest is too long to read at once. Do the task with this, or read one of its files.)"
    if not file:  # name the skill's other files, so the links in SKILL.md can be followed
        others = sorted(f.relative_to(folder).as_posix() for f in folder.rglob("*") if f.is_file()
                        and f.name != "SKILL.md" and not any(x.startswith(".") for x in f.relative_to(folder).parts))
        if others:
            text += ("\n\nOther files in this skill. Read one with use_skill, giving its path as file:\n"
                     + "\n".join(others[:60]))
    return text


def car():
    global _car
    if _car is None:
        from gpiozero import Motor, Robot  # Raspberry Pi only
        _car = Robot(left=Motor(*PINS["left"]), right=Motor(*PINS["right"]))
    return _car


def drive(direction: str, seconds: float = 1.0) -> str:
    """Drive the robot car a short distance.

    Args:
        direction: "forward", "backward", "left" or "right".
        seconds: How long to move, at most 2.
    """
    if direction not in ("forward", "backward", "left", "right"):
        return "Unknown direction."
    if len(moves) >= 5:
        return "Too many moves at once."
    # shortcut: no obstacle sensor, so every move is capped at 2 s; add one before allowing longer runs
    moves.append((direction, min(max(float(seconds), 0.2), 2.0)))
    return f"The car will move {direction} after you answer."


def roll():
    try:
        while moves:
            direction, seconds = moves.pop(0)
            try:
                getattr(car(), direction)(SETTINGS.get("speed", 0.6))
                time.sleep(seconds)
            finally:
                car().stop()  # also runs on Ctrl+C
    finally:
        moves.clear()


exploring_until = 0.0  # 0 means standing still
ROAM_EVERY = 2 * 60 * 60
next_roam = time.monotonic() + ROAM_EVERY  # sits still after start-up
_eyes = None  # front distance sensor
_turn, _turn_until = "left", 0.0


def explore():
    global _eyes, exploring_until, next_roam
    next_roam = time.monotonic() + ROAM_EVERY  # set first: a broken sensor isn't retried nonstop
    car()
    if _eyes is None:
        from gpiozero import DistanceSensor
        _eyes = DistanceSensor(echo=6, trigger=5)
    exploring_until = time.monotonic() + 60 * SETTINGS.get("roam_minutes", 10)


def halt():
    if _car:
        _car.stop()


def stop_exploring():
    global exploring_until
    exploring_until = 0.0
    halt()


def wander_step():
    """Roam on schedule, then park. Call many times a second; it never blocks."""
    global _turn, _turn_until
    try:
        now = time.monotonic()
        if SETTINGS.get("car") and now >= next_roam:
            explore()
        if not exploring_until:
            return
        speed = SETTINGS.get("speed", 0.6)
        # Time's up: keep going to the next thing and stop there (or give up after a minute).
        # shortcut: one front sensor can't tell a wall from a couch; needs more sensors or a camera
        if now >= exploring_until and (_eyes.distance < 0.35 or now >= exploring_until + 60):
            stop_exploring()
        elif now < _turn_until:
            getattr(car(), _turn)(speed)
        elif now % 7 >= 5:  # rest 2 s in every 7, so motor noise can't drown out "Hey Gizmo"
            halt()
        elif _eyes.distance < 0.35:  # metres
            if now - _turn_until > 1:  # still boxed in: keep turning the same way
                _turn = random.choice(["left", "right"])
            _turn_until = now + 0.8
            getattr(car(), _turn)(speed)
        else:
            car().forward(speed)
    except Exception as error:
        print("Exploring stopped:", error)
        stop_exploring()


def after_turn():
    """Run any drive moves that were asked for. Returns a problem to say, or None."""
    try:
        roll()
    except Exception as error:
        print("Motors:", error)
        return "My motors did not respond."
    return None


# Which tools each kind of message may need. Offering every tool on every message makes a small model call them
# at random and costs reading time before the first word.
# shortcut: keyword matching; a model good at choosing tools could be offered them all instead
WORKSPACE = Path(SETTINGS.get("workspace") or HERE / "workspace").expanduser()  # where Gizmo builds things


def _inside(path):
    """A path inside the workspace folder; anything else is refused."""
    WORKSPACE.mkdir(parents=True, exist_ok=True)
    root, target = WORKSPACE.resolve(), (WORKSPACE / path).resolve()
    if target != root and root not in target.parents:
        raise ValueError(f"{path} is outside the workspace folder")
    return target


def list_files(folder: str = ".") -> str:
    """List the files in the workspace folder, where you build things.

    Args:
        folder: A folder inside the workspace, such as "." or "site".
    """
    base = _inside(folder)
    found = sorted(f.relative_to(WORKSPACE.resolve()).as_posix() + ("/" if f.is_dir() else "")
                   for f in base.rglob("*") if not any(x.startswith(".") for x in f.relative_to(base).parts))
    return "\n".join(found[:500]) or "The folder is empty."


def read_file(path: str) -> str:
    """Read a file in the workspace folder: text, Word or Excel (with its column letters and row numbers).

    Args:
        path: The file's path inside the workspace, such as "site/index.html".
    """
    target = _inside(path)
    if target.suffix.lower() in OFFICE:
        import office
        target = EDITED.get(target) or _current(path)
        text = office.grid(target) if target.suffix.lower() in (".xlsx", ".xlsm") else read_office(target)
        return text[:60000] or "This kind of file can't be read. Ask the user to save it as .docx, .xlsx or PDF."
    return _inside(path).read_text(encoding="utf-8", errors="replace")[:60000]


def write_file(path: str, content: str) -> str:
    """Create or replace a text file in the workspace folder. The user approves it first.

    Args:
        path: The file's path inside the workspace, such as "site/index.html".
        content: The whole new text of the file.
    """
    target = _inside(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    _give(target)
    return f"Saved {path} ({len(content)} characters)."


def edit_file(path: str, old_str: str, new_str: str) -> str:
    """Change part of a text file in the workspace folder by replacing exact text. Use it for small changes instead of
    rewriting the whole file. To create a new file, leave old_str empty. The user approves it first.

    Args:
        path: The file's path inside the workspace, such as "site/index.html".
        old_str: The exact text to replace, copied from read_file, long enough to appear only once.
        new_str: The text to put in its place.
    """
    target = _inside(path)
    if target.suffix.lower() in OFFICE:
        raise ValueError("use edit_word for .docx files and edit_excel for .xlsx files")
    if old_str == new_str:
        raise ValueError("old_str and new_str are the same, so there is nothing to change")
    if not old_str:  # only for a new file: an empty old_str matches everywhere in an existing one
        if target.exists():
            raise ValueError(f"{path} already exists; give old_str to change part of it")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(new_str, encoding="utf-8")
        _give(target)
        return f"Created {path}."
    text = target.read_text(encoding="utf-8")
    found = text.count(old_str)
    if found != 1:
        raise ValueError(f"old_str appears {found} times in {path}; it must appear exactly once. "
                         + ("Read the file again and copy the text exactly." if not found else "Include more lines around it."))
    target.write_text(text.replace(old_str, new_str), encoding="utf-8")
    _give(target)
    return f"Edited {path}."


# ---------- giving files back: shown in the conversation under the answer ----------
GIVEN = []  # files to show when this answer ends
LAST = []  # files shown with the answer before, so "make it bigger" has something to change
MAKES = {".html", ".svg", ".mmd", ".md", ".txt", ".csv", ".json", ".ics", ".srt", ".docx", ".xlsx"}  # nothing that runs on its own
EDITED = {}  # in this answer: the file a change was asked for, and its edited copy, so more changes go into the same copy


def _give(target):
    path = target.relative_to(WORKSPACE.resolve()).as_posix()
    GIVEN[:] = [p for p in GIVEN if p != path] + [path]
    return path


def _free(target):
    """The path itself, or with a number when that name is taken, so nothing is ever overwritten."""
    target.parent.mkdir(parents=True, exist_ok=True)
    free, n = target, 2
    while free.exists():
        free, n = target.with_stem(f"{target.stem}-{n}"), n + 1
    return free


def make_file(name: str, content: str) -> str:
    """Make a new file and show it to the user in the conversation. Use it for anything better seen than told:
    a diagram or chart (name.mmd, in Mermaid), a drawing (name.svg), a web page, game or small app
    (name.html, everything in one file, no internet), a document (name.md or name.txt), a table (name.csv), a Word file (name.docx, written
    in Markdown), an Excel file (name.xlsx, written as CSV; use formulas for totals, such as =SUM(B2:B9), and a line
    "## Sheet: Name" starts another sheet). To change a Word or Excel file, use edit_word or edit_excel instead.
    Use color to show which things belong together. In a Mermaid flowchart, add a color to each box by its group, such as
    A[Plan]:::blue --> B[Build]:::green; the colors are blue, green, orange, purple, red, teal, pink and gray. In a
    drawing or page, give each group its own color, and leave a drawing's background empty.

    Args:
        name: The file's name with its ending, such as "plan.mmd" or "budget.csv".
        content: The whole text of the file. For a .docx or .xlsx, it can also be the path of a .md, .txt or .csv file in
            the workspace to turn into one.
    """
    content = content.strip()
    if fenced := re.fullmatch(r"```\w*\n(.*?)\n?```", content, re.S):  # small models often wrap it in a code block
        content = fenced[1].strip()
    stem, kind = Path(name).stem, Path(name).suffix.lower()
    if not kind or kind == ".mermaid":
        kind = ".svg" if content.startswith("<svg") else ".html" if content.startswith("<") else ".mmd" if kind else ".md"
    if kind not in MAKES:
        raise ValueError(f"make_file can't make {kind} files, only {', '.join(sorted(MAKES))}; use write_file for code")
    if kind == ".svg" and "xmlns=" not in content:  # needed for an SVG to show as a picture
        content = content.replace("<svg", '<svg xmlns="http://www.w3.org/2000/svg"', 1)
    target = _free(_inside("made") / ((re.sub(r"[^\w -]+", "-", stem).strip("- ")[:60] or "file") + kind))
    note = ""
    if kind in (".docx", ".xlsx"):
        import office
        if "\n" not in content and re.fullmatch(r"[^|=,]{1,200}\.(md|txt|csv|tsv)", content, re.I) and _inside(content).is_file():
            content = _inside(content).read_text(encoding="utf-8-sig", errors="replace")
        note = (office.make_word if kind == ".docx" else office.make_excel)(target, content) or ""
    else:
        target.write_text(content, encoding="utf-8")
    return f"Made {_give(target)}.{note} The user sees it under your answer, so don't repeat its contents."


def make_dashboard(title: str, data: str, charts: str = "") -> str:
    """Make a live dashboard and show it to the user: totals, charts, filters and a table that update when the data
    changes. Use it to analyze or track numbers. You give the data and Gizmo draws it, so don't write any HTML.

    Args:
        title: The dashboard's title.
        data: A CSV or JSON file in the workspace, such as "attached/sales.csv"; or the CSV text itself, starting with a
            line of column names; or "stocks: AAPL, MSFT" for live stock prices.
        charts: Optional. One chart a line, written like "bar: Sales by Region", "line: average Price by Date",
            "line: Sales by Month per Product" or "pie: count by Status". Leave it empty and Gizmo picks good ones.
    """
    import dash
    spec = {"title": " ".join(title.split())[:100] or "Dashboard"}
    slug = re.sub(r"[^\w -]+", "-", spec["title"]).strip("- ")[:60] or "dashboard"
    data = data.strip()
    if live := re.fullmatch(r"stocks?\s*:?\s*([\w^.,\s-]*)", data, re.I):
        spec["stocks"] = [s.upper() for s in re.split(r"[,\s]+", live[1]) if s][:6] or list(INDEXES)
        spec["latest"] = {"value": "Price", "per": "Symbol", "change": "Change %"}
        spec["charts"] = [{"kind": "line", "how": "average", "value": "Change %", "by": "Time", "per": "Symbol"}]
        columns, rows = dash.stocks(spec["stocks"])
    else:
        if fenced := re.fullmatch(r"```\w*\n(.*?)\n?```", data, re.S):
            data = fenced[1]
        if "\n" in data:
            columns, rows = dash.parse(data)
            source = _free(_inside("made") / f"{slug}.csv")
            source.write_text(data, encoding="utf-8")
        else:
            source = _inside(data)
            if not source.is_file():
                raise ValueError(f"there is no file {data}; use list_files to see what there is")
            columns, rows = dash.parse(source.read_text(encoding="utf-8", errors="replace"), source.suffix.lower())
        spec["data"] = source.relative_to(WORKSPACE.resolve()).as_posix()
        spec["charts"] = [dash.chart(line, columns) for line in re.split(r"[\n;]+", charts) if line.strip()][:8]
    target = _free(_inside("made") / f"{slug}.dash")
    target.write_text(json.dumps(spec, indent=1), encoding="utf-8")
    return (f"Made {_give(target)} from {len(rows)} rows with the columns {', '.join(columns)}. The user sees it under your "
            f"answer. The first rows: {'; '.join(', '.join(r) for r in rows[:3])[:600]}")


def show_file(path: str) -> str:
    """Show the user a file from the workspace folder in the conversation, where they can save it. Use it for a picture,
    page or document that a command made.

    Args:
        path: The file's path inside the workspace, such as "site/index.html".
    """
    target = _inside(path)
    if not target.is_file():
        raise ValueError(f"there is no file {path}")
    return f"The user sees {_give(target)} under your answer."


def edit_picture(path: str, rotate: float = 0, crop: str = "", width: int = 0, height: int = 0,
                 grayscale: bool = False, brightness: float = 1.0, contrast: float = 1.0, flip: str = "",
                 format: str = "") -> str:
    """Make an edited copy of a picture in the workspace folder and show it to the user. The picture itself stays as it is.

    Args:
        path: The picture's path inside the workspace, such as "attached/photo.jpg".
        rotate: Degrees to turn it clockwise.
        crop: The part to keep, as percentages "left,top,right,bottom", such as "0,0,50,100" for the left half.
        width: New width in pixels. Give only width or only height to keep the proportions.
        height: New height in pixels.
        grayscale: True for black and white.
        brightness: 1 leaves it, 1.3 is brighter, 0.7 is darker.
        contrast: 1 leaves it, 1.3 is stronger, 0.7 is weaker.
        flip: "horizontal" to mirror it, or "vertical".
        format: "png", "jpg" or "webp" to change the kind of file.
    """
    from PIL import Image, ImageEnhance, ImageOps
    source = _inside(path)
    with Image.open(source) as opened:
        image = ImageOps.exif_transpose(opened)  # phone photos keep "which way is up" in a note, not the pixels
        # its color profile, unless the colors are about to be converted and it would no longer fit
        profile = opened.info.get("icc_profile") if opened.mode in ("RGB", "RGBA", "P") else None
    if crop:
        edges = [float(x) for x in re.findall(r"[\d.]+", crop)]
        if len(edges) != 4 or not (0 <= edges[0] < edges[2] <= 100 and 0 <= edges[1] < edges[3] <= 100):
            raise ValueError('crop must be percentages "left,top,right,bottom", such as "10,0,90,100"')
        image = image.crop([round(e / 100 * image.size[i % 2]) for i, e in enumerate(edges)])
    image = image.convert("RGBA" if image.has_transparency_data else "RGB")
    if float(rotate) % 360:
        image = image.rotate(-float(rotate), expand=True, resample=Image.Resampling.BICUBIC)
    if flip:
        image = ImageOps.flip(image) if flip.lower().startswith("v") else ImageOps.mirror(image)
    width, height = int(width), int(height)
    if width > 0 or height > 0:
        w, h = image.size
        size = (width if width > 0 else max(1, round(w * height / h)), height if height > 0 else max(1, round(h * width / w)))
        if max(size) > 10000:
            raise ValueError("pictures can be at most 10,000 pixels wide or tall")
        image = image.resize(size, Image.Resampling.LANCZOS)
    if str(grayscale).lower() == "true":  # some models send words instead of true and false
        image = ImageEnhance.Color(image).enhance(0)
    image = ImageEnhance.Contrast(ImageEnhance.Brightness(image).enhance(float(brightness))).enhance(float(contrast))
    kind = "." + format.lower().strip(". ").replace("jpeg", "jpg") if format else source.suffix.lower()
    if not format and kind not in SEEN:
        kind = ".png"
    if kind not in SEEN:
        raise ValueError("format must be png, jpg or webp")
    if kind in (".jpg", ".jpeg"):
        flat = Image.new("RGB", image.size, "white")  # JPEG has no see-through parts
        flat.paste(image, mask=image.getchannel("A") if image.mode == "RGBA" else None)
        image = flat
    target = _free(_inside("made") / f"{source.stem}-edited{kind}")
    image.save(target, quality=92, **({"icc_profile": profile} if profile else {}))
    return f"Made {_give(target)}, {image.width} by {image.height} pixels. The user sees it under your answer."


def _current(path):
    """The Word or Excel file a model means. After a change it often names the first version again, which would lose that
    change, so the newest copy is used; also when it has the right name in the wrong folder."""
    source = _inside(path)
    newest = next((f for p in reversed(LAST) if (f := _inside(p)).is_file() and f.suffix == source.suffix
                   and re.sub(r"-edited(-\d+)?$", "", f.stem) == re.sub(r"-edited(-\d+)?$", "", source.stem)), None)
    if newest and source not in EDITED and source not in [_inside(p) for p in GIVEN]:
        return newest
    if not source.is_file():
        return next((f for d in ("made", "attached") if (f := _inside(d) / source.name).is_file()), source)
    return source


def _edit_copy(path, kinds):
    """(file to read, file to write) for a change: the user's file stays as it is, and one answer makes one edited copy."""
    source = _current(path)
    if source.suffix.lower() not in kinds:
        raise ValueError(f"this only changes {' and '.join(kinds)} files. For an older kind, read it and make a new one with make_file")
    if not source.is_file():
        raise ValueError(f"{path} isn't there. Files the user sent are in attached/; files you made are in made/")
    if source in EDITED.values() or source.relative_to(WORKSPACE.resolve()).as_posix() in GIVEN:
        return source, source
    if source in EDITED:
        return EDITED[source], EDITED[source]
    stem = re.sub(r"-edited(-\d+)?$", "", source.stem)
    return source, _free(_inside("made") / f"{stem}-edited{source.suffix.lower()}")


def edit_word(path: str, old_text: str = "", new_text: str = "") -> str:
    """Change a Word file and show the user the edited copy; the original stays as it is, and so does the formatting. Call
    it once for each change, with the same path.

    Args:
        path: The file's path inside the workspace, such as "attached/letter.docx".
        old_text: The words to replace, copied exactly from the file, from one paragraph or one table cell. Leave it empty
            to add new_text at the end.
        new_text: What to put there instead; more lines become more paragraphs. Leave it empty to delete old_text.
    """
    import office
    if old_text and str(old_text).strip() == str(new_text).strip():
        raise ValueError("old_text and new_text are the same, so nothing would change. Put the new words in new_text")
    source, target = _edit_copy(path, (".docx",))
    done = office.change_word(source, target, str(old_text), str(new_text))
    EDITED[_inside(path)] = EDITED[source] = target
    return (f"{done} The edited copy is {_give(target)}. The user sees it under your answer with a Save button, so don't repeat its contents or write a link to it."
            " If the user asked for more changes, make them now; then answer.")


def edit_excel(path: str, changes: str, sheet: str = "") -> str:
    """Change an Excel file and show the user the edited copy; the original stays as it is, and so do its looks and
    formulas. The cells' letters and numbers are in the file's text, or use read_file to see them.

    Args:
        path: The file's path inside the workspace, such as "attached/budget.xlsx".
        changes: One change on each line: "B2 = 45", "C9 = =SUM(C2:C8)", "add row: Nails, 4, $2.50" (at the end; one
            value for each column, in their order, and nothing between two commas for an empty cell),
            "insert row 5: Nails, 4, $2.50", "delete row 7" or "add sheet: March".
        sheet: The sheet's name. Leave it empty for the first one.
    """
    import office
    source, target = _edit_copy(path, (".xlsx", ".xlsm"))
    done = office.change_excel(source, target, changes, str(sheet or ""))
    EDITED[_inside(path)] = EDITED[source] = target
    return (f"{done} The edited copy is {_give(target)}. The user sees it under your answer with a Save button, so don't repeat its contents or write a link to it."
            " If the user asked for more changes, make them now; then answer.")


def lend(names):
    """Copy the files sent with a message into the workspace, so Gizmo edits copies and never the user's originals."""
    import shutil
    paths = []
    for name in names:
        source = KNOWLEDGE / Path(name).name
        target = _inside("attached") / source.name
        if not source.is_file():
            continue
        if not (target.is_file() and target.read_bytes() == source.read_bytes()):  # the same file again: no second copy
            target = _free(target)
            shutil.copyfile(source, target)
        paths.append(target.relative_to(WORKSPACE.resolve()).as_posix())
    return paths


def found_in(text):
    """A diagram, drawing or page a model wrote in its answer instead of calling make_file: show that too."""
    for kind, body in re.findall(r"```(\w*)[ \t]*\n(.*?)```", text, re.S):
        start = body.strip().lower()
        name = ("diagram.mmd" if kind.lower() == "mermaid" else "drawing.svg" if start.startswith("<svg") else
                "page.html" if start.startswith(("<!doctype html", "<html")) else "")
        if name:
            make_file(name, body)


def hand_over(text=""):
    """The answer is done: show its files in the app. Returns their paths."""
    if not GIVEN:
        found_in(text)
    paths, GIVEN[:] = list(GIVEN), []
    EDITED.clear()
    if paths:
        LAST[:] = paths[-6:]
    if APP:
        for path in paths[-6:]:  # shortcut: the newest 6; a big project's other files are in the workspace folder
            print("@@file " + json.dumps({"path": path, "size": _inside(path).stat().st_size}), flush=True)
    return paths


def run_command(command: str) -> str:
    """Run a command in the workspace folder, such as "python app.py" or "npm install". The user approves it first.

    Args:
        command: The command line to run.
    """
    import subprocess
    try:
        done = subprocess.run(command, shell=True, cwd=_inside("."), capture_output=True, text=True,
                              errors="replace", timeout=300)
    except subprocess.TimeoutExpired:
        return "The command was still running after 5 minutes, so it was stopped."
    out = (done.stdout + done.stderr).strip()
    return f"Exit code {done.returncode}.\n" + (out[-8000:] or "(no output)")


def learn_lesson(lesson: str, topic: str = "general") -> str:
    """Save a lesson so you do better from now on: a rule learned from the user's correction or from a mistake you
    fixed. It is saved right away.

    Args:
        lesson: One short rule in your own words, such as "Give temperatures in Fahrenheit".
        topic: One or two words for what it's about, such as "weather" or "coding", or "any task" for a lesson
            that helps with every task.
    """
    import lessons
    return lessons.learn(lesson, topic)


def save_skill(name: str, description: str, instructions: str) -> str:
    """Save a reusable skill: the steps for a kind of task you just did and may do again. The user approves it first.

    Args:
        name: A short name in lowercase with dashes, such as "weekly-report".
        description: One sentence on when to use the skill.
        instructions: The steps, written so you can follow them next time.
    """
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:60] or "skill"
    folder = SKILLS / slug
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "SKILL.md").write_text(f"---\nname: {slug}\ndescription: {' '.join(description.split())[:300]}\n---\n\n"
                                     f"{instructions.strip()}\n", encoding="utf-8")
    return f"Saved the skill {slug}."


ASK = {"write_file", "edit_file", "run_command", "save_skill"}  # tools that change this computer or Gizmo itself;
# MCP tools always ask too
_ids = iter(range(1, 10**9))


def _event(**fields):
    if APP:
        print("@@tool " + json.dumps(fields), flush=True)


def allowed(tid, name):
    """Ask the user in the app whether this tool may run. Without the app, nothing risky runs."""
    if name in SETTINGS.get("always_allow", []):
        return True
    if not APP:
        return False
    _event(id=tid, state="ask")
    deadline = time.monotonic() + 600
    while time.monotonic() < deadline:
        try:
            answer = _answers.get(timeout=1)
        except queue.Empty:
            continue
        if answer.get("id") == tid:
            if answer.get("choice") == "always":
                SETTINGS.setdefault("always_allow", []).append(name)
            return answer.get("choice") in ("once", "always")
    return False


TOPICS = [(r"weather|temperature|forecast|rain|snow|sunny|cloudy|wind|humid|umbrella|jacket|degrees", ["get_weather"]),
          (r"\b(search|look up|google|internet|online|web|website|latest|current|happening|who (is|won)|news)\b", ["web_search"]),
          ("|".join(words for words, _ in LEAGUES.values()), ["get_games", "web_search"]),
          (TIMELY.pattern, ["web_search", "read_webpage"]),
          (r"\b(news|headlines?|latest|newest|breaking|happening|recent(ly)?|this week)\b", ["get_news"]),
          (r"https?://|www\.|\b\w+\.(com|org|net|gov|edu|io)\b|\b(page|article|link)\b", ["web_search", "read_webpage"]),
          (r"stock|market|\bdow\b|nasdaq|s&p|shares|ticker|russell|invest", ["get_stocks", "get_news"]),
          (r"\b(files?|notes?|documents?|pdfs?|pictures?|photos?|receipts?|look up|find)\b", ["search_knowledge"]),
          (r"\b(build|code|coding|program|script|apps?|website|html|css|python|javascript|project|folders?|workspace|"
           r"write|create|make|run|command|terminal|install|compile|debug|fix|edit|files?)\b",
           ["list_files", "read_file", "edit_file", "write_file", "run_command", "show_file", "make_file"]),
          (r"\b(diagrams?|flow ?charts?|charts?|graphs?|plot|mind ?maps?|timelines?|org chart|draw|drawing|sketch|"
           r"illustrat\w*|image|picture|svg|icon|logo|tables?|csv|spread ?sheets?|documents?|report|page|dashboard|excel|xlsx|docx|workbook|"
           r"word (doc\w*|file|version)|(in|to|as|for|into|microsoft|ms) word|letter|resume|cover letter|invoice|budget|"
           r"artifacts?|mock ?up|game|quiz|calculator|visuali[sz]e|export|download|show me|give me)\b", ["make_file", "show_file"]),
          (r"\b(dash ?boards?|analytics?|analy[sz]\w*|kpis?|metrics?|trends?|track\w*|compare|breakdown|stats|statistics)\b",
           ["make_dashboard", "list_files"]),
          (r"\b(drive|forward|backward|turn|move)\b", ["drive"]),
          # a correction, or a task worth keeping: Gizmo may save what it learned
          (r"\b(no|wrong|incorrect|not what|don'?t|do not|never|always|remember|next time|instead|stop|mistake|"
           r"forgot|actually|prefer|from now on|skill)\b", ["learn_lesson", "save_skill"])]


CHANGE = re.compile(
    r"\b(edit\w*|chang\w*|fix\w*|rewrit\w*|revis\w*|improv\w*|correct\w*|translat\w*|shorten|proofread|updat\w*|add\w*|remov\w*|"
    r"delet\w*|replac\w*|clean|sort|rename|instead|put|set|fill\w*|insert\w*|make|write|give|rais\w*|lower\w*|increas\w*|decreas\w*|"
    r"mark|swap|sign|undo|total\w*|calculat\w*|formulas?|column|row|cell|should (be|say))\b", re.I)
QUESTION = re.compile(r"\W*(what|which|who|when|where|why|how|is|are|was|were|does|do|did|should|summari[sz]e|explain|tell me|read)\b", re.I)
NEW_FILE = re.compile(r"\b(make|create|write|build|draft|generate|give me|turn|convert|put|save|export)\b.*"
                      r"\b(excel|xlsx|spread ?sheet|workbook|docx|word (doc\w*|file)|(in|to|as|for|into|microsoft|ms) word)\b", re.I | re.S)


def _office_here(text):
    """The kinds of Word and Excel files a message may be about: sent with it, shown with the last answer, or named in it."""
    return ({Path(n).suffix.lower() for n in ATTACHED or LAST} | set(re.findall(r"\.(?:docx|xls[xm])\b", text.lower()))) & {".docx", ".xlsx", ".xlsm"}


def due_tool(text):
    """The tool a clear request for a Word or Excel file needs, or "": a small model may answer as if it had done it."""
    if QUESTION.match(text):
        return ""
    if NEW_FILE.search(text) and (not _office_here(text) or re.search(r"\b(an?|new|another)\b", text, re.I) and not ATTACHED):
        return "make_file"
    office = _office_here(text)
    return "" if not office or not CHANGE.search(text) else "edit_word" if ".docx" in office else "edit_excel"


def tools_for(text):
    """Only the tools a message is about: a small model given every tool calls them at random."""
    import mcp_host
    global ASKED, FAILED, WEB_READ
    if text:  # not for the warm-up at the start, which may run beside the first message
        ASKED, FAILED, WEB_READ = text, False, False
        FOUND.clear()
    names = {n for pattern, found in TOPICS if re.search(pattern, text, re.I) for n in found}
    if SETTINGS.get("agent"):  # Agent mode: the workspace tools on every message, so any request can become a task
        names |= {"list_files", "read_file", "edit_file", "write_file", "run_command", "make_file", "show_file"}
    if any(Path(n).suffix.lower() in PICTURES for n in ATTACHED) and re.search(r"\b(where|which|what|identify|name|guess|locat\w*)\b", text, re.I):
        names |= {"web_search", "read_webpage"}  # to check a guess about a picture
    here = ATTACHED or LAST  # files sent with this message, or else shown with the last answer: it may be about changing them
    if here and re.search(r"\b(edit\w*|chang\w*|fix|rewrite|revise|improve|correct|translat\w*|convert|shorten|proofread|"
                          r"update|add|remove|delete|replace|clean|sort|format|rename|bigger|smaller|version|redo|instead)\b",
                          text, re.I):
        names |= {"read_file", "edit_file", "make_file", "show_file"}
        if any(Path(n).suffix.lower() in (".dash", ".csv", ".json") for n in here):
            names |= {"make_dashboard"}
    office = _office_here(text)
    if due := due_tool(text):
        names |= {due, "make_file", "read_file"}
    if office:  # also for a question about one: the answer may need a cell looked up
        names |= {"read_file"} | ({"edit_word"} if ".docx" in office and CHANGE.search(text) else set()) \
            | ({"edit_excel"} if office & {".xlsx", ".xlsm"} and CHANGE.search(text) else set())
        if {Path(n).suffix.lower() for n in here} <= OFFICE and CHANGE.search(text) and not SETTINGS.get("agent"):
            names -= {"edit_file", "write_file", "run_command"}  # these can't change such a file, and a small model would try
    if any(Path(n).suffix.lower() in PICTURES for n in here) and re.search(
            r"\b(edit\w*|chang\w*|crop\w*|rotat\w*|turn|flip|mirror|resi[sz]e|bigger|smaller|larger|shrink|scale|bright\w*|"
            r"dark\w*|light\w*|contrast|gr[ae]y\w*|black and white|convert|png|jpe?g|webp|cut|trim|upside)\b", text, re.I):
        names |= {"edit_picture"}
    if skills_for(text):
        names.add("use_skill")
    words = _words(text)
    # Firecrawl for reading and scraping the web in general; Apify only for platforms that need its ready-made scrapers
    web_task = re.search(r"\b(scrap\w*|crawl\w*|extract\w*|research\w*|read|summari[sz]e|docs?|documentation|pdf)\b"
                         r"|https?://|www\.", text, re.I)
    platform = re.search(r"\b(linkedin|instagram|youtube|tiktok|facebook|twitter|x\.com|reddit|google maps|maps|amazon|"
                         r"ebay|walmart|etsy|shopify|yelp|tripadvisor|zillow|airbnb|booking|reviews?|social media|apify)\b", text, re.I)

    def wanted(server, name):
        if server == "firecrawl":
            return bool(re.search(r"\bfirecrawl\b", text, re.I) or (web_task and not platform))
        if server == "apify":
            return bool(platform)
        return bool(re.search(r"\b(mcp|tools?)\b", text, re.I) or words & _words(f"{server} {name.replace('_', ' ')}"))

    mcp = [tool for server, name, tool in mcp_host.TOOLS.values() if wanted(server, name)]
    if "run_command" in names:  # building: an error it fixes is worth remembering
        names |= {"learn_lesson"}
    return [f for f in TOOLS if f.__name__ in names] + mcp


TOOLS = ([get_weather, get_stocks, get_news, get_games, web_search, read_webpage, search_knowledge, use_skill,
          list_files, read_file, edit_file, write_file, make_file, make_dashboard, show_file, edit_picture,
          edit_word, edit_excel, run_command,
          learn_lesson, save_skill]
         + ([drive] if SETTINGS.get("car") else []))


WEB_TOOLS = ("get_weather", "get_stocks", "get_news", "get_games", "web_search", "read_webpage")


CORRECTION = TOPICS[-1][0]
FOUND = []  # in this turn: what web_search turned up
FAILED = WEB_READ = False  # in this turn: a tool failed; something from the internet was read


def lesson_due():
    """Lessons save themselves, so only when there is one: the user corrected Gizmo, or a tool failed and it found a way.
    Never after reading the web, where a page could tell Gizmo what to "learn" for good."""
    return not WEB_READ and (FAILED or bool(re.search(CORRECTION, ASKED, re.I)))


def run(name, args):
    """Run a tool the model asked for, asking the user first when it changes things. Shown in the app as it goes."""
    global FAILED, WEB_READ
    import mcp_host
    tid = next(_ids)
    if name == "learn_lesson" and not lesson_due():
        return "Nothing to save. Answer the user now."
    args = {k: current(v) if k in ("query", "topic") and name != "learn_lesson" and isinstance(v, str) else v for k, v in args.items()}
    _event(id=tid, name=name, args=args, state="run")
    if (name in ASK or name in mcp_host.TOOLS) and not allowed(tid, name):
        _event(id=tid, state="denied")
        return "The user did not allow this. Do not try it again; say what you would have done instead."
    WEB_READ = WEB_READ or name in WEB_TOOLS or name in mcp_host.TOOLS
    try:
        result = mcp_host.call(name, args) if name in mcp_host.TOOLS else next(f for f in TOOLS if f.__name__ == name)(**args)
    except Exception as error:  # the model hears the failure instead of Gizmo crashing
        print(name, "failed:", error)
        FAILED = True
        _event(id=tid, state="failed", text=str(error)[:300])
        if isinstance(error, OSError) and (name in WEB_TOOLS or name in mcp_host.TOOLS):  # the site's trouble, not a lesson
            return f"{name} failed: {error}. This is probably temporary: try another tool now. Don't save a lesson about it."
        return f"{name} failed: {error}. If you find out how to avoid this, save it with learn_lesson."
    _event(id=tid, state="done", text=str(result)[:300])
    if name == "web_search" and APP and FOUND:
        result += "\n\n[Answer from these results only. After each fact, copy its source from the brackets. Don't write a reference list; the app adds it.]"
    elif name in ("web_search", "read_webpage", "get_news") and "Nothing about this" not in result or name.startswith(("apify__", "firecrawl__")):
        result = f"{result}\n\n{CITE.format(today=time.strftime('%B %d, %Y').replace(' 0', ' '))}"
    return result


# every model, big or small, gets the pattern with each web result, not only once in its instructions
CITE = ("[Cite what you use from this in APA style (7th edition). In the text, in brackets: the last name of the "
        "author, or the site's name, then the year. At the end, a list called References: author, date in brackets, title, site, URL.\n"
        "No author: start with the title. No date: write (n.d.) and end with: Retrieved {today}, from URL]")


if __name__ == "__main__":  # motor test: put the wheels off the ground first
    for way in ("forward", "backward", "left", "right"):
        input(f"Press Enter to test {way}...")
        drive(way, 0.5)
        roll()
