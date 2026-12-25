"""Run all of Gizmo's tests with one command:   python tests/run_tests.py

1. The core tests (test_gizmo.py): plain Python, nothing to install beyond what Gizmo uses.
2. The screen test (ui_test.mjs), when Node.js and Playwright are installed (once, in the tests folder:
   npm install  then  npx playwright install chromium). Without them it is skipped, and says so.
If anything fails, copy the output into your AI chat so it can fix it.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

TESTS = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS))


def core():
    suite = unittest.defaultTestLoader.discover(str(TESTS), pattern="test_*.py")
    return unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful()


def screen():
    node = shutil.which("node")
    if not node or not (TESTS / "node_modules" / "playwright").exists():
        print("\nScreen test skipped: run 'npm install' and 'npx playwright install chromium' in the tests folder once.")
        return True
    import test_gizmo
    work = Path(tempfile.mkdtemp(prefix="gizmo-screen-"))
    app, log = work / "app", work / "ollama_posts.log"
    shutil.copytree(TESTS.parent / "app", app, ignore=test_gizmo.SKIP)
    (app / "settings.json").write_text(json.dumps({"name": "Gizmo", "city": "Chicago, Illinois", "model": "qwen3.5:4b-q4_K_M"}))
    (app / "memory.json").write_text(json.dumps([{"role": "user", "content": "what did we say before"},
                                                 {"role": "assistant", "content": "Hi"}]))
    port = test_gizmo.free_port()
    ollama = subprocess.Popen([sys.executable, str(TESTS / "fake_ollama.py"), str(port), str(log)])
    test_gizmo.make_wiki(work / "wikipedia_en_simple_all_nopic_2026-06.zim")  # the screen test puts it in place
    env = dict(os.environ, GIZMO_NO_WINDOW="1", GIZMO_WIKI=str(work / "wiki"), GIZMO_OLLAMA=f"http://127.0.0.1:{port}",
               GIZMO_ROBOT=f'"{sys.executable}" -u "{TESTS / "fake_robot.py"}"')
    server = subprocess.Popen([sys.executable, "server.py"], cwd=app, env=env)
    try:
        for _ in range(100):
            if (app / ".server.json").exists():
                break
            time.sleep(0.1)
        result = subprocess.run([node, str(TESTS / "ui_test.mjs")], cwd=TESTS, timeout=300,
                                env=dict(os.environ, GIZMO_TEST_APP=str(app), GIZMO_TEST_LOG=str(log)))
        return result.returncode == 0
    finally:
        for p in (server, ollama):
            p.kill()
            p.wait()
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    ok = core() and screen()
    print("\nALL TESTS PASSED" if ok else "\nSOME TESTS FAILED: copy the output above into your AI chat.")
    sys.exit(0 if ok else 1)
