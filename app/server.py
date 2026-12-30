"""Gizmo's own window: a small web server that only this computer can reach, with Gizmo running behind it.

Double-click the Gizmo icon (or run: venv\\Scripts\\pythonw.exe server.py, or venv/bin/python server.py on a Mac). A second launch just opens another window.
"""
import json
import os
import re
import secrets
import shlex
import shutil
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
import webbrowser
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from queue import Empty, Queue

HERE = Path(__file__).resolve().parent
WEB = HERE / "web"
SETTINGS = HERE / "settings.json"
MEMORY = HERE / "memory.json"
STATE = HERE / ".server.json"  # port and key of a running Gizmo, so a second launch reuses it
FOLDERS = {"saved": HERE / "saved", "skills": HERE / "skills", "knowledge": HERE / "knowledge", "models": HERE / "models",
           "bg": WEB / "bg"}
TOKEN = secrets.token_urlsafe(24)  # every API call must carry it: other web pages can't reach Gizmo
# The console Python, never pythonw, so Gizmo's output reaches this server; hidden all the same.
PYTHON = str(Path(sys.executable).with_name("python.exe")) if Path(sys.executable).name.lower() == "pythonw.exe" else sys.executable
ROBOT = shlex.split(os.environ["GIZMO_ROBOT"]) if os.environ.get("GIZMO_ROBOT") else [PYTHON, "-X", "utf8", "-u", "robot.py", "--app"]
HIDDEN = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
OLLAMA = os.environ.get("GIZMO_OLLAMA", "http://127.0.0.1:11434")  # tests point this at a stand-in

lock = threading.Lock()
lines, listeners = [], []  # what Gizmo printed since it last started, and the open windows' event streams
proc = None


