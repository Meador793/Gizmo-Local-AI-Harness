# Gizmo Local AI Harness: project notes for AI helpers

Read this first in a new chat. Update **Current status** at the end of every coding session.

## Tech stack
- **Python 3.13** (stdlib HTTP server, no web framework), run from a private `venv` made by [uv](https://docs.astral.sh/uv/).
- **Ollama** runs the local AI model (default `qwen3.5:4b`) through the `ollama` Python client 0.6.5.
- **Frontend:** plain HTML, CSS and JavaScript (`app/web/`), opened as an Edge/Chrome `--app` window. No build step.
- **Speech:** faster-whisper (hearing), openWakeWord ("Hey Gizmo"), Piper (voice), sounddevice.
- **Tools:** MCP Python SDK 2.4.0 (Firecrawl by default, Apify with a token, plus the user's `mcp.json`).
- **Installers:** PowerShell one-liner on Windows (`app/install.ps1`), `install-mac.sh` on Mac. `build-release.sh` makes the zips in `downloads/`.
- **Tests:** Python `unittest` and Playwright (Node.js), run on GitHub Actions for every push.

## Folder structure
```
app/
  server.py       local web server: API, live updates (SSE), starts robot.py, unloads the model on close
  robot.py        the engine: conversation loop, Ollama calls, tool loop, listening and speaking
  skills.py       Gizmo's tools: weather, stocks, web search/read, files in the workspace, approvals, citations
  mcp_host.py     connects MCP servers (Firecrawl, Apify, mcp.json)
  refs.py         sources and APA references for factual answers
  wiki.py         offline Wikipedia: downloads a Kiwix .zim (resume, checksum) and finds articles in it with libzim
  office.py       Word and Excel files: reads, makes and changes them (python-docx, openpyxl); PowerPoint is read only
  dash.py         live dashboards: reads their data (CSV, JSON, stocks)
  lessons.py      self-improvement: lessons by topic, scores, consolidation, permanent rules
  web/            the window: index.html, gizmo.js, bg/ (34 backgrounds, milky-way is the default)
  skills/         SKILL.md folders (icm-architect is bundled)
  install.ps1     Windows installer, run as one PowerShell line (kept OUT of the zip: Defender flagged the zip)
  install-mac.sh  Mac installer (wrapped by "Install Gizmo (Mac).command" in the Mac zips)
  settings.json   public defaults: city must stay blank, no tokens
tests/            run_tests.py (one command), test_gizmo.py, ui_test.mjs, live_check.py (real services), fake_ollama.py, fake_robot.py
downloads/        the release zips linked from the README
build-release.sh  builds the three zips into dist/
docs/gizmo.jpg    README screenshot
```

## Rules that must not break
- The public repo never holds the owner's city, tokens or keys (`app/settings.json` city is `""`).
- Risky tools (`write_file`, `edit_file`, `run_command`, `save_skill`, every MCP tool) ask before running, and only then does a tool box show. Lessons save themselves (owner's request), only after a correction or a fixed failure and never in a turn that read the web (`lesson_due`).
- File tools stay inside the workspace folder. `make_file`, `edit_picture`, `edit_word` and `edit_excel` don't ask first, so they must never overwrite a file or make anything that runs.
- Model-written pages and Mermaid run only through `sealed()` in gizmo.js (sandboxed blob frame, CSP blocks all network). Never add allow-same-origin or serve them from Gizmo's own address: a page could then approve Gizmo's tools.
- The Windows zip contains no installer script (.ps1/.cmd); Windows installs with the one-line command.
- Closing the window quits Gizmo and unloads the model from Ollama.
- Outbound traffic uses strict TLS (1.2 minimum, `skills.TLS`).
- After changes: run the tests, rebuild the zips (`./build-release.sh`, copy `dist/*.zip` to `downloads/`), push.

## How to test
```
python tests/run_tests.py
```
The screen test also needs, once, in the `tests` folder: `npm install` then `npx playwright install chromium`.
If a test fails, paste its output into the chat.

## Current status (2026-12-24)
**Just finished**
- Small models: `due_tool` spots a clear request for a Word or Excel file; `reply` holds back an answer that claims it without a tool call and asks again (twice), and says so when nothing was changed. The tools accept what 4B and 9B models really wrote (whole passages, tables, several changes on one line, a wrong column); `test_what_small_models_get_wrong` keeps those.
- Word and Excel files can be made (`make_file`: Markdown to .docx, CSV to .xlsx) and changed (`edit_word`, `edit_excel`). One answer makes one edited copy (`EDITED`), whatever the number of changes; originals stay. Formulas that reach outside the workbook stay text (`REACHES_OUT`): their text may come from a web page. openpyxl doesn't move formulas when rows are put in or taken out, so `_shift` does, and refuses where it can't be sure. It also drops some charts and pivot tables; `_parts` notices and the user is warned.
- Every file kind LiteParse reads can be added. .docx, .xlsx and .pptx work for everyone (`office.read`). LibreOffice is used quietly when it's already there (`office_program`) and is the only way to read older Office, OpenDocument and Apple files. The owner doesn't want it offered or installed. With it, spreadsheets go to CSV instead of through LiteParse, which reads printed pages and cut wide tables apart. Slide speaker notes are only read without LibreOffice.
- PDFs are read by LiteParse (`read_pdf` in skills.py), chosen over pypdf after a side-by-side on 125 real PDFs: tables keep their columns and empty cells, scans are read, fewer broken words. pypdf stays as the fallback. `app/ocr/eng.traineddata` must ship: without it LiteParse downloads OCR data and fails offline, even on ordinary PDFs.
- Offline Wikipedia (wiki.py, Settings card, `/api/wiki`): kept in `~/Gizmo Wikipedia` or `wiki_folder`, outside the app so updates keep it. Used only when nothing else was found, offline, or when "Wikipedia" is in the question (`refs.lookup`, `web_search`); never a trusted source, and labelled with its date. Kiwix renames files and hosts now and then: `newest()` matches loosely, and live_check.py asks for all four copies. libzim has no build for macOS 12, so both installers go on without it.
- The Tavily key field in Settings never saved by itself; now it does.
- The Windows installer hung at "Checking for an AI model" when Ollama was closed: `ollama list` opens Ollama's app, which inherits the output pipe, and PowerShell waits for it to close. install.ps1 now asks over HTTP. Never pipe or capture an `ollama` command while its server may be down. Replayed on real Windows. install-mac.sh had the same step and stopped there with an error; it now asks over HTTP too, for up to 5 minutes (replayed on a real Mac).
- Ollama going away loses no question. Ollama's Windows app updates itself and closes for minutes (its installer runs taskkill): that once broke a chat. The engine waits (`wait_for_brain`, up to 10 minutes, `@@brain <why>` then `@@brain`) and starts the same answer again; `ensure_ollama` starts Ollama, but never while OllamaSetup is running. Checked on real Windows with real Ollama. Questions typed during an answer show as waiting and are answered in order.
- Most messages are looked up (owner's rule): `refs.is_factual` says yes unless it's small talk, sums, a task, a skill, or the user's own things. `test_most_questions_are_looked_up` lists examples; add each new miss there.
- Skills: hundreds can be installed (`skills_for` picks at most 2, only for a task they're for; `_skill_words` weighs rare words). Only `icm-architect` is in this repo. Never add the owner's personal skill library here: most of those skills state no license.
- Search wording (all kinds of questions): `VAGUE` words (made, directed, fix) aren't the subject; `_bing` asks 4 ways; `search_results` drops results sharing under half the subject, and `web_search` says so when nothing is left, so the model doesn't invent. A 45-question check found 42 answers with Bing alone. Optional `tavily_key` in Settings.
- Search order: DuckDuckGo (refuses programs most of the time), Tavily keyless (very good results, but a small free limit, so one search per question), Bing's feed. Bing takes a question's first words literally, so `_bing` asks twice and ranks by shared words. Try changes with real questions on a scratch branch: the results differ from run to run.
- Schedules of any kind (`TIMELY`, `dated()` in skills.py): days become real dates, the open web is searched (not only trusted sites), and event dates and opening hours are read from pages' JSON-LD (`_times`). Games (`league()`, `get_games`) come from ESPN, fetched by code in `refs.lookup` before the model answers. Greetings are cut from questions (`HELLO`) and a page must share most of the question's words (`about`): "hey, whats the nfl schedule" was once answered from hey.com.
- Dark window title bar: Edge ignores the page's theme-color in `--app` windows, so `open_window` passes `--install-autogenerated-theme` (checked in real Edge on Windows). Mac Chrome gets the same option, untested.
- Web search and news: `first_that_answers` in skills.py tries the next service when one refuses (DuckDuckGo's robot check used to read as "No results found"). `get_news(topic)` replaced `get_stock_news` (Yahoo's feed is gone). `current()` drops an old year the model made up; today's date ends the system prompt. `lessons.OUTAGE` keeps "don't use X, it returned an error" out of the lessons. `tests/live_check.py` asks the real services after the tests on GitHub (a warning only).
- The estimated progress bar on replies was removed at the owner's request: don't bring it back. The model copy bar stays.
- Speed: context starts at 16k and doubles when needed (`room()` in robot.py); long instructions only with tools; lessons go in the user's message and the last tool set is kept, so Ollama reuses what it has read; big pictures shrunk to 1536 px for the model; book search doesn't hold up the answer. Keep the system prompt the same between turns: any change makes the model reread everything.
- "Yes" to an offer (`AGREED`) picks tools from the offer; pictures stay in view for 3 more exchanges; picture questions get `CLUES` steps and web_search.
- Fact checking (refs.py): factual questions are looked up before the answer; code, never the model, writes the APA list. Setting `references`, on by default. Wikipedia and its copies are never sources (`NOT_SOURCES` in skills.py). Trusted sites by topic are in `TRUSTED` (refs.py), primary sources first; PubMed, arXiv and Federal Register go through their APIs.
- Live dashboards: `make_dashboard` writes a `.dash` spec; dash.py reads the data and stamps it; web/dashboard.html draws it in a sealed frame; gizmo.js polls `/api/dashboard` (5 s files, 60 s stocks).
- Answers render headings, bullets, bold, code and tables (`rich()`, plain elements only, never HTML). One palette for diagrams and tags: `COLORS` in gizmo.js.
- Answers can carry files: `make_file` (mmd, svg, html, md, txt, csv, json, ics, srt, docx, xlsx), `show_file`, `edit_picture` (Pillow). `hand_over()` prints `@@file {path,size}` before `@@end`; gizmo.js `fileCard` shows them. Fenced mermaid/svg/html in an answer counts too.
- Files sent with a message are copied to workspace/attached; edits go to the copy.
- Status line returns to Ready after every message, command or error, and a few seconds after any notice.
- Pictures are read only when sent with a message, never at startup (old screenshots were re-read on every start).
- Attachments are per message (up to 15), shown in the sent bubble; a model that sees gets pictures directly; otherwise the smallest vision model reads them (900 s timeout); 👁 badge for vision models.
- Context up to 1M tokens, sized to the model and this computer's RAM; the model sees as much of the conversation as fits (was the last 10 messages); up to 15 attachments.
- Backgrounds: add by drop or file picker, delete with two clicks (Recycle Bin), deleted built-ins stay hidden after updates.
- Model copy shows a percentage bar (and size); a missing Ollama gives a clear message on import.
- Split GGUF models (-00001-of-0000N) import: pieces uploaded with their numbers, the server writes the Modelfile itself.
- Model import: Folder button, vision files found by their GGUF header, one model version per folder (Q4_K_M first).
- Repo renamed to Gizmo-Local-AI-Harness; all links updated.
- Ctrl+V pastes a screenshot into the conversation; attached pictures are read right away (before the answer), by the brain or, if it can't see, any installed vision model; GGUF imports keep their mmproj vision file.
- From Harness² (google-research/harness2): Agent mode reflects after tasks of 3+ tool steps and offers one lesson; "any task" lessons (best 5) go with every real request. Its probe-several-versions step was left out: too slow on a local model.
- Optional Agent mode (Settings) following ampcode's "How to Build an Agent" loop, plus an `edit_file` tool (exact text, one match, asks first). Off by default; nothing else changed.
- Windows install changed to one PowerShell line; the zip no longer holds an installer (Windows Defender had flagged it as a Trojan). Ollama installs with winget.
- Lessons: one file per topic with an index, at most 15 per message, helped/harmed scores, merging, retiring, promotion to permanent rules, 150 max.
- Automated tests and GitHub Actions; this file.

**Next up**
- PowerPoint files can be read but not made or changed yet.
- Image generation: Ollama removed it in 0.32.6; add a tool when it returns.
- Context size is estimated from model info and RAM (robot.fitting_context); hybrid and MoE models use less memory than the estimate, so it is cautious for them.
- Confirm on a real Windows PC that the one-line installer runs without a Defender warning.
- Report false alarms to Microsoft (microsoft.com/wdsi/filesubmission) after each release if Defender flags anything.
- Code signing: free for open source via SignPath Foundation (Windows); Mac signing and notarization (Apple Developer account) are still open.
- The robot repo (gizmo-the-robot) has an unpushed commit (encrypted brain link): add that repo to the Claude GitHub App, then push.

## Related
- Robot version: github.com/Meador793/gizmo-the-robot (Raspberry Pi 5 tank robot; its movement settings stay as they are unless the owner asks).
