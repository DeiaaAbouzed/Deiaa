"""Run a statistics review and write its outputs: the review report, the revised manuscript with tracked changes and
margin comments, and the response letter."""
from __future__ import annotations

import math
import os
import re
from dataclasses import dataclass, field
from datetime import date

from . import audit as AU
from . import comments as CM
from . import extract as EX
from . import reader as RD
from . import recheck as RC
from . import writer as WR
from ..core.result import APP_NAME, APP_VERSION


@dataclass
class Options:
    n: int = 0                   # 0 = as found in the manuscript
    err: str = "auto"            # what the ± in the tables is: auto | SD | SEM
    to_sd: bool = False          # rewrite SEM values as SD in the revised manuscript
    software: list | None = None # override [(name, version, vendor)]
    medstatix: bool = True
    unit: str = "animals"
    control: str = ""
    model: str = ""
    fix_symbols: bool = True     # tracked changes for significance symbols that do not match the numbers
    use_ai: bool = False
    api_key: str = ""
    ai_model: str = ""


@dataclass
class Review:
    doc: RD.Doc
    facts: EX.Facts
    markers: list
    rechecks: list
    issues: list
    plan: WR.Plan
    methods: str
    legend: str
    footnote: str
    software: str
    confirm: list
    points: list = field(default_factory=list)
    comments_text: str = ""
    raw_done: bool = False
    raw_table: object = None
    raw_methods: str = ""
    err: str = "SD"
    options: Options = field(default_factory=Options)
    ai_model: str = ""
    ai_flagged: list = field(default_factory=list)

    @property
    def counts(self):
        c = {"major": 0, "minor": 0, "info": 0}
        for i in self.issues:
            c[i.severity] += 1
        return c


def _raw(path):
    """Re-run the whole analysis on the raw data (one row per animal) with the journal table procedure."""
    from ..core.smartimport import smart_read_excel, smart_read_csv, guess_roles
    from ..analyses.journal import journal_table
    df, _ = (smart_read_csv(path) if path.lower().endswith((".csv", ".tsv", ".txt")) else smart_read_excel(path))
    roles = guess_roles(df)
    if not roles["group"] or not roles["measure"]:
        raise ValueError("The raw data file needs a group column and at least one numeric marker column.")
    res = journal_table(df, roles["measure"], roles["group"][0])
    tab = res.tables[0].content
    facts = next((b.content for b in res.blocks if b.kind == "results"), {}) or {}
    nn = [str(x) for x in tab["n"].tolist()[:-1]]
    try:
        n = int(nn[0]) if len(set(nn)) == 1 else 0
    except ValueError:
        n = 0
    meth = next((b.content for b in res.blocks if b.kind == "methods"), "")
    return {"tests": facts.get("tests", []), "n": n, "k": len(tab) - 1, "control": facts.get("facts", {}).get("control", ""),
            "model": facts.get("facts", {}).get("model", ""), "table": tab, "note": res.tables[0].note, "methods": meth}


def run(manuscript: str, comments: str = "", raw: str = "", opt: Options | None = None, getter=None) -> Review:
    opt = opt or Options()
    doc = RD.read(manuscript)
    F = EX.facts(doc)
    if opt.n:
        F.n = [opt.n] * 3 + F.n
    err = opt.err if opt.err in ("SD", "SEM") else ("SEM" if F.dispersion == "SEM" else "SD")
    markers = EX.markers_from_tables(doc.tables)
    rechecks = [r for r in (RC.recheck(m, F.n_group, err, opt.control, opt.model) for m in markers) if r is not None]
    raw_info = None
    if raw:
        raw_info = _raw(raw)
    k = (raw_info or {}).get("k") or max([len(m.groups) for m in markers] or [0])
    issues = AU.run(doc, F, rechecks, k)
    P = WR.plan_from(F, rechecks, raw_info, opt.unit)
    if opt.software is not None:
        P.software = [s for s in opt.software if s and s[0]]
    P.medstatix = opt.medstatix
    if opt.to_sd:
        P.dispersion = "SD"
    if opt.control:
        P.control = opt.control
    if opt.model:
        P.model = opt.model
    raw_done = raw_info is not None
    R = Review(doc, F, markers, rechecks, issues, P, WR.methods_text(P, raw_done), WR.legend_text(P, "figure"),
               WR.legend_text(P, "table"), WR.software_statement(P, raw_done), WR.to_confirm(P, raw_done),
               raw_done=raw_done, err=err, options=opt)
    if raw_info:
        R.raw_table, R.raw_methods = raw_info["table"], raw_info["methods"]
    text = RD.read_text_any(comments) if comments else ""
    if doc.kind == "word" and doc.comments:           # remarks left in the margin of the manuscript itself
        text = (text + "\n\n" if text else "") + "\n".join(f"- {t}" for _, t, _ in doc.comments if t)
    R.comments_text = text
    R.points = CM.respond(CM.split_points(text), {"plan": P, "methods": R.methods, "legend": R.legend,
                                                  "rechecks": rechecks, "raw_done": raw_done}) if text.strip() else []
    if opt.use_ai:
        from .ai import polish
        polish(R, opt.api_key, opt.ai_model or "claude-opus-5-5")
    return R