def load_settings():
    try:
        return json.loads(SETTINGS.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {}


settings_lock = threading.Lock()


def save_settings(patch):
    with settings_lock:  # two saves at once (say, a setting and "Always allow") must not undo each other
        s = load_settings()
        s.update(patch)
        tmp = SETTINGS.with_suffix(".tmp")
        tmp.write_text(json.dumps(s, indent=2), encoding="utf-8")
        tmp.replace(SETTINGS)  # in one step, so a crash can't leave half a file
        return s


def broadcast(line):
    with lock:
        lines.append(line)
        del lines[:-3000]
        for q in listeners:
            q.put(line)


def start():
    global proc
    with lock:
        if proc and proc.poll() is None:
            return
        lines.clear()
    broadcast("@@starting")
    p = proc = subprocess.Popen(ROBOT, cwd=HERE, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
                                bufsize=1, creationflags=HIDDEN)

    def pump():
        for line in p.stdout:
            broadcast(line.rstrip("\r\n"))
            if line.startswith("@@brain "):  # Gizmo lost Ollama and is waiting for it
                threading.Thread(target=ensure_ollama, args=(10,), daemon=True).start()
        code = p.wait()
        if p is proc:  # not one we stopped on purpose
            broadcast(f"@@exit {code}")

    threading.Thread(target=pump, daemon=True).start()


def stop():
    global proc
    p, proc = proc, None
    if p and p.poll() is None:
        p.terminate()
        try:
            p.wait(5)
        except subprocess.TimeoutExpired:
            p.kill()


def save_conversation():
    """Copy what Gizmo remembers into saved/. Returns False when there is nothing to save."""
    try:
        history = json.loads(MEMORY.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        history = []
    if not history:
        return False
    FOLDERS["saved"].mkdir(exist_ok=True)
    who = {"user": "You", "assistant": "Robot"}
    (FOLDERS["saved"] / f"{datetime.now():%Y-%m-%d_%H-%M-%S}.txt").write_text(
        "\n".join(f"{who.get(m['role'], m['role'])}: {m['content']}" for m in history), encoding="utf-8")
    return True


def restart():
    """Every (re)start is a new conversation: the old one is saved first, so the window and Gizmo's memory match."""
    stop()  # so Gizmo can't write the old memory back
    save_conversation()
    if MEMORY.exists():
        trash(MEMORY)
    start()


def tell(msg):
    """Send one message to Gizmo. False if it isn't running."""
    p = proc
    if not p or p.poll() is not None:
        return False
    try:
        p.stdin.write(json.dumps(msg) + "\n")
        p.stdin.flush()
        return True
    except OSError:
        return False


def models():
    try:
        with urllib.request.urlopen(OLLAMA + "/api/tags", timeout=5) as r:
            return [m["name"] for m in json.load(r)["models"]]
    except Exception:
        return None


def ollama_command():
    """Ollama's command-line tool. Apps opened from the desktop may not see it on the PATH, so look where its installers put it."""
    for path in (shutil.which("ollama"),
                 os.path.expandvars(r"%LOCALAPPDATA%\Programs\Ollama\ollama.exe"),
                 "/Applications/Ollama.app/Contents/Resources/ollama",
                 os.path.expanduser("~/Applications/Ollama.app/Contents/Resources/ollama"),
                 "/opt/homebrew/bin/ollama", "/usr/local/bin/ollama"):
        if path and os.path.isfile(path):
            return path
    return "ollama"


def ollama_updating():
    """Whether Ollama's Windows installer is running. It updates by itself and closes Ollama for a few minutes."""
    if os.name != "nt":
        return False
    try:
        return "ollamasetup" in subprocess.run(["tasklist", "/FO", "CSV", "/NH"], capture_output=True, text=True, errors="replace",
                                               timeout=20, creationflags=HIDDEN).stdout.lower()
    except (OSError, subprocess.TimeoutExpired):
        return False


_starting = threading.Lock()  # one start at a time


def ensure_ollama(patience=0):
    """Start Ollama unless it answers. patience: seconds it gets to come back by itself first."""
    if not _starting.acquire(blocking=False):
        return
    try:
        until = time.time() + patience
        while models() is None:
            if ollama_updating():  # starting it now would break the update; the installer opens it again when done
                until = time.time() + 20
            elif time.time() >= until:
                _start_ollama()
                return
            time.sleep(1)
    finally:
        _starting.release()


def _start_ollama():
    try:  # installed but not running: start it
        subprocess.Popen([ollama_command(), "serve"], creationflags=HIDDEN, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        return
    for _ in range(20):
        time.sleep(0.5)
        if models() is not None:
            return


_devices = None


def devices(refresh=False):
    global _devices
    if _devices is None or refresh:
        try:
            out = subprocess.run([PYTHON, "-X", "utf8", "robot.py", "--devices"], cwd=HERE, capture_output=True,
                                 text=True, timeout=60, creationflags=HIDDEN).stdout
            _devices = json.loads(out.strip().splitlines()[-1])
        except Exception:
            _devices = {"input": [], "output": []}
    return _devices


MAX_ATTACHED = 15  # files and pictures sent with one message
PHOTO = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*\.jpg")  # background file names: lowercase words joined by dashes


def safe(name):
    """One file or folder name, never a path that leaves its folder."""
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", str(name)).strip(" .")
    return name[:120] or "file"


def listing(kind):
    folder = FOLDERS[kind]
    if not folder.exists():
        return []
    items = [f for f in folder.iterdir() if not f.name.startswith(".")]
    if kind == "skills":
        return sorted(f.name for f in items if f.is_dir())
    return sorted((f.name for f in items if f.is_file()), reverse=kind == "saved")


def backgrounds():
    """The background photos in web/bg, less those the user deleted (an update copies built-in ones back)."""
    gone = set(load_settings().get("hidden_backgrounds", []))
    return sorted(f.stem for f in (WEB / "bg").glob("*.jpg") if PHOTO.fullmatch(f.name) and f.stem not in gone)


def trash(path):
    from send2trash import send2trash  # the Recycle Bin, so nothing is lost by mistake
    send2trash(str(path))


def state(refresh=False):
    s = load_settings()
    return {"settings": s, "devices": devices(refresh), "models": models(), "running": bool(proc and proc.poll() is None),
            "saved": [{"name": n, "first": first_line(n)} for n in listing("saved")],
            "pinned": [n for n in s.get("pinned", []) if (FOLDERS["saved"] / n).exists()],
            "skills": listing("skills"), "knowledge": listing("knowledge"), "tools_models": tool_models(), "vision_models": vision_models(),
            "mcp": (HERE / "mcp.json").read_text(encoding="utf-8") if (HERE / "mcp.json").exists() else "",
            "lessons": lessons_page()}


def lessons_page():
    import lessons
    return lessons.as_text()


_tool_models = {}


def capabilities():
    """What each model can do, from Ollama: "tools" (LM Studio's hammer badge), "vision" (it sees pictures)."""
    for name in models() or []:
        if name not in _tool_models:
            try:
                request = urllib.request.Request(OLLAMA + "/api/show", json.dumps({"model": name}).encode(),
                                                 {"Content-Type": "application/json"})
                with urllib.request.urlopen(request, timeout=10) as r:
                    _tool_models[name] = set(json.load(r).get("capabilities") or [])
            except Exception:
                continue  # ask again next time
    return _tool_models


def tool_models():
    return sorted(n for n, caps in capabilities().items() if "tools" in caps)


def vision_models():
    return sorted(n for n, caps in capabilities().items() if "vision" in caps)


def first_line(name):
    """What the user said first in a saved conversation, as its title."""
    try:
        with open(FOLDERS["saved"] / name, encoding="utf-8") as f:
            for _, text in zip(range(50), f):
                if text.startswith("You: "):
                    return text[5:].strip()[:80]
    except OSError:
        pass
    return ""


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send(self, code, body=b"", kind="application/json"):
        if not isinstance(body, bytes):
            body = json.dumps(body).encode() if kind == "application/json" else str(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def allowed(self):
        port = self.server.server_address[1]
        if self.headers.get("Host") not in (f"127.0.0.1:{port}", f"localhost:{port}"):
            return False  # stops other sites reaching Gizmo through a look-alike address
        query = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
        return not self.path.startswith("/api/") or secrets.compare_digest(
            self.headers.get("X-Gizmo") or query.get("t", [""])[0], TOKEN)

    def body(self):
        size = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(size) or b"{}")

    def do_GET(self):
        if not self.allowed():
            return self.send(403, {"error": "not allowed"})
        url = urllib.parse.urlparse(self.path)
        path, query = url.path, urllib.parse.parse_qs(url.query)
        if path == "/":
            return self.send(200, (WEB / "index.html").read_bytes(), "text/html; charset=utf-8")
        if path == "/gizmo.js":
            return self.send(200, (WEB / "gizmo.js").read_bytes(), "text/javascript; charset=utf-8")
        if path == "/bg/list.json":  # whatever photos are in web/bg, so people can add their own
            return self.send(200, {"names": backgrounds(), "scene": load_settings().get("scene", "")})
        if PHOTO.fullmatch(path[4:]) and path.startswith("/bg/") and (WEB / path[1:]).exists():
            return self.send(200, (WEB / path[1:]).read_bytes(), "image/jpeg")
        if path == "/dashboard.html":  # the drawing part only; the window runs it sealed, with the data handed in
            return self.send(200, (WEB / "dashboard.html").read_bytes(), "text/plain; charset=utf-8")
        if path == "/api/wiki":
            import wiki
            return self.send(200, wiki.state())
        if path == "/api/dashboard":
            import dash
            f, root = self.workspace_file(query)
            if not f or f.suffix != ".dash":
                return self.send(404, {"error": "That dashboard isn't there any more."})
            try:
                return self.send(200, dash.load(f, root, query.get("since", [""])[0]))
            except (ValueError, OSError) as error:
                return self.send(409, {"error": str(error)[:300]})
        if path == "/mermaid.min.js":  # draws Gizmo's diagrams, kept here so it works offline
            return self.send(200, (WEB / "mermaid.min.js").read_bytes(), "text/javascript; charset=utf-8")
        if path == "/api/file":  # a file Gizmo shows in the conversation: only from its workspace folder
            f, _ = self.workspace_file(query)
            if not f:
                return self.send(404, {"error": "That file isn't there any more."})
            if "text" in query:  # what's in a Word or Excel file, to show it
                import office
                try:
                    return self.send(200, office.read(f).encode(), "text/plain; charset=utf-8")
                except Exception:  # damaged, or locked with a password
                    return self.send(422, {"error": "This file can't be shown here. Save it to open it."})
            return self.send(200, f.read_bytes(), "application/octet-stream")  # never run as a page of Gizmo's own
        if path == "/api/ping":
            return self.send(200, {"ok": True})
        if path == "/api/state":
            return self.send(200, state("refresh" in query))
        if path.startswith("/api/saved/"):
            f = FOLDERS["saved"] / safe(urllib.parse.unquote(path[len("/api/saved/"):]))
            return self.send(200, f.read_bytes(), "text/plain; charset=utf-8") if f.is_file() else self.send(404, {})
        if path == "/api/events":
            return self.events()
        self.send(404, {"error": "not found"})

    def workspace_file(self, query):
        """(the file asked for, the workspace folder), or None for the file when it isn't a file inside that folder."""
        root = Path(load_settings().get("workspace") or HERE / "workspace").expanduser().resolve()
        f = (root / query.get("path", [""])[0]).resolve()
        return (f if root in f.parents and f.is_file() else None), root

    def events(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        q = Queue()
        with lock:
            backlog = list(lines)
            listeners.append(q)
        try:
            for line in ["@@replay"] + backlog:
                self.wfile.write(f"data: {line}\n\n".encode())
            self.wfile.flush()
            while True:
                try:
                    self.wfile.write(f"data: {q.get(timeout=5)}\n\n".encode())  # a closed window shows up on the next write
                except Empty:
                    self.wfile.write(b": still here\n\n")
                self.wfile.flush()
        except OSError:
            pass  # the window closed
        finally:
            with lock:
                listeners.remove(q)
                last = not listeners
            if last:
                threading.Thread(target=quit_if_closed, daemon=True).start()

    def do_POST(self):
        if not self.allowed():
            return self.send(403, {"error": "not allowed"})
        url = urllib.parse.urlparse(self.path)
        path, query = url.path, urllib.parse.parse_qs(url.query)
        if path == "/api/upload":
            return self.upload(query)
        msg = self.body()
        if path == "/api/say":
            have = listing("knowledge")  # files and pictures sent with this message only, up to 15
            files = [n for n in msg.get("files", []) if n in have][:MAX_ATTACHED]
            return self.send(200 if tell({"typed": str(msg.get("text", ""))[:4000], "files": files}) else 409, {})
        if path == "/api/settings":
            old = load_settings().get("model")
            save_settings({k: v for k, v in msg.items() if k in ("input", "output", "model", "speech_speed", "think", "agent", "references",
                                                                   "speak", "listen", "city", "name", "workspace",
                                                                   "apify_token", "firecrawl_key", "tavily_key")})
            def apply():
                restart()
                if old != load_settings().get("model"):
                    unload(old)  # don't keep two models in memory
            threading.Thread(target=apply, daemon=True).start()
            return self.send(200, {})
        if path == "/api/wiki":  # the offline Wikipedia: download, stop, delete
            import wiki
            do = msg.get("do")
            if do == "download":
                where = str(msg.get("folder", "")).strip()
                if msg.get("which") not in wiki.CHOICES or (where and not Path(where).is_absolute()):
                    return self.send(400, {"error": "Give the whole folder address, such as D:\\Wikipedia."})
                if where and Path(where) != wiki.folder():
                    save_settings({"wiki_folder": where})
                if not wiki.download(msg["which"]):
                    return self.send(409, {"error": "There is already a copy, or one is downloading."})
            elif do == "stop":
                wiki.stop()
            elif do == "delete":
                try:
                    wiki.delete()
                except OSError:
                    return self.send(409, {"error": "Gizmo is reading it just now. Try again in a moment."})
            else:
                return self.send(400, {"error": "Unknown action."})
            return self.send(200, wiki.state())
        if path == "/api/restart":
            threading.Thread(target=restart, daemon=True).start()
            return self.send(200, {})
        if path == "/api/save":
            if not save_conversation():
                return self.send(409, {"error": "There is nothing to save yet."})
            return self.send(200, {})
        if path == "/api/answer":  # the user's answer to "may Gizmo use this tool?"
            choice, tid, tool = msg.get("choice"), msg.get("id"), str(msg.get("tool", ""))[:100]
            if choice not in ("once", "always", "deny") or not isinstance(tid, int):
                return self.send(400, {})
            if choice == "always" and tool:
                save_settings({"always_allow": sorted(set(load_settings().get("always_allow", [])) | {tool})})
            return self.send(200 if tell({"answer": {"id": tid, "choice": choice}}) else 409, {})
        if path == "/api/forget-tools":  # ask before every tool again
            save_settings({"always_allow": []})
            threading.Thread(target=restart, daemon=True).start()
            return self.send(200, {})
        if path == "/api/lessons":  # what Gizmo learned, as edited in Settings
            import lessons
            lessons.from_text(str(msg.get("text", ""))[:200_000])
            return self.send(200, {})
        if path == "/api/consolidate":  # merge duplicates, promote recurring lessons, retire harmful ones
            import lessons
            return self.send(200, {"note": lessons.consolidate()})
        if path == "/api/mcp":  # mcp.json, as typed in Settings
            text = str(msg.get("text", ""))
            try:
                servers = json.loads(text or "{}").get("mcpServers", {})
                if not isinstance(servers, dict):
                    raise ValueError('"mcpServers" must be an object')
            except (ValueError, AttributeError) as error:
                return self.send(400, {"error": f"That isn't valid mcp.json: {error}"})
            (HERE / "mcp.json").write_text(text or "{}", encoding="utf-8")
            threading.Thread(target=restart, daemon=True).start()
            return self.send(200, {})
        if path == "/api/pin":
            name = safe(msg.get("name", ""))
            if not (FOLDERS["saved"] / name).exists():
                return self.send(404, {})
            pinned = [n for n in load_settings().get("pinned", []) if n != name] + ([name] if msg.get("pinned") else [])
            save_settings({"pinned": pinned})
            return self.send(200, {"pinned": pinned})
        if path == "/api/fresh":
            restart()
            return self.send(200, {})
        if path == "/api/scene":  # the background picked, for next time
            if msg.get("name") not in backgrounds():
                return self.send(404, {"error": "No such picture."})
            save_settings({"scene": msg["name"]})
            return self.send(200, {})
        if path == "/api/delete-background":  # to the Recycle Bin / Trash, and remembered so updates don't bring it back
            name, names = str(msg.get("name", "")), backgrounds()
            if name not in names or not PHOTO.fullmatch(name + ".jpg"):
                return self.send(404, {"error": "No such picture."})
            if len(names) == 1:
                return self.send(409, {"error": "Keep at least one picture. Add another first."})
            trash(WEB / "bg" / f"{name}.jpg")
            save_settings({"hidden_backgrounds": sorted({*load_settings().get("hidden_backgrounds", []), name})})
            return self.send(200, {"names": backgrounds()})
        if path == "/api/delete":
            kind, name = msg.get("kind"), safe(msg.get("name", ""))
            if kind not in ("saved", "skills", "knowledge") or not (FOLDERS[kind] / name).exists():
                return self.send(404, {})
            trash(FOLDERS[kind] / name)
            if kind == "saved":
                save_settings({"pinned": [n for n in load_settings().get("pinned", []) if n != name]})
            if kind == "knowledge":
                (FOLDERS["knowledge"] / ".read" / f"{name}.txt").unlink(missing_ok=True)
            return self.send(200, {})
        if path == "/api/import-model":
            return self.import_model(safe(msg.get("name", "")).lower(), msg.get("from", "gguf"))
        if path == "/api/quit":
            self.send(200, {})
            threading.Thread(target=quit_all, daemon=True).start()
            return
        self.send(404, {"error": "not found"})

    def upload(self, query):
        """A file the person dropped in, sent in its raw bytes and written in pieces so big models fit."""
        kind = query.get("kind", [""])[0]
        parts = [safe(p) for p in query.get("path", [""])[0].split("/") if p not in ("", ".", "..")]
        if kind not in ("knowledge", "skills", "models", "bg") or not parts or (kind in ("knowledge", "bg") and len(parts) != 1) \
                or (kind == "bg" and not PHOTO.fullmatch(parts[0])):
            return self.send(400, {"error": "bad upload"})
        dest = FOLDERS[kind].joinpath(*parts)
        dest.parent.mkdir(parents=True, exist_ok=True)
        left = int(self.headers.get("Content-Length") or 0)
        with open(dest, "wb") as out:
            while left > 0:
                chunk = self.rfile.read(min(left, 8 << 20))
                if not chunk:
                    break
                out.write(chunk)
                left -= len(chunk)
        if kind == "bg":  # a picture added again comes back to the list
            stem = parts[0][:-4]
            save_settings({"hidden_backgrounds": [n for n in load_settings().get("hidden_backgrounds", []) if n != stem]})
        if kind == "knowledge":  # read a replaced file again
            (FOLDERS["knowledge"] / ".read" / f"{parts[0]}.txt").unlink(missing_ok=True)
        self.send(200, {"name": parts[0]})

    def import_model(self, name, source):
        folder = FOLDERS["models"] / name
        if not name or source not in ("gguf", "FROM .") or not folder.is_dir():
            return self.send(400, {"error": "bad model"})
        if source == "gguf":  # the model (one file, or its numbered pieces in order), then its vision file if any
            pieces = sorted(f.name for f in folder.glob("model*.gguf"))
            if not pieces:
                return self.send(400, {"error": "bad model"})
            source = "\n".join(f"FROM ./{n}" for n in pieces + (["mmproj.gguf"] if (folder / "mmproj.gguf").exists() else []))
        (folder / "Modelfile").write_text(source + "\n", encoding="utf-8")
        ensure_ollama()  # closed, the command below would open its app and wait for that to close
        try:
            result = subprocess.run([ollama_command(), "create", name, "-f", "Modelfile"], cwd=folder, capture_output=True,
                                    text=True, errors="replace", creationflags=HIDDEN)
        except OSError:
            shutil.rmtree(folder, ignore_errors=True)
            return self.send(500, {"error": "Couldn't find Ollama. Install it from ollama.com, then add the model again."})
        for line in (result.stdout + result.stderr).splitlines()[-20:]:
            broadcast(line)
        shutil.rmtree(folder, ignore_errors=True)  # our copy; Ollama keeps its own
        self.send(200 if result.returncode == 0 else 500, {"name": name})


server = None


def unload(model):
    """Free the model's memory in Ollama, like `ollama stop MODEL`."""
    if not model:
        return
    try:
        with urllib.request.urlopen(OLLAMA + "/api/ps", timeout=5) as r:  # only a running model: unloading another loads it
            if model not in {m.get("name") for m in json.load(r).get("models", [])}:
                return
        request = urllib.request.Request(OLLAMA + "/api/generate", json.dumps({"model": model, "keep_alive": 0}).encode(),
                                         {"Content-Type": "application/json"})
        urllib.request.urlopen(request, timeout=10).read()
    except Exception as error:
        print("Could not unload the model:", error)


def quit_if_closed():
    """Closing the last Gizmo window quits Gizmo, unless a window comes back (a reload) within 10 seconds."""
    time.sleep(10)
    with lock:
        if listeners:
            return
    quit_all()


def quit_all():
    stop()
    unload(load_settings().get("model"))
    STATE.unlink(missing_ok=True)
    server.shutdown()


def open_window(url):
    if os.environ.get("GIZMO_NO_WINDOW"):
        return
    # Gizmo's own browser profile: an Edge or Chrome that's already open ignores --start-maximized,
    # but a separate profile always starts a window of its own, which then honours it
    flags = [f"--app={url}", "--start-maximized", f"--user-data-dir={HERE / '.browser'}", "--no-first-run",
             "--no-default-browser-check",
             "--install-autogenerated-theme=6,28,44"]  # a dark title bar: Edge ignores the page's theme-color here
    if os.name == "nt":  # Edge's app mode: a plain window with no tabs or address bar
        for base in (os.environ.get("ProgramFiles(x86)", ""), os.environ.get("ProgramFiles", ""), os.environ.get("LOCALAPPDATA", "")):
            edge = Path(base) / "Microsoft" / "Edge" / "Application" / "msedge.exe"
            if edge.exists():
                subprocess.Popen([str(edge), *flags])
                return
    if sys.platform == "darwin":  # Chrome's or Edge's app mode on a Mac, if either is installed
        for name in ("Google Chrome", "Microsoft Edge"):
            if Path(f"/Applications/{name}.app").exists():
                subprocess.Popen(["open", "-na", name, "--args", *flags])
                return
    webbrowser.open(url)


def already_running():
    try:
        old = json.loads(STATE.read_text())
        request = urllib.request.Request(f"http://127.0.0.1:{old['port']}/api/ping", headers={"X-Gizmo": old["token"]})
        urllib.request.urlopen(request, timeout=2).read()
    except Exception:
        return None
    try:  # opening the app again starts a new conversation, like a first launch
        urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{old['port']}/api/fresh", data=b"{}",
                               headers={"X-Gizmo": old["token"], "Content-Type": "application/json"}), timeout=15).read()
    except Exception as error:
        print("Could not start a new conversation:", error)
    return f"http://127.0.0.1:{old['port']}/?t={old['token']}"


def main():
    global server
    if url := already_running():
        open_window(url)
        return
    server = ThreadingHTTPServer(("127.0.0.1", int(os.environ.get("GIZMO_PORT", 0))), Handler)
    server.daemon_threads = True
    port = server.server_address[1]
    STATE.write_text(json.dumps({"port": port, "token": TOKEN}))
    url = f"http://127.0.0.1:{port}/?t={TOKEN}"
    print("Gizmo is at", url, flush=True)
    threading.Thread(target=lambda: (ensure_ollama(), restart()), daemon=True).start()  # saves last time's chat, starts new
    open_window(url)
    try:
        server.serve_forever()
    finally:
        stop()


if __name__ == "__main__":
    main()
