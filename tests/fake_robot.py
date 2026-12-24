"""A stand-in for robot.py: streams a fixed reply, shows a tool card for 'build', reports two MCP servers."""
import json, sys, time
from pathlib import Path
print("Loading: the AI model…", flush=True)
time.sleep(0.2)
print("Robot: Ready. Type a message below.", flush=True)
print("@@mcp " + json.dumps([{"name": "math", "ok": True, "text": "1 tools: add"}, {"name": "broken", "ok": False, "text": "FileNotFoundError"}]), flush=True)
history = []
for line in sys.stdin:
    msg = json.loads(line)
    if "answer" in msg:  # the user's answer to a tool card
        a = msg["answer"]
        print("@@tool " + json.dumps({"id": a["id"], "state": "done" if a["choice"] != "deny" else "denied",
                                      "text": "Saved index.html" if a["choice"] != "deny" else ""}), flush=True)
        for t in ["I built ", "your page."]:
            print("@@tok " + json.dumps(t), flush=True)
        print("@@end", flush=True)
        continue
    if "typed" in msg and msg["typed"] == "save this conversation":  # a command: one line, then done
        print("You:", msg["typed"], flush=True)
        print("Robot: Conversation saved.", flush=True)
        print("@@end", flush=True)
        continue
    if "typed" in msg and msg["typed"] == "give me files":  # one of each kind the window can show
        made = Path("workspace/made")
        made.mkdir(parents=True, exist_ok=True)
        files = {
            "plan.mmd": "flowchart LR\n  A[Wake up] --> B{Coffee?}\n  B -->|yes| C[Work]\n  B -->|no| D[Make coffee]\n  D --> C",
            "bad.mmd": "flowchart LR\n  A[[[ --> ",
            "drawing.svg": '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 100"><circle cx="100" cy="50" r="40" fill="teal"/></svg>',
            "notes.md": "# Notes\nHello",
            # a hostile page: it tries to use Gizmo, read this window, and send something out
            "page.html": """<!DOCTYPE html><html><body><h1>Counter</h1><button onclick="n.textContent=+n.textContent+1">+</button>
<b id=n>0</b><script>window.got={ref:document.referrer,base:document.baseURI,here:location.href,origin:origin};
try{got.parent=parent.document.title}catch(e){got.parent='blocked'}
try{got.store=String(localStorage.length)}catch(e){got.store='blocked'}
fetch(BASE+'/api/ping').then(()=>got.net='reached').catch(()=>got.net='blocked');</script></body></html>""",
        }
        print("You:", msg["typed"], flush=True)
        print("@@tok " + json.dumps("Here they are."), flush=True)
        base = "'http://127.0.0.1:%d'" % json.loads(Path(".server.json").read_text())["port"]
        for name, text in files.items():
            (made / name).write_text(text.replace("BASE", base))
            print("@@file " + json.dumps({"path": f"made/{name}", "size": len(text)}), flush=True)
        print("@@end", flush=True)
        continue
    if "typed" in msg and "build" in msg["typed"]:
        print("You:", msg["typed"], flush=True)
        print("@@tool " + json.dumps({"id": 1, "name": "write_file", "args": {"path": "index.html", "content": "<h1>Hi</h1>"}, "state": "run"}), flush=True)
        print("@@tool " + json.dumps({"id": 1, "state": "ask"}), flush=True)
        continue
    if "typed" in msg:
        print("You:", msg["typed"], flush=True)
        if msg.get("files"):
            print("Files:", json.dumps(msg["files"]), flush=True)
        for t in ["Hi ", "there! ", "I'm Gizmo."]:
            time.sleep(0.15); print("@@tok " + json.dumps(t), flush=True)
        print("Timing: 1.2 s in all. Read 40 new tokens in 0.4 s, wrote 6 at 9.0 a second.", flush=True)
        print("@@end", flush=True)
        history += [{"role": "user", "content": msg["typed"]}, {"role": "assistant", "content": "Hi there! I'm Gizmo."}]
        Path("memory.json").write_text(json.dumps(history))