# ----------------------------------------------------------------------------- report


def _cell_shade(cell, hex_):
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    tcPr = cell._tc.get_or_add_tcPr()
    sh = OxmlElement("w:shd"); sh.set(qn("w:val"), "clear"); sh.set(qn("w:color"), "auto"); sh.set(qn("w:fill"), hex_)
    tcPr.append(sh)


def _table(doc, header, rows, widths=None, shade=None):
    from docx.shared import Pt, Cm
    t = doc.add_table(rows=1, cols=len(header))
    t.style = "Table Grid"
    for i, h in enumerate(header):
        c = t.rows[0].cells[i]; c.text = ""; r = c.paragraphs[0].add_run(h); r.bold = True; r.font.size = Pt(9)
        _cell_shade(c, "1F3A5F"); r.font.color.rgb = __import__("docx").shared.RGBColor(255, 255, 255)
    for k, row in enumerate(rows):
        cells = t.add_row().cells
        for i, v in enumerate(row):
            cells[i].text = ""
            run = cells[i].paragraphs[0].add_run(str(v)); run.font.size = Pt(9)
            if shade and shade(k, i):
                _cell_shade(cells[i], shade(k, i))
    if widths:
        from docx.oxml.ns import qn
        t.autofit = False
        for i, gc in enumerate(t._tbl.tblGrid.findall(qn("w:gridCol"))):
            gc.set(qn("w:w"), str(int(widths[i] * 567)))
        for row in t.rows:
            for i, w in enumerate(widths):
                row.cells[i].width = Cm(w)
    return t


SEV_FILL = {"major": "F8D7DA", "minor": "FFF3CD", "info": "E2E8F0"}


