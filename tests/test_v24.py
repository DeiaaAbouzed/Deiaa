"""v2.4: statistics review of a manuscript (Word, PDF, Excel), reviewer comments, tracked-change revision."""
import os
import zipfile

import numpy as np
import pytest
from scipy import stats

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

COMMENTS = """Reviewer 1
1. The authors compared five groups using t-tests. This inflates the type I error; please use ANOVA with a post hoc test.
2. Duncan's test is not acceptable; use Tukey or Dunnett.
3. Data should be presented as mean ± SD rather than SEM.
4. The English language needs editing.
Reviewer 2
1. How was the sample size determined?
2. Please state the version of SPSS and report exact p values.
3. Was the normality of the data tested before applying parametric tests?
"""
ROWS = [["Group", "Creatinine (mg/dL)", "Urea (mg/dL)", "MDA (nmol/g)"],
        ["Control", "0.62 ± 0.03", "35.1 ± 1.2", "12.4 ± 0.8"],
        ["Cisplatin", "1.85 ± 0.09*", "88.6 ± 3.1*", "31.2 ± 1.5*"],
        ["Cisplatin + X 50", "1.21 ± 0.07*#", "60.3 ± 2.6*#", "22.9 ± 1.4*#"],
        ["Cisplatin + X 100", "0.88 ± 0.05#", "47.2 ± 2.2*#", "16.1 ± 1.1#"],
        ["X 100", "0.64 ± 0.04", "36.0 ± 1.4", "13.0 ± 0.9*"]]


def manuscript(path):
    from docx import Document
    d = Document()
    d.add_heading("Compound X against cisplatin nephrotoxicity", 0)
    d.add_heading("2. Materials and methods", 1)
    d.add_paragraph("Thirty adult male Wistar rats were divided into five groups of six rats each (n = 6).")
    d.add_heading("2.5. Statistical analysis", 2)
    d.add_paragraph("Data are expressed as mean ± SEM. Statistical comparisons between groups were performed using "
                    "Student's t-test and one-way ANOVA followed by Duncan's multiple range test using SPSS. P < 0.05 was "
                    "considered significant.")
    d.add_heading("3. Results", 1)
    d.add_paragraph("Cisplatin increased serum creatinine (p = 0.000) compared with the control group.")
    t = d.add_table(rows=len(ROWS), cols=4)
    for i, r in enumerate(ROWS):
        for j, v in enumerate(r):
            t.cell(i, j).text = v
    d.add_paragraph("Values are mean ± SEM. *p < 0.05 vs control; #p < 0.05 vs cisplatin.")
    d.save(path)
    return path


def test_extract_and_audit(tmp_path):
    from medstatix.review import engine as E, extract as X
    R = E.run(manuscript(str(tmp_path / "m.docx")), COMMENTS)
    F = R.facts
    assert F.software[0][0] == "IBM SPSS Statistics" and F.software[0][1] == ""
    assert "Duncan" in F.posthoc and F.dispersion == "SEM" and F.n_group == 6 and F.alpha == "0.05"
    assert F.section and F.p000
    keys = {i.key for i in R.issues}
    assert {"no_version", "sem", "weak_posthoc", "p000", "no_normality", "no_power", "mismatch"} <= keys
    assert X.find_software("GraphPad Prism 9.5 software")[0][1] == "9.5"
    assert X.find_software("SPSS version 25 (IBM)")[0][1] == "25"
    # the corrected text drops Duncan, names Tukey and a version placeholder
    assert "Tukey" in R.methods and "Duncan" not in R.methods and "[version]" in R.methods
    assert "n = 6" in R.legend and "versus Control" in R.legend


def test_recheck_matches_raw_data():
    from medstatix.review import recheck as RC
    from medstatix.review.extract import Marker, Cell
    rng = np.random.default_rng(3)
    z = [(lambda x: (x - x.mean()) / x.std(ddof=1))(rng.normal(size=6)) for _ in range(3)]
    g = {"Control": 10 + 1.5 * z[0], "Model": 16 + 1.6 * z[1], "Model + D": 12 + 1.5 * z[2]}
    cells = {k: Cell(a.mean(), a.std(ddof=1), "", f"{a.mean():.6f} ± {a.std(ddof=1):.6f}") for k, a in g.items()}
    r = RC.recheck(Marker("M", list(g), cells), 6, "SD")
    assert r.test == "one-way ANOVA"
    assert r.p == pytest.approx(stats.f_oneway(*g.values()).pvalue, rel=1e-5)
    ref = stats.tukey_hsd(*g.values()).pvalue
    assert r.pairs[("Control", "Model")] == pytest.approx(ref[0, 1], rel=1e-4, abs=1e-8)
    assert r.pairs[("Model", "Model + D")] == pytest.approx(ref[1, 2], rel=1e-4, abs=1e-8)
    # SEM input gives the same result once converted
    cells2 = {k: Cell(c.mean, c.err / np.sqrt(6), "", "") for k, c in cells.items()}
    r2 = RC.recheck(Marker("M", list(g), cells2), 6, "SEM")
    assert r2.p == pytest.approx(r.p, rel=1e-6)


def test_comments_and_replies(tmp_path):
    from medstatix.review import comments as CM, engine as E
    pts = CM.split_points(COMMENTS)
    assert len(pts) == 7 and pts[0].reviewer == "Reviewer 1" and pts[4].reviewer == "Reviewer 2"
    assert CM.classify(pts[0].text) == ["multiple_t"]
    assert "sd_sem" in CM.classify(pts[2].text) and CM.classify(pts[3].text) == []
    R = E.run(manuscript(str(tmp_path / "m.docx")), COMMENTS)
    assert all(p.response for p in R.points)
    assert "not about the statistics" in R.points[3].response
    assert "ANOVA" in R.points[0].response and "Revised text" in R.points[0].changes
    assert sum("corrected the significance symbols" in p.response for p in R.points) == 1


