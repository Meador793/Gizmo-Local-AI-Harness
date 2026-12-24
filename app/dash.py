"""Live dashboards. A dashboard is a small .dash file (title, where the data is, which charts); the data stays in its own
file and is read again whenever it changes, so the dashboard follows it. web/dashboard.html draws it."""
import csv
import io
import json
import re
import time
import urllib.parse
from pathlib import Path

MOST_ROWS = 20_000
KINDS = {"bar": "bar", "column": "bar", "line": "line", "trend": "line", "area": "line", "pie": "pie", "donut": "pie", "share": "pie"}


def parse(text, kind=".csv"):
    """(columns, rows of text) from CSV, or from JSON holding a list of records."""
    if kind == ".json":
        data = json.loads(text)
        if isinstance(data, dict):  # {"items": [...]}: use the list inside
            data = next((v for v in data.values() if isinstance(v, list)), [data])
        records = [r for r in data if isinstance(r, dict)]
        columns = list(dict.fromkeys(k for r in records for k in r))
        rows = [[("" if r.get(c) is None else str(r.get(c))) for c in columns] for r in records]
    else:
        first = text.lstrip("\ufeff").split("\n", 1)[0]
        mark = max(",;\t", key=first.count)
        rows = [r for r in csv.reader(io.StringIO(text.lstrip("\ufeff")), delimiter=mark) if any(x.strip() for x in r)]
        columns, rows = ([c.strip() for c in rows[0]], rows[1:]) if rows else ([], [])
        rows = [(r + [""] * len(columns))[:len(columns)] for r in rows]
    if not columns or not rows:
        raise ValueError("there is no table in that data: it needs a first line of column names, then rows")
    return columns, rows


def pick(name, columns):
    """The column meant by a name a model wrote, or an error listing the real ones, so it can try again."""
    want = re.sub(r"\W+", "", name).lower()
    for test in (lambda c: c == want, lambda c: want and (want in c or c in want)):
        for column in columns:
            if test(re.sub(r"\W+", "", column).lower()):
                return column
    raise ValueError(f'there is no column "{name.strip()}"; the columns are: {", ".join(columns)}')


def chart(line, columns):
    """"bar: average Price by Region" or "line: Sales by Date per Product" as the parts of a chart."""
    m = re.match(r"\s*(\w+)(?:\s+chart)?\s*:\s*(.+?)\s+(?:by|over)\s+(.+?)(?:\s+(?:per|for each)\s+(.+))?\s*$", line, re.I)
    if not m or m[1].lower() not in KINDS:
        raise ValueError(f'"{line.strip()}" is not a chart. Write each like "bar: Sales by Region", "line: Sales by Date" or '
                         '"pie: count by Status"')
    value, how = m[2], ""
    if w := re.match(r"(sum|total|average|avg|mean|count|number)\b(?:\s+of)?\s*(.*)$", value, re.I):
        how = {"s": "sum", "t": "sum", "a": "average", "m": "average", "c": "count", "n": "count"}[w[1][0].lower()]
        value = w[2]
    return {"kind": KINDS[m[1].lower()], "how": how, "value": "" if how == "count" else pick(value, columns),
            "by": pick(m[3], columns), **({"per": pick(m[4], columns)} if m[4] else {})}


def stocks(symbols):
    """Today's prices every 5 minutes, from the same free Yahoo feed as get_stocks."""
    import skills
    rows = []
    for symbol in symbols[:6]:
        try:
            r = json.loads(skills.web("https://query1.finance.yahoo.com/v8/finance/chart/"
                                      f"{urllib.parse.quote(symbol)}?range=1d&interval=5m"))["chart"]["result"][0]
            before, name = r["meta"]["chartPreviousClose"], skills.INDEXES.get(symbol, symbol)
            for at, price in zip(r["timestamp"], r["indicators"]["quote"][0]["close"]):
                if price is not None:
                    rows.append([time.strftime("%Y-%m-%dT%H:%M", time.localtime(at)), name, f"{price:.2f}",
                                 f"{(price - before) / before * 100:.2f}"])
        except Exception as error:
            print("Stocks:", symbol, error)
    if not rows:
        raise ValueError("no prices came back just now")
    return ["Time", "Symbol", "Price", "Change %"], rows


def load(file, root, since=""):
    """What the window needs to draw a .dash file, or {"same": True} when nothing changed since that stamp."""
    spec = json.loads(file.read_text(encoding="utf-8"))
    if spec.get("stocks"):
        columns, rows = stocks([str(s) for s in spec["stocks"]])
        stamp, every = str(time.time()), 60
    else:
        data = (root / str(spec.get("data", ""))).resolve()
        if root.resolve() not in data.parents or not data.is_file():  # only the workspace, whatever the file says
            raise ValueError("The dashboard's data file isn't there any more.")
        stamp, every = f"{data.stat().st_mtime_ns}-{file.stat().st_mtime_ns}", 5
        if stamp == since:
            return {"same": True, "stamp": stamp, "every": every}
        columns, rows = parse(data.read_text(encoding="utf-8", errors="replace"), data.suffix.lower())
    return {"title": spec.get("title", ""), "source": spec.get("data") or "Yahoo Finance", "charts": spec.get("charts", []),
            "latest": spec.get("latest"), "columns": columns, "rows": rows[:MOST_ROWS], "total": len(rows), "stamp": stamp, "every": every}
