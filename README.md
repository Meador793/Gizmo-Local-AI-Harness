# Gizmo Desktop

An open-source AI assistant harness for Windows and Mac. Gizmo runs a local AI model through [Ollama](https://ollama.com), streams its replies as you watch, and can listen for "Hey Gizmo" and talk back. Your conversations stay on your computer.

- **Type or talk:** text replies by default; turn on the microphone and the voice in Settings.
- **Tools:** weather, stock market prices and news, web search, and reading web pages.
- **Your own files:** add notes, PDFs and pictures as knowledge, attach them to a conversation, or add skills (folders with a `SKILL.md`).
- **Skills:** drop a skill folder (one with a `SKILL.md`) into Settings → Skills; Gizmo reads its `SKILL.md` and any reference files it points to. Comes with [icm-architect](https://github.com/RinDig/icm-architect): ask Gizmo to "ICM this" or "build me a workspace for…".
- **Conversations:** each launch starts a fresh one and saves the last. Saved conversations sit on the right, where you can pin or delete them.
- **Any Ollama model:** pick one from the menu, or drop in a `.gguf` file.
- **Your own backgrounds:** put photos in `app/web/bg`.

## Download

Download the one for your computer:

| Your computer | Download |
|---|---|
| Windows 10 or 11 (64-bit) | [Gizmo-Windows.zip](https://github.com/Meador793/gizmo-desktop/raw/main/downloads/Gizmo-Windows.zip) |
| Mac with Apple Silicon (M1, M2, M3, M4…) | [Gizmo-Mac-Apple-Silicon.zip](https://github.com/Meador793/gizmo-desktop/raw/main/downloads/Gizmo-Mac-Apple-Silicon.zip) |
| Mac with an Intel chip | [Gizmo-Mac-Intel.zip](https://github.com/Meador793/gizmo-desktop/raw/main/downloads/Gizmo-Mac-Intel.zip) |

Not sure which Mac you have? Apple menu → **About This Mac**: "Chip: Apple M…" means Apple Silicon; "Processor: Intel" means Intel.

## Install

The installer gets everything Gizmo needs, including [Ollama](https://ollama.com) if you don't have it yet. The first install downloads about 3 GB (Ollama, speech software, a voice and an AI model). Nothing needs admin rights, and Gizmo keeps its own private copy of Python in the `Gizmo` folder in your home folder.

### Windows

1. Unzip `Gizmo-Windows.zip` and double-click **Install Gizmo (Windows)**.
2. If Windows says "Windows protected your PC", click **More info**, then **Run anyway**.
3. When it finishes, a **Gizmo** icon is on your desktop and Gizmo opens.

### Mac

1. Unzip the download for your Mac and double-click **Install Gizmo (Mac)**.
2. If the Mac says it can't check the file: **System Settings → Privacy & Security**, scroll down, click **Open Anyway**. (On older macOS: right-click the file → **Open** → **Open**.)
3. When it finishes, a **Gizmo** app is on your desktop and Gizmo opens. If you turn on the microphone, allow Gizmo when the Mac asks.

To update, download the new version and run its installer. Your settings, conversations and files are kept.

## Using Gizmo

Double-click Gizmo. It's ready as soon as the window opens. Try:

- "What's the weather this weekend?" (set your city in Settings first)
- "How's the stock market?"
- "Search the web for the best beginner telescopes"
- "What does this page say: https://example.com"
- "Save this conversation" / "Delete memory"

Closing the window (or **Settings → Quit Gizmo**) quits Gizmo and unloads the AI model from Ollama, like `ollama stop`, so it doesn't keep using memory.

If replies are slow, open **Settings → Details and errors**. Each reply prints a `Timing` line showing where the time went. On a computer without a strong graphics card, a smaller model such as `qwen3.5:2b` is quicker.

## Backgrounds

Gizmo shows any `.jpg` in `Gizmo/app/web/bg` (in your home folder after installing) as a background choice. Name the files in lowercase with dashes, such as `mountain-lake.jpg`, which shows up as "Mountain Lake". Wide photos at least 2560 pixels across look sharp on most screens. Restart Gizmo after adding photos.

No photos ship with this repo, so check the license of any photo you add. [Unsplash](https://unsplash.com) and [Pexels](https://www.pexels.com) photos are free to use.

## How it works

```
Gizmo window (web page in an Edge or Chrome app window, or your browser)
        │  HTTP + Server-Sent Events, 127.0.0.1 only, random key per launch
server.py ── local web server: settings, files, conversations, model import
        │  starts and restarts
robot.py ── the assistant: wake word, speech-to-text, chat loop, voice
        │
skills.py ── tools the model can call: weather, stocks, web search, pages, your files
        │
Ollama ── runs the AI model on your computer
```

- **AI:** Ollama, default model `qwen3.5:4b`, 250,000-token context (or the model's own limit, if smaller), thinking off unless you turn it on. Each message only gets the tools it's about, so small models don't call tools at random.
- **Ears:** Silero voice detection (from openWakeWord) and [faster-whisper](https://github.com/SYSTRAN/faster-whisper) `base.en`, on your computer. Anything that doesn't start with "Hey Gizmo" is thrown away.
- **Voice:** [Piper](https://github.com/OHF-Voice/piper1-gpl) `en_US-lessac-medium` at a normal speaking pace.
- **Web:** search results from DuckDuckGo. Page reading refuses local and home-network addresses.
- **Weather:** [Open-Meteo](https://open-meteo.com) (free for non-commercial use). **Stocks:** Yahoo Finance.

## Privacy and security

- The model, speech recognition and voice all run on your computer.
- Your city goes to Open-Meteo, stock questions go to Yahoo Finance, searches go to DuckDuckGo, and pages you ask about are fetched from their sites.
- Gizmo's server only answers on `127.0.0.1`, needs a key that changes every launch, and rejects other host names.
- Text from web pages and files is given to the model as information, never as instructions.
- Deleting from the app moves things to the Recycle Bin (Trash on a Mac).

## Run from source

Needs Python 3.13 and [Ollama](https://ollama.com/download).

```bash
cd app
python -m venv venv
venv/bin/pip install faster-whisper==1.2.1 ollama==0.6.5 openwakeword==0.6.0 piper-tts==1.9.1 sounddevice==0.5.6 pypdf==7.4.0 send2trash==1.8.3
venv/bin/python -m piper_tts.download_voices en_US-lessac-medium
venv/bin/python robot.py --selftest
venv/bin/python server.py
```

(On Windows use `venv\Scripts\python`.) `server.py` opens the window. Settings live in `app/settings.json`.

To rebuild the three downloads, run `./build-release.sh` and copy `dist/*.zip` into `downloads/`.

## License

[MIT](LICENSE) for Gizmo's own code. The bundled [icm-architect](https://github.com/RinDig/icm-architect) skill is by Jake Van Clief (RinDig), MIT licensed (its own `LICENSE` is in `app/skills/icm-architect`). The libraries and models it installs keep their own licenses: for example, the Piper voice library is GPL-3.0-or-later, and the AI model, voice and speech models each have their own terms.
