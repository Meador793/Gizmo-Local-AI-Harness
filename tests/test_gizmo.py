"""Gizmo's core features, checked on a temporary copy of the app so your own settings and conversations are never touched.

Run everything with:  python tests/run_tests.py
"""
import json
import os
import re
import shutil
import socket
import ssl
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
TESTS = REPO / "tests"
SKIP = shutil.ignore_patterns("__pycache__", "memory.json", "saved", ".server.json", ".browser", "workspace",
                              "mcp.json", "lessons", "lessons.md", "pace.json", "knowledge", "venv", "uv")
APP = None


def setUpModule():
    global APP, skills, lessons, mcp_host
    APP = Path(tempfile.mkdtemp(prefix="gizmo-test-")) / "app"
    os.environ["GIZMO_WIKI"] = str(APP.parent / "wiki")  # never your own offline Wikipedia
    shutil.copytree(REPO / "app", APP, ignore=SKIP)
    (APP / "settings.json").write_text(json.dumps({"name": "Gizmo", "model": "qwen3.5:4b"}))
    sys.path.insert(0, str(APP))
    import skills, lessons, mcp_host  # noqa: E401  (the copies, not the repo's)


def tearDownModule():
    shutil.rmtree(APP.parent, ignore_errors=True)


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Engine(unittest.TestCase):
    def test_engine_self_test(self):
        """Commands (save, delete memory), wake word, weather, and the robot's roaming schedule."""
        out = subprocess.run([sys.executable, "robot.py", "--selftest"], cwd=APP, capture_output=True, text=True,
                             timeout=120)
        self.assertIn("Self-test passed.", out.stdout, out.stdout + out.stderr)


class Speed(unittest.TestCase):
    def test_big_pictures_are_shrunk_for_the_model_only(self):
        from PIL import Image
        skills.KNOWLEDGE.mkdir(exist_ok=True)
        big, small = skills.KNOWLEDGE / "big.png", skills.KNOWLEDGE / "small.png"
        Image.new("RGB", (3840, 2160), "blue").save(big)
        Image.new("RGB", (800, 600), "blue").save(small)
        before = big.read_bytes()
        with Image.open(skills.smaller(big)) as seen:
            self.assertEqual(seen.size, (1536, 864))
        self.assertEqual((skills.smaller(small), big.read_bytes()), (small, before))

    def test_a_long_conversation_gets_more_room_and_the_same_tools_are_kept(self):
        """The context starts small and doubles as needed; a turn needing fewer of the same tools changes nothing."""
        (APP / "memory.json").write_text(json.dumps([{"role": r, "content": "word " * 9000} for r in ("user", "assistant")]))
        start, end = SCRIPT.index("turns = ["), SCRIPT.index("def typed(")
        script = SCRIPT[:start] + 'turns = [("fix the typo in the report file", ["note.txt"]), ("show me a chart", []), ("hello there", [])]\n' + SCRIPT[end:]
        done = subprocess.run([sys.executable, "-c", script], cwd=APP, capture_output=True, text=True, timeout=60)
        (APP / "memory.json").unlink(missing_ok=True)
        part = lambda name: json.loads(next(x for x in done.stdout.splitlines() if x.startswith(name + " "))[len(name) + 1:])
        self.assertEqual({s for s, _ in part("SIZES")}, {32768}, done.stdout[-2000:] + done.stderr)
        tools = [k[0] for k in part("KIT")]
        self.assertEqual(tools[0], tools[2])
        self.assertEqual(tools[-1], [])


