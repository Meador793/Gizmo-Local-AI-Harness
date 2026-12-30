# Gizmo Desktop

![Gizmo answering a weather question and building a website, over the Waves background](docs/gizmo.jpg)

An open-source AI assistant harness for Windows and Mac. Gizmo runs a local AI model through [Ollama](https://ollama.com), streams its replies as you watch, and can listen for "Hey Gizmo" and talk back. Your conversations stay on your computer.

- **Ask as fast as you like:** questions typed while Gizmo is answering wait in line and are answered in order. If Ollama updates itself or stops, Gizmo waits, starts it again and carries on with the same question.
- **Type or talk:** text replies by default; turn on the microphone and the voice in Settings.
- **Tools:** weather, stock market prices, this week's news on any topic (with dates and links), web search, and reading web pages. If one search service refuses or is down, Gizmo uses another, and it knows today's date, so it looks for current things. Ask when anything happens (concerts, movies, opening hours, releases, holidays) and "this weekend" is searched as real dates; games, TV channels and scores for the big leagues come straight from ESPN.
- **Offline Wikipedia:** Settings → Offline Wikipedia downloads a copy (1 to 53 GB, in English, without pictures), and Gizmo can answer from it without the internet, with any AI model. Pause and continue whenever you like.
- **Your own files:** add notes, PDFs (scanned ones too, in English), Word, Excel and PowerPoint files, and pictures as knowledge, attach them to a conversation, or add skills (folders with a `SKILL.md`). Older Office files (.doc, .xls, .ppt), .docm, .rtf, OpenDocument files and Apple's Pages, Numbers and Keynote files can be read too if LibreOffice is already on the computer.
- **More than words:** ask for a diagram, chart, drawing, web page, small game, document, Word file, Excel file or table and Gizmo shows it under its answer, with a **Save** button (diagrams save as PNG pictures). Send a text, Word (.docx) or Excel (.xlsx) file or a picture and ask for a change, and you get an edited copy back; your original is never touched. Pictures can be cropped, turned, resized, brightened, made black and white or converted. Pages Gizmo makes run sealed off, with no internet and no access to Gizmo or your files. Diagrams and documents are see-through, so your background shows, and copy or save with a white background for use elsewhere. Everything is kept in the workspace folder, under `made` and `attached`. Gizmo can't make photo-style pictures, because Ollama can't generate images at the moment.
- **Questions about pictures:** for "where is this" or "what is this", Gizmo lists the telling details first, then gives its best guess with how sure it is, and can check it with a web search. It keeps seeing a picture for the next few messages. **Find online**, under a picture you sent, copies it and opens Google Images so you can paste it there; Gizmo never sends it anywhere itself. How much it recognizes depends on the model: bigger ones know far more places and things.
- **Live dashboards:** send a CSV or JSON file and ask for a dashboard, or ask for one of live stock prices. You get totals, charts, filters, a sortable table and a row for making your own charts. It follows its data: when the file in the workspace changes, the dashboard updates within about 5 seconds (stocks every minute, from Yahoo's free feed). **Save** gives one web page with the data inside that opens anywhere.
- **Color that sorts things:** each section of an answer has its own color, repeated words in a table (status, owner) become colored tags, and diagrams color their groups, decisions and starts and ends.
- **Backgrounds:** Settings → Backgrounds: drop pictures in or choose them (JPG, PNG or WebP; wide ones fill the window best). Delete takes a second click and sends the picture to the Recycle Bin or Trash; a deleted built-in picture stays gone after updates.
- **Screenshots:** press **Ctrl+V** in the window to add a screenshot to your next message (up to 15 files or pictures per message); they show in your message bubble once sent. A model that can see (👁 in the Brain list) gets the picture itself; otherwise Gizmo reads it first with any model that can see pictures: Qwen 3.5, Gemma 3, Llama 3.2 Vision, LLaVA, MiniCPM-V, Muse Glimmer 1.5 and others. If the model you picked can't see, Gizmo borrows the smallest one you have installed that can, just to read the picture; if none can, it tells you how to get one. To add a model, drop a `.gguf` file or a whole model folder (or use **Files** / **Folder**) in Settings. From a folder Gizmo takes the model and its vision file (`mmproj`, found by what the file is, not its name), so the model can see pictures; if the folder holds several sizes of the model, it adds one (Q4_K_M first) instead of copying them all. Models split into pieces (`-00001-of-00003.gguf`) work too: drop the folder or all the pieces, and Gizmo joins them in order (it tells you if a piece is missing).
- **Skills:** drop a skill folder (one with a `SKILL.md`) into Settings → Skills; Gizmo reads its `SKILL.md` and any reference files it points to. Comes with [icm-architect](https://github.com/RinDig/icm-architect): ask Gizmo to "ICM this" or "build me a workspace for…".
- **Conversations:** each launch starts a fresh one and saves the last. Saved conversations sit on the right, where you can pin or delete them.
- **Tools and building:** Gizmo can read and write files and run commands in a workspace folder, and use tools from any [MCP server](https://modelcontextprotocol.io), like LM Studio and Claude Desktop. It asks before every change, right in the conversation: **Allow once**, **Always allow** or **Don't allow**.
- **Learns from its mistakes:** when you correct Gizmo, or it fixes its own mistake, it saves a short lesson and follows it from then on. It can also turn a task it did into a reusable skill. Lessons save by themselves, a skill asks first, and you can edit both in Settings.
- **Any Ollama model:** pick one from the menu, or drop in a `.gguf` file. 🔨 marks models trained to use tools.
- **34 photo backgrounds** (Milky Way by default), or add your own to `app/web/bg`.
- **Web scraping:** [Firecrawl](https://firecrawl.dev) is built in, free with no account, for reading, scraping and researching any web page or PDF. Add an [Apify](https://apify.com) token for social media, maps and online stores. Anything Gizmo takes from the web, it cites in APA style with a References list.

## Download

Download the one for your computer:

| Your computer | Download |
|---|---|
| Windows 10 or 11 (64-bit) | One line in PowerShell, below |
| Mac with Apple Silicon (M1, M2, M3, M4…) | [Gizmo-Mac-Apple-Silicon.zip](https://github.com/Meador793/Gizmo-Local-AI-Harness/raw/main/downloads/Gizmo-Mac-Apple-Silicon.zip) |
| Mac with an Intel chip | [Gizmo-Mac-Intel.zip](https://github.com/Meador793/Gizmo-Local-AI-Harness/raw/main/downloads/Gizmo-Mac-Intel.zip) |

Not sure which Mac you have? Apple menu → **About This Mac**: "Chip: Apple M…" means Apple Silicon; "Processor: Intel" means Intel.

## Install

The installer gets everything Gizmo needs, including [Ollama](https://ollama.com) if you don't have it yet. The first install downloads about 3 GB (Ollama, speech software, a voice and an AI model). Nothing needs admin rights, and Gizmo keeps its own private copy of Python in the `Gizmo` folder in your home folder. On Windows, Ollama is installed with winget, Windows' own app installer.

Windows installs with one line in PowerShell rather than a double-click file in a zip, because Windows Defender mistakes a zip that runs a downloading script for malware. The script is [app/install.ps1](app/install.ps1); you can read it first.

### Windows

1. Open **PowerShell** (Start menu, type *PowerShell*).
2. Paste this line and press Enter:

   ```powershell
   irm https://github.com/Meador793/Gizmo-Local-AI-Harness/raw/main/app/install.ps1 | iex
   ```

3. When it finishes, a **Gizmo** icon is on your desktop and Gizmo opens.

### Mac

1. Unzip the download for your Mac and double-click **Install Gizmo (Mac)**.
2. If the Mac says it can't check the file: **System Settings → Privacy & Security**, scroll down, click **Open Anyway**. (On older macOS: right-click the file → **Open** → **Open**.)
3. When it finishes, a **Gizmo** app is on your desktop and Gizmo opens. If you turn on the microphone, allow Gizmo when the Mac asks.

To update, download the new version and run its installer. Your settings, conversations and files are kept.

## Using Gizmo

Double-click Gizmo. It opens full screen and ready, showing just the conversation; **Settings** and **Conversations** at the top open the side panels. Try:

- "What's the weather this weekend?" (set your city in Settings first)
- "How's the stock market?"
- "Search the web for the best beginner telescopes"
- "What does this page say: https://example.com"
- "Save this conversation" / "Delete memory"

Closing the window (or **Settings → Quit Gizmo**) quits Gizmo and unloads the AI model from Ollama, like `ollama stop`, so it doesn't keep using memory.

If replies are slow, open **Settings → Details and errors**. Each reply prints a `Timing` line showing where the time went. On a computer without a strong graphics card, a smaller model such as `qwen3.5:2b` is quicker.

## Tools, MCP servers and building

**Workspace:** Gizmo builds things in a workspace folder (Settings → Tools and MCP servers; it's `Gizmo/app/workspace` unless you choose another). There it can list and read files freely, but it asks before it writes or edits a file or runs a command. Ask something like "build me a one-page website about my dog" or "write a Python script that renames my photos by date".

**Agent mode** (Settings → Agent mode, off by default) turns building requests into tasks Gizmo works through on its own, following the loop in [How to Build an Agent](https://ampcode.com/notes/how-to-build-an-agent): look at the files, change one thing with `edit_file` (exact text, one place at a time), run the code, read the result, fix and repeat, up to 50 steps, then say what it changed. It still asks before every change. It offers the file tools on every message, so replies start a little slower, and small models (4B) can wander or repeat themselves; a 9B or larger model with the 🔨 badge does much better. Leave it off for everyday chat.

**Firecrawl (web scraping, on by default):** Gizmo connects to Firecrawl's hosted server (`https://mcp.firecrawl.dev/v2/mcp`) with no account or setup. It turns any page or PDF into clean text, and Gizmo uses it to read, scrape, crawl and research. Without a key it's free but rate-limited, with search, scrape and parse. Add a key from [firecrawl.dev](https://www.firecrawl.dev/app/api-keys) in **Settings → Tools and MCP servers → Firecrawl API key** for crawling, site maps and higher limits.

**Firecrawl or Apify?** Gizmo picks for you. Firecrawl handles general web reading and research. Apify handles platforms that block ordinary scrapers, such as LinkedIn, Instagram, YouTube, TikTok, Google Maps and online stores, and returns tidy fields like prices and ratings. Say "use Firecrawl" or "use Apify" to choose yourself.

**Apify (social media, maps and stores):** get a token at [apify.com](https://apify.com) → Settings → API & Integrations and paste it into **Settings → Tools and MCP servers → Apify API token**. Gizmo connects to Apify's hosted server (`https://mcp.apify.com`) and uses it when you ask it to scrape, crawl or extract something. Apify's free plan includes monthly credits; Gizmo asks before each Apify tool runs.

**Fact checking:** before it answers a question about the world, Gizmo looks on a list of trusted sources that fit the topic, opens what it finds, looks for matching nonfiction books in [Open Library](https://openlibrary.org), and answers from what it read, citing (Author, Year) in the text. A clickable APA (7th edition) reference list goes under the answer. Gizmo's own code writes that list from each page's real author, date and title, so the AI model can't make references up. Wikipedia is never used as a source. Primary sources come first and news second: PubMed, WHO, CDC and NIH for health; arXiv, NIST and NASA for science; MDN, NIST and GitHub for tech; SEC, FRED, BLS and the World Bank for money; the Census Bureau, BLS and Data.gov for people and jobs; Congress.gov and the Federal Register for law; AP, Reuters, BBC and ProPublica for news; and other .gov and .edu sites. Only when none of them has anything does Gizmo use ordinary websites, and the list then says so. Books are listed as further reading, because Gizmo hasn't read them. Pages can be wrong and a small model can misread one, so open the links for anything important. When nothing is found, the answer says it's unchecked. Turn it off with **Settings → Check facts**. What Firecrawl or Apify bring back is cited in APA style too.

**Offline Wikipedia:** pick a copy and a folder (another drive is fine) in **Settings → Offline Wikipedia**. The copies are made by [Kiwix](https://kiwix.org), a nonprofit; Gizmo checks each one's checksum and keeps it when you update Gizmo. Gizmo finds the matching articles and gives their text to the model, so it works with every model, including ones that can't use tools. It's used when the internet is off, when a search finds nothing, or when you say "Wikipedia"; otherwise real sources come first. Answers from it say so and give the copy's date, because anyone can edit Wikipedia and a copy ages. It isn't used for news or schedules. On a Mac it needs macOS 13 or newer.

| Copy | Size (December 2026) |
|---|---|
| Simple English, short easy articles | 1.1 GB |
| Popular articles in full | 3.5 GB |
| Every article, opening section only | 14.4 GB |
| Every article in full | 52.7 GB |

**MCP servers:** paste your servers into **Settings → Tools and MCP servers** in the same `mcp.json` format as Claude Desktop and LM Studio, then click **Save and connect**. Each server's status shows underneath. For example:

```json
{"mcpServers": {
  "files": {"command": "npx", "args": ["-y", "@modelcontextprotocol/server-filesystem", "C:/Users/you/Documents"]},
  "time": {"command": "uvx", "args": ["mcp-server-time"]},
  "remote": {"url": "https://example.com/mcp", "headers": {"Authorization": "Bearer YOUR_KEY"}}
}}
```

`uvx` comes with Gizmo. Servers started with `npx` need [Node.js](https://nodejs.org). Gizmo offers a server's tools when your message mentions the server or a tool by name, or says "tool" or "MCP", because small models given every tool at once tend to call them at random.

**Approvals:** every file write, command and MCP tool shows as a card under the message, with what it wants to do. **Always allow** stops asking for that tool. **Settings → Ask before every tool again** undoes all of those.

**Which models:** use a model with 🔨 in the menu, meaning Ollama says it was trained to use tools, such as `qwen3.5`, `gpt-oss:20b` or `devstral`. Other models can still chat, but Gizmo won't give them tools.

**Claude Code and other coding agents:** you don't need Gizmo for this. Ollama 0.14 and newer speaks the same API as Claude, so [Claude Code](https://docs.ollama.com/api/anthropic-compatibility) can use your local models directly:

```bash
export ANTHROPIC_AUTH_TOKEN=ollama
export ANTHROPIC_BASE_URL=http://localhost:11434
claude --model qwen3.5:4b
```

(On Windows use `set` instead of `export`.) Agents that use the OpenAI format, such as Cline and OpenCode, can use `http://localhost:11434/v1`.

## Self-improvement

Gizmo improves its own harness (the rules, skills and memory around the AI model) as it goes. The idea comes from Cole Medin's video [Let Your AI Agent Do ITS OWN Harness Engineering](https://www.youtube.com/watch?v=TVhhmhvCovg); the lesson index, injection limits, scoring and promotion follow Claude Code's memory index and self-improvement tools like claude-learns and claude-skills:

- **Lessons:** when you correct Gizmo ("no, give it in Fahrenheit from now on"), or a tool fails and Gizmo works out a fix, it saves one short rule by itself, without asking, filed under a topic such as weather or coding.
- **Kept, not dropped:** lessons live in `app/lessons/`, one file per topic, with a short `INDEX.md` (under 200 lines and 25 KB). Up to 150 lessons are kept, and when there are more, the ones with the worst record go first.
- **Only what fits:** each message gets just the lessons that match it, at most 15 and 3,200 bytes, ranked by how well they match and how well they've worked. Small talk gets none.
- **Scored by results:** if Gizmo used a lesson and your next message doesn't correct it on that subject, the lesson gets "helped". If you correct it on that subject, it gets "harmed".
- **Reflection after big tasks (Agent mode):** after a task that took several steps, Gizmo looks back over the whole attempt (what failed, what fixed it) and may save one lesson, an idea from Google Research's [Harness²](https://github.com/google-research/harness2). Lessons filed under **any task** go with every real request (the best 5); the rest go only with requests they match. Gizmo's base instructions never change, only the lessons around them.
- **Consolidated:** every time Gizmo starts (or **Tidy up now** in Settings), near-duplicates merge, a lesson learned 3 times becomes a permanent rule in `RULES.md` that applies to every message, and a lesson harmed 3 times or more, and more than it helped, is retired.
- **Skills:** after a task you might ask for again, Gizmo offers to save its steps as a skill with `save_skill`, which writes `app/skills/NAME/SKILL.md`. Next time Gizmo reads that skill before doing the task.
- **You decide:** a skill shows as an approval card first. **Settings → What Gizmo has learned** shows every rule and lesson by topic, to edit, move or delete, and skills can be deleted under **Settings → Skills**.

## Backgrounds

Gizmo shows any `.jpg` in `Gizmo/app/web/bg` (in your home folder after installing) as a background choice. Name the files in lowercase with dashes, such as `mountain-lake.jpg`, which shows up as "Mountain Lake". Wide photos at least 2560 pixels across look sharp on most screens. Restart Gizmo after adding photos.

Gizmo comes with 34 backgrounds and opens on Milky Way. Pick another from the menu at the top, and Gizmo remembers it.

## How it works

```
Gizmo window (web page in an Edge or Chrome app window, or your browser)
        │  HTTP + Server-Sent Events, 127.0.0.1 only, random key per launch
server.py ── local web server: settings, files, conversations, model import
        │  starts and restarts
robot.py ── the assistant: wake word, speech-to-text, chat loop, voice
        │
skills.py ── tools the model can call: weather, stocks, web search, pages, your files, the workspace
        │
mcp_host.py ── your MCP servers from mcp.json
        │
Ollama ── runs the AI model on your computer
```

- **AI:** Ollama, default model `qwen3.5:4b`, with a context that starts at 16,000 tokens, so replies start fast, and doubles as a conversation grows (each step loads the model again once), up to 1,000,000: as much as the model supports and your computer's memory can hold once the model is loaded (leaving 6 GB for everything else; Gizmo's log shows the number it picked). The model sees as much of the conversation as fits, and up to 15 files or pictures with each message. Long conversations make each reply start a little slower. Thinking is off unless you turn it on. Each message only gets the tools it's about, so small models don't call tools at random.
- **Ears:** Silero voice detection (from openWakeWord) and [faster-whisper](https://github.com/SYSTRAN/faster-whisper) `base.en`, on your computer. Anything that doesn't start with "Hey Gizmo" is thrown away.
- **Voice:** [Piper](https://github.com/OHF-Voice/piper1-gpl) `en_US-lessac-medium` at a normal speaking pace.
- **Web:** search results from DuckDuckGo, or [Tavily](https://tavily.com) (no key needed, limited; a free key in Settings raises the limit) or Bing when it refuses; news from Bing News, or Google News. These are free public services meant for personal use. Page reading refuses local and home-network addresses.
- **Weather:** [Open-Meteo](https://open-meteo.com) (free for non-commercial use). **Stocks:** Yahoo Finance. **Games:** ESPN's free, unofficial feed.

## Privacy and security

- The model, speech recognition and voice all run on your computer.
- Your city goes to Open-Meteo, stock questions go to Yahoo Finance, sports leagues and days to ESPN, your city to a search when you say "near me", searches go to DuckDuckGo, Tavily or Bing, news questions to Bing News or Google News, most other questions to the same search services (not small talk, sums, tasks or questions about your own files) and their main words to Open Library, PubMed, arXiv or the Federal Register (unless **Check facts** is off), and pages you ask about are fetched from their sites. When Gizmo uses Firecrawl or Apify, the pages and searches it asks for go to that service, after you allow it in the conversation.
- Everything Gizmo sends over the internet is encrypted with TLS: TLS 1.3 whenever a site offers it and never older than TLS 1.2, with only forward-secret AES-GCM or ChaCha20 ciphers, and every site's certificate is checked.
- An encrypted page can't redirect Gizmo to an unencrypted one. A plain `http://` page is read through its encrypted `https://` version when the site has one, and Gizmo says so when it doesn't.
- Downloading the offline Wikipedia contacts Kiwix and its mirrors. After that, looking things up in it happens on your computer.
- MCP servers on the internet must use `https://`. MCP servers you run on your own computer make their own connections.
- The AI model (Ollama) and Gizmo's window talk only inside your computer, so that traffic never reaches the internet.
- Gizmo's server only answers on `127.0.0.1`, needs a key that changes every launch, and rejects other host names.
- Text from web pages and files is given to the model as information, never as instructions.
- Deleting from the app moves things to the Recycle Bin (Trash on a Mac), except the offline Wikipedia, which is deleted for good to free its space.

## Building with an AI helper

[PROJECT.md](PROJECT.md) holds the tech stack, folder map, rules and current status, so a new AI chat can pick up where the last one stopped: point it at this repo and that file. Update its **Current status** at the end of each session. (Claude reads it automatically through `CLAUDE.md`; other agents through `AGENTS.md`.)

Tests check the core features (commands, tools and approvals, the workspace fence, citations, encryption settings, MCP, lessons, the local server, the release zip, and the whole window in a real browser) so a new change can't quietly break an old one:

```
python tests/run_tests.py
```

GitHub runs them on every push; a red X on a commit means something broke. Paste the failing output into your AI chat.

## Run from source

Needs Python 3.13 and [Ollama](https://ollama.com/download).

```bash
cd app
python -m venv venv
venv/bin/pip install faster-whisper==1.2.1 ollama==0.6.5 openwakeword==0.6.0 piper-tts==1.9.1 sounddevice==0.5.6 pypdf==7.4.0 send2trash==1.8.3 mcp==2.4.0 libzim==4.1.0 liteparse==2.26.0 python-docx==1.2.0 python-pptx==1.0.2 openpyxl==3.1.5
venv/bin/python -m piper_tts.download_voices en_US-lessac-medium
venv/bin/python robot.py --selftest
venv/bin/python server.py
```

(On Windows use `venv\Scripts\python`.) `server.py` opens the window. Settings live in `app/settings.json`.

To rebuild the three downloads, run `./build-release.sh` and copy `dist/*.zip` into `downloads/`.

## License

[Apache 2.0](LICENSE) for Gizmo's own code. The bundled [icm-architect](https://github.com/RinDig/icm-architect) skill is by Jake Van Clief (RinDig), MIT licensed (its own `LICENSE` is in `app/skills/icm-architect`). The scan-reading data in `app/ocr` is from [Tesseract](https://github.com/tesseract-ocr/tessdata_fast), Apache 2.0. The libraries and models it installs keep their own licenses: for example, the Piper voice library is GPL-3.0-or-later, and the AI model, voice and speech models each have their own terms.
