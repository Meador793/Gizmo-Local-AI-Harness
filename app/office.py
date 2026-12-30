"""Word (.docx) and Excel (.xlsx) files: reading, making and changing them, without Word, Excel or LibreOffice.
Nothing here overwrites a file by itself: skills.py picks a free name first."""
import copy
import csv
import io
import re
from datetime import date, datetime

# formulas that reach outside the workbook. The text may come from a web page, so these stay plain text
REACHES_OUT = re.compile(r"\||\[|https?:|file:|\\\\|\b(WEBSERVICE|FILTERXML|HYPERLINK|IMAGE|RTD|CALL|REGISTER(\.ID)?|EXEC|IMPORT\w*|STOCKHISTORY|CUBE\w*)\s*\(", re.I)


# ---------- reading ----------
def read(path):
    """Word, Excel and PowerPoint files (2007 and newer) as Markdown and CSV."""
    kind = path.suffix.lower()
    if kind in (".xlsx", ".xlsm"):
        return "\n\n".join(f"## Sheet: {name}\n" + _csv(rows) for name, rows in _sheets(path))
    if kind == ".docx":
        import docx
        from docx.table import Table
        parts = []
        for block in docx.Document(str(path)).iter_inner_content():
            if isinstance(block, Table):
                parts.append(_table([[c.text for c in row.cells] for row in block.rows]))
            elif block.text.strip():
                style = (block.style.name if block.style else "") or ""
                level = re.fullmatch(r"Heading (\d)", style)
                parts.append(("#" * int(level[1]) + " " if level else "1. " if style.startswith("List Number") else "- " if style.startswith("List") else "") + block.text.strip())
        return "\n\n".join(parts)
    if kind in (".pptx", ".pptm"):
        import pptx

        def said(shapes):
            for shape in shapes:
                if hasattr(shape, "shapes"):  # a group
                    yield from said(shape.shapes)
                elif getattr(shape, "has_table", False):
                    yield _table([[c.text for c in row.cells] for row in shape.table.rows])
                elif shape.has_text_frame and shape.text_frame.text.strip():
                    yield shape.text_frame.text.strip()
        return "\n\n".join("\n".join([f"## Slide {i}", *said(slide.shapes)]
                                     + ([f"Speaker notes: {slide.notes_slide.notes_text_frame.text}"] if slide.has_notes_slide and slide.notes_slide.notes_text_frame else []))
                           for i, slide in enumerate(pptx.Presentation(str(path)).slides, 1))
    return ""


def _table(rows):
    return "\n".join("| " + " | ".join(" ".join(c.split()) for c in row) + " |" + ("\n|" + "---|" * len(row) if i == 0 else "")
                     for i, row in enumerate(rows))


def _csv(rows):
    out = io.StringIO()
    csv.writer(out, lineterminator="\n").writerows(rows)
    return out.getvalue().rstrip()


def _shown(value):
    if isinstance(value, datetime) and not (value.hour or value.minute or value.second):
        value = value.date()
    return "" if value is None else value


def _sheets(path, formulas=False):
    """(name, rows) of each sheet. A formula shows its result; where no program has worked it out yet, the formula."""
    import openpyxl
    results, written = (openpyxl.load_workbook(path, read_only=True, data_only=d) for d in (True, False))
    try:
        for name in results.sheetnames:
            if not hasattr(results[name], "iter_rows"):
                continue  # a sheet that is only a chart
            rows = []
            # shortcut: the first 20,000 rows of a sheet; far more than a model can take in
            for known, wrote in zip(results[name].iter_rows(values_only=True, max_row=20000), written[name].iter_rows(values_only=True, max_row=20000)):
                rows.append([f"{_shown(k)} [{w}]" if formulas and k is not None and k != w and isinstance(w, str) and w.startswith("=") else _shown(w if k is None else k)
                             for k, w in zip(known, wrote)])
            while rows and not any(v != "" for v in rows[-1]):
                rows.pop()
            yield name, rows
    finally:
        results.close()  # Windows can't replace or delete a file that is still open
        written.close()


def grid(path):
    """The sheets with column letters and row numbers, so cells can be named; a formula goes in brackets after its result."""
    from openpyxl.utils import get_column_letter
    out = []
    for name, rows in _sheets(path, formulas=True):
        if sum(map(len, rows)) <= 1500:  # each cell with its name: small models miscount columns
            out.append(f"## Sheet: {name}\n" + "\n".join(
                " | ".join(f"{get_column_letter(c)}{n}={v}" for c, v in enumerate(row, 1) if v != "") or f"(row {n} is empty)" for n, row in enumerate(rows, 1)))
            continue
        wide = max(map(len, rows), default=0)
        out.append(f"## Sheet: {name}\n" + _csv([["row", *(get_column_letter(i + 1) for i in range(wide))], *([n, *row] for n, row in enumerate(rows, 1))]))
    return "\n\n".join(out)