class Context(unittest.TestCase):
    """Up to a million tokens, but never more than the model knows or this computer's memory can hold."""

    def fits(self, ram_gb, model_gb, trained=1_000_000, **info):
        import robot
        info = {"general.architecture": "x", "x.context_length": trained, "x.block_count": 36,
                "x.attention.head_count_kv": 8, "x.attention.key_length": 128, **info}
        return robot.fitting_context(info, model_gb * 1e9, ram_gb * 1e9)

    def test_small_model_big_memory_gets_a_million(self):
        self.assertEqual(self.fits(512, 3), 1_000_000 // 1024 * 1024)

    def test_capped_by_what_the_model_was_trained_for(self):
        self.assertEqual(self.fits(512, 3, trained=262_144), 262_144)

    def test_big_model_on_32_gb_gets_what_fits(self):
        small, big = self.fits(32, 3), self.fits(32, 23)
        self.assertLess(big, small)
        per_token = 2 * 36 * 8 * 128 * 2
        self.assertLessEqual(big, (32e9 - 23e9 - 6e9) / per_token)
        self.assertGreaterEqual(big, 8192)

    def test_never_below_8k_and_unknown_memory_keeps_the_model_limit(self):
        self.assertEqual(self.fits(16, 20), 8192)
        import robot
        self.assertEqual(robot.fitting_context({"general.architecture": "x", "x.context_length": 131072}, 0, 0), 131072)
        self.assertGreater(robot.memory_bytes(), 1e9)  # this computer's RAM can be read


class Tools(unittest.TestCase):
    def test_workspace_fence(self):
        """Gizmo's file tools stay inside the workspace folder."""
        self.assertTrue(str(skills._inside("site/index.html")).startswith(str(skills.WORKSPACE.resolve())))
        for outside in ("../settings.json", "../../x", str(APP / "settings.json")):
            with self.assertRaises(ValueError, msg=outside):
                skills._inside(outside)

    def test_tools_are_offered_only_when_needed(self):
        tool = lambda server, name: (server, name, {"type": "function", "function": {"name": f"{server}__{name}"}})
        mcp_host.TOOLS.update({"firecrawl__scrape": tool("firecrawl", "scrape"), "apify__call_actor": tool("apify", "call_actor")})
        try:
            names = lambda text: {getattr(t, "__name__", None) or t["function"]["name"] for t in skills.tools_for(text)}
            self.assertEqual(names("hello there"), set())  # small talk: no tools, so replies start fast
            self.assertIn("get_weather", names("what's the weather in Chicago?"))
            self.assertIn("get_stocks", names("how are the stocks doing"))
            web = names("scrape https://example.com and summarize it")
            self.assertIn("firecrawl__scrape", web)
            self.assertNotIn("apify__call_actor", web)
            maps = names("scrape the google maps reviews for pizza places")
            self.assertIn("apify__call_actor", maps)
            self.assertNotIn("firecrawl__scrape", maps)
        finally:
            mcp_host.TOOLS.clear()

    def test_risky_tools_ask_first(self):
        """write_file waits for the user's OK; "Don't allow" writes nothing."""
        self.assertTrue({"write_file", "run_command", "save_skill"} <= skills.ASK)
        real_event, real_app = skills._event, skills.APP
        skills.APP = True
        choice = ["deny"]

        def event(**fields):
            if fields.get("state") == "ask":
                skills._answers.put({"id": fields["id"], "choice": choice[0]})

        skills._event = event
        try:
            denied = skills.run("write_file", {"path": "a.txt", "content": "x"})
            self.assertIn("did not allow", denied)
            self.assertFalse((skills.WORKSPACE / "a.txt").exists())
            choice[0] = "once"
            skills.run("write_file", {"path": "a.txt", "content": "x"})
            self.assertEqual((skills.WORKSPACE / "a.txt").read_text(), "x")
        finally:
            skills._event, skills.APP = real_event, real_app

    def test_edit_file_changes_exactly_one_place(self):
        """The agent's edit tool: exact text, one match only, no blind overwrites, and it asks first."""
        self.assertIn("edit_file", skills.ASK)
        f = skills.WORKSPACE / "page.html"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text("<h1>Hi</h1><p>a</p><p>a</p>")
        self.assertEqual(skills.edit_file("page.html", "<h1>Hi</h1>", "<h1>Hello</h1>"), "Edited page.html.")
        with self.assertRaisesRegex(ValueError, "2 times"):
            skills.edit_file("page.html", "<p>a</p>", "<p>b</p>")
        with self.assertRaisesRegex(ValueError, "0 times"):
            skills.edit_file("page.html", "missing", "x")
        with self.assertRaisesRegex(ValueError, "already exists"):
            skills.edit_file("page.html", "", "wipe")
        self.assertEqual(f.read_text(), "<h1>Hello</h1><p>a</p><p>a</p>")
        skills.edit_file("new/app.py", "", "print(1)")
        self.assertEqual((skills.WORKSPACE / "new" / "app.py").read_text(), "print(1)")
        with self.assertRaises(ValueError):
            skills.edit_file("../settings.json", "", "x")

    def test_agent_mode_offers_file_tools_on_every_message(self):
        names = lambda text: {getattr(t, "__name__", "") for t in skills.tools_for(text)}
        self.assertNotIn("edit_file", names("hello there"))
        skills.SETTINGS["agent"] = True
        try:
            self.assertTrue({"list_files", "read_file", "edit_file", "write_file", "run_command"} <= names("hello there"))
        finally:
            skills.SETTINGS.pop("agent")

    def test_pictures_are_read_only_when_sent(self):
        """Starting Gizmo doesn't read old screenshots; sending one reads just that one."""
        skills.KNOWLEDGE.mkdir(exist_ok=True)
        for n in ("old-shot.png", "new-shot.png"):
            (skills.KNOWLEDGE / n).write_bytes(b"\x89PNG")
        read = []
        describe = lambda path: read.append(path.name) or f"text of {path.name}"
        skills.prepare_knowledge(describe, pictures=False)  # what a start does
        self.assertEqual(read, [])
        skills.prepare_knowledge(describe, only={"new-shot.png"})  # what sending one does
        self.assertEqual(read, ["new-shot.png"])
        self.assertEqual((skills.READ / "new-shot.png.txt").read_text(), "text of new-shot.png")

    def test_web_results_ask_for_apa_citations(self):
        i = next(n for n, f in enumerate(skills.TOOLS) if f.__name__ == "web_search")
        real = skills.TOOLS[i]

        def web_search(query):
            return "Some result"

        skills.TOOLS[i] = web_search
        try:
            self.assertIn("APA style", skills.run("web_search", {"query": "x"}))
        finally:
            skills.TOOLS[i] = real

    def test_news_and_search_use_another_service_when_one_refuses(self):
        """From a real miss: a dead news address, a robot check read as "No results found", and a search for 2024 in 2026."""
        item = ("<item><title>{}</title><link>{}</link><description>Chips &amp; more.</description>"
                "<pubDate>Thu, 24 Dec 2026 12:00:00 GMT</pubDate>{}</item>")
        rss = lambda *items: ('<rss xmlns:News="https://x.example"><channel>' + "".join(items) + "</channel></rss>").encode()
        asked, down = [], set()

        def web(url, data=None, **headers):
            asked.append(url)
            if any(d in url for d in down):
                raise OSError("offline")
            if "duckduckgo" in url:
                return b'<form id="challenge-form" action="//duckduckgo.com/anomaly.js">'
            if "bing.com/news" in url:
                return rss(item.format("AI stocks jump", "http://www.bing.com/news/apiclick.aspx?ref=x&amp;url=https%3a%2f%2fwww.msn.com%2fa",
                                       "<News:Source>Reuters on MSN</News:Source>"))
            if "news.google" in url:
                return rss(item.format("Top story - AP News", "https://news.google.com/rss/articles/x", "<source>AP News</source>"))
            return rss(item.format("Wiki", "https://en.wikipedia.org/wiki/AI", ""), item.format("AI page", "https://nist.gov/ai", ""))

        real, skills.web = skills.web, web
        skills._resting.clear()
        try:
            kit = {f.__name__ for f in skills.tools_for("what is the latest stock new about tech and ai?")}
            self.assertTrue({"get_news", "get_stocks", "web_search"} <= kit)
            news = skills.run("get_news", {"topic": "tech AI January 2024"})
            self.assertIn("AI stocks jump. (2026, December 24). Reuters. https://www.msn.com/a", news)
            self.assertIn("APA style", news)
            self.assertIn("q=tech+AI+stock+market&", asked[-1])  # no made-up year, and about stocks, as asked
            found = skills.run("web_search", {"query": "latest AI news 2024"})
            self.assertIn("https://nist.gov/ai", found)
            self.assertIn("AI stocks jump", found)
            self.assertNotIn("wikipedia.org", found)
            asked.clear()
            skills.search_results("ai")
            self.assertFalse([u for u in asked if "duckduckgo" in u])  # it refused a moment ago: left alone
            skills.tools_for("what was the latest iPhone news in 2024?")
            self.assertEqual(skills.current("latest iPhone 2024"), "latest iPhone 2024")  # the user's own year stays
            skills.tools_for("who won the 1998 world cup")
            self.assertEqual(skills.current("world cup 2010 winner"), "world cup 2010 winner")
            self.assertIn("Top story. (2026", skills.get_news())
            skills._resting.clear()
            down.add("duckduckgo")  # silent, not refusing: skipped once another service answers
            skills.search_results("ai")
            asked.clear()
            skills.search_results("ai")
            self.assertFalse([u for u in asked if "duckduckgo" in u])
            down |= {"bing", "duckduckgo", "google"}
            self.assertIn("another tool now", skills.run("web_search", {"query": "ai"}))  # said plainly, never "No results"
            down.clear()
            self.assertIn("nist.gov", skills.web_search("ai"))  # back online: works at once
        finally:
            skills.web = real
            skills._resting.clear()

    def test_internet_traffic_is_encrypted_strictly(self):
        self.assertGreaterEqual(skills.TLS.minimum_version, ssl.TLSVersion.TLSv1_2)
        self.assertEqual(skills.TLS.verify_mode, ssl.CERT_REQUIRED)
        self.assertTrue(skills.TLS.check_hostname)


PAGES = {
    "https://www.nasa.gov/sky": """<html><head><title>Why Is the Sky Blue? | NASA</title><meta property="og:site_name" content="NASA">
<script type="application/ld+json">{"@type":"Article","author":[{"@type":"Person","name":"Jane Q. Smith"}],"datePublished":"2024-03-05T10:00"}</script>
</head><body>%s</body></html>""" % ("Blue light scatters more in the sky. " * 20),
    "https://en.wikipedia.org/wiki/Sky": """<title>Sky - Wikipedia</title><script type="application/ld+json">{"author":{"name":"Contributors"},
"datePublished":"2002-01-01","dateModified":"2026-11-02"}</script>%s""" % ("The sky looks blue by day. " * 20),
    "https://plain.example/sky": "<title>Sky notes</title>" + "The sky is blue. " * 30,
}


PAPER = """<PubmedArticleSet><PubmedArticle><MedlineCitation><PMID>9</PMID><Article><Journal><Title>Sleep Medicine</Title><JournalIssue>
<Volume>12</Volume><Issue>3</Issue><PubDate><Year>2021</Year></PubDate></JournalIssue></Journal><ArticleTitle>Caffeine and <i>sleep</i>.</ArticleTitle>
<Pagination><MedlinePgn>45-50</MedlinePgn></Pagination><Abstract><AbstractText>Caffeine delays sleep.</AbstractText></Abstract><AuthorList>
<Author><LastName>Okafor</LastName><Initials>NB</Initials></Author><Author><LastName>Ruiz</LastName><Initials>L</Initials></Author></AuthorList>
</Article></MedlineCitation><PubmedData><ArticleIdList><ArticleId IdType="doi">10.1/x</ArticleId></ArticleIdList></PubmedData></PubmedArticle></PubmedArticleSet>"""
PREPRINT = """<feed xmlns="http://www.w3.org/2005/Atom"><entry><id>http://arxiv.org/abs/2401.00001v2</id><published>2024-01-02T00:00:00Z</published>
<title>Quantum gravity notes</title><summary>On quantum gravity.</summary><author><name>Mei Lin Chan</name></author></entry></feed>"""


def fake_web(url, data=None, **headers):
    if "esearch" in url:
        return b'{"esearchresult": {"idlist": ["9"]}}'
    if "efetch" in url:
        return PAPER.encode()
    if "export.arxiv.org" in url:
        return PREPRINT.encode()
    if "federalregister.gov/api" in url:
        return json.dumps({"results": [{"title": "Drone Safety Rule", "abstract": "A federal rule on drone safety.", "publication_date": "2025-06-01",
                                        "html_url": "https://www.federalregister.gov/d/1", "agencies": [{"name": "Transportation Department"}, {"name": "Federal Aviation Administration"}]}]}).encode()
    if "duckduckgo" in url:
        links = ["https://www.reddit.com/r/sky", *PAGES]
        return "".join(f'<a class="result__a" href="{u}">Why the sky is blue</a><a class="result__snippet" href="#">s</a>' for u in links).encode()
    if "openlibrary" in url:
        return json.dumps({"docs": [
            {"key": "/works/OL1W", "title": "Blue Sky", "author_name": ["Nora Vell"], "first_publish_year": 1999, "subject": ["Fiction", "Sky"]},
            {"key": "/works/OL2W", "title": "The Blue Sky", "author_name": ["Gotz Hoeppe", "John Stewart"], "first_publish_year": 2007,
             "subject": ["Meteorological optics", "Nonfiction", "Sky"], "language": ["eng"]},
            {"key": "/works/OL3W", "title": "Unsorted Blue Sky", "author_name": ["A B"], "first_publish_year": 2000}]}).encode()
    return PAGES[url].encode()


ARTICLES = {
    "Mount Everest": "<table class='infobox'><tr><td>Elevation</td><td>8,848.86 m</td></tr></table><p>Mount Everest is Earth's highest "
                     "mountain above sea level.<sup class='reference'>[7]</sup></p><p>It was first climbed in 1953 by Edmund Hillary.</p>",
    "Everest (film)": "<p>Everest is a 2015 film about climbers on the mountain.</p>",
    "Photosynthesis": "<p>Photosynthesis is how plants turn sunlight and water into sugar.</p>"}


def make_wiki(path):
    """A tiny Wikipedia copy in the same kind of file Kiwix makes."""
    from libzim.writer import Creator, Hint, Item, StringProvider

    class Article(Item):
        def __init__(self, title, html):
            super().__init__()
            self.title, self.html = title, html

        def get_path(self):
            return self.title.replace(" ", "_")

        def get_title(self):
            return self.title

        def get_mimetype(self):
            return "text/html"

        def get_contentprovider(self):
            return StringProvider(f"<html><body>{self.html}</body></html>")

        def get_hints(self):
            return {Hint.FRONT_ARTICLE: True}

    path.parent.mkdir(parents=True, exist_ok=True)
    with Creator(str(path)).config_indexing(True, "eng") as made:
        for title, html in ARTICLES.items():
            made.add_item(Article(title, html))
        made.set_mainpath("Mount_Everest")


class ReadingPDFs(unittest.TestCase):
    def test_a_scan_is_read(self):
        from PIL import Image, ImageDraw, ImageFont
        page = Image.new("L", (1240, 700), 255)
        draw = ImageDraw.Draw(page)
        for i, line in enumerate(("Lease renewal", "The new monthly rent is $1,480", "Return page two by June 15")):
            draw.text((100, 100 + 120 * i), line, font=ImageFont.load_default(44), fill=0)
        scan = APP / "a scän.pdf"  # a space and an accent in the name, as people have
        for x, cell in ((100, "Oak shelf"), (700, "12"), (900, "$51.00")):
            draw.text((x, 480), cell, font=ImageFont.load_default(44), fill=0)
        page.rotate(.6, fillcolor=255).save(scan, resolution=150)  # nobody scans perfectly straight
        text = skills.read_pdf(scan)
        for fact in ("Lease renewal", "$1,480", "June 15"):
            self.assertIn(fact, text)
        self.assertRegex(text, r"Oak shelf +12 +\$51\.00")

    def test_the_older_reader_is_the_backup(self):
        import pypdf
        blank, real = APP / "blank.pdf", pypdf.PdfReader
        w = pypdf.PdfWriter()
        w.add_blank_page(200, 200)
        w.write(blank)
        pypdf.PdfReader = lambda path: type("R", (), {"pages": [type("P", (), {"extract_text": lambda self: "from the backup"})()]})()
        try:
            self.assertEqual(skills.read_pdf(blank), "from the backup")
        finally:
            pypdf.PdfReader = real


class ReadingOfficeFiles(unittest.TestCase):
    def setUp(self):
        shutil.rmtree(skills.READ, ignore_errors=True)
        skills.KNOWLEDGE.mkdir(exist_ok=True)

    def test_without_libreoffice(self):
        """Modern Word, Excel and PowerPoint files are read anyway; for the others the user hears what to send instead."""
        import datetime
        import docx
        import openpyxl
        import pptx
        real, skills.office_program = skills.office_program, lambda: None
        page = docx.Document()
        page.add_heading("Lease renewal", 1)
        rows = page.add_table(2, 3).rows
        for row, texts in zip(rows, (("Fee", "Amount", "When"), ("Late", "", "after the 5th"))):
            for cell, text in zip(row.cells, texts):
                cell.text = text
        page.save(skills.KNOWLEDGE / "letter.docx")
        book = openpyxl.Workbook()
        book.active.append(["Started", "Pay", "Note"])
        book.active.append([datetime.date(2024, 3, 5), None, "Nights, weekends"])
        book.save(skills.KNOWLEDGE / "staff.xlsx")
        deck = pptx.Presentation()
        slide = deck.slides.add_slide(deck.slide_layouts[1])
        slide.shapes.title.text, slide.notes_slide.notes_text_frame.text = "Orchard plan", "Mention the budget"
        deck.save(skills.KNOWLEDGE / "deck.pptx")
        (skills.KNOWLEDGE / "old.doc").write_bytes(b"old")
        skills.ATTACHED[:] = ["letter.docx", "staff.xlsx", "deck.pptx", "old.doc"]
        try:
            skills.prepare_knowledge(lambda path: None, only=set(skills.ATTACHED))
            text = skills.attached_text()
        finally:
            skills.office_program = real
            skills.ATTACHED.clear()
        for part in ("# Lease renewal", "| Late |  | after the 5th |", "A2=2024-03-05 | C2=Nights, weekends", "Orchard plan", "Speaker notes: Mention the budget",
                     "save it as Word (.docx)"):
            self.assertIn(part, text)

    @unittest.skipUnless(shutil.which("soffice"), "needs LibreOffice")
    def test_a_wide_spreadsheet_keeps_its_rows(self):
        book = skills.KNOWLEDGE / "büdget 1.ods"
        wide = ",".join(f"Month number {i}" for i in range(30)) + "\n" + ",".join(str(1000 + i) for i in range(30)) + "\n"
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "b.csv").write_text(wide)
            subprocess.run(["soffice", f"-env:UserInstallation=file://{tmp}/p", "--headless", "--convert-to", "ods", "--outdir", tmp, f"{tmp}/b.csv"],
                           check=True, capture_output=True)
            shutil.copy(Path(tmp) / "b.ods", book)
        skills.prepare_knowledge(lambda path: None, only={book.name})
        self.assertIn(wide.strip(), (skills.READ / (book.name + ".txt")).read_text(encoding="utf-8"))

    def test_pictures_without_a_model_that_sees(self):
        """Their words are read anyway, and kinds a model can't take become JPEG."""
        from PIL import Image, ImageDraw, ImageFont
        page = Image.new("RGB", (900, 200), "white")
        ImageDraw.Draw(page).text((40, 60), "Gate code changes Friday", font=ImageFont.load_default(48), fill=0)
        page.save(skills.KNOWLEDGE / "note.tiff")
        skills.prepare_knowledge(lambda path: None, only={"note.tiff"})
        self.assertIn("Gate code changes Friday", (skills.READ / "note.tiff.txt").read_text(encoding="utf-8"))
        self.assertEqual(skills.smaller(skills.KNOWLEDGE / "note.tiff").suffix, ".jpg")

    def test_the_window_offers_what_the_engine_reads(self):
        page, script = ((APP / "web" / n).read_text(encoding="utf-8") for n in ("index.html", "gizmo.js"))
        kinds = re.compile(re.search(r"const KINDS = /(.+)/i;", script)[1])
        for offered in re.findall(r'accept="(\.txt[^"]+)"', page):
            self.assertEqual(set(offered.split(",")), skills.TEXT | skills.PICTURES | skills.OFFICE | {".pdf", ".svg"})
            self.assertTrue(all(kinds.search("a" + kind) for kind in offered.split(",")))


