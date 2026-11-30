"""Read the files the user gives: Word (.docx), PDF, Excel/CSV and plain text.

Everything becomes a Doc: the paragraphs in order, every table as a grid of strings, and, for Word, the comments
written in the margin (journals and co-authors often put the statistical remarks there)."""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field

WORD = (".docx", ".docm", ".dotx")
PDF = (".pdf",)
SHEET = (".xlsx", ".xlsm", ".xls", ".csv", ".tsv")
TEXT = (".txt", ".md", ".rtf")
FILTER = "Manuscript (*.docx *.pdf *.xlsx *.xls *.csv *.txt)"


@dataclass
class Doc:
    path: str = ""
    kind: str = "text"                      # word | pdf | sheet | text
    paragraphs: list = field(default_factory=list)      # [str]
    styles: list = field(default_factory=list)          # paragraph style names (Word), "" otherwise
    tables: list = field(default_factory=list)          # [[[cell, …], …], …]
    comments: list = field(default_factory=list)        # [(author, text, anchored text)]
    frames: dict = field(default_factory=dict)          # sheet name → DataFrame (Excel)

    @property
    def name(self):
        return os.path.basename(self.path)

    @property
    def text(self):
        return "\n".join(self.paragraphs)


def read(path: str) -> Doc:
    ext = os.path.splitext(path)[1].lower()
    if ext in WORD:
        return read_word(path)
    if ext in PDF:
        return read_pdf(path)
    if ext in SHEET:
        return read_sheet(path)
    return read_text(path)


def read_text_any(path_or_text: str) -> str:
    """Comments may come as a file of any supported kind, or as pasted text."""
    if path_or_text and os.path.isfile(path_or_text):
        d = read(path_or_text)
        parts = list(d.paragraphs) + [f"{a}: {t}" if a else t for a, t, _ in d.comments]
        for t in d.tables:
            parts += [" | ".join(c for c in row if c) for row in t]
        return "\n".join(p for p in parts if p.strip())
    return path_or_text or ""


def read_word(path: str) -> Doc:
    from docx import Document
    d = Document(path)
    doc = Doc(path, "word")
    for p in d.paragraphs:
        doc.paragraphs.append(p.text)
        try:
            doc.styles.append(p.style.name if p.style is not None else "")
        except (AttributeError, KeyError):
            doc.styles.append("")
    for t in d.tables:
        grid = []
        for row in t.rows:
            cells = []
            for c in row.cells:
                cells.append(c.text.strip())
            grid.append(cells)
        doc.tables.append(grid)
    try:
        for c in d.comments:
            anchored = ""
            doc.comments.append((c.author or "", c.text.strip(), anchored))
    except Exception:       # noqa: BLE001 — older files or python-docx without comments support
        pass
    return doc


def read_pdf(path: str) -> Doc:
    doc = Doc(path, "pdf")
    lines = []
    try:
        import pdfplumber
    except Exception:        # noqa: BLE001 — fall back to pypdf (text only)
        pdfplumber = None
    if pdfplumber is not None:
        with pdfplumber.open(path) as pdf:
            for page in pdf.pages:
                lines += (page.extract_text() or "").splitlines() + [""]
                for t in page.extract_tables() or []:
                    grid = [[(c or "").replace("\n", " ").strip() for c in row] for row in t]
                    if len(grid) > 1:
                        doc.tables.append(grid)
    else:
        from pypdf import PdfReader
        for page in PdfReader(path).pages:
            lines += (page.extract_text() or "").splitlines() + [""]
    doc.paragraphs = _join_lines(lines)
    doc.styles = [""] * len(doc.paragraphs)
    if not doc.tables:
        doc.tables = _tables_from_lines(lines)
    return doc


def _join_lines(lines):
    """PDF text comes as broken lines: join them back into paragraphs (a short line or a heading ends a paragraph)."""
    out, cur = [], ""
    for ln in lines:
        s = ln.strip()
        if not s:
            if cur:
                out.append(cur); cur = ""
            continue
        heading = len(s) < 60 and not s.endswith((".", ",", ";")) and (s[:1].isupper() or s[:1].isdigit()) and \
            not re.search(r"±|\d\s*[±]", s)
        if heading:
            if cur:
                out.append(cur)
            out.append(s); cur = ""
            continue
        if cur.endswith("-") and not cur.endswith(" -"):
            cur = cur[:-1] + s
        else:
            cur = (cur + " " + s).strip()
        if s.endswith(".") and len(s) < 0.6 * 90:
            out.append(cur); cur = ""
    if cur:
        out.append(cur)
    return out


PM = re.compile(r"-?\d+(?:\.\d+)?\s*(?:±|\+/-|\+-)\s*\d+(?:\.\d+)?")


def _tables_from_lines(lines):
    """Without pdfplumber: rows of a table are lines holding two or more 'mean ± SD' values."""
    grid = []
    for ln in lines:
        vals = PM.findall(ln)
        if len(vals) >= 2:
            label = PM.split(ln)[0].strip(" :|")
            cells = [label] + [m.group(0) + _tail(ln, m.end()) for m in PM.finditer(ln)]
            grid.append(cells)
    return [grid] if len(grid) >= 2 else []


def _tail(s, i):
    m = re.match(r"[*#$@a-e†‡§]*", s[i:].replace(" ", "", 0))
    return m.group(0) if m else ""


def read_sheet(path: str) -> Doc:
    import pandas as pd
    doc = Doc(path, "sheet")
    ext = os.path.splitext(path)[1].lower()
    if ext in (".csv", ".tsv"):
        frames = {"Sheet1": pd.read_csv(path, header=None, sep=None, engine="python", dtype=str)}
    else:
        frames = pd.read_excel(path, sheet_name=None, header=None, dtype=str)
    for name, f in frames.items():
        f = f.fillna("")
        grid = [[str(x).strip() for x in row] for row in f.values.tolist()]
        grid = [r for r in grid if any(r)]
        if grid:
            doc.tables.append(grid)
            for r in grid:          # free text in the sheet (e.g. a methods note) is also searched
                t = " ".join(x for x in r if x and not re.fullmatch(r"[-\d.,±\s*#]+", x))
                if len(t) > 40:
                    doc.paragraphs.append(t)
        doc.frames[name] = f
    doc.styles = [""] * len(doc.paragraphs)
    return doc


def read_text(path: str) -> Doc:
    with open(path, encoding="utf-8", errors="replace") as fh:
        txt = fh.read()
    doc = Doc(path, "text")
    doc.paragraphs = [p.strip() for p in re.split(r"\n\s*\n|\r\n\s*\r\n|\n", txt) if p.strip()]
    doc.styles = [""] * len(doc.paragraphs)
    return doc
