#!/bin/bash
# Installs Gizmo for this Mac user: its own private Python, speech parts, and a Gizmo app on the desktop. No admin password needed.
set -euo pipefail
SRC="$(cd "$(dirname "$0")" && pwd)"
G="$HOME/Gizmo"
step() { printf '\n\033[36m== %s\033[0m\n' "$1"; }
fail() { printf '\n\033[31mInstall stopped: %s\033[0m\n' "$1"; exit 1; }
trap 'fail "the step above did not finish. Copy the lines above and send them to Claude."' ERR

# The Apple Silicon and Intel downloads each say which chip they are for
if [ -n "${GIZMO_ARCH:-}" ] && [ "$GIZMO_ARCH" != "$(uname -m)" ]; then
  trap - ERR
  [ "$(uname -m)" = arm64 ] && want='Apple Silicon (M1, M2, M3, M4...)' || want='Intel'
  fail "This download is for a different kind of Mac. Download the $want version of Gizmo instead."
fi

step 'Copying Gizmo to your home folder (your settings, memory and files are kept)'
mkdir -p "$G"
(cd "$SRC" && tar -cf - --exclude ./settings.json --exclude ./install-mac.sh --exclude ./install.ps1 .) | (cd "$G" && tar -xf -)
[ -f "$G/settings.json" ] || cp "$SRC/settings.json" "$G/"
cd "$G"
# a Gizmo left running from an older version must restart to use the new files
pkill -f "$G/server.py" || true
pkill -f "$G/robot.py" || true
rm -f .server.json

step 'Checking for Ollama (the AI engine)'
OLLAMA="$(command -v ollama || true)"
for app in /Applications/Ollama.app "$HOME/Applications/Ollama.app"; do
  if [ -z "$OLLAMA" ] && [ -x "$app/Contents/Resources/ollama" ]; then OLLAMA="$app/Contents/Resources/ollama"; fi
done
if [ -z "$OLLAMA" ]; then
  step 'Installing Ollama'
  # /Applications if this account may write there (admin accounts can), otherwise this user's own Applications folder
  if [ -w /Applications ]; then DEST=/Applications; else DEST="$HOME/Applications"; mkdir -p "$DEST"; fi
  rm -rf ollama-dl && mkdir ollama-dl
  curl -fsSL https://ollama.com/download/Ollama-darwin.zip -o ollama-dl/Ollama.zip
  unzip -q ollama-dl/Ollama.zip -d ollama-dl
  # only an app that Apple has checked and that is signed intact
  if ! codesign --verify --deep --strict ollama-dl/Ollama.app 2>/dev/null || ! spctl --assess --type execute ollama-dl/Ollama.app 2>/dev/null; then
    rm -rf ollama-dl; trap - ERR
    fail "Ollama's download did not pass the Mac's security check, so it was not installed. Install Ollama from https://ollama.com/download, then double-click Install Gizmo (Mac) again."
  fi
  mv ollama-dl/Ollama.app "$DEST/"
  rm -rf ollama-dl
  OLLAMA="$DEST/Ollama.app/Contents/Resources/ollama"
  open -g -a "$DEST/Ollama.app"
  sleep 5
fi

step 'Getting a private copy of Python (it does not touch any other Python)'
if [ ! -x uv/uv ] || [ ! -x uv/uvx ]; then  # uvx starts many MCP servers
  # uv fetches Python for Gizmo alone; each checksum is PyPI's for that exact file
  if [ "$(uname -m)" = arm64 ]; then
    URL=https://files.pythonhosted.org/packages/11/e6/4aa347863e6dfd61e834e529ea8b0d16e357cc798ced8af406cc13cb1f35/uv-0.13.15-py3-none-macosx_11_0_arm64.whl
    SUM=ad07db18d9b73584fdd080232756121175c8444f09a1c2198c5652f5ff28a796
  else
    URL=https://files.pythonhosted.org/packages/56/40/51cc69e0b10352e7904b3fa2e578449d829326d49e7ad29a1d5e0c49673e/uv-0.13.15-py3-none-macosx_10_12_x86_64.whl
    SUM=c3ca48aa0e7c8a9af3af6317f4e9c7be139df337a0bb3c6259512cc650f18680
  fi
  curl -fsSL "$URL" -o uv.zip
  if ! echo "$SUM  uv.zip" | shasum -a 256 -c - >/dev/null; then
    rm -f uv.zip; trap - ERR
    fail 'The download did not match its checksum, so it was not used. Try again later.'
  fi
  rm -rf uvpkg && unzip -q uv.zip 'uv-0.13.15.data/scripts/uv' 'uv-0.13.15.data/scripts/uvx' -d uvpkg
  mkdir -p uv && mv uvpkg/uv-0.13.15.data/scripts/uv uvpkg/uv-0.13.15.data/scripts/uvx uv/ && chmod +x uv/uv uv/uvx
  rm -rf uv.zip uvpkg