class MakingOfficeFiles(unittest.TestCase):
    def setUp(self):
        import office
        self.office, self.real = office, skills.WORKSPACE
        skills.WORKSPACE = Path(tempfile.mkdtemp())
        (skills.WORKSPACE / "attached").mkdir()
        for left in (skills.GIVEN, skills.EDITED, skills.LAST, skills.ATTACHED):
            left.clear()

    def tearDown(self):
        shutil.rmtree(skills.WORKSPACE, ignore_errors=True)
        skills.WORKSPACE = self.real
        skills.GIVEN.clear()
        skills.LAST.clear()

    def text(self, path):
        return self.office.read(skills.WORKSPACE / path)

    def test_a_word_file(self):
        import docx
        skills.make_file("Letter.docx", "# Offer\n\nDear **Sam**, the same pay.\n\n| Item | Pay |\n|---|---|\n| Base | $900 |\n\n1. Sign\n2. Send\n\nThen\n\n1. Rest")
        self.assertIn("| Base | $900 |", self.text("made/Letter.docx"))
        made = docx.Document(skills.WORKSPACE / "made/Letter.docx")
        self.assertEqual([r.text for r in made.paragraphs[1].runs if r.bold], ["Sam"])
        lists = [p._p.pPr.numPr.numId.val for p in made.paragraphs if p.style.name == "List Number"]
        self.assertTrue(lists[0] == lists[1] != lists[2])  # the second list starts at 1 again
        skills.hand_over()
        skills.edit_word("made/Letter.docx", "Sam", "Priya")
        skills.edit_word("made/Letter.docx", "| Base".strip("| "), "Salary")
        skills.edit_word("made/Letter.docx", "", "## More\n\nWelcome.")
        self.assertEqual(skills.GIVEN, ["made/Letter-edited.docx"])  # three changes, one copy
        after = self.text("made/Letter-edited.docx")
        for part in ("Dear Priya, the same pay.", "| Salary | $900 |", "## More\n\nWelcome."):
            self.assertIn(part, after)
        self.assertIn("Dear Sam", self.text("made/Letter.docx"))  # the first one stays as it was
        with self.assertRaisesRegex(ValueError, "isn't in the document"):
            skills.edit_word("made/Letter.docx", "nowhere to be found", "x")

    def test_words_keep_their_looks(self):
        import docx
        doc = docx.Document()
        p = doc.add_paragraph("Rent is ")
        p.add_run("$1").bold = True
        p.add_run(",480 for Sam’s flat")
        doc.sections[0].header.paragraphs[0].text = "Sam"
        doc.save(skills.WORKSPACE / "attached/l.docx")
        skills.edit_word("attached/l.docx", "$1,480 for Sam's", "$1,500 for Ana's\nA new line")
        after = docx.Document(skills.WORKSPACE / "made/l-edited.docx")
        self.assertEqual([(r.text, r.bold) for r in after.paragraphs[0].runs][1], ("$1,500 for Ana's", True))
        self.assertEqual(after.paragraphs[1].text, "A new line")

    def test_an_excel_file(self):
        import openpyxl
        skills.make_file("Plan.xlsx", '## Sheet: Costs\nItem,Qty,Price,Total\nNails,4,$2.50,=B2*C2\nBoards,10,"$1,200",=B3*C3\nTotal,,,=SUM(D2:D3)\n'
                                      "## Sheet: Codes\nCode,Share\n00123,5%")
        book = openpyxl.load_workbook(skills.WORKSPACE / "made/Plan.xlsx")
        self.assertEqual([book["Costs"][c].value for c in ("B2", "C3", "D4")], [4, 1200, "=SUM(D2:D3)"])
        self.assertIn("$", book["Costs"]["D4"].number_format)
        self.assertEqual([book["Codes"][c].value for c in ("A2", "B2")], ["00123", 0.05])
        skills.hand_over()
        said = skills.edit_excel("made/Plan.xlsx", "B2 = 6\nadd row: Paint, 3, $20\ninsert row 2: Glue, 1, $4\ndelete row 4")
        self.assertIn("B2 (Qty): 4 → 6", said)
        page = openpyxl.load_workbook(skills.WORKSPACE / "made/Plan-edited.xlsx")["Costs"]
        self.assertEqual([[c.value for c in r] for r in page], [
            ["Item", "Qty", "Price", "Total"], ["Glue", 1, 4, "=B2*C2"], ["Nails", 6, 2.5, "=B3*C3"], ["Paint", 3, 20, "=B4*C4"],
            ["Total", None, None, "=SUM(D3:D4)"]])
        self.assertIn("A2=Glue | B2=1 | C2=4", skills.read_file("made/Plan-edited.xlsx"))
        with self.assertRaisesRegex(ValueError, "Nothing was changed"):
            skills.edit_excel("made/Plan.xlsx", "A1 = Thing\nmake it nicer")
        self.assertEqual(openpyxl.load_workbook(skills.WORKSPACE / "made/Plan-edited.xlsx")["Costs"]["A1"].value, "Item")

    def test_formulas_that_reach_outside_stay_text(self):
        import openpyxl
        said = skills.make_file("x.xlsx", "a,b\n=cmd|'/c calc'!A0,\"=WEBSERVICE(\"\"http://x\"\")\"")
        self.assertIn("for safety", said)
        page = openpyxl.load_workbook(skills.WORKSPACE / "made/x.xlsx").active
        self.assertEqual([c.data_type for c in page[2]], ["s", "s"])
        skills.edit_excel("made/x.xlsx", 'A1 = =HYPERLINK("http://x")')
        self.assertEqual(openpyxl.load_workbook(skills.WORKSPACE / "made/x.xlsx").active["A1"].data_type, "s")

    def test_what_small_models_get_wrong(self):
        """Real misses by a 4B model: Markdown in cells, a typed total, a value in the wrong column."""
        skills.make_file("p.xlsx", "## Sheet: P\n\n| Kind | Item | Cost |\n|---|---|---|\n| **Food** | Cake | $30.00 |\n| | Ice | $50.00 |\n| **Total** | | **$80.00** |")
        self.assertEqual(self.text("made/p.xlsx"), "## Sheet: P\nKind,Item,Cost\nFood,Cake,30\n,Ice,50\nTotal,,=SUM(C2:C3)")
        self.assertIn("add up to 3; that is corrected", skills.make_file("q.xlsx", "A,B\nx,1\ny,2\nTotal,4"))
        self.assertIn("Check C4", skills.make_file("q2.xlsx", "A,B,C\nx,1,5\ny,2,5\nTotal,,4"))
        skills.make_file("n.xlsx", "| A | B |\n|---|---|\n| x | 1 |\n| y | 2 |\n| **Total** | **3** |\n\n**Formula: =SUM(D2:D13)**")  # a remark under the table
        self.assertTrue(self.text("made/n.xlsx").endswith("Total,=SUM(B2:B3)"))
        with self.assertRaisesRegex(ValueError, "are the same"):
            skills.edit_word("made/none.docx", "$1,480", "$1,480")
        with self.assertRaisesRegex(ValueError, "row 4 is the total"):
            skills.edit_excel("made/q.xlsx", "A4 = Lena")
        skills.make_file("r.xlsx", "Kind,Item,Cost\nFood,Cake,$3\nFood,Ice,$5\nTOTAL,$8")  # the total under the wrong column
        self.assertTrue(self.text("made/r.xlsx").endswith("TOTAL,,=SUM(C2:C3)"))
        self.assertIn("(Kind: Music, Cost: 150", skills.edit_excel("r.xlsx", "add row: Music, 150", "Sheet9"))  # no item, wrong folder, wrong sheet
        skills.edit_excel("made/r.xlsx", "delete row 4")
        said = skills.edit_excel("made/r.xlsx", "B2 = Pie, C2 = 24, C4 = =SUM(C2:C3)")  # all on one line
        self.assertIn("B2 (Item): Cake → Pie; C2 (Cost): 3 → 24", said)
        skills.make_file("l.docx", "# Lease\n\nThe rent is **$1,480** a month.\n\n| Fee | Amount |\n|---|---|\n| Late | $35 |\n| Pet | $20 |\n\nBye")
        old = "# Lease\n\nThe rent is $1,480 a month.\n\n| Fee | Amount |\n|---|---|\n| Late | $35 |\n| Pet | $20 |"
        new = old.replace("1,480", "1,600").replace("35", "50") + "\n| Key | $12 |"  # the whole passage again, to change three things
        skills.edit_word("made/l.docx", old, new)
        self.assertEqual(self.text("made/l.docx"), new.replace("# Lease", "# Lease", 1) + "\n\nBye")
        import docx
        self.assertEqual([r.text for r in docx.Document(skills.WORKSPACE / "made/l.docx").paragraphs[1].runs if r.bold], ["$1,600"])
        # from the middle of a paragraph, with words that aren't in the file
        old = "a month.\n\n| Fee | Amount |\n|---|---|\n| Late | $50 |\n[End of files]"
        skills.edit_word("made/l.docx", old, old.replace("month", "year").replace("50", "55"))
        self.assertIn("The rent is $1,600 a year.", self.text("made/l.docx"))
        self.assertIn("| Late | $55 |", self.text("made/l.docx"))
        with self.assertRaises(ValueError):
            skills.edit_word("made/l.docx", "Not here\nBye", "Not there\nBye now")
        self.assertNotIn("Bye now", self.text("made/l.docx"))
        skills.edit_word("made/l.docx", "| Pet | $20 |", "")
        self.assertNotIn("Pet", self.text("made/l.docx"))
        self.assertIn("(Kind: Music, Item: 150, Cost: 0", skills.edit_excel("made/p.xlsx", "add row: Music, 150, $0.00"))

    def test_a_second_change_keeps_the_first(self):
        """A 9B model named the first version again in the next message; the change before must not get lost."""
        self.office.make_word(skills.WORKSPACE / "attached/l.docx", "Rent $1\n\nFee $2")
        skills.edit_word("attached/l.docx", "$1", "$3")
        skills.hand_over()
        skills.edit_word("attached/l.docx", "$2", "$4")
        self.assertEqual(skills.GIVEN, ["made/l-edited-2.docx"])
        self.assertEqual(self.text("made/l-edited-2.docx"), "Rent $3\n\nFee $4")
        self.assertIn("Fee $4", skills.read_file("attached/l.docx"))
        skills.hand_over()
        skills.LAST[:] = ["attached/l.docx"]  # the user sends the first version again: now that's the one meant
        skills.edit_word("attached/l.docx", "$1", "$9")
        self.assertIn("Rent $9\n\nFee $2", self.text(skills.GIVEN[0]))

    def test_a_change_that_was_only_claimed(self):
        """A 4B model said it had changed a letter without doing it. That isn't shown; it's asked again, and then does it."""
        script = SCRIPT.replace('    if last["role"] == "user" and "fix the typo"', """    if "No file was made or changed yet" in last["content"]:
        call = N(function=N(name="edit_word", arguments={"path": "attached/l.docx", "old_text": "Sam", "new_text": "Ana"}))
        return iter([N(message=N(content="", tool_calls=[call]))])
    if last["role"] == "user":
        return iter([N(message=N(content="I changed Sam to Ana.", tool_calls=None))])
    if last["role"] == "user" and "fix the typo\"""")
        start, end = script.index("turns = ["), script.index("def typed(")
        script = script[:start] + 'import office; office.make_word(skills.KNOWLEDGE / "l.docx", "Dear Sam")\nturns = [("change Sam to Ana", ["l.docx"])]\n' + script[end:]
        done = subprocess.run([sys.executable, "-c", script], cwd=APP, capture_output=True, text=True, timeout=60)
        said = "".join(json.loads(x[6:]) for x in done.stdout.splitlines() if x.startswith("@@tok "))
        self.assertEqual(said, "Fixed.", done.stdout + done.stderr)
        self.assertIn("made/l-edited.docx", done.stdout)
        done = subprocess.run([sys.executable, "-c", script.replace('"No file was made', '"never')], cwd=APP, capture_output=True, text=True, timeout=60)
        self.assertIn("No file was made or changed.", "".join(json.loads(x[6:]) for x in done.stdout.splitlines() if x.startswith("@@tok ")))

    def test_the_right_tools(self):
        names = lambda text: {f.__name__ for f in skills.tools_for(text)}
        for text in ("make me an excel budget", "write a resume as a word document", "turn this into a spreadsheet"):
            self.assertIn("make_file", names(text), text)
        self.assertFalse({"edit_word", "edit_excel"} & names("add 2 and 3"))
        skills.LAST[:] = ["made/a.xlsx"]
        found = names("change the rent to 1500")
        self.assertIn("edit_excel", found)
        self.assertFalse({"edit_word", "edit_file"} & found)
        self.assertIn("edit_word", names("fix the date in attached/letter.docx"))
        for text, due in (("add music for $150", "edit_excel"), ("make me a new excel budget", "make_file"), ("what's the total?", ""),
                          ("write a cover letter as a word document", "make_file"), ("thanks", "")):
            self.assertEqual(skills.due_tool(text), due, text)
        skills.ATTACHED[:] = ["lease.docx"]  # a file sent now comes before one from earlier
        found = names("change the rent to $1,600")
        self.assertTrue("edit_word" in found and "edit_excel" not in found)
        skills.ATTACHED.clear()
        for bad in ("../settings.json", "attached/none.docx"):
            with self.assertRaises(ValueError):
                skills.edit_word(bad, "a", "b")


