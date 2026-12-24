GIZMO - your AI assistant for Windows and Mac

INSTALL ON WINDOWS (once)
1. Open PowerShell (Start menu, type PowerShell), paste this line and press Enter:
   irm https://github.com/Meador793/Gizmo-Local-AI-Harness/raw/main/app/install.ps1 | iex
2. It downloads Gizmo and installs everything Gizmo needs, including Ollama if you don't have it.
   The first time it downloads about 3 GB. A Gizmo icon appears on your desktop.

INSTALL ON A MAC (once)
1. Unzip, then double-click "Install Gizmo (Mac)".
   If the Mac says it can't check the file, open System Settings > Privacy &
   Security, scroll down and click "Open Anyway" (on older Macs: right-click
   the file, choose Open, then Open).
2. It installs everything Gizmo needs, including Ollama if you don't have it.
   The first time it downloads about 3 GB. A Gizmo app appears on your desktop.
   If you turn on the microphone, allow Gizmo when the Mac asks.

USE
Double-click Gizmo. It's ready as soon as the window opens: type, or say
"Hey Gizmo..." if the microphone is on (Settings). Replies come as text;
turn on "Speak replies out loud" in Settings to hear them.
Ask about the weather, stocks, anything on the web ("search the web for...",
"what does this page say: https://..."), or the files you add in Settings.
Closing the window quits Gizmo and frees the AI model's memory in Ollama.

CONVERSATIONS
Each time you open Gizmo (or it restarts), it saves the last conversation and
starts a new one. "New conversation" does that straight away. Saved
conversations are listed on the right: click one to read it, Pin the ones you
want at the top, or Delete them.

WHERE THINGS ARE
Everything lives in the Gizmo folder in your user (home) folder: settings.json,
memory.json (what Gizmo remembers now), saved, knowledge, skills.
Deleting from the app moves things to the Recycle Bin (Trash on a Mac).

IF SOMETHING IS WRONG
Open Settings > Details and errors. Its "Timing" lines show where the time
goes on each reply. Copy anything odd into Claude.
