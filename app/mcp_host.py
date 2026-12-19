"""MCP servers from mcp.json, in the same format as Claude Desktop and LM Studio:
{"mcpServers": {"name": {"command": "npx", "args": [...], "env": {...}}, "web": {"url": "https://...", "headers": {...}}}}
Each server runs in its own task on one background event loop; Gizmo calls its tools from ordinary threads."""
import asyncio
import json
import os
import re
import shutil
import threading
import urllib.parse
from contextlib import AsyncExitStack
from pathlib import Path

HERE = Path(__file__).resolve().parent
CONFIG = HERE / "mcp.json"
TOOLS = {}  # Gizmo's name for a tool -> (server, the server's name for it, the tool for Ollama)
STATUS = []  # one line per server, for Settings
_queues = {}  # server -> queue of (tool, arguments, future)
_loop = asyncio.new_event_loop()


def config():
    """The servers in mcp.json, plus Firecrawl (always) and Apify (with an Apify token in Settings)."""
    try:
        servers = json.loads(CONFIG.read_text(encoding="utf-8")).get("mcpServers", {})
    except (OSError, ValueError, AttributeError):
        servers = {}
    servers = servers if isinstance(servers, dict) else {}
    if "firecrawl" not in servers:  # Firecrawl's hosted server, on by default: any page as clean text, search, crawl
        key = _setting("firecrawl_key")  # optional; without one it's free, rate-limited, and only scrape/search/parse
        servers["firecrawl"] = {"url": "https://mcp.firecrawl.dev/v2/mcp",
                                **({"headers": {"Authorization": f"Bearer {key}"}} if key else {})}
    token = _setting("apify_token")
    if token and "apify" not in servers:  # Apify's hosted server: ready-made scrapers for specific platforms
        servers["apify"] = {"url": "https://mcp.apify.com", "headers": {"Authorization": f"Bearer {token}"}}
    return servers


def _setting(key):
    try:
        return json.loads((HERE / "settings.json").read_text(encoding="utf-8")).get(key)
    except (OSError, ValueError):
        return None


def _text(result):
    """A tool result as text for the model."""
    parts = [getattr(c, "text", None) or f"[{getattr(c, 'type', 'content')}]" for c in result.content or []]
    if not parts and result.structured_content is not None:
        parts = [json.dumps(result.structured_content)]
    text = "\n".join(parts) or "Done."
    return ("Error: " + text if result.is_error else text)[:20000]


async def _serve(name, cfg, ready):
    from mcp import Client, StdioServerParameters
    try:
        async with AsyncExitStack() as stack:
            if cfg.get("url"):
                import httpx2
                from skills import TLS
                host = urllib.parse.urlparse(cfg["url"]).hostname or ""
                if not cfg["url"].startswith("https://") and host not in ("localhost", "127.0.0.1", "::1"):
                    raise ValueError("internet MCP servers must use https://, so what Gizmo sends them is encrypted")
                from mcp.client.streamable_http import streamable_http_client
                # the SDK's own timeouts: a client without them gives up on tool calls after 5 seconds
                http = await stack.enter_async_context(httpx2.AsyncClient(
                    headers=cfg.get("headers") or {}, timeout=httpx2.Timeout(30, read=300), verify=TLS))
                target = streamable_http_client(cfg["url"], http_client=http)
            else:
                env = {**os.environ, **{k: str(v) for k, v in (cfg.get("env") or {}).items()}}
                env["PATH"] = str(HERE / "uv") + os.pathsep + env.get("PATH", "")  # Gizmo's own uv and uvx
                command = shutil.which(cfg["command"], path=env["PATH"]) or cfg["command"]  # npx is npx.cmd on Windows
                target = StdioServerParameters(command=command, args=[str(a) for a in cfg.get("args", [])], env=env,
                                               cwd=cfg.get("cwd"))
            client = await stack.enter_async_context(Client(target))
            tools = (await client.list_tools()).tools
            calls = asyncio.Queue()
            ready.set_result((calls, tools))
            while True:
                tool, args, done = await calls.get()
                try:
                    done.set_result(_text(await client.call_tool(tool, args)))
                except Exception as error:
                    done.set_exception(error)
    except Exception as error:  # reported in Settings, not as a crash
        while isinstance(error, BaseExceptionGroup) and error.exceptions:  # the real reason, not "errors in a TaskGroup"
            error = error.exceptions[0]
        if not ready.done():
            ready.set_exception(error if isinstance(error, Exception) else RuntimeError(str(error)))


async def _start(name, cfg):
    ready = _loop.create_future()
    _loop.create_task(_serve(name, cfg, ready))
    return await asyncio.wait_for(ready, 60)


def start():
    """Connect to every server in mcp.json. Returns STATUS."""
    if not _loop.is_running():
        threading.Thread(target=_loop.run_forever, daemon=True).start()
    for name, cfg in config().items():
        try:
            if not isinstance(cfg, dict) or not (cfg.get("command") or cfg.get("url")):
                raise ValueError('needs a "command" or a "url"')
            calls, tools = asyncio.run_coroutine_threadsafe(_start(name, cfg), _loop).result(75)
        except Exception as error:
            STATUS.append({"name": name, "ok": False, "text": f"{type(error).__name__}: {error}"[:300]})
            continue
        _queues[name] = calls
        for t in tools:
            gizmo = re.sub(r"[^A-Za-z0-9_-]", "_", f"{name}__{t.name}")[:64]
            TOOLS[gizmo] = (name, t.name, {"type": "function", "function": {
                "name": gizmo, "description": (t.description or t.name)[:1000],
                "parameters": t.input_schema or {"type": "object", "properties": {}}}})
        STATUS.append({"name": name, "ok": True, "text": f"{len(tools)} tools: " + ", ".join(t.name for t in tools)[:300]})
    return STATUS


def call(gizmo, args):
    """Run an MCP tool and return its result as text."""
    name, tool, _ = TOOLS[gizmo]

    async def ask():
        done = _loop.create_future()
        await _queues[name].put((tool, args or {}, done))
        return await done

    return asyncio.run_coroutine_threadsafe(ask(), _loop).result(300)