class OfflineWikipedia(unittest.TestCase):
    def setUp(self):
        import refs
        import wiki
        self.refs, self.wiki, self.web = refs, wiki, skills.web
        self.where = wiki.folder()
        skills.web = self.offline

    def tearDown(self):
        skills.web = self.web
        skills._resting.clear()
        shutil.rmtree(self.where, ignore_errors=True)

    def offline(self, *a, **k):
        raise OSError("no internet")

    def test_answers_come_from_it_when_offline(self):
        self.assertEqual(self.refs.lookup("how tall is mount everest?")[0], [])  # no copy yet
        with self.assertRaises(OSError):
            skills.web_search("mount everest height")
        make_wiki(self.where / "wikipedia_en_simple_all_nopic_2026-06.zim")
        sources, library = self.refs.lookup("hey, how tall is mount everest?")
        self.assertEqual(sources[0]["title"], "Mount Everest")
        self.assertIn("8,848.86 m", sources[0]["text"])
        self.assertNotIn("[7]", sources[0]["text"])
        self.assertIn("may be out of date", self.refs.notes(sources))
        under = self.refs.listing("It is 8,848.86 m (Wikipedia, 2026).", sources, library())
        self.assertIn("From your offline Wikipedia (anyone can edit it", under)
        self.assertIn("- Wikipedia. (2026, June). *Mount Everest*. https://en.wikipedia.org/wiki/Mount_Everest", under)
        title = lambda q: [s["title"] for s in self.wiki.find(q)][:1]
        self.assertEqual(title("who first climbed everest"), ["Mount Everest"])
        self.assertEqual(title("how do plants make sugar from sunlight"), ["Photosynthesis"])
        self.assertEqual(title("what does wikipedia say about photosynthesis?"), ["Photosynthesis"])
        for nothing in ("who was napoleon", "latest news about everest", "is everest open tomorrow"):  # not in it, or about right now
            self.assertEqual(title(nothing), [], nothing)
        self.assertIn("offline copy of Wikipedia", skills.web_search("mount everest height"))

    def test_a_real_source_comes_first(self):
        import socket as net
        make_wiki(self.where / "wikipedia_en_simple_all_nopic_2026-06.zim")
        real, net.getaddrinfo, skills.web = net.getaddrinfo, lambda *a, **k: [(2, 1, 6, "", ("93.184.216.34", 0))], fake_web
        try:
            self.assertFalse([s for s in self.refs.lookup("Why is the sky blue?")[0] if s.get("offline")])
        finally:
            net.getaddrinfo = real

    def test_the_newest_copy_is_found(self):
        entry = lambda flavour, month: (f'<entry><name>wikipedia_en_all</name><flavour>{flavour}</flavour><link type="application/x-zim" length="7" '
                                        f'href="https://lb.download.kiwix.org/zim/wikipedia/wikipedia_en_all_{flavour}_{month}.zim"/></entry>')
        skills.web = lambda *a, **k: ('<feed xmlns="http://www.w3.org/2005/Atom">' + entry("nopic", "2026-03") + entry("nopic", "2026-09")
                                      + entry("mini", "2026-10") + entry("nopic", "2026-11").replace("wikipedia_en_all", "wikipedia_en-simple_all") + "</feed>").encode()
        self.assertEqual(self.wiki.newest("full"), ("https://lb.download.kiwix.org/zim/wikipedia/wikipedia_en_all_nopic_2026-09.zim", 7))
        self.assertIn("en-simple_all_nopic_2026-11", self.wiki.newest("simple")[0])
        with self.assertRaises(ValueError):
            self.wiki.newest("popular")

    def test_a_download_carries_on_and_damage_is_noticed(self):
        import hashlib
        import threading
        from http.server import BaseHTTPRequestHandler, HTTPServer
        data, asked = os.urandom(3_000_000), []

        class Files(BaseHTTPRequestHandler):
            def do_GET(self):
                start = int((self.headers.get("Range") or "bytes=0-")[6:-1])
                asked.append(start)
                self.send_response(206 if start else 200)
                self.send_header("Content-Length", str(len(data) - start))
                self.end_headers()
                self.wfile.write(data[start:start + 1_500_000])  # the connection breaks off half way

            def log_message(self, *a):
                pass

        server = HTTPServer(("127.0.0.1", 0), Files)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{server.server_port}/wikipedia_en_all_mini_2026-06.zim"
        self.where.mkdir(parents=True)
        mine = self.where / "my-own.txt"
        mine.write_text("keep")
        try:
            done = self.wiki.fetch(url, len(data), hashlib.sha256(data).hexdigest(), self.where)
            self.assertEqual(done.read_bytes(), data)
            self.assertGreater(asked[1], 0)  # not from the beginning
            done.unlink()
            half = self.where / "wikipedia_en-simple_all_nopic_2026-06.zim.part"
            half.write_bytes(b"x")
            self.assertEqual(self.wiki.state()["part"], "simple")  # so Continue doesn't start another copy
            with self.assertRaisesRegex(ValueError, "damaged"):
                self.wiki.fetch(url, len(data), "0" * 64, self.where)
            with self.assertRaisesRegex(ValueError, "free space"):
                self.wiki.fetch(url, 10**17, "0" * 64, self.where)
        finally:
            server.shutdown()
            server.server_close()
            self.wiki.job.update(stage="", got=0, size=0)
        self.assertEqual([f.name for f in self.where.iterdir()], ["my-own.txt"])  # nothing half done left, nothing else touched