fi
uv/uv venv --python 3.13 --allow-existing venv

step 'Installing the speech and helper software (about 1 GB, first time only)'
uv/uv pip install --python venv/bin/python \
  faster-whisper==1.2.1 ollama==0.6.5 openwakeword==0.6.0 piper-tts==1.9.1 sounddevice==0.5.6 \
  pypdf==7.4.0 pillow==13.0.0 send2trash==1.8.3 mcp==2.4.0 \
  python-docx==1.2.0 python-pptx==1.0.2 openpyxl==3.1.5
# reads the offline Wikipedia (macOS 13 or newer); Gizmo works without it, so an older Mac goes on
uv/uv pip install --python venv/bin/python --only-binary libzim libzim==4.1.0 || echo 'The offline Wikipedia reader needs macOS 13 or newer. Everything else works.'
# reads PDFs and scans; without it Gizmo reads PDFs in a simpler way
uv/uv pip install --python venv/bin/python --only-binary liteparse liteparse==2.26.0 || echo 'The better PDF reader is not available for this Mac. Gizmo uses its simpler one.'

step 'Downloading the voice and the ears'
[ -f en_US-lessac-medium.onnx ] || venv/bin/python -m piper_tts.download_voices en_US-lessac-medium
venv/bin/python -c "from openwakeword.utils import download_models as d; d(['hey_jarvis_v0.1']); from faster_whisper import WhisperModel; WhisperModel('base.en')"

step 'Checking for an AI model'
# Asked over its local address, never with `ollama list`: that opens Ollama's app when it's closed, and no answer isn't "no models"
MODELS=''
for try in $(seq 300); do
  if MODELS="$(curl -fsS -m 5 http://127.0.0.1:11434/api/tags 2>/dev/null)"; then break; fi
  if [ "$try" = 300 ]; then trap - ERR; fail 'Ollama is not answering. Open Ollama from your Applications, then double-click Install Gizmo (Mac) again.'; fi
  if [ "$try" = 1 ]; then open -g -a Ollama 2>/dev/null || true; fi
  if [ "$try" = 30 ]; then nohup "$OLLAMA" serve >/dev/null 2>&1 & fi  # its app didn't open, or waits for a click
  sleep 1
done
if ! grep -q '"name"' <<< "$MODELS"; then "$OLLAMA" pull qwen3.5:4b; fi

step 'Putting a Gizmo app on your desktop'
APP="$HOME/Desktop/Gizmo.app"
rm -rf "$APP"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"
cp gizmo.icns "$APP/Contents/Resources/gizmo.icns"
cat > "$APP/Contents/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleName</key><string>Gizmo</string>
  <key>CFBundleExecutable</key><string>Gizmo</string>
  <key>CFBundleIdentifier</key><string>local.gizmo</string>
  <key>CFBundleIconFile</key><string>gizmo</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>NSMicrophoneUsageDescription</key><string>Gizmo listens for "Hey Gizmo" when listening is on.</string>
</dict></plist>
PLIST
# The app only starts Gizmo's server, which opens the window and stays ready in the background.
printf '#!/bin/bash\ncd "%s" && nohup venv/bin/python server.py >/dev/null 2>&1 &\n' "$G" > "$APP/Contents/MacOS/Gizmo"
chmod +x "$APP/Contents/MacOS/Gizmo"

step 'Done! Opening Gizmo. Next time, just double-click Gizmo on your desktop.'
open "$APP"