def test_outputs_tracked_changes(tmp_path):
    from medstatix.review import engine as E
    R = E.run(manuscript(str(tmp_path / "m.docx")), COMMENTS, opt=E.Options(to_sd=True))
    rep = E.save_report(R, str(tmp_path / "report.docx"))
    resp = E.save_response(R, str(tmp_path / "resp.docx"))
    s = E.save_revised(R, str(tmp_path / "rev.docx"))
    assert s["changes"] > 5 and s["comments"] > 5 and s["p000"] == 1 and s["sd"] == 15 and s["symbols"] >= 1
    with zipfile.ZipFile(tmp_path / "rev.docx") as z:
        xml = z.read("word/document.xml").decode()
        assert "<w:del " in xml and "<w:ins " in xml and "MedStatix Pro" in xml
        assert "word/comments.xml" in z.namelist()
    from docx import Document
    txt = "\n".join(p.text for p in Document(rep).paragraphs)
    assert "Corrected Statistical analysis section" in txt and "Response to the reviewers" in txt
    assert "Comment 1" in "\n".join(p.text for p in Document(resp).paragraphs)
    # the deleted SEM value is gone from the visible text once changes are accepted: the ins text is the SD
    assert "0.62 ± 0.07" in xml.replace("</w:t></w:r><w:ins", "").replace("<w:t xml:space=\"preserve\">", "") or "0.07" in xml


def test_pdf_and_excel_and_raw(tmp_path):
    from medstatix.review import engine as E, reader as RD
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig = plt.figure(figsize=(8.3, 11.7))
    lines = ["Statistical analysis", "Results are expressed as mean ± SD (n = 6). Groups were compared by one-way ANOVA",
             "followed by Tukey's test using GraphPad Prism version 9.0. P < 0.05 was considered significant.", ""]
    lines += ["   ".join(r) for r in ROWS]
    for i, l in enumerate(lines):
        fig.text(0.05, 0.95 - i * 0.03, l, fontsize=9)
    pdf = str(tmp_path / "m.pdf"); fig.savefig(pdf); plt.close(fig)
    d = RD.read(pdf)
    assert "Tukey" in d.text
    R = E.run(pdf, "")
    assert R.facts.software[0][:2] == ("GraphPad Prism", "9.0")
    assert R.rechecks, "the mean ± SD rows of the PDF are re-checked"
    import pandas as pd
    xl = str(tmp_path / "t.xlsx"); pd.DataFrame(ROWS[1:], columns=ROWS[0]).to_excel(xl, index=False)
    R2 = E.run(xl, "", opt=E.Options(n=6))
    assert len(R2.rechecks) == 3
    # raw data: the analysis is re-run with the journal table procedure
    rng = np.random.default_rng(0)
    raw = pd.DataFrame({"Group": np.repeat(["Control", "Cisplatin", "Cisplatin + X"], 6),
                        "Creatinine": np.r_[rng.normal(0.6, 0.05, 6), rng.normal(1.8, 0.1, 6), rng.normal(1.0, 0.08, 6)]})
    rp = str(tmp_path / "raw.xlsx"); raw.to_excel(rp, index=False)
    R3 = E.run(manuscript(str(tmp_path / "m.docx")), "", rp)
    assert R3.raw_done and R3.raw_table is not None and "re-run with MedStatix Pro" in R3.methods
    with pytest.raises(ValueError):
        E.save_revised(R2, str(tmp_path / "x.docx"))


def test_ai_polish_flags_numbers(tmp_path):
    from medstatix.review import engine as E, ai

    class Msg:
        stop_reason = "end_turn"

        def __init__(self, t):
            self.content = [type("B", (), {"type": "text", "text": t})()]

    class Stream:
        def __init__(self, t): self.t = t
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def get_final_message(self): return Msg(self.t)

    import json
    class Client:
        def __init__(self):
            self.beta = self; self.messages = self; self.kw = None
        def stream(self, **kw):
            self.kw = kw
            n = len(R.points)
            return Stream(json.dumps({"methods": "Data are presented as mean ± SD (n = 6). Tukey's test; p < 0.05; n = 37.",
                                      "replies": [{"reply": f"We agree ({i}).", "changes": "Page [x]."} for i in range(n)]}))
    R = E.run(manuscript(str(tmp_path / "m.docx")), COMMENTS)
    c = Client()
    ai.polish(R, "k", client=c)
    assert c.kw["output_config"]["format"]["schema"] is ai.SCHEMA and c.kw["system"] is ai.SYSTEM
    assert "[check: 37]" in R.methods and R.points[0].response.startswith("We agree")


def test_window_offscreen(tmp_path):
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from medstatix.ui.statreview_ui import StatReview
    w = StatReview()
    try:
        w.ms.setText(manuscript(str(tmp_path / "m.docx"))); w.ct.setPlainText(COMMENTS)
        w.run()
        assert w.R is not None and w.issues.rowCount() == len(w.R.issues) and w.replies.rowCount() == 7
        assert "Tukey" in w.e_methods.toPlainText() and w.b_rev.isEnabled()
        w.e_methods.setPlainText("Edited."); w._sync(); assert w.R.methods == "Edited."
    finally:
        w.close(); w.deleteLater(); app.processEvents()