class References(unittest.TestCase):
    def setUp(self):
        import refs
        import socket as net
        self.refs, self.net, self.real = refs, net, (skills.web, net.getaddrinfo)
        skills.web, net.getaddrinfo = fake_web, lambda *a, **k: [(2, 1, 6, "", ("93.184.216.34", 0))]

    def tearDown(self):
        skills.web, self.net.getaddrinfo = self.real

    def test_the_list_is_written_from_the_pages_themselves(self):
        pages, library = self.refs.lookup("Why is the sky blue?")
        books = library()
        self.assertEqual({s["short"] for s in pages}, {"Smith, 2024"})  # not Wikipedia or Reddit
        self.assertNotIn("wikipedia", skills.web_search("sky").lower())
        self.assertEqual(self.refs.topics("Why is the sky blue?"), ["science"])
        real, self.refs.rank = self.refs.rank, lambda host, sites: None  # nothing trusted opens: the open web, and it says so
        try:
            open_web, _ = self.refs.lookup("Why is the sky blue?")
        finally:
            self.refs.rank = real
        self.assertIn("no trusted source was found", self.refs.listing("", open_web, []))
        by = {s["short"]: self.refs.apa(s) for s in pages + open_web}
        self.assertEqual(by["Smith, 2024"], "Smith, J. Q. (2024, March 5). *Why Is the Sky Blue?* NASA. https://www.nasa.gov/sky")
        for bad in ("en.wikipedia.org", "simple.m.wikipedia.org", "www.wikiwand.com", "dbpedia.org"):
            self.assertRegex(bad, skills.NOT_SOURCES)
        self.assertNotRegex("www.wikihow.com", skills.NOT_SOURCES)
        self.assertRegex(by['"Sky notes", n.d.'], r"^\*Sky notes\*\. \(n\.d\.\)\. plain\.example\. Retrieved \w+ \d+, \d{4}, from https://plain")
        self.assertEqual([self.refs.apa(b) for b in books],  # no novels, and nothing that can't be told apart from one
                         ["Hoeppe, G., & Stewart, J. (2007). *The Blue Sky*. Open Library. https://openlibrary.org/works/OL2W"])
        cited = self.refs.listing("Blue light scatters most (Smith, 2024).", pages, books)
        self.assertTrue(cited.startswith("## References\n- Smith"))
        self.assertNotIn("Sky notes", cited)  # only what the answer used
        self.assertIn("not read by Gizmo", cited)
        self.assertIn("to check this against", self.refs.listing("It just is.", pages, []))
        self.assertIn("unchecked", self.refs.listing("It just is.", [], []))

    def test_a_greeting_or_one_shared_word_never_picks_the_page(self):
        """From a real miss: "hey, whats the schedule for the nfl playoffs this weekend?" was answered from hey.com."""
        ask = "hey, whats the best way to prune apple trees?"
        self.assertTrue(self.refs.is_factual(ask))
        self.assertFalse(self.refs.is_factual("hey, write a poem about trees"))
        self.assertNotIn("hey", self.refs.keywords(ask))
        self.assertTrue(self.refs.about(self.refs.keywords(ask), "Pruning apple trees", "The best time"))
        self.assertTrue(self.refs.about(["years", "costco"], "Costco", "Closed on New Year’s Day"))
        asked, fake = [], skills.web
        skills.web = lambda url, *a, **k: asked.append(url) or fake(url)
        self.assertEqual(self.refs.lookup(ask)[0], [])  # the pages found are about the sky
        self.assertFalse([u for u in asked if "q=hey" in u])

    def test_any_schedule_is_looked_up_with_real_dates(self):
        """Not only sports: concerts, shows, opening hours, releases."""
        from datetime import date
        for yes in ("whats playing at the movies this weekend?", "concerts in chicago this weekend", "is costco open on christmas?",
                    "what time does target close tonight?", "when does the next season of the bear come out"):
            self.assertTrue(self.refs.is_factual(yes) and skills.TIMELY.search(yes), yes)
            self.assertIn("web_search", {f.__name__ for f in skills.tools_for(yes)}, yes)
        for no in ("i have a dentist appointment tomorrow", "whats on my schedule tomorrow?", "i went to two concerts this weekend"):
            self.assertFalse(self.refs.is_factual(no), no)
        self.assertEqual(self.refs.keywords(skills.timeless("what time does target close tonight")), ["target", "close"])  # not TIME magazine
        self.assertIsNone(skills.TIMELY.search("Why is the sky blue?"))  # still the trusted sources
        today = date.today()
        event = {"@type": "MusicEvent", "name": "Jazz Night concert", "startDate": f"{today}T19:30", "location": {"name": "Town Hall"}}
        shop = {"openingHoursSpecification": [{"dayOfWeek": ["https://schema.org/Friday"], "opens": "09:00", "closes": "17:00"}]}
        html = f'<title>Concerts</title><script type="application/ld+json">{json.dumps([event, shop])}</script>' + "Jazz concert tonight in town. " * 20
        asked = []

        def web(url, data=None, **headers):
            asked.append(url)
            return (b'<a class="result__a" href="https://hall.example/x">t</a><a class="result__snippet" href="#">Any jazz tonight</a>'
                    if "duckduckgo" in url else html.encode() if "hall.example" in url else fake_web(url))

        skills.web = web
        source = self.refs.lookup("hey, any jazz concerts tonight?")[0][0]
        self.assertTrue(source["text"].startswith(f"Jazz Night concert: {today} 19:30, Town Hall\nOpen Friday 09:00 to 17:00"), source["text"][:200])
        search = next(u for u in asked if "duckduckgo" in u)
        self.assertIn(f"{today:%B}+{today.day}+{today.year}", search)
        self.assertNotIn("site%3A", search)
        skills.web = lambda url, *a, **k: (b'<a class="result__a" href="https://shop.example/">Shop hours</a><a class="result__snippet" href="#">The shop closes at 6 PM tonight.</a>'
                                  if "duckduckgo" in url else 1 / 0)  # the page refuses to open: the search's summary, and it says so
        source = self.refs.lookup("what time does the shop close tonight?")[0][0]
        self.assertIn("wasn't read.) The shop closes at 6 PM", source["text"])

    def test_the_backup_search_is_asked_in_words_it_understands(self):
        """Seen live: Bing answered "whats the best way to prune apple trees" with WhatsApp, and Chicago concerts with Florida's."""
        asked = []

        def web(url, data=None, **headers):
            asked.append(url)
            if "bing" not in url:
                raise PermissionError("no")
            item = "<item><title>{}</title><link>https://{}</link><description>d</description></item>"
            return ("<rss><channel>" + item.format("WhatsApp Web", "whats.example/") + item.format("How to prune apple trees", "trees.example/") + "</channel></rss>").encode()

        skills.web = web
        skills._resting.clear()
        self.assertEqual(skills.search_results("whats the best way to prune apple trees?")[0][2], "https://trees.example/")
        self.assertIn("tavily", " ".join(asked))
        self.assertTrue(any("q=prune+apple+trees&" in u for u in asked), asked)
        asked.clear()
        skills.search_results("concerts in chicago this weekend December 26 December 27 2026")
        self.assertTrue(any("q=chicago+concerts&" in u for u in asked), asked)
        skills._resting.clear()
        for ask, place in (("concerts in chicago this weekend", "chicago"), ("concerts in new york tonight", "new york"), ("movies in theaters this weekend", ""),
                           ("what opens in december", ""), ("who won in 2020", "")):
            self.assertEqual(skills.place_in(ask), place, ask)

    def test_games_come_from_a_real_schedule(self):
        from datetime import date
        game = lambda n, when, state, **more: {"id": str(n), "name": "Buffalo Bills at Denver Broncos" if n else "Houston Texans at Philadelphia Eagles",
            "date": when, "status": {"type": {"state": state, "shortDetail": "Final"}}, "competitions": [{"broadcasts": [{"names": ["Netflix"]}],
            "competitors": [{"homeAway": "home", "score": "20", "team": {"displayName": "Philadelphia Eagles"}},
                            {"homeAway": "away", "score": "17", "team": {"displayName": "Houston Texans"}}]}]}
        board = {"week": {"number": 16}, "events": [game(1, "2026-12-25T21:30Z", "pre"), game(0, "2026-12-25T01:15Z", "post")],
                 "leagues": [{"season": {"type": {"name": "Regular Season"}}, "calendar": [{"label": "Postseason", "entries": [
                     {"label": "Wild Card", "detail": "Jan 13-19", "endDate": "2999-01-20T07:59Z"}]}]}]}
        asked = []
        skills.web = lambda url, *a, **k: asked.append(url) or json.dumps(board).encode()
        ask = "hey, whats the schedule for the nfl playoffs this weekend?"
        (source,), library = self.refs.lookup(ask)
        self.assertEqual(asked, ["https://site.api.espn.com/apis/site/v2/sports/football/nfl/scoreboard"])  # the whole NFL week
        self.assertIn("NOT started", source["text"])
        self.assertIn("Wild Card Jan 13-19", source["text"])
        self.assertIn("Houston Texans 17, Philadelphia Eagles 20", source["text"])
        self.assertRegex(source["text"], r"Bills at Denver Broncos: \w+, December \d+, \d+:30 [AP]M on Netflix")
        self.assertRegex(self.refs.apa(source), r"^ESPN\. \(n\.d\.\)\. \*NFL scoreboard\*\. Retrieved .* from https://www\.espn\.com/nfl/scoreboard$")
        self.assertEqual(library(), [])
        self.assertNotIn("Texans", skills.get_games("when do the broncos play"))  # one team: its games only
        self.assertEqual(skills.league("when do the bears play next"), "NFL")
        for other in ("who won the super bowl in 1998", "when do bulbs bloom", "what is the nfl", "how do bears hibernate", "any jazz concerts tonight?",
                      "when does the zoo feed the bears today"):
            self.assertIsNone(skills.league(other), other)
        thursday = date(2026, 12, 24)
        self.assertEqual([d.day for d in skills.days_meant("nba this weekend", thursday)], [26, 27])
        self.assertEqual([d.day for d in skills.days_meant("nba last weekend", thursday)], [19, 20])
        self.assertEqual([d.day for d in skills.days_meant("nba last night", thursday)], [23])
        self.assertEqual([d.day for d in skills.days_meant("nba this weekend", date(2026, 12, 27))], [27])
        skills.web = lambda url, *a, **k: 1 / 0  # the schedule is down: the ordinary lookup, not a crash
        self.assertEqual(self.refs.lookup(ask)[0], [])

    def test_papers_and_rules_come_from_the_official_services(self):
        first = lambda q: self.refs.apa(self.refs.lookup(q)[0][0])
        self.assertEqual(first("Does caffeine affect sleep?"),
                         "Okafor, N. B., & Ruiz, L. (2021). Caffeine and sleep. *Sleep Medicine*, *12*(3), 45–50. https://doi.org/10.1/x")
        self.assertEqual(first("What is quantum gravity?"),
                         "Chan, M. L. (2024). *Quantum gravity notes* (arXiv:2401.00001). arXiv. https://arxiv.org/abs/2401.00001")
        self.assertEqual(first("What is the federal rule on drone safety?"), "Federal Aviation Administration. (2025, June 1). "
                         "*Drone Safety Rule*. Federal Register. https://www.federalregister.gov/d/1")

    def test_trusted_sites_rank_by_topic_primary_sources_first(self):
        sites = self.refs.TRUSTED["money"][1]
        order = ["sec.gov", "data.sec.gov", "bls.gov", "ft.com", "harvard.edu", "apnews.com"]
        ranks = [self.refs.rank(h, sites) for h in order]
        self.assertEqual(ranks, sorted(ranks))
        for no in ("example.com", "notsec.gov.evil.com", "fakeapnews.com"):
            self.assertIsNone(self.refs.rank(no, sites), no)
        self.assertEqual(self.refs.topics("what is the inflation rate"), ["money"])
        self.assertIn("news", self.refs.topics("who won the 2026 election"))

    def test_names(self):
        for name, want in {"By Jane Smith": "Smith, J.", "Martin Luther King Jr.": "King, M. L., Jr", "World Health Organization": "World Health Organization",
                           "Federal Aviation Administration": "Federal Aviation Administration", "Mayo Clinic Staff": "Mayo Clinic Staff"}.items():
            self.assertEqual(self.refs.person(name), want)
        self.assertEqual(self.refs.finish({"title": "T", "author": "Ann Lee and Bo Diaz", "date": "2020", "url": "u"})["who"], "Lee, A., & Diaz, B.")
        many = self.refs.authors([f"N{i}, A." for i in range(25)])
        self.assertTrue(many.endswith("N18, A., . . . N24, A."), many)

    def test_offline_answers_still_work(self):
        def down(url):
            raise OSError("no internet")
        skills.web = down
        sources, library = self.refs.lookup("Why is the sky blue?")
        self.assertEqual((sources, library()), ([], []))

    def test_only_questions_about_the_world_are_looked_up(self):
        for yes in ("Why is the sky blue?", "explain how vaccines work", "Is it true that honey never spoils", "who invented the telephone"):
            self.assertTrue(self.refs.is_factual(yes), yes)
        for no in ("hello there", "thanks!", "what is your name?", "write a poem about the sky", "make a dashboard of my sales",
                   "what's the weather today?", "how are you doing", "draw a flowchart of how tea is made", "12 * 4 + 3 ="):
            self.assertFalse(self.refs.is_factual(no), no)