def save_report(R: Review, path: str) -> str:
    from docx import Document
    from docx.shared import Pt, RGBColor
    doc = Document()
    st = doc.styles["Normal"]; st.font.name = "Calibri"; st.font.size = Pt(10.5)
    from docx.shared import Cm
    for sec in doc.sections:
        sec.left_margin = sec.right_margin = Cm(1.8)
    doc.add_heading("Statistical review", 0)
    p = doc.add_paragraph(); p.add_run(f"Manuscript: {R.doc.name}").bold = True
    doc.add_paragraph(f"Prepared with {APP_NAME} {APP_VERSION} on {date.today():%d %B %Y}."
                      + (f" Replies and the Statistical analysis text were polished with Claude ({R.ai_model}) from the "
                         f"facts below; numbers not in those facts are marked [check: …]." if R.ai_model else ""))
    c = R.counts
    doc.add_heading("1. Summary", 1)
    F = R.facts
    doc.add_paragraph(f"{c['major']} major and {c['minor']} minor problems, and {c['info']} suggestions. "
                      f"{len(R.rechecks)} table markers were re-checked from the reported values"
                      + (", and the analysis was re-run on the raw data" if R.raw_done else "") + ".")
    for lab, v in (("Software", ", ".join(f"{a} {b}".strip() for a, b, _ in F.software) or "not stated"),
                   ("Tests", ", ".join(F.tests) or "not stated"), ("Post hoc", ", ".join(F.posthoc) or "not stated"),
                   ("Dispersion", F.dispersion or "not stated"), ("n per group", str(F.n_group or "not stated")),
                   ("Significance level", F.alpha or "not stated"),
                   ("Statistical analysis section", "found" if F.section else "not found")):
        q = doc.add_paragraph(style="List Bullet"); q.add_run(lab + ": ").bold = True; q.add_run(v)
    doc.add_heading("2. Problems found and corrections", 1)
    rows = [(i + 1, x.severity.capitalize(), x.title, x.evidence or "—", x.why, x.fix, "Yes" if x.fixed else "Authors")
            for i, x in enumerate(R.issues)]
    _table(doc, ["#", "Severity", "Problem", "Found", "Why it matters", "Correction", "Corrected in text"], rows,
           [0.7, 1.4, 3.0, 2.6, 4.0, 4.0, 1.7], shade=lambda k, i: SEV_FILL[R.issues[k].severity] if i == 1 else None)
    doc.add_heading("3. Re-check of the reported tables", 1)
    if not R.rechecks:
        doc.add_paragraph("No table of mean ± SD/SEM values with n was found, so nothing could be re-checked. Give n per "
                          "group in the window, or the raw data file.")
    else:
        doc.add_paragraph(f"Each marker was re-analysed from the reported mean, {R.err} and n (n = {R.facts.n_group or 'from table'}). "
                          "With only these values the parametric procedures can be recomputed exactly: one-way ANOVA with the "
                          "Tukey-Kramer test, or Welch's ANOVA with the Games-Howell test when Bartlett's test or an SD ratio "
                          "above 3 showed unequal variances. A mismatch therefore means either an error in the table or a "
                          "different test (e.g. Dunnett or non-parametric), which must then be stated.")
        for r in R.rechecks:
            doc.add_heading(r.marker, 2)
            doc.add_paragraph(f"{r.test}: {r.stat}, p = {RC.fmt(r.p)}" + (f"; post hoc: {r.posthoc}" if r.posthoc else "")
                              + (f"; Bartlett p = {RC.fmt(r.bartlett_p)}" if r.bartlett_p == r.bartlett_p else "")
                              + f"; largest/smallest SD = {r.sd_ratio:.1f}.")
            rows = []
            for g in r.groups:
                rows.append((g, R.markers and next((m.cells[g].text for m in R.markers if m.name == r.marker and g in m.cells), ""),
                             r.n[g], _msd(r, g, R.markers), RC.fmt(r.pairs.get((g, r.control))) if g != r.control else "—",
                             RC.fmt(r.pairs.get((g, r.model))) if r.model and g != r.model else "—", r.revised.get(g, "")))
            bad = {g for g, *_ in r.mismatches}
            _table(doc, ["Group", "Reported", "n", "Mean ± SD", f"p vs {r.control}", f"p vs {r.model or '—'}", "Corrected symbols"],
                   rows, [3.4, 2.6, 0.9, 2.6, 2.4, 2.4, 3.1], shade=lambda k, i, rows=rows, bad=bad: "F8D7DA" if rows[k][0] in bad and i in (1, 6) else None)
            for n_ in r.notes:
                doc.add_paragraph(n_, style="List Bullet")
    if R.raw_done and R.raw_table is not None:
        doc.add_heading("Re-analysis of the raw data", 2)
        tab = R.raw_table
        _table(doc, [str(c) for c in tab.columns], [[str(v) for v in row] for row in tab.values.tolist()])
        doc.add_paragraph(R.raw_methods)
    doc.add_heading("4. Corrected Statistical analysis section", 1)
    doc.add_paragraph(R.methods)
    if R.confirm:
        doc.add_paragraph().add_run("Before submitting, the authors should:").bold = True
        for x in R.confirm:
            doc.add_paragraph(x, style="List Bullet")
    doc.add_heading("5. Captions", 1)
    for lab, v in (("Figure legend (statistics sentence)", R.legend), ("Table footnote", R.footnote),
                   ("Software statement", R.software)):
        q = doc.add_paragraph(); q.add_run(lab + ". ").bold = True; q.add_run(v)
    if R.points:
        doc.add_heading("6. Response to the reviewers", 1)
        _response_body(doc, R)
    doc.add_heading("How this review was made", 1)
    doc.add_paragraph("The manuscript text was searched for the software, tests, post hoc procedures, assumption checks, "
                      "dispersion measure, n and p-value reporting, and compared with common reviewer requirements (ARRIVE "
                      "2.0, ICMJE/SAMPL guidelines and journal author instructions). Tables were re-analysed from their "
                      "summary statistics. The report cannot see the raw data unless they are given, cannot judge the "
                      "experimental design beyond what is written, and every correction should be read by the authors.")
    doc.save(path)
    return path