# ---------- making ----------
def _inline(paragraph, text):
    """Markdown's **bold**, *italics*, `code` and [links](address) inside a line."""
    text = re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+)\)", lambda m: m[1] if m[1] == m[2] else f"{m[1]} ({m[2]})", text)
    for piece in re.split(r"(\*\*.+?\*\*|(?<![\w*])\*[^*\s](?:[^*]*[^*\s])?\*(?![\w*])|`[^`]+`)", text):
        if piece.startswith("**") and len(piece) > 4:
            paragraph.add_run(piece[2:-2]).bold = True
        elif piece[:1] == "*" and len(piece) > 2:
            paragraph.add_run(piece[1:-1]).italic = True
        elif piece[:1] == "`" and len(piece) > 2:
            paragraph.add_run(piece[1:-1]).font.name = "Consolas"
        elif piece:
            paragraph.add_run(piece)


def _styled(doc, *names):
    """The first of these styles the document has: one made elsewhere may lack Word's own."""
    have = {s.name for s in doc.styles}
    return next((n for n in names if n in have), None)


def _add_markdown(doc, text):
    lines, i, numbering = text.replace("\r\n", "\n").split("\n"), 0, None
    while i < len(lines):
        line = lines[i].rstrip()
        i += 1
        if not line.strip():
            continue
        if line.lstrip().startswith("|") and i < len(lines) and re.fullmatch(r"\s*\|?[\s:|-]*-[\s:|-]*", lines[i]):
            rows = [line]
            i += 1
            while i < len(lines) and lines[i].lstrip().startswith("|"):
                rows.append(lines[i])
                i += 1
            cells = [[c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", r.strip().removeprefix("|").removesuffix("|"))] for r in rows]
            table = doc.add_table(len(cells), max(map(len, cells)))
            table.style = _styled(doc, "Table Grid")
            for r, (row, values) in enumerate(zip(table.rows, cells)):
                for cell, value in zip(row.cells, values):
                    _inline(cell.paragraphs[0], re.sub(r"\s*<br\s*/?>\s*", "\n", value))
                    if r == 0:
                        for run in cell.paragraphs[0].runs:
                            run.bold = True
            doc.add_paragraph()
            numbering = None
        elif line.lstrip().startswith("```"):
            code = []
            while i < len(lines) and not lines[i].lstrip().startswith("```"):
                code.append(lines[i])
                i += 1
            i += 1
            doc.add_paragraph().add_run("\n".join(code)).font.name = "Consolas"
        elif m := re.match(r"(#{1,6})\s+(.*)", line):
            level = len(m[1])
            _inline(doc.add_paragraph(style=_styled(doc, f"Heading {level}", "Heading 1")), m[2].strip("# "))
            numbering = None
        elif re.fullmatch(r"\s*([-*_])(\s*\1){2,}\s*", line):
            numbering = None  # a dividing line: the headings already divide it
        elif m := re.match(r"(\s*)([-*+•]|\d+[.)])\s+(.*)", line):
            deep, numbered = len(m[1].expandtabs(4)) >= 2, m[2][0].isdigit()
            name = "List Number" if numbered else "List Bullet"
            p = doc.add_paragraph(style=_styled(doc, name + (" 2" if deep else ""), name))
            _inline(p, ("☐ " if m[3].startswith("[ ] ") else "☑ " if m[3][:4].lower() == "[x] " else "") + re.sub(r"^\[[ xX]\] ", "", m[3]))
            if numbered and not deep:
                numbering = _count(doc, p, numbering)
        else:
            _inline(doc.add_paragraph(), line.strip())
            numbering = None


def _count(doc, paragraph, numbering):
    """Each numbered list starts at 1; Word would carry on from the list before."""
    try:
        style = paragraph.style.element.pPr.numPr.numId.val
        numbers = doc.part.numbering_part.element
        if numbering is None:
            kind = next(n for n in numbers.num_lst if n.numId == style).abstractNumId.val
            fresh = numbers.add_num(kind)
            fresh.add_lvlOverride(ilvl=0).add_startOverride(1)
            numbering = fresh.numId
        paragraph._p.get_or_add_pPr().get_or_add_numPr().get_or_add_numId().val = numbering
    except (AttributeError, StopIteration):
        pass  # a document without Word's own list styles
    return numbering


def make_word(target, text):
    import docx
    doc = docx.Document()
    doc.core_properties.author = doc.core_properties.comments = ""
    _add_markdown(doc, text)
    doc.save(str(target))


def _clean(text):
    """A cell without Markdown's marks: small models put them in tables out of habit."""
    text = str(text).strip()
    return text if text.startswith("=") else re.sub(r"(\*\*|__|`)(.+?)\1", r"\2", text).strip()


def _value(text):
    """(what goes in the cell, its number format or None). Money, percentages and dates become real ones."""
    text = str(text).strip()
    if text.startswith("="):
        return text, None
    if m := re.fullmatch(r"(-|\()?\s*([$€£])?\s*(-)?(\d{1,3}(?:,\d{3})+|\d+)(\.\d+)?\s*(%)?(\))?", text):
        whole = m[4].replace(",", "")
        minus = bool(m[1] or m[3])
        if bool(m[7]) == (m[1] == "(") and len(whole) <= 15 and not (len(whole) > 1 and whole[0] == "0"):  # 00123 is a code, not a number
            number = float(whole + m[5]) if m[5] else int(whole)
            number = -number if minus else number
            decimals = "." + "0" * (len(m[5]) - 1) if m[5] else ""
            if m[6]:
                return number / 100, "0" + decimals + "%"
            comma = "#,##0" if "," in m[4] or m[2] else "0"
            return number, f'"{m[2]}"{comma}{decimals}' if m[2] else comma + decimals if "," in m[4] else None
    if re.fullmatch(r"\d{4}-\d\d-\d\d", text):
        try:
            return date.fromisoformat(text), "yyyy-mm-dd"
        except ValueError:
            pass
    return text, None


def _put(cell, text):
    value, style = _value(text)
    formula = isinstance(value, str) and value.startswith("=")
    cell.value = value if value != "" else None
    if isinstance(value, str) and (value[:1] in "=+-@") and not (formula and not REACHES_OUT.search(value)):
        cell.data_type = "s"  # plain text, not something for Excel to run
        return formula
    if style and (cell.number_format == "General" or style.endswith("%") != cell.number_format.endswith("%") or style.startswith("yyyy")):
        cell.number_format = style
    return False


BLOCKED = " A formula that reaches outside the workbook was kept as plain text, for safety."


def make_excel(target, text):
    """CSV, with a line "## Sheet: Name" before each sheet when there are several."""
    import openpyxl
    from openpyxl.styles import Font
    from openpyxl.utils import get_column_letter
    book, blocked, notes = openpyxl.Workbook(), False, []
    book.remove(book.active)
    pieces = re.split(r"^#+\s*(?:Sheet:?\s*)?(.+?)\s*$", text.strip(), flags=re.M)
    sheets = ([("Sheet1", pieces[0])] if pieces[0].strip() else []) + list(zip(pieces[1::2], pieces[2::2]))
    if not sheets:
        raise ValueError("give the rows as CSV")
    for name, body in sheets:
        body = body.strip("\n")
        if body.lstrip().startswith("|"):  # a Markdown table instead of CSV
            rows = [[c.strip() for c in line.strip().strip("|").split("|")] for line in body.splitlines()
                    if line.lstrip().startswith("|") and not re.fullmatch(r"[\s:|-]+", line)]
        else:
            first = body.split("\n", 1)[0]
            rows = list(csv.reader(io.StringIO(body), delimiter="\t" if "\t" in first and "," not in first else ",", skipinitialspace=True))
        for row in rows[1:]:  # "Total,48" under three columns: the sum belongs in the last one
            if len(row) == 2 < len(rows[0]) and TOTAL.match(_clean(row[0])):
                row[1:1] = [""] * (len(rows[0]) - 2)
        sheet = book.create_sheet(re.sub(r"[\[\]:*?/\\']", " ", name).strip()[:31] or "Sheet")
        for r, row in enumerate(rows, 1):
            for c, value in enumerate(row, 1):
                blocked |= _put(sheet.cell(r, c), _clean(value))
        notes.append(_totals(sheet))
        for line in sheet.iter_rows():
            for cell in line:  # a sum of money shows as money, as it does when typed into Excel
                if cell.data_type == "f" and not re.search(r"\b(COUNT|RANK|MATCH)", cell.value, re.I):
                    used = (sheet[ref].number_format for ref in re.findall(r"(?<![\w!:$.])[A-Z]{1,2}[1-9]\d{0,5}\b(?!\()", cell.value))
                    cell.number_format = next((f for f in used if f[:3] in ('"$"', '"€"', '"£"')), "General")
        if len(rows) > 1:
            for cell in sheet[1]:
                cell.font = Font(name=cell.font.name, size=cell.font.size, bold=True)
            sheet.freeze_panes = "A2"
        for c in range(1, max(map(len, rows), default=0) + 1):
            longest = max((len(row[c - 1]) for row in rows if len(row) >= c and not row[c - 1].startswith("=")), default=0)
            sheet.column_dimensions[get_column_letter(c)].width = min(60, max(10, longest + 2))
    book.save(target)
    return "".join(notes) + (BLOCKED if blocked else "")


TOTAL = re.compile(r"(grand )?totals?\b", re.I)


def _total_row(sheet):
    """The row with the total, 0 without one. A note may stand under it."""
    last = max((c.row for r in sheet.iter_rows() for c in r if c.value is not None), default=0)
    return next((r for r in range(last, max(last - 3, 2), -1) if any(isinstance(c.value, str) and TOTAL.match(c.value) for c in sheet[r])), 0)


def _totals(sheet):
    """A total typed as a number becomes a real sum, so it follows later changes. One that doesn't add up is reported back."""
    from openpyxl.utils import get_column_letter
    last = _total_row(sheet)
    if last < 4:
        return ""
    wrong = []
    # with numbers in one column only, there is nothing else the total could mean
    single = sum(any(type(sheet.cell(r, c).value) in (int, float) for r in range(2, last)) for c in range(1, sheet.max_column + 1)) == 1
    for cell in sheet[last]:
        above = [sheet.cell(r, cell.column).value for r in range(2, last)]
        numbers = [v for v in above if isinstance(v, (int, float))]
        if not isinstance(cell.value, (int, float)) or len(numbers) < 2 or any(isinstance(v, str) and v.startswith("=") for v in above):
            continue
        letter = get_column_letter(cell.column)
        if abs(sum(numbers) - cell.value) < .005:
            cell.value = f"=SUM({letter}2:{letter}{last - 1})"
        elif single:
            wrong.append(f" You wrote {cell.value} as the total, but the numbers add up to {round(sum(numbers), 2)}; that is corrected.")
            cell.value = f"=SUM({letter}2:{letter}{last - 1})"
        else:
            wrong.append(f" Check {cell.coordinate}: it says {cell.value}, but the numbers above it add up to {round(sum(numbers), 2)}.")
    return "".join(wrong)


# ---------- changing Word files ----------
SAME = str.maketrans({"’": "'", "‘": "'", "“": '"', "”": '"', "\u00a0": " ", "–": "-", "—": "-"})  # one character for one


def _plain(line):
    """A line as the model saw it, in Markdown, back to the words in the document."""
    line = re.sub(r"^\s*(#{1,6}|[-*+•]|\d+[.)])\s+", "", line)
    return re.sub(r"\*\*(.+?)\*\*", r"\1", line).strip()


def _pieces(p, tag):
    """The text pieces of this paragraph itself, not of a text box inside it."""
    return [t for t in p.iter(tag("w:t")) if next(t.iterancestors(tag("w:p"))) is p]


def _swap(p, old, new, tag, words=False):
    """Replace old by new in a paragraph wherever it is, keeping each piece's looks. Returns how many times.
    words: only whole words, so "Sam" leaves "Same" alone."""
    pieces, done, at = _pieces(p, tag), 0, 0
    look = re.escape(old.translate(SAME))
    if words:
        look = r"(?<!\w)" * old[:1].isalnum() + look + r"(?!\w)" * old[-1:].isalnum()
    while True:
        whole = "".join(t.text or "" for t in pieces)
        hit = re.compile(look).search(whole.translate(SAME), at)
        if not hit:
            return done
        start = hit.start()
        _cut(p, start, start + len(old), new, tag)
        done, at = done + 1, start + len(new)


def _said(p, tag):
    return " ".join("".join(t.text or "" for t in _pieces(p, tag)).split())


def _lines(text):
    """Markdown as lines: a paragraph is its words, a table row is a tuple of its cells."""
    out = []
    for line in text.strip().split("\n"):
        if not line.strip() or re.fullmatch(r"[\s|:-]+", line):  # empty, or the line under a table's heading
            continue
        cells = re.split(r"(?<!\\)\|", line.strip().strip("|")) if line.strip().startswith("|") else None
        out.append(tuple(_plain(c) for c in cells) if cells else _plain(line))
    return out or [""]


def _change_lines(doc, old, new, tag):
    """Change only what differs between two versions of some lines that follow each other in the document."""
    import difflib
    same = lambda x: tuple(map(same, x)) if isinstance(x, tuple) else " ".join(x.split()).translate(SAME)
    there = []  # (line, element), in order
    for block in doc.element.body.iterchildren(tag("w:p"), tag("w:tbl")):
        for e in [block] if block.tag == tag("w:p") else block.iterchildren(tag("w:tr")):
            line = _said(e, tag) if e.tag == tag("w:p") else tuple(" ".join(filter(None, (_said(p, tag) for p in c.iter(tag("w:p"))))) for c in e.iterchildren(tag("w:tc")))
            if line:
                there.append((same(line), e))
    want = [same(x) for x in old]
    spot = next((k for k in range(len(there)) if [x for x, _ in there[k:k + len(want)]] == want), None)
    if spot is None:
        return _change_loose(doc, there, old, new, same, tag)
    elements, count = [e for _, e in there[spot:spot + len(want)]], 0
    last = elements[0]
    for what, a, b, c, d in difflib.SequenceMatcher(None, want, [same(x) for x in new], autojunk=False).get_opcodes():
        if what == "equal":
            last = elements[b - 1]
            continue
        pairs = min(b - a, d - c)
        for e, line in zip(elements[a:a + pairs], new[c:c + pairs]):
            _write(e, line, tag)
            last, count = e, count + 1
        for line in new[c + pairs:d]:
            fresh = copy.deepcopy(last)
            for extra in list(fresh.iter(tag("w:drawing"), tag("w:sectPr"), tag("w:bookmarkStart"), tag("w:bookmarkEnd"))):
                extra.getparent().remove(extra)
            _write(fresh, line, tag)
            last.addnext(fresh)
            last, count = fresh, count + 1
        for e in elements[a + pairs:b]:
            count += 1
            _drop(e, tag) if e.tag == tag("w:p") else e.getparent().remove(e)
    return count


def _change_loose(doc, there, old, new, same, tag):
    """The same when the lines don't match as a whole, such as a copy that starts in the middle of a paragraph: find each
    changed line by itself. 0 when one of them isn't there."""
    import difflib
    count, last = 0, None

    def find(line):
        if isinstance(line, tuple):
            return next((e for x, e in there if x == same(line)), None)
        return next((e for x, e in there if isinstance(x, str) and same(line) and same(line) in x), None)

    for what, a, b, c, d in difflib.SequenceMatcher(None, [same(x) for x in old], [same(x) for x in new], autojunk=False).get_opcodes():
        if what == "equal":
            last = find(old[b - 1])
            continue
        for i, line in enumerate(old[a:b]):
            e, now = find(line), new[c + i] if c + i < d else None
            if e is None:
                return 0
            if isinstance(line, tuple):
                _write(e, now, tag) if now is not None else e.getparent().remove(e)
            elif isinstance(now, tuple) or not _swap(e, line, now or "", tag):
                return 0
            elif not _said(e, tag):
                _drop(e, tag)
            last, count = e, count + 1
        for line in new[c + b - a:d]:
            if last is None or last.getparent() is None:
                return 0
            fresh = copy.deepcopy(last)
            _write(fresh, line, tag)
            last.addnext(fresh)
            last, count = fresh, count + 1
    return count


def _write(e, line, tag):
    """Put a line's words in a paragraph, or a row's in its cells, keeping their looks."""
    if e.tag == tag("w:p"):
        if isinstance(line, tuple):
            raise ValueError("a table row can only replace or follow a table row")
        places = [(e, line)]
    else:
        cells = list(e.iterchildren(tag("w:tc")))
        if not isinstance(line, tuple) or len(line) != len(cells):
            raise ValueError(f"this table has {len(cells)} columns; give each row that many cells")
        places = [(next(c.iter(tag("w:p"))), words) for c, words in zip(cells, line)]
    for p, words in places:
        was = "".join(t.text or "" for t in _pieces(p, tag))
        if " ".join(was.split()).translate(SAME) == " ".join(words.split()).translate(SAME):
            continue
        if was:
            # only the part that differs, so bold words around it stay bold
            head = len(re.match(r".*?(?=\0)", "".join(x if x == y else "\0" for x, y in zip(was, words)) + "\0", re.S)[0])
            tail = 0
            while tail < min(len(was), len(words)) - head and was[-1 - tail] == words[-1 - tail]:
                tail += 1
            old = was[head:len(was) - tail]
            if old:
                _cut(p, head, len(was) - tail, words[head:len(words) - tail], tag)
            else:
                _cut(p, max(head - 1, 0), max(head, 1), was[max(head - 1, 0):head] + words[head:len(words) - tail] + ("" if head else was[:1]), tag)
        else:
            import docx.text.paragraph
            docx.text.paragraph.Paragraph(p, None).add_run(words)


def _cut(p, start, end, new, tag):
    """Replace the characters from start to end of a paragraph."""
    here, put = 0, False
    for t in _pieces(p, tag):
        text = t.text or ""
        a, b = max(start - here, 0), min(end - here, len(text))
        if a < b:
            t.text = text[:a] + ("" if put else new) + text[b:]
            t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
            put = True
        here += len(text)


def change_word(source, target, old, new):
    import docx
    from docx.oxml.ns import qn
    doc = docx.Document(str(source))
    if not old.strip():
        if not new.strip():
            raise ValueError("give old_text, new_text or both")
        _add_markdown(doc, new)
        doc.save(str(target))
        return "Added it at the end."
    roots = [doc.element.body] + [part._element for s in doc.sections for part in (s.header, s.footer) if not part.is_linked_to_previous]
    paragraphs = [p for root in roots for p in root.iter(qn("w:p"))]
    old_lines, new_lines = _lines(old), _lines(new) if new.strip() else []
    count = 0
    if len(old_lines) > 1 or isinstance(old_lines[0], tuple):
        count = _change_lines(doc, old_lines, new_lines, qn)
    else:
        many = [x for x in new.strip().split("\n") if x.strip()]
        first = _plain(many[0]) if many and (len(many) > 1 or many[0].lstrip()[:1] in "#-*•") else many[0] if many else ""
        for want, words in ((w, whole) for w in dict.fromkeys((old.strip(), old_lines[0])) for whole in (True, False)):
            for p in paragraphs if want else ():
                if hits := _swap(p, want, first, qn, words):
                    count += hits
                    _follow(p, [_plain(x) for x in many[1:]], qn)
                    if not first and not _said(p, qn):
                        _drop(p, qn)
            if count:
                break
    if not count:
        raise ValueError("old_text isn't in the document. Copy the words exactly, from one paragraph or one table cell")
    doc.save(str(target))
    return f"Changed {count} place{'s' if count > 1 else ''}."


def _drop(p, tag):
    """Delete a paragraph, but only empty it where Word needs one (the last in a table cell) or where it holds more than text."""
    parent = p.getparent()
    if parent.tag == tag("w:tc") and len(parent.findall(tag("w:p"))) == 1 or any(True for _ in p.iter(tag("w:drawing"), tag("w:sectPr"))):
        for t in _pieces(p, tag):
            t.text = ""
    else:
        parent.remove(p)


def _follow(p, lines, tag):
    """New paragraphs after this one, looking the same."""
    for line in lines:
        fresh = copy.deepcopy(p)
        for extra in list(fresh.iter(tag("w:drawing"), tag("w:sectPr"), tag("w:bookmarkStart"), tag("w:bookmarkEnd"))):
            extra.getparent().remove(extra)
        for i, t in enumerate(_pieces(fresh, tag)):
            t.text = line if i == 0 else ""
        p.addnext(fresh)
        p = fresh


# ---------- changing Excel files ----------
def _parts(path):
    """How many charts, pictures and such a workbook has: openpyxl can't carry all of them over."""
    import collections
    import zipfile
    with zipfile.ZipFile(path) as z:
        return collections.Counter(m[1] for n in z.namelist() if (m := re.match(r"xl/(charts/chart|media/|pivotTables/|slicers/|diagrams/|ctrlProps/|richData/)", n)))


def _moved(formula, own, sheet, at, by, here):
    """A formula after rows were put in (by=1) or taken out (by=-1) at row `at` of `sheet`. here: the sheet the formula is on."""
    from openpyxl.formula import Tokenizer
    tokens = Tokenizer(formula)

    def row(m):
        n = int(m[3])
        return m[1] + m[2] + str(n + by if n > at or n == at and by > 0 else n)

    for t in tokens.items:
        if t.type != "OPERAND" or t.subtype != "RANGE":
            continue
        place, _, cells = t.value.rpartition("!")
        if (place.strip("'").replace("''", "'") or here) != sheet:
            continue
        ends = cells.split(":")
        match = [re.fullmatch(r"(\$?[A-Za-z]{1,3})?(\$?)(\d+)", e) for e in ends]
        if not all(match):
            continue  # whole columns, or a name
        match = [re.fullmatch(r"(\$?[A-Za-z]{1,3}|)(\$?)(\d+)", e) for e in ends]
        rows = [int(m[3]) for m in match]
        if by < 0 and rows[0] == rows[-1] == at:
            t.value = "#REF!"
            continue
        moved = [row(m) for m in match]
        if len(ends) == 2:
            if by < 0 and rows[1] == at:  # the last row of the range is gone: it ends one higher
                moved[1] = match[1][1] + match[1][2] + str(at - 1)
            if by > 0 and rows[1] == at - 1 and rows[0] < rows[1] and own >= at and here == sheet:  # a row put right above a total counts too
                moved[1] = match[1][1] + match[1][2] + str(at)
        t.value = (place + "!" if place else "") + ":".join(moved)
    return "=" + "".join(t.value for t in tokens.items)


def _shift(book, sheet, at, by):
    from openpyxl.utils import range_boundaries
    trouble = [what for what, there in (
        ("merged cells", any(range_boundaries(str(r))[3] >= at for r in sheet.merged_cells.ranges)), ("a table", bool(sheet.tables)),
        ("a chart or picture", bool(sheet._charts or sheet._images)), ("rules for cells", bool(sheet.data_validations.dataValidation or len(sheet.conditional_formatting))),
        ("named cells", bool(book.defined_names or sheet.defined_names))) if there]
    if trouble:
        raise ValueError(f"rows can't be put in or taken out safely here, because the sheet has {trouble[0]}. Change cells, or add a row at the end")
    formulas = [(s, c) for s in book.worksheets for line in s.iter_rows() for c in line if c.data_type == "f"]
    if any(not isinstance(c.value, str) for _, c in formulas):
        raise ValueError("rows can't be put in or taken out safely here, because of an array formula. Change cells instead")
    for s, c in formulas:
        c.value = _moved(c.value, c.row, sheet.title, at, by, s.title)
    heights = {n: d.height for n, d in sheet.row_dimensions.items() if d.height}
    (sheet.insert_rows if by > 0 else sheet.delete_rows)(at)
    for n in heights:
        sheet.row_dimensions[n].height = None
    for n, height in heights.items():
        if n != at or by > 0:
            sheet.row_dimensions[n + by if n >= at else n].height = height


def _fill(sheet, row, values, like):
    """Put values in a row that looks like another one; a cell left out gets that row's formula."""
    from openpyxl.formula.translate import Translator
    blocked = False
    # "Music, 150" under Category | Item | Cost: a number left under words goes to the next column that holds numbers
    kinds = {c: {type(_value(v)[0]) in (int, float) for r in range(2, sheet.max_row + 1) if r != row and (v := sheet.cell(r, c).value) not in (None, "")
                 and not str(v).startswith("=")} for c in range(1, sheet.max_column + 1)}
    if values and len(values) < sheet.max_column and type(_value(values[-1])[0]) in (int, float) and kinds.get(len(values)) == {False}:
        better = next((c for c in range(len(values) + 1, sheet.max_column + 1) if True in kinds[c]), None)
        if better:
            values = values[:-1] + [""] * (better - len(values)) + values[-1:]
    for c in range(1, max(len(values), sheet.max_column) + 1):
        cell, model = sheet.cell(row, c), sheet.cell(like, c) if like else None
        if type(cell).__name__ == "MergedCell":
            continue
        if model is not None and model.has_style:
            cell._style = copy.copy(model._style)
        given = values[c - 1] if len(values) >= c else ""
        if given.strip():
            blocked |= _put(cell, given)
        elif model is not None and model.data_type == "f" and isinstance(model.value, str) and not re.search(r"\b(SUM|AVERAGE|COUNT|MAX|MIN)\w*\(\$?[A-Z]+\$?\d+:", model.value, re.I):
            cell.value = Translator(model.value, model.coordinate).translate_formula(cell.coordinate)
    return blocked


def _named(sheet, row):
    """A row read back under its column names, so the model sees when a value landed in the wrong one."""
    pairs = [f"{h.value}: {_shown(c.value)}" for h, c in zip(sheet[1], sheet[row]) if h.value is not None and c.value is not None]
    return f" ({', '.join(pairs)[:300]}; if a value is under the wrong name, fix it now)" if pairs and row > 1 else ""


def change_excel(source, target, changes, sheet=""):
    import openpyxl
    from openpyxl.formula.tokenizer import TokenizerError
    before = _parts(source)
    book = openpyxl.load_workbook(source, keep_vba=source.suffix.lower() == ".xlsm")
    if not book.worksheets:
        raise ValueError("this workbook has no sheets that can be read")
    page = next((s for s in book.worksheets if s.title.lower() == sheet.strip().lower()), None) if sheet.strip() else \
        book.active if book.active in book.worksheets else book.worksheets[0]
    if page is None and len(book.worksheets) == 1:
        page = book.worksheets[0]  # a guessed name, and only one it can be
    if page is None:
        raise ValueError(f"there is no sheet called {sheet}; there is {', '.join(s.title for s in book.worksheets)}")
    said, blocked = [], False
    # several changes on one line happen too: "B2 = 4, C2 = 5"
    changes = re.sub(r"[,;]\s*(?=\$?[A-Za-z]{1,3}\$?\d+\s+=\s)|;\s*(?=(?:add|insert|delete|remove) (?:row|sheet))", "\n", str(changes).replace("\\n", "\n"))
    for line in (x.strip() for x in changes.split("\n")):
        line = re.sub(r"^[-*•]\s+", "", line).strip("`")
        if not line:
            continue
        try:
            row = lambda text: [_clean(v) for v in next(csv.reader([text.strip().strip('|')], delimiter="|" if text.count("|") > text.count(",") else ",", skipinitialspace=True), [])]
            if m := re.fullmatch(r"\$?([A-Za-z]{1,3})\$?(\d+)\s*(?:=|:|->|→)\s*(.*)", line):
                cell = page[m[1].upper() + m[2]]
                if type(cell).__name__ == "MergedCell":
                    raise ValueError("that cell is part of a merged one; change its top left cell")
                was, value = cell.value, m[3].strip()
                if isinstance(was, str) and TOTAL.match(was) and value and not TOTAL.match(_clean(value).strip('"')):
                    raise ValueError(f'row {cell.row} is the total. To put something new in the list, write "add row: ..." and it goes above the total')
                blocked |= _put(cell, _clean(value[1:-1] if len(value) > 1 and value[0] == value[-1] == '"' else value))
                name = page.cell(1, cell.column).value if cell.row > 1 else None
                said.append(f"{cell.coordinate}{f' ({name})' if isinstance(name, str) else ''}: {_shown(was) if was is not None else '(empty)'} → {_shown(cell.value) if cell.value is not None else '(empty)'}")
            elif m := re.fullmatch(r"add row\s*[:=]?\s*(.+)", line, re.I):
                last = max((c.row for r in page.iter_rows() for c in r if c.value is not None), default=0)
                at, total = last + 1, _total_row(page)
                if total:
                    try:
                        _shift(book, page, total, 1)  # above the total, where it counts
                        at = total
                    except ValueError:
                        pass
                blocked |= _fill(page, at, row(m[1]), at - 1 if at > 2 else 0)
                said.append(f"new row {at}" + (", above the total" if at == total else "") + _named(page, at))
            elif m := re.fullmatch(r"insert row\s+(\d+)\s*[:=]\s*(.+)", line, re.I):
                at = int(m[1])
                _shift(book, page, at, 1)
                blocked |= _fill(page, at, row(m[2]), at - 1 if at > 2 else at + 1)
                said.append(f"new row {at}" + _named(page, at))
            elif m := re.fullmatch(r"(?:delete|remove) row\s+(\d+)", line, re.I):
                _shift(book, page, int(m[1]), -1)
                said.append(f"row {m[1]} deleted")
            elif m := re.fullmatch(r"add sheet\s*[:=]?\s*(.+)", line, re.I):
                page = book.create_sheet(re.sub(r"[\[\]:*?/\\']", " ", m[1]).strip()[:31])
                said.append(f"new sheet {page.title}")
            else:
                raise ValueError('write one change on each line, such as "B2 = 45", "add row: Nails, 4, $2.50", "insert row 5: Nails, 4", "delete row 7" or "add sheet: March"')
        except TokenizerError as error:
            raise ValueError(f"{line}: {error}") from None
        except ValueError as error:
            raise ValueError(f"{line[:80]}: {error}. Nothing was changed") from None
    if not said:
        raise ValueError("changes is empty")
    if book.calculation:
        book.calculation.fullCalcOnLoad = True  # Excel works every formula out again when it opens the file
    book.save(target)
    lost = before - _parts(target)
    names = {"charts/chart": "charts", "media/": "pictures", "pivotTables/": "pivot tables", "slicers/": "slicers", "diagrams/": "diagrams",
             "ctrlProps/": "buttons", "richData/": "special cells"}
    return (f"On sheet {page.title}: " + "; ".join(said[:30]) + "." + (BLOCKED if blocked else "")
            + (f" WARNING, tell the user: this copy lost {' and '.join(names[k] for k in lost)} that the original still has." if lost else ""))
