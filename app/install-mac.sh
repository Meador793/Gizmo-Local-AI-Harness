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

step 'Checking for Ollama'
OLLAMA="$(command -v ollama || true)"
if [ -z "$OLLAMA" ] && [ -x /Applications/Ollama.app/Contents/Resources/ollama ]; then
  OLLAMA=/Applications/Ollama.app/Contents/Resources/ollama
fi
if [ -z "$OLLAMA" ]; then
  open https://ollama.com/download
  trap - ERR
  fail 'Gizmo needs Ollama. Its download page is open: install it, open it once, then double-click Install Gizmo (Mac) again.'
fi

step 'Getting a private copy of Python (it does not touch any other Python)'
if [ ! -x uv/uv ]; then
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
  rm -rf uvpkg && unzip -q uv.zip 'uv-0.13.15.data/scripts/uv' -d uvpkg
  mkdir -p uv && mv uvpkg/uv-0.13.15.data/scripts/uv uv/uv && chmod +x uv/uv
  rm -rf uv.zip uvpkg
fi
uv/uv venv --python 3.13 --allow-existing venv

step 'Installing the speech and helper software (about 1 GB, first time only)'
uv/uv pip install --python venv/bin/python \
  faster-whisper==1.2.1 ollama==0.6.5 openwakeword==0.6.0 piper-tts==1.9.1 sounddevice==0.5.6 \
  pypdf==7.4.0 send2trash==1.8.3

step 'Downloading the voice and the ears'
[ -f en_US-lessac-medium.onnx ] || venv/bin/python -m piper_tts.download_voices en_US-lessac-medium
venv/bin/python -c "from openwakeword.utils import download_models as d; d(['hey_jarvis_v0.1']); from faster_whisper import WhisperModel; WhisperModel('base.en')"

step 'Checking for an AI model'
if ! "$OLLAMA" list >/dev/null 2>&1; then
  open -a Ollama 2>/dev/null || ("$OLLAMA" serve >/dev/null 2>&1 &)
  sleep 5
fi
if [ -z "$("$OLLAMA" list 2>/dev/null | tail -n +2)" ]; then "$OLLAMA" pull qwen3.5:4b; fi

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