def _msd(r, g, markers):
    m = next((m for m in markers if m.name == r.marker and g in m.cells), None)
    dec = 2
    if m is not None:
        md = re.match(r"\s*-?\d+(?:[.,](\d+))?", m.cells[g].text)
        dec = len(md.group(1)) if md and md.group(1) else 0
    return f"{r.mean[g]:.{dec}f} ± {r.sd[g]:.{dec + 1}f}"


def _response_body(doc, R):
    from docx.shared import RGBColor
    who = None
    for i, p in enumerate(R.points, 1):
        if p.reviewer and p.reviewer != who:
            doc.add_heading(p.reviewer, 2); who = p.reviewer
        q = doc.add_paragraph(); q.add_run(f"Comment {i}. ").bold = True
        r = q.add_run(p.text); r.italic = True; r.font.color.rgb = RGBColor(0x33, 0x41, 0x55)
        q = doc.add_paragraph(); q.add_run("Response: ").bold = True; q.add_run(p.response)
        if p.changes and p.statistical:
            doc.add_paragraph(p.changes)


def save_response(R: Review, path: str) -> str:
    from docx import Document
    from docx.shared import Pt
    doc = Document()
    doc.styles["Normal"].font.name = "Calibri"; doc.styles["Normal"].font.size = Pt(11)
    doc.add_heading("Response to the reviewers", 1)
    doc.add_paragraph("Dear Editor,")
    doc.add_paragraph("We thank you and the reviewers for the careful reading of our manuscript. We have revised the "
                      "statistical analysis as requested and answer each comment below; changes are tracked in the revised "
                      "manuscript.")
    _response_body(doc, R)
    doc.add_paragraph("Yours sincerely,\n[Corresponding author, on behalf of all authors]")
    doc.save(path)
    return path


# ----------------------------------------------------------------------------- revised manuscript