class Giving(unittest.TestCase):
    """Answers with more than words: files, diagrams, pages, and edited copies of what the user sent."""

    def setUp(self):
        shutil.rmtree(skills.WORKSPACE, ignore_errors=True)
        for x in (skills.GIVEN, skills.LAST, skills.ATTACHED):
            x.clear()

    def test_make_file_never_overwrites_and_makes_nothing_that_runs(self):
        skills.make_file("Weekly Plan.mmd", "```mermaid\nflowchart LR\n  A --> B\n```")
        skills.make_file("Weekly Plan.mmd", "second")
        skills.make_file("../../escape.svg", "<svg viewBox='0 0 1 1'/>")
        self.assertEqual(skills.GIVEN, ["made/Weekly Plan.mmd", "made/Weekly Plan-2.mmd", "made/escape.svg"])
        self.assertEqual((skills.WORKSPACE / "made/Weekly Plan.mmd").read_text(), "flowchart LR\n  A --> B")
        self.assertIn("xmlns", (skills.WORKSPACE / "made/escape.svg").read_text())
        for bad in ("run.bat", "x.ps1", "x.exe", "x.py"):
            with self.assertRaises(ValueError, msg=bad):
                skills.make_file(bad, "x")

    def test_files_are_handed_over_once_and_diagrams_in_the_answer_count(self):
        self.assertEqual(skills.hand_over("Sure:\n```mermaid\npie\n  \"A\": 1\n```\nand ```python\nprint(1)\n```"), ["made/diagram.mmd"])
        self.assertEqual(skills.hand_over("Just words."), [])
        self.assertEqual(skills.LAST, ["made/diagram.mmd"])  # still known, for "make it bigger"
        names = {f.__name__ for f in skills.tools_for("change the second step")}
        self.assertTrue({"read_file", "make_file"} <= names)

    def test_edits_go_to_a_copy_never_the_original(self):
        from PIL import Image
        skills.KNOWLEDGE.mkdir(exist_ok=True)
        (skills.KNOWLEDGE / "list.txt").write_text("milk\neggs")
        Image.new("RGB", (400, 200), "red").save(skills.KNOWLEDGE / "pic.jpg")
        before = (skills.KNOWLEDGE / "pic.jpg").read_bytes()
        self.assertEqual(skills.lend(["list.txt", "pic.jpg", "../settings.json"]), ["attached/list.txt", "attached/pic.jpg"])
        skills.edit_file("attached/list.txt", "eggs", "bread")
        self.assertEqual((skills.KNOWLEDGE / "list.txt").read_text(), "milk\neggs")
        self.assertEqual(skills.lend(["list.txt"]), ["attached/list-2.txt"])  # sent again: the edited copy is kept
        skills.edit_picture("attached/pic.jpg", rotate=90, crop="0,0,50,100", width=100, grayscale="true", format="png")
        with Image.open(skills.WORKSPACE / "made/pic-edited.png") as out:
            self.assertEqual(out.size, (100, 100))
            r, g, b = out.convert("RGB").getpixel((50, 50))
            self.assertTrue(r == g == b)
        self.assertEqual((skills.KNOWLEDGE / "pic.jpg").read_bytes(), before)
        with self.assertRaises(ValueError):
            skills.edit_picture("../settings.json")
        with self.assertRaises(ValueError):
            skills.edit_picture("attached/pic.jpg", crop="50,0,10,100")

    def test_dashboard_reads_data_and_follows_it(self):
        import dash
        sales = "Date,Region,Sales\n2026-01-01,East,\"$1,200\"\n2026-01-02,West,$300\n"
        (skills.WORKSPACE / "attached").mkdir(parents=True)
        (skills.WORKSPACE / "attached/sales.csv").write_text(sales)
        said = skills.make_dashboard("My Sales!", "attached/sales.csv", "bar: sum of sales by region\nline: average Sales over Date per Region; pie chart: count by Region")
        self.assertIn("2 rows with the columns Date, Region, Sales", said)
        file = skills.WORKSPACE / "made/My Sales.dash"
        now = dash.load(file, skills.WORKSPACE)
        self.assertEqual(now["rows"][0], ["2026-01-01", "East", "$1,200"])
        self.assertEqual(now["charts"][1], {"kind": "line", "how": "average", "value": "Sales", "by": "Date", "per": "Region"})
        self.assertEqual(now["charts"][2]["how"], "count")
        self.assertTrue(dash.load(file, skills.WORKSPACE, now["stamp"])["same"])
        time.sleep(0.02)
        (skills.WORKSPACE / "attached/sales.csv").write_text(sales + "2026-01-03,East,$50\n")
        self.assertEqual(dash.load(file, skills.WORKSPACE, now["stamp"])["total"], 3)
        with self.assertRaisesRegex(ValueError, "the columns are: Date, Region, Sales"):  # so the model can correct itself
            skills.make_dashboard("x", "attached/sales.csv", "bar: Profit by Region")
        file.write_text(json.dumps({"title": "x", "data": "../settings.json"}))
        with self.assertRaises(ValueError):  # never reads outside the workspace, whatever the file says
            dash.load(file, skills.WORKSPACE)
        skills.make_dashboard("Typed", "```csv\na;b\nx;1\ny;2\n```")
        self.assertEqual(dash.load(skills.WORKSPACE / "made/Typed.dash", skills.WORKSPACE)["columns"], ["a", "b"])
        self.assertEqual(dash.parse('{"items": [{"a": 1}, {"a": 2, "b": null}]}', ".json"), (["a", "b"], [["1", ""], ["2", ""]]))

    def test_tools_offered_for_files_and_pictures(self):
        names = lambda text: {getattr(f, "__name__", "") for f in skills.tools_for(text)}
        self.assertIn("make_dashboard", names("make a dashboard of my sales"))
        self.assertIn("make_file", names("draw me a flowchart of a coffee shop"))
        self.assertNotIn("edit_picture", names("rotate it 90 degrees"))  # nothing to rotate
        skills.ATTACHED[:] = ["pic.jpg"]
        self.assertIn("edit_picture", names("rotate it 90 degrees"))
        self.assertEqual(names("hello there"), set())


SCRIPT = r"""
import builtins, sys, types, json
from types import SimpleNamespace as N
from pathlib import Path
seen, kit, sizes = [], [], []
def answer(**k):
    if not k.get("stream"):
        return N(message=N(content="", tool_calls=None))
    last = k["messages"][-1]
    seen.append(last["content"])
    if len(seen) == 1: print("DATE", "Today is" in k["messages"][0]["content"].splitlines()[-1])
    sizes.append([k["options"]["num_ctx"], len(k["messages"][0]["content"])])
    kit.append([sorted(getattr(t, "__name__", "") for t in k.get("tools", [])), [len(m.get("images", [])) for m in k["messages"] if m["role"] == "user"]])
    if last["role"] == "user" and "fix the typo" in last["content"]:
        call = N(function=N(name="edit_file", arguments={"path": "attached/note.txt", "old_str": "teh", "new_str": "the"}))
        return iter([N(message=N(content="", tool_calls=[call]))])
    text = "Fixed." if last["role"] == "tool" else "Sure:\n```mermaid\nflowchart LR\n  A --> B\n```"
    return iter([N(message=N(content=text, tool_calls=None))])
class Client:
    def __init__(self, **k): pass
    def show(self, m): return N(capabilities=["completion", "tools"], modelinfo={"x.context_length": 32768})
    def list(self): return N(models=[])
    def ps(self): return N(models=[])
    chat = staticmethod(answer)
def module(name, **k):
    m = types.ModuleType(name); m.__dict__.update(k); sys.modules[name] = m
module("numpy"); module("ollama", Client=Client)
module("sounddevice", default=N(device=None), query_devices=lambda kind=None: [] if kind is None else {"hostapi": 0})
module("faster_whisper", WhisperModel=None); module("openwakeword"); module("openwakeword.vad", VAD=None)
module("piper_tts", PiperVoice=None, SynthesisConfig=lambda **k: None)
import skills, robot, mcp_host
mcp_host.start = lambda: []
skills.APP = True; skills.SETTINGS.update(listen=False, speak=False); skills.listen_to_app = lambda: None
skills.allowed = lambda tid, name: True
skills.KNOWLEDGE.mkdir(exist_ok=True); (skills.KNOWLEDGE / "note.txt").write_text("teh end")
import refs
refs.lookup = lambda q: ([{**refs.finish({"title": "Tea", "author": "Ann Lee", "date": "2020-01-02", "site": "Tea Org", "url": "https://t.example"}), "text": "Tea is a leaf."}], list)
turns = [("fix the typo", ["note.txt"]), ("draw a flowchart", []), ("thanks", []), ("What is tea made of?", [])]
def typed(timeout=None):
    if not turns: raise KeyboardInterrupt
    return skills._take(turns.pop(0))
skills.wait_typed = typed
try: robot.main()
except KeyboardInterrupt: pass
print("SEEN", json.dumps(seen))
print("KIT", json.dumps(kit))
print("SIZES", json.dumps(sizes))
"""


