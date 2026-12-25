"""Asks the real services Gizmo uses, to notice when an address dies or a site changes. It needs the internet, so it's
not one of the tests: GitHub runs it after them, and a failure here doesn't fail the run. Run: python tests/live_check.py"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import skills

q = {"q": "tech ai stocks", "format": "rss"}
CHECKS = {
    "DuckDuckGo": lambda: skills._duckduckgo("latest tech ai news"),
    "Bing": lambda: skills.feed("https://www.bing.com/search?" + skills.urllib.parse.urlencode(q)),
    "Search, any service": lambda: skills.search_results("why is the sky blue"),
    "News on a topic": lambda: skills.get_news("tech and AI stocks"),
    "Top stories": lambda: skills.get_news(),
    "Stock prices": lambda: skills.get_stocks("NVDA"),
    "Weather": lambda: skills.get_weather("Paris"),
}
failed = 0
for name, check in CHECKS.items():
    try:
        got = check()
        ok = bool(got) and "No news" not in str(got)
    except Exception as error:
        got, ok = error, False
    failed += not ok
    print("OK  " if ok else "FAIL", name, "->", str(got)[:700].replace("\n", " / "))
sys.exit(bool(failed))