def save_revised(R: Review, path: str) -> dict:
    """A copy of the Word manuscript with each correction as a tracked change, and a margin comment for each problem."""
    if R.doc.kind != "word":
        raise ValueError("Tracked changes need a Word (.docx) manuscript. For PDF or Excel, use the report and copy the "
                         "corrected text from it.")
    from docx import Document
    from .track import Tracker, comment
    doc = Document(R.doc.path)
    T = Tracker()
    paras = doc.paragraphs
    stats = {"changes": 0, "comments": 0, "symbols": 0, "p000": 0, "sd": 0}
    # 1. comments for each problem, anchored where the evidence is (or on the Statistical analysis section)
    anchor_default = R.facts.section[0] if R.facts.section else (R.facts.section_head if R.facts.section_head >= 0 else None)
    for x in R.issues:
        idx = (x.where or ([anchor_default] if anchor_default is not None else []))[:1]
        if not idx or idx[0] >= len(paras):
            continue
        txt = f"[{x.severity.upper()}] {x.title}. {x.why} Correction: {x.fix}"
        if comment(doc, paras[idx[0]], txt):
            stats["comments"] += 1
    # 2. p = 0.000 → p < 0.001
    for i, _ in R.facts.p000:
        p = paras[i]
        txt = "".join(r.text for r in p.runs)
        for old in sorted({m.group(0) for m in EX.P000.finditer(txt)}, key=len, reverse=True):
            new = re.sub(r"[=＝]\s*0?\.0+", "< 0.001", old)
            stats["p000"] += T.replace_text(p, old, new)
    # SEM → SD in the text (tables are recalculated below)
    if R.options.to_sd and R.err == "SEM":
        for i, p in enumerate(paras):
            if i in R.facts.section:
                continue
            for old in ("mean ± SEM", "mean ± S.E.M.", "mean ± S.E.M", "Mean ± SEM", "± SEM", "±SEM"):
                if old in "".join(r.text for r in p.runs):
                    n_ = T.replace_text(p, old, old.replace("S.E.M.", "SD").replace("S.E.M", "SD").replace("SEM", "SD"))
                    if n_ and re.match(r"\s*(values|data)\s+are", p.text, re.I):
                        comment(doc, p, "Suggested footnote: " + R.footnote)
                        stats["comments"] += 1
    # 3. the Statistical analysis section
    if R.facts.section:
        first = paras[R.facts.section[0]]
        head = EX.INLINE_STAT_HEAD.match(first.text) if R.facts.section_head == R.facts.section[0] else None
        if head:
            T.replace(first, head.end(), len("".join(r.text for r in first.runs)), R.methods)
        else:
            T.replace_all(first, R.methods)
        for j in R.facts.section[1:]:
            T.replace_all(paras[j], "")
    else:
        after = _methods_end(paras)
        if after is not None:
            h = T.insert_paragraph_after(after, "Statistical analysis", style=_heading_style(doc, paras), bold=True)
            T.insert_paragraph_after(h, R.methods)
    # 4. table cells: corrected symbols, SEM → SD
    tables = doc.tables
    for r, m in ((r, next((m for m in R.markers if m.name == r.marker), None)) for r in R.rechecks):
        if m is None:
            continue
        bad = {g for g, *_ in r.mismatches}
        for g in r.groups:
            c = m.cells[g]
            if not c.pos or c.pos[0] >= len(tables):
                continue
            ti, ri, ci = c.pos
            try:
                cell = tables[ti].rows[ri].cells[ci]
            except IndexError:
                continue
            p = next((q for q in cell.paragraphs if q.text.strip()), None)
            if p is None:
                continue
            new = r.revised.get(g, c.text)
            if R.options.to_sd and R.err == "SEM":
                md = re.search(r"±\s*\d+(?:[.,](\d+))?", c.text)
                dec = len(md.group(1)) if md and md.group(1) else 0
                sdv = c.err * math.sqrt(r.n[g])
                mean_txt = c.text.split("±")[0].strip()
                tail = new[len(re.sub(r"[\s*#$@†‡§a-e,^]*$", "", new)):] if (R.options.fix_symbols and g in bad) else c.marks
                new = f"{mean_txt} ± {sdv:.{dec}f}{tail}"
                stats["sd"] += 1
            elif not (R.options.fix_symbols and g in bad):
                continue
            old = "".join(x.text for x in p.runs)
            if old.strip() == new.strip():
                continue
            i0 = len(old) - len(old.lstrip())
            k = 0
            while k < min(len(old) - i0, len(new)) and old[i0 + k] == new[k]:
                k += 1
            if k < len(old.rstrip()) - i0:          # change whole numbers, not single digits
                while k > 0 and old[i0 + k - 1] not in " ±":
                    k -= 1
            T.replace(p, i0 + k, len(old.rstrip()), new[k:])
            if g in bad:
                stats["symbols"] += 1
                comment(doc, p, f"Recomputed from mean, SD and n ({r.test}, {r.posthoc}): "
                        + "; ".join(f"vs {v}: p = {RC.fmt(pv)}" for gg, v, _, pv in r.mismatches if gg == g)
                        + ". Reject this change if a different test was used, and name that test in the footnote.")
                stats["comments"] += 1
    stats["changes"] = T.count
    doc.save(path)
    return stats


def _methods_end(paras):
    res = next((i for i, p in enumerate(paras) if re.match(r"^\s*(?:\d+\.?\s*)?results?\s*$", p.text, re.I)), None)
    if res:
        j = res - 1
        while j > 0 and not paras[j].text.strip():
            j -= 1
        return paras[j]
    return paras[-1] if paras else None


def _heading_style(doc, paras):
    for p in paras:
        if re.match(r"^\s*(?:\d+(?:\.\d+)*\.?\s*)?(?:animals?|chemicals|drugs|experimental design|study design)\b", p.text, re.I) \
                and len(p.text) < 70:
            return p.style
    return None