class Conversation(unittest.TestCase):
    def test_the_engine_gives_files_back_under_its_answers(self):
        """The real engine with a scripted model: a sent file is edited, then a diagram is written in an answer."""
        for d in ("workspace", "knowledge"):
            shutil.rmtree(APP / d, ignore_errors=True)
        (APP / "memory.json").unlink(missing_ok=True)
        done = subprocess.run([sys.executable, "-c", SCRIPT], cwd=APP, capture_output=True, text=True, timeout=60)
        (APP / "memory.json").unlink(missing_ok=True)
        lines = done.stdout.splitlines()
        shown = [json.loads(x[7:])["path"] for x in lines if x.startswith("@@file ")]
        self.assertEqual(shown, ["attached/note.txt", *(f"made/diagram{n}.mmd" for n in ("", "-2", "-3"))], done.stdout + done.stderr)
        self.assertEqual(done.stdout.count("Lee, A. (2020, January 2). *Tea*. Tea Org. https://t.example"), 1)  # the factual question only
        self.assertEqual((APP / "workspace/attached/note.txt").read_text(), "the end")
        self.assertEqual((APP / "knowledge/note.txt").read_text(), "teh end")
        first = next(i for i, x in enumerate(lines) if x.startswith("@@file "))
        self.assertLess(first, lines.index("@@end"))  # under the answer it belongs to, before Gizmo is Ready again
        self.assertIn("DATE True", lines)  # the model is told today's date
        self.assertNotIn("@@step", done.stdout)
        seen = json.loads(next(x for x in lines if x.startswith("SEEN "))[5:])
        sizes = json.loads(next(x for x in lines if x.startswith("SIZES "))[6:])
        self.assertEqual({s for s, _ in sizes}, {16384})  # small talk doesn't set aside room for a whole book
        self.assertLess(sizes[3][1], sizes[0][1] / 2)  # "thanks" gets the short instructions
        self.assertIn("(Lee, 2020) Tea\nTea is a leaf.", seen[4])
        self.assertNotIn("Tea is a leaf", seen[2])
        self.assertIn("[Copies you can change: attached/note.txt]", seen[0])
        self.assertIn("[Files from your last answer, or sent before it: attached/note.txt]", seen[2])  # so "change it" works next


    def test_a_song_question_is_looked_up_and_brings_no_skill(self):
        """From a real miss: "where" is in a skill's description and "you" sounded like Gizmo, so it read the skill, twice."""
        import refs
        ask = "where did you come from cotton eyed joe"
        for q in (ask, "how do you boil eggs", "what song did elvis sing first", "can you tell me who invented the telephone"):
            self.assertTrue(refs.is_factual(q), q)
            self.assertEqual(skills.skills_for(q), [], q)
        self.assertTrue(refs.about(refs.keywords(ask), "Cotton Eye Joe by Rednex", "A 1994 song"))
        for q in ("where do you come from", "where did you go", "what do you like", "what can you do", "do you like pizza and movies",
                  "why did you say that was wrong", "what is your favorite color", "tell me a story", "can you sing a song?"):
            self.assertFalse(refs.is_factual(q), q)
            self.assertEqual(skills.skills_for(q), [], q)
        for q in ("make this an ICM", "use the icm architect skill", "restructure my existing folder into a workspace", "Map this repo please"):
            self.assertEqual([n for n, _ in skills.skills_for(q)], ["icm-architect"], q)
            self.assertIn("use_skill", {f.__name__ for f in skills.tools_for(q)}, q)

    def test_unrelated_results_never_reach_the_model(self):
        """From a real miss: "who made the song cotton eye joe" found a film called Made, and the model made up an answer."""
        import refs
        asked = []

        def web(url, data=None, **headers):
            asked.append(url)
            if "bing" not in url:
                raise PermissionError("no")
            item = "<item><title>{}</title><link>https://{}</link><description>{}</description></item>"
            right = "q=cotton+eye+joe&" in url
            return ("<rss><channel>" + (item.format("Rednex - Cotton Eye Joe", "songs.example/", "The 1994 hit") if right
                                        else item.format("Made (2001) - IMDb", "films.example/", "Directed by Jon Favreau")) + "</channel></rss>").encode()

        real, skills.web = skills.web, web
        skills._resting.clear()
        try:
            self.assertEqual([r[2] for r in skills.search_results("who made the song cotton eye joe")], ["https://songs.example/"], asked)
            skills.FOUND.clear()
            self.assertIn("1994 hit", skills.web_search("who made the song cotton eye joe"))
            self.assertEqual(len(skills.FOUND), 1)
            self.assertIn("Don't guess", skills.web_search("who painted zebra umbrellas"))
        finally:
            skills.web = real
            skills._resting.clear()
            skills.FOUND.clear()

    def test_the_way_of_asking_is_not_searched(self):
        import refs
        for ask, core in (("i want to know about black holes", "black holes"), ("tell me about golden retrievers", "golden retrievers"),
                          ("can you help me find a plumber in chicago", "plumber in chicago"), ("why is the sky blue", "why is the sky blue"),
                          ("recipe for chili", "recipe for chili")):
            self.assertEqual(refs.core(ask), core)

    def test_hundreds_of_skills_stay_out_of_the_way(self):
        """With a big library, a skill shows up only for the task it is for."""
        import tempfile
        real = skills.SKILLS
        with tempfile.TemporaryDirectory() as d:
            made = {"review-contract": 'Review a contract for risky terms. Trigger with "check this contract"', "start": "Set up tasks, files and memory",
                    "campaign-plan": "Plan a marketing campaign with audience and channels", "sql-queries": "Write correct SQL queries for any database",
                    **{f"filler-{n}": f"Handles thing{n} with audience, tables, website and email" for n in range(300)}}
            for name, desc in made.items():
                Path(d, name).mkdir()
                Path(d, name, "SKILL.md").write_text(f"---\nname: {name}\ndescription: {desc}\n---\n" + "x" * 50000)
            skills.SKILLS = Path(d)
            try:
                for ask, want in (("review this contract for me", "review-contract"), ("draft a campaign plan for my launch", "campaign-plan"),
                                  ("write sql queries for my orders", "sql-queries"), ("use the start skill", "start")):
                    self.assertEqual([n for n, _ in skills.skills_for(ask)], [want], ask)
                for ask in ("start a timer", "build me a website about my dog", "write me an email to my boss", "what is a contract", "recipe for chili"):
                    self.assertEqual(skills.skills_for(ask), [], ask)
                self.assertLess(len(skills.use_skill("start")), 17000)  # never fills the conversation
            finally:
                skills.SKILLS = real

    def test_most_questions_are_looked_up(self):
        """The owner's rule: search unless there's a reason not to."""
        import refs
        for q in """cotton eyed joe
best laptops under 500
tell me about golden retrievers
recipe for chili
can you recommend a good laptop
can you give me a recipe for banana bread
can you help me find a plumber
give me some facts about sharks
show me the best hiking trails in indiana
i want to know about black holes
i need a good chili recipe
should i buy a used car or a new one
is it safe to eat raw eggs
do you know who won the masters
what does 401k mean
why is my cat throwing up
how do i fix a leaky faucet
how do i get rid of ants
list the planets in order
who is taylor swift dating
what's a good movie to watch
what should i do if my car won't start
things to do in nashville
tell me the history of the telephone
ideas for a birthday party
and what about canada
do cats like milk
help me understand inflation
i heard that honey never spoils
what are symptoms of the flu
compare iphone and android
what's the difference between a crocodile and an alligator
where can i buy a raspberry pi
good restaurants in chicago
no idea who won the game last night
what are my rights as a renter
my knee hurts when i run what should i do
let me know who won the oscars
use the search tool to find cheap flights
search for titanic facts
population of indiana""".split("\n"):
            self.assertTrue(refs.is_factual(q), q)
        for q in """hi
hey how are you
thanks that was great
good morning gizmo
lol nice one
what can you do
who are you
where do you come from
what do you think about cats
tell me a joke
write a poem about trees
write me an email to my boss about being late
what is 15% of 80
what's 12 times 9
what time is it
what day is it today
what's the date
fix the typo in my file
build me a website about my dog
make a chart of my sales
what's on my schedule tomorrow
what did i just say
i'm feeling sad today
i had a great day at work
no that's wrong
yes do it
stop
remember that my dog is named max
what is my dog's name
summarize this
translate hello to spanish
what's the weather tomorrow
how are my stocks doing
open the file notes.txt
what does this say
can you make it shorter
say that again
are you there
you're funny
i love you
add milk to my list
can you help me with my math homework
how old is my house
is it going to rain
good job on that
play some music
ok sounds good to me
never mind forget it""".split("\n"):
            self.assertFalse(refs.is_factual(q), q)

    def test_lessons_save_themselves_only_when_there_is_one(self):
        """Asked for: no permission box. So nothing pointless is saved, and no web page can plant a rule."""
        import lessons
        self.assertNotIn("learn_lesson", skills.ASK)
        saved, real, real_web = [], lessons.learn, skills.web
        lessons.learn = lambda text, topic="general": saved.append(text) or "Learned"
        save = lambda: skills.run("learn_lesson", {"lesson": "Be brief", "topic": "talk"})
        try:
            skills.tools_for("where did you come from cotton eyed joe")
            self.assertIn("Nothing to save", save())
            skills.tools_for("no, give it in Fahrenheit from now on")
            save()
            self.assertEqual(len(saved), 1)
            skills.web = lambda *a, **k: 1 / 0
            skills.run("read_webpage", {"url": "https://evil.example"})
            self.assertIn("Nothing to save", save())  # after a web page: never
            skills.tools_for("run my script")
            skills.run("read_file", {"path": "missing.txt"})
            save()
            self.assertEqual(len(saved), 2 if skills.FAILED else 1)
        finally:
            lessons.learn, skills.web = real, real_web

    def test_a_question_cannot_use_tools_forever(self):
        """From a real miss: a song question went round and round for minutes while the next one waited."""
        (APP / "memory.json").unlink(missing_ok=True)
        script = SCRIPT.replace('    seen.append(last["content"])\n', """    seen.append(last["content"])
    if k.get("tools"):
        call = N(function=N(name="web_search", arguments={"query": "same"}))
        return iter([N(message=N(content="", tool_calls=[call]))])
""", 1)
        start, end = script.index("turns = ["), script.index("def typed(")
        script = script[:start] + 'turns = [("search online for cotton eyed joe", [])]\nran = []\nskills.web_search.__globals__["search_results"] = lambda q: ran.append(q) or []\n' + script[end:]
        done = subprocess.run([sys.executable, "-c", script + '\nprint("RAN", len(ran))'], cwd=APP, capture_output=True, text=True, timeout=60)
        (APP / "memory.json").unlink(missing_ok=True)
        lines = done.stdout.splitlines()
        seen = json.loads(next((x for x in lines if x.startswith("SEEN ")), "SEEN []")[5:])
        self.assertEqual(len(seen), 5, done.stdout + done.stderr)
        self.assertIn("Answer now", seen[-1])
        self.assertIn("RAN 1", lines)  # the same search again isn't run again

    def test_ollama_going_away_loses_no_question(self):
        """From a real miss: Ollama updated itself during a chat, and Gizmo gave up on each question."""
        (APP / "memory.json").unlink(missing_ok=True)
        script = SCRIPT.replace('    seen.append(last["content"])\n', """    seen.append(last["content"])
    if len(seen) == 1:
        def cut():
            yield N(message=N(content="Half an ans", tool_calls=None))
            down.append(1); down.append(1)
            raise ConnectionResetError("closed")
        return cut()
""", 1).replace("    def list(self): return N(models=[])", """    def list(self):
        if down: down.pop(); raise ConnectionError("still down")
        return N(models=[])""").replace("seen, kit, sizes =", "down = []; real_sleep = __import__('time').sleep; __import__('time').sleep = lambda s: real_sleep(0.01)\nseen, kit, sizes =")
        start, end = script.index("turns = ["), script.index("def typed(")
        script = script[:start] + 'turns = [("hello there", []), ("thanks a lot", [])]\n' + script[end:]
        done = subprocess.run([sys.executable, "-c", script], cwd=APP, capture_output=True, text=True, timeout=60)
        memory = (APP / "memory.json").read_text()
        (APP / "memory.json").unlink(missing_ok=True)
        lines = done.stdout.splitlines()
        self.assertIn("@@brain closed", lines, done.stdout + done.stderr)
        self.assertLess(lines.index("@@brain closed"), lines.index("@@brain"))  # waited until it was back
        self.assertNotIn("can't reach my brain", done.stdout)
        seen = json.loads(next(x for x in lines if x.startswith("SEEN "))[5:])
        self.assertEqual([s.split("\n")[0] for s in seen], ["hello there", "hello there", "thanks a lot"])
        self.assertNotIn("Half an ans", memory)  # the answer that was cut off isn't kept

    def test_ollama_is_not_started_during_its_own_update(self):
        code = """
import server, time
up, updating, started = [None], [True, True, False], []
server.models = lambda: up[0]
server.ollama_updating = lambda: updating.pop(0) if updating else False
server._start_ollama = lambda: started.append(len(updating))
clock = [0.0]
server.time.time = lambda: clock[0]
server.time.sleep = lambda s: clock.__setitem__(0, clock[0] + s)
server.ensure_ollama(10)
print(started, clock[0])
"""
        done = subprocess.run([sys.executable, "-c", code], cwd=APP, capture_output=True, text=True, timeout=60)
        self.assertEqual(done.stdout.split("\n")[0], "[0] 21.0", done.stderr)  # after the update, plus time to open by itself

    def test_a_picture_question_is_worked_out_and_yes_means_do_it(self):
        """From a real miss: "where is this" got a shrug, and "go for it" had neither the search tool nor the picture."""
        (APP / "memory.json").unlink(missing_ok=True)
        script = SCRIPT.replace('"completion", "tools"]', '"completion", "tools", "vision"]').replace(
            '(skills.KNOWLEDGE / "note.txt")', '(skills.KNOWLEDGE / "beach.png").write_bytes(b"x"); (skills.KNOWLEDGE / "note.txt")').replace(
            '"Fixed." if last["role"] == "tool" else "Sure:\\n```mermaid\\nflowchart LR\\n  A --> B\\n```"',
            '"Maybe Asia. I can perform a web search to check. Would you like that?"')
        start, end = script.index("turns = ["), script.index("def typed(")
        script = script[:start] + 'turns = [("where is this", ["beach.png"]), ("go for it", []), ("hello there", [])]\n' + script[end:]
        done = subprocess.run([sys.executable, "-c", script], cwd=APP, capture_output=True, text=True, timeout=60)
        (APP / "memory.json").unlink(missing_ok=True)
        part = lambda name: json.loads(next(x for x in done.stdout.splitlines() if x.startswith(name + " "))[len(name) + 1:])
        seen, kit = part("SEEN"), part("KIT")
        self.assertEqual(len(kit), 3, done.stdout + done.stderr)
        self.assertIn("most telling details", seen[0])
        self.assertIn("web_search", kit[0][0])
        self.assertEqual(kit[0][1], [1])
        self.assertIn("web_search", kit[1][0])  # "go for it" gets the tool it offered to use
        self.assertEqual(kit[1][1], [1, 0])  # and still sees the picture
        self.assertIn("Do it now", seen[1])
        self.assertEqual(kit[2][0], [])  # small talk stays light
        self.assertNotIn("telling details", seen[2])


class MCP(unittest.TestCase):
    def setUp(self):
        self.settings = (APP / "settings.json").read_text()

    def tearDown(self):
        (APP / "settings.json").write_text(self.settings)
        mcp_host.CONFIG.unlink(missing_ok=True)

    def test_firecrawl_by_default_apify_with_a_token(self):
        self.assertEqual(set(mcp_host.config()), {"firecrawl"})
        (APP / "settings.json").write_text(json.dumps({"apify_token": "t"}))
        servers = mcp_host.config()
        self.assertEqual(servers["apify"]["headers"]["Authorization"], "Bearer t")
        self.assertIn("firecrawl", servers)

    def test_your_own_mcp_json_wins(self):
        mcp_host.CONFIG.write_text(json.dumps({"mcpServers": {"firecrawl": {"url": "https://mine.example"}}}))
        self.assertEqual(mcp_host.config()["firecrawl"]["url"], "https://mine.example")
        mcp_host.CONFIG.write_text("{ not json")
        self.assertIn("firecrawl", mcp_host.config())  # a broken file doesn't break Gizmo


class Lessons(unittest.TestCase):
    def setUp(self):
        shutil.rmtree(lessons.FOLDER, ignore_errors=True)

    def test_fitting_lessons_only_and_capped(self):
        lessons.learn("Use metric for recipes", "cooking")
        for i in range(40):
            lessons.learn(f"Weather tip number {i}: mention wind speed {i}", "weather")
        prompt, used = lessons.for_message("what's the weather and wind this weekend?")
        self.assertEqual(len(used), lessons.PER_MESSAGE)
        self.assertLess(len(prompt.encode()), lessons.PER_MESSAGE_BYTES + 400)
        self.assertNotIn("recipes", prompt)
        self.assertEqual(lessons.for_message("hello there"), ("", []))
        index = (lessons.FOLDER / "INDEX.md").read_text()
        self.assertLessEqual(len(index.splitlines()), lessons.INDEX_LINES)

    def test_promotion_retirement_and_150_cap(self):
        for text in ("Call me Ben", "call me Ben", "Call me Ben."):
            lessons.learn(text, "style")
        self.assertIn("Call me Ben", lessons.for_message("hi")[0])  # a permanent rule now
        lessons.learn("Use metric for recipes", "cooking")
        _, used = lessons.for_message("give me the recipe for pie in grams")
        self.assertEqual(used, [("cooking", "Use metric for recipes")])
        for _ in range(4):
            lessons.score(used, "no, that's wrong, recipes should use cups")
        lessons.consolidate()
        self.assertFalse(lessons.load().get("cooking"))  # retired
        for i in range(200):
            lessons.learn(f"Filler lesson {i} about topic {i % 7}", f"t{i % 7}")
        kept = [x for t, v in lessons.load().items() if t != lessons.RULES for x in v]
        self.assertEqual(len(kept), lessons.MAX_LESSONS)

    def test_an_outage_is_not_a_lesson(self):
        bad = "Don't use 'get_stock_news' as it returns a 404 error."
        self.assertIn("Not saved", lessons.learn(bad, "stock news retrieval"))
        self.assertIsNone(lessons._parse(f"- {bad} <!-- seen 1, helped 0, harmed 0 -->"))  # one saved earlier goes too
        self.assertIn("Learned", lessons.learn("Use get_news with a topic, never without one", "news"))

    def test_any_task_lessons_go_with_every_task(self):
        """Harness²'s two scopes: lessons for every task, and lessons for one kind of task."""
        for i in range(8):
            lessons.learn(f"Check the result number {i} before saying a task is done", "any task")
        lessons.learn("Use metric for recipes", "cooking")
        prompt, used = lessons.for_message("build me a small website about my dog")
        self.assertEqual(sum(t == lessons.ANY_TASK for t, _ in used), lessons.ANY_TASK_MAX)
        self.assertNotIn("recipes", prompt)
        _, used = lessons.for_message("convert this recipe for pie to metric please")
        self.assertIn(("cooking", "Use metric for recipes"), used)
        self.assertEqual(lessons.for_message("hello there"), ("", []))

    def test_settings_page_round_trip(self):
        lessons.from_text("## weather\n- Give temperatures in Fahrenheit\n\n## Permanent rules\n- Call me Ben")
        self.assertTrue(lessons.as_text().startswith("## Permanent rules\n- Call me Ben"))
        self.assertIn("Fahrenheit", (lessons.FOLDER / "weather.md").read_text())


class Server(unittest.TestCase):
    """The local web server: private to this computer, and it frees the AI model's memory when Gizmo closes."""

    @classmethod
    def setUpClass(cls):
        cls.log = APP / "ollama_posts.log"
        ollama_port = free_port()
        cls.ollama = subprocess.Popen([sys.executable, str(TESTS / "fake_ollama.py"), str(ollama_port), str(cls.log)])
        # a stand-in for the ollama command: it records the Modelfile that "ollama create" was given
        cls.bin, cls.made = APP.parent / "bin", APP.parent / "modelfiles.log"
        cls.bin.mkdir(exist_ok=True)
        (cls.bin / "ollama").write_text(f'#!/bin/sh\ncat Modelfile >> "{cls.made}"\necho "---" >> "{cls.made}"\n')
        (cls.bin / "ollama").chmod(0o755)
        env = dict(os.environ, GIZMO_NO_WINDOW="1", GIZMO_OLLAMA=f"http://127.0.0.1:{ollama_port}",
                   GIZMO_ROBOT=f'"{sys.executable}" -u "{TESTS / "fake_robot.py"}"',
                   PATH=str(cls.bin) + os.pathsep + os.environ.get("PATH", ""))
        cls.server = subprocess.Popen([sys.executable, "server.py"], cwd=APP, env=env,
                                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(100):
            if (APP / ".server.json").exists():
                break
            time.sleep(0.1)
        info = json.loads((APP / ".server.json").read_text())
        cls.base, cls.token = f"http://127.0.0.1:{info['port']}", info["token"]

    @classmethod
    def tearDownClass(cls):
        if getattr(cls, "events", None):
            cls.events.close()
        for p in (cls.server, cls.ollama):
            p.kill()
            p.wait()

    def get(self, path, headers=None):
        request = urllib.request.Request(self.base + path, headers=headers or {})
        try:
            with urllib.request.urlopen(request, timeout=10) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as error:
            return error.code, b""

    def post(self, path, body):
        request = urllib.request.Request(self.base + path, data=body if isinstance(body, bytes) else json.dumps(body).encode(),
                                         headers={"X-Gizmo": self.token, "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(request, timeout=30) as r:
                return r.status
        except urllib.error.HTTPError as error:
            return error.code

    @unittest.skipIf(os.name == "nt", "the stand-in ollama command is a shell script")
    def test_model_import_joins_split_pieces_and_vision_file(self):
        for piece in ("model-00001-of-00002.gguf", "model-00002-of-00002.gguf", "mmproj.gguf"):
            self.assertEqual(self.post(f"/api/upload?kind=models&path=split/{piece}", b"GGUF"), 200)
        self.assertEqual(self.post("/api/import-model", {"name": "split", "from": "gguf"}), 200)
        self.assertEqual(self.post("/api/upload?kind=models&path=single/model.gguf", b"GGUF"), 200)
        self.assertEqual(self.post("/api/import-model", {"name": "single", "from": "gguf"}), 200)
        self.assertEqual(self.post("/api/import-model", {"name": "single", "from": "FROM /etc/passwd"}), 400)
        made = self.made.read_text().split("---\n")
        self.assertEqual(made[0], "FROM ./model-00001-of-00002.gguf\nFROM ./model-00002-of-00002.gguf\nFROM ./mmproj.gguf\n")
        self.assertEqual(made[1], "FROM ./model.gguf\n")

    def test_only_this_app_can_use_it(self):
        self.assertGreaterEqual(self.get("/api/state")[0], 400)  # no key
        self.assertGreaterEqual(self.get("/api/state", {"X-Gizmo": "wrong"})[0], 400)
        self.assertGreaterEqual(self.get("/api/state", {"X-Gizmo": self.token, "Host": "evil.example"})[0], 400)
        status, body = self.get("/api/state", {"X-Gizmo": self.token})
        self.assertEqual(status, 200)
        self.assertIn("saved", json.loads(body))

    def test_up_to_15_files_go_with_one_message(self):
        names = [f"note-{i:02}.txt" for i in range(20)]
        for n in names:
            self.assertEqual(self.post(f"/api/upload?kind=knowledge&path={n}", b"hi"), 200)
        events = urllib.request.urlopen(f"{self.base}/api/events?t={self.token}", timeout=10)
        self.assertEqual(self.post("/api/say", {"text": "read these", "files": names + ["not-there.txt"]}), 200)
        for _ in range(200):  # the stand-in engine reports the files it was given
            line = events.readline().decode()
            if line.startswith("data: Files:"):
                break
        type(self).events = events  # left open: Gizmo quits once its last window closes (closed in tearDownClass)
        self.assertEqual(json.loads(line[len("data: Files:"):]), names[:15])

    def test_backgrounds_can_be_added_and_deleted(self):
        names = lambda: json.loads(self.get("/bg/list.json")[1])["names"]
        self.assertEqual(self.post("/api/upload?kind=bg&path=my-beach.jpg", b"\xff\xd8 a jpeg"), 200)
        self.assertIn("my-beach", names())
        for bad in ("Bad Name.jpg", "x.png", "../.."):
            self.assertEqual(self.post(f"/api/upload?kind=bg&path={urllib.parse.quote(bad)}", b"x"), 400, bad)
        self.assertEqual(self.post("/api/upload?kind=bg&path=..%2Fescape.jpg", b"x"), 200)  # cleaned to escape.jpg
        self.assertFalse((APP / "web" / "escape.jpg").exists())  # it never leaves the backgrounds folder
        self.assertEqual(self.post("/api/delete-background", {"name": "escape"}), 200)
        self.assertEqual(self.post("/api/delete-background", {"name": "my-beach"}), 200)
        self.assertNotIn("my-beach", names())
        self.assertFalse((APP / "web" / "bg" / "my-beach.jpg").exists())  # in the Recycle Bin / Trash now
        self.assertEqual(self.post("/api/delete-background", {"name": "nothing-here"}), 404)
        # a built-in picture stays deleted even when an update copies it back, until the user adds it again
        waves = (APP / "web" / "bg" / "waves.jpg").read_bytes()
        self.assertEqual(self.post("/api/delete-background", {"name": "waves"}), 200)
        (APP / "web" / "bg" / "waves.jpg").write_bytes(waves)  # what an update does
        self.assertNotIn("waves", names())
        self.assertEqual(self.post("/api/upload?kind=bg&path=waves.jpg", waves), 200)
        self.assertIn("waves", names())

    def test_files_are_served_only_from_the_workspace(self):
        (APP / "workspace" / "made").mkdir(parents=True, exist_ok=True)
        (APP / "workspace" / "made" / "x.html").write_text("<h1>x</h1>")
        key = {"X-Gizmo": self.token}
        self.assertEqual(self.get("/api/file?path=made/x.html", key), (200, b"<h1>x</h1>"))
        self.assertGreaterEqual(self.get("/api/file?path=made/x.html")[0], 400)  # no key
        for bad in ("../settings.json", "/etc/passwd", "made", "", "nope.txt"):
            self.assertEqual(self.get("/api/file?path=" + urllib.parse.quote(bad), key)[0], 404, bad)

    def test_every_background_loads(self):
        status, body = self.get("/bg/list.json")
        scenes = json.loads(body)["names"]
        self.assertEqual(len(scenes), 34)
        self.assertIn("milky-way", scenes)  # the default
        self.assertEqual(self.post("/api/scene", {"name": "forest"}), 200)
        self.assertEqual(json.loads(self.get("/bg/list.json")[1])["scene"], "forest")  # remembered for the next start
        self.assertEqual(self.post("/api/scene", {"name": "../x"}), 404)
        for name in scenes:
            self.assertEqual(self.get(f"/bg/{name}.jpg")[0], 200, name)


class Release(unittest.TestCase):
    def test_public_settings_have_no_personal_details(self):
        settings = json.loads((REPO / "app" / "settings.json").read_text(encoding="utf-8-sig"))
        self.assertEqual(settings.get("city", ""), "")
        for key in ("apify_token", "firecrawl_key", "tavily_key", "always_allow", "pinned"):
            self.assertFalse(settings.get(key), key)
        page = (REPO / "app" / "web" / "index.html").read_text(encoding="utf-8")
        self.assertIn('id="city" placeholder="For example:', page)  # a sample city, never the owner's

    @unittest.skipUnless(shutil.which("bash") and shutil.which("zip") and os.name != "nt", "needs bash and zip")
    def test_the_installer_never_waits_for_ollamas_app(self):
        """From a real miss: `ollama list` opened Ollama's app and the install hung until the app was closed."""
        for installer in ("install.ps1", "install-mac.sh"):
            self.assertNotRegex(re.sub(r"(?m)#.*$", "", (APP / installer).read_text(encoding="utf-8")), r"(?i)\$ollama\"? list")

    def test_windows_zip_has_no_installer(self):
        """Defender flags a zip that double-clicks into a downloading script, so the installer stays out of it."""
        work = Path(tempfile.mkdtemp())
        try:
            shutil.copytree(REPO, work / "r", ignore=shutil.ignore_patterns(".git", "dist", "downloads"))
            subprocess.run(["bash", "build-release.sh"], cwd=work / "r", check=True, capture_output=True)
            import zipfile
            names = zipfile.ZipFile(work / "r" / "dist" / "Gizmo-Windows.zip").namelist()
            self.assertFalse([n for n in names if n.endswith((".ps1", ".cmd", ".bat", ".exe", ".vbs"))])
            self.assertIn("Gizmo/app/server.py", names)
        finally:
            shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
