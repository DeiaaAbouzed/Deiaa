"""Statistics review window: give the manuscript (Word, PDF, Excel or text), the journal's comments and, if you have
them, the raw data; get the problems, a re-check of the tables, the corrected Statistical analysis section and
captions, the reply to the reviewers, and a revised Word file with tracked changes."""
from __future__ import annotations

import os

from PySide6.QtCore import QSettings, Qt, QTimer
from PySide6.QtGui import QColor, QGuiApplication
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFileDialog, QFormLayout, QGroupBox, QHBoxLayout, QHeaderView,
                               QLabel, QLineEdit, QMainWindow, QMessageBox, QPlainTextEdit, QPushButton, QScrollArea,
                               QSpinBox, QSplitter, QTableWidget, QTableWidgetItem, QTabWidget, QTextBrowser, QVBoxLayout,
                               QWidget)

from ..core.settings import SETTINGS
from ..review import engine as E
from ..review import extract as EX
from ..review import reader as RD
from ..review.recheck import fmt
from .refman_ui import _busy

SEV = {"major": ("#F8D7DA", "Major", "جوهري"), "minor": ("#FFF3CD", "Minor", "ثانوي"), "info": ("#E2E8F0", "Suggestion", "اقتراح")}


def T(en, ar):
    return ar if SETTINGS.language == "ar" else en


class StatReview(QMainWindow):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(T("Statistics review — MedStatix Pro", "مراجعة الإحصاء — MedStatix Pro"))
        self.qs = QSettings("MedStatix", "MedStatixPro")
        self.R = None
        self.setAcceptDrops(True)
        split = QSplitter(Qt.Horizontal)
        split.addWidget(self._inputs())
        split.addWidget(self._outputs())
        split.setSizes([380, 900])
        self.setCentralWidget(split)
        self.resize(1320, 820)
        if SETTINGS.language == "ar":
            self.setLayoutDirection(Qt.RightToLeft)

    # ------------------------------------------------------------------ inputs
    def _file_row(self, edit, filt, title):
        w = QWidget(); h = QHBoxLayout(w); h.setContentsMargins(0, 0, 0, 0)
        h.addWidget(edit, 1)
        b = QPushButton("…"); b.setFixedWidth(34); h.addWidget(b)
        b.clicked.connect(lambda: self._browse(edit, filt, title))
        return w

    def _browse(self, edit, filt, title):
        p, _ = QFileDialog.getOpenFileName(self, title, self.qs.value("review_dir", "") or "", filt)
        if p:
            edit.setText(p); self.qs.setValue("review_dir", os.path.dirname(p))

    def _inputs(self):
        box = QWidget(); v = QVBoxLayout(box)
        intro = QLabel(T("Give the manuscript and, if you have them, the reviewers' comments and the raw data. The app finds "
                         "the statistical problems, re-checks the tables, writes the corrected Statistical analysis section, "
                         "the captions and the reply to each comment, and a revised Word file with tracked changes.",
                         "ارفع البحث، ومعه تعليقات المحكّمين والبيانات الخام إن وُجدت. يكتشف البرنامج أخطاء الإحصاء، ويعيد "
                         "فحص الجداول، ويكتب فقرة التحليل الإحصائي المصححة والكابشن والرد على كل تعليق، ونسخة Word معدّلة "
                         "بتتبع التغييرات."))
        intro.setWordWrap(True); intro.setStyleSheet("color:#475569")
        v.addWidget(intro)
        g = QGroupBox(T("Files", "الملفات")); f = QFormLayout(g)
        self.ms = QLineEdit(); self.ms.setPlaceholderText(T("Word, PDF, Excel or text", "Word أو PDF أو Excel أو نص"))
        f.addRow(T("Manuscript", "البحث"), self._file_row(self.ms, RD.FILTER, T("Manuscript", "البحث")))
        self.cf = QLineEdit(); self.cf.setPlaceholderText(T("optional", "اختياري"))
        f.addRow(T("Reviewers' comments (file)", "تعليقات المجلة (ملف)"),
                 self._file_row(self.cf, "Comments (*.docx *.pdf *.txt *.eml *.md)", T("Comments", "التعليقات")))
        self.ct = QPlainTextEdit(); self.ct.setPlaceholderText(T("…or paste the comments here (Reviewer 1, 1., 2., …)",
                                                                 "…أو الصق التعليقات هنا (Reviewer 1، ثم 1. و2. …)"))
        self.ct.setMinimumHeight(110)
        f.addRow(self.ct)
        self.raw = QLineEdit(); self.raw.setPlaceholderText(T("optional: one row per animal", "اختياري: صف لكل حيوان"))
        f.addRow(T("Raw data", "البيانات الخام"), self._file_row(self.raw, "Data (*.xlsx *.xls *.csv)", T("Raw data", "البيانات الخام")))
        v.addWidget(g)
        g2 = QGroupBox(T("Options", "الخيارات")); f2 = QFormLayout(g2)
        self.sw = QLineEdit(); self.sw.setPlaceholderText(T("as found (e.g. GraphPad Prism 10.2; SPSS 26)",
                                                            "كما في البحث (مثل GraphPad Prism 10.2; SPSS 26)"))
        f2.addRow(T("Software used", "البرنامج المستخدم"), self.sw)
        self.n = QSpinBox(); self.n.setRange(0, 500); self.n.setSpecialValueText(T("as in the manuscript", "كما في البحث"))
        f2.addRow(T("n per group", "عدد العينة لكل مجموعة"), self.n)
        self.err = QComboBox()
        for k, t in (("auto", T("as stated", "كما ذُكر")), ("SD", "SD"), ("SEM", "SEM")):
            self.err.addItem(t, k)
        f2.addRow(T("The ± in the tables is", "القيمة بعد ± في الجداول"), self.err)
        self.unit = QComboBox(); self.unit.setEditable(True); self.unit.addItems(["animals", "rats", "mice", "rabbits", "patients", "samples"])
        f2.addRow(T("Units", "الوحدات"), self.unit)
        self.to_sd = QCheckBox(T("Convert SEM to SD in the revised file", "تحويل SEM إلى SD في الملف المعدّل")); self.to_sd.setChecked(True)
        self.fix_sym = QCheckBox(T("Correct significance symbols (tracked)", "تصحيح رموز الدلالة (بتتبع التغييرات)")); self.fix_sym.setChecked(True)
        self.msx = QCheckBox(T("Mention MedStatix Pro in the software statement", "ذكر MedStatix Pro في جملة البرامج")); self.msx.setChecked(True)
        for c in (self.to_sd, self.fix_sym, self.msx):
            f2.addRow(c)
        self.mode = QComboBox()
        self.mode.addItem(T("Templates (no internet)", "قوالب (بدون إنترنت)"), "tpl")
        self.mode.addItem(T("Claude polishes the replies (API key)", "Claude يحسّن صياغة الردود (مفتاح API)"), "ai")
        if self.qs.value("review_mode", "tpl") == "ai":
            self.mode.setCurrentIndex(1)
        f2.addRow(T("Writing", "الصياغة"), self.mode)
        self.key = QLineEdit(self.qs.value("anthropic_key", "") or ""); self.key.setEchoMode(QLineEdit.Password)
        self.key.setPlaceholderText("sk-ant-…")
        f2.addRow(T("Anthropic API key", "مفتاح Anthropic API"), self.key)
        v.addWidget(g2)
        self.go = QPushButton("🔍  " + T("Review the statistics", "راجع الإحصاء"))
        self.go.setMinimumHeight(40); self.go.setStyleSheet("font-weight:600")
        self.go.clicked.connect(self.run)
        v.addWidget(self.go)
        v.addStretch(1)
        sc = QScrollArea(); sc.setWidget(box); sc.setWidgetResizable(True); sc.setMinimumWidth(360)
        return sc

    # ------------------------------------------------------------------ outputs
    def _outputs(self):
        w = QWidget(); v = QVBoxLayout(w)
        self.summary = QLabel(T("Results appear here.", "تظهر النتائج هنا.")); self.summary.setWordWrap(True)
        self.summary.setStyleSheet("font-size:13px; padding:4px")
        v.addWidget(self.summary)
        self.tabs = QTabWidget()
        self.issues = QTableWidget(0, 4)
        self.issues.setHorizontalHeaderLabels([T("Severity", "الأهمية"), T("Problem", "المشكلة"), T("Found", "الموجود"),
                                               T("Correction", "التصحيح")])
        hh = self.issues.horizontalHeader(); hh.setSectionResizeMode(QHeaderView.Interactive); hh.setStretchLastSection(True)
        self.issues.setColumnWidth(0, 90); self.issues.setColumnWidth(1, 250); self.issues.setColumnWidth(2, 200)
        self.issues.setWordWrap(True); self.issues.verticalHeader().setVisible(False)
        self.tabs.addTab(self.issues, T("Problems", "المشكلات"))
        self.check = QTextBrowser()
        self.tabs.addTab(self.check, T("Table re-check", "إعادة فحص الجداول"))
        cap = QWidget(); cv = QFormLayout(cap)
        self.e_methods = QPlainTextEdit(); self.e_methods.setMinimumHeight(190)
        self.e_legend = QPlainTextEdit(); self.e_legend.setMaximumHeight(90)
        self.e_foot = QPlainTextEdit(); self.e_foot.setMaximumHeight(90)
        self.e_sw = QPlainTextEdit(); self.e_sw.setMaximumHeight(70)
        self.confirm = QLabel(); self.confirm.setWordWrap(True); self.confirm.setStyleSheet("color:#92400E")
        cv.addRow(T("Statistical analysis", "التحليل الإحصائي"), self.e_methods)
        cv.addRow(T("Figure legend", "كابشن الشكل"), self.e_legend)
        cv.addRow(T("Table footnote", "حاشية الجدول"), self.e_foot)
        cv.addRow(T("Software", "البرامج"), self.e_sw)
        cv.addRow(self.confirm)
        self.tabs.addTab(cap, T("Corrected methods and captions", "طرق الإحصاء والكابشن"))
        self.replies = QTableWidget(0, 3)
        self.replies.setHorizontalHeaderLabels([T("Comment", "التعليق"), T("Response", "الرد"), T("Changes", "التعديل")])
        self.replies.setWordWrap(True); self.replies.verticalHeader().setVisible(False)
        self.replies.setColumnWidth(0, 260); self.replies.setColumnWidth(1, 420); self.replies.horizontalHeader().setStretchLastSection(True)
        self.tabs.addTab(self.replies, T("Reply to reviewers", "الرد على المحكّمين"))
        self.tabs.currentChanged.connect(lambda _: QTimer.singleShot(0, self._fit_rows))
        v.addWidget(self.tabs, 1)
        h = QHBoxLayout()
        self.b_rep = QPushButton("📄  " + T("Save review report…", "حفظ تقرير المراجعة…"))
        self.b_rev = QPushButton("✍  " + T("Save revised manuscript (tracked changes)…", "حفظ البحث المعدّل (تتبع التغييرات)…"))
        self.b_resp = QPushButton("✉  " + T("Save response letter…", "حفظ خطاب الرد…"))
        self.b_copy = QPushButton("📋  " + T("Copy the methods", "نسخ فقرة الإحصاء"))
        for b, fn in ((self.b_rep, self.save_report), (self.b_rev, self.save_revised), (self.b_resp, self.save_response),
                      (self.b_copy, self.copy_methods)):
            b.clicked.connect(fn); b.setEnabled(False); h.addWidget(b)
        v.addLayout(h)
        return w

    # ------------------------------------------------------------------ drag and drop
    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        for u in e.mimeData().urls():
            p = u.toLocalFile()
            low = p.lower()
            if not self.ms.text():
                self.ms.setText(p)
            elif low.endswith((".xlsx", ".xls", ".csv")) and not self.raw.text():
                self.raw.setText(p)
            else:
                self.cf.setText(p)

    # ------------------------------------------------------------------ run
    def options(self) -> E.Options:
        sw = None
        if self.sw.text().strip():
            sw = []
            for part in self.sw.text().split(";"):
                found = EX.find_software(part)
                sw += found or [(part.strip(), "", "")]
        return E.Options(n=self.n.value(), err=self.err.currentData(), to_sd=self.to_sd.isChecked(), software=sw,
                         medstatix=self.msx.isChecked(), unit=self.unit.currentText().strip() or "animals",
                         fix_symbols=self.fix_sym.isChecked(), use_ai=self.mode.currentData() == "ai",
                         api_key=self.key.text().strip(), ai_model=self.qs.value("paper_ai_model", "") or "")

    def run(self):
        ms = self.ms.text().strip()
        if not ms or not os.path.isfile(ms):
            QMessageBox.information(self, "", T("Choose the manuscript file first.", "اختر ملف البحث أولًا.")); return
        comments = self.ct.toPlainText().strip()
        if self.cf.text().strip():
            comments = (RD.read_text_any(self.cf.text().strip()) + "\n\n" + comments).strip()
        opt = self.options()
        self.qs.setValue("review_mode", self.mode.currentData())
        if opt.use_ai:
            if not opt.api_key:
                QMessageBox.information(self, "", T("Enter your Anthropic API key, or choose Templates.",
                                                    "أدخل مفتاح Anthropic API، أو اختر القوالب.")); return
            self.qs.setValue("anthropic_key", opt.api_key)
        try:
            self.R = _busy(self, lambda: E.run(ms, comments, self.raw.text().strip(), opt),
                           T("Reviewing the statistics…", "جارٍ مراجعة الإحصاء…"))
        except Exception as e:        # noqa: BLE001
            QMessageBox.warning(self, "", f"{e}"); return
        self.show_review()

    def show_review(self):
        R = self.R
        c = R.counts
        F = R.facts
        sw = ", ".join(f"{a} {b}".strip() for a, b, _ in F.software) or T("not stated", "غير مذكور")
        self.summary.setText(T(f"<b>{c['major']} major</b> and <b>{c['minor']} minor</b> problems, {c['info']} suggestions. "
                               f"Software: {sw}. Tests: {', '.join(F.tests) or 'not stated'}. n per group: {F.n_group or '?'}. "
                               f"{len(R.rechecks)} table markers re-checked; {len(R.points)} reviewer comments.",
                               f"<b>{c['major']} مشكلات جوهرية</b> و<b>{c['minor']} ثانوية</b> و{c['info']} اقتراحات. "
                               f"البرنامج: {sw}. الاختبارات: {', '.join(F.tests) or 'غير مذكورة'}. العدد لكل مجموعة: "
                               f"{F.n_group or '؟'}. أُعيد فحص {len(R.rechecks)} مؤشرًا في الجداول، و{len(R.points)} تعليقًا."))
        self.issues.setRowCount(len(R.issues))
        for i, x in enumerate(R.issues):
            col, en, ar = SEV[x.severity]
            vals = [T(en, ar), T(x.title, x.title_ar) + ("" if not x.fixed else T("  ✓ corrected", "  ✓ صُحّح")),
                    x.evidence or "—", x.fix + "\n" + x.why]
            for j, v in enumerate(vals):
                it = QTableWidgetItem(v); it.setFlags(it.flags() & ~Qt.ItemIsEditable)
                if j == 0:
                    it.setBackground(QColor(col))
                self.issues.setItem(i, j, it)
        self.issues.resizeRowsToContents()
        h = []
        if not R.rechecks:
            h.append(T("<p>No table of mean ± SD/SEM was found, or n per group is unknown. Set n in the options, or give the "
                       "raw data.</p>", "<p>لم يُعثر على جدول بالمتوسط ± الانحراف، أو أن عدد العينة غير معروف. أدخل العدد في "
                       "الخيارات، أو أضف البيانات الخام.</p>"))
        for r in R.rechecks:
            bad = {g for g, *_ in r.mismatches}
            h.append(f"<h3>{r.marker}</h3><p>{r.test}: {r.stat}, p = {fmt(r.p)}" + (f"; {r.posthoc}" if r.posthoc else "")
                     + "</p><table border=1 cellspacing=0 cellpadding=4><tr><th>Group</th><th>Reported</th><th>n</th>"
                     f"<th>p vs {r.control}</th><th>p vs {r.model or '—'}</th><th>Corrected</th></tr>")
            m = next((m for m in R.markers if m.name == r.marker), None)
            for g in r.groups:
                st = " style='background:#F8D7DA'" if g in bad else ""
                h.append(f"<tr{st}><td>{g}</td><td>{m.cells[g].text if m else ''}</td><td>{r.n[g]}</td>"
                         f"<td>{fmt(r.pairs.get((g, r.control))) if g != r.control else '—'}</td>"
                         f"<td>{fmt(r.pairs.get((g, r.model))) if r.model and g != r.model else '—'}</td>"
                         f"<td>{r.revised.get(g, '')}</td></tr>")
            h.append("</table>" + "".join(f"<p style='color:#92400E'>{n}</p>" for n in r.notes))
        self.check.setHtml("".join(h))
        self.e_methods.setPlainText(R.methods); self.e_legend.setPlainText(R.legend)
        self.e_foot.setPlainText(R.footnote); self.e_sw.setPlainText(R.software)
        self.confirm.setText(("⚠ " + T("Before submitting: ", "قبل الإرسال: ") + " ".join(R.confirm)) if R.confirm else "")
        self.replies.setRowCount(len(R.points))
        for i, p in enumerate(R.points):
            for j, v in enumerate(((p.reviewer + ": " if p.reviewer else "") + p.text, p.response, p.changes)):
                it = QTableWidgetItem(v)
                if j == 0:
                    it.setFlags(it.flags() & ~Qt.ItemIsEditable)
                self.replies.setItem(i, j, it)
        self.replies.resizeRowsToContents()
        for b in (self.b_rep, self.b_resp, self.b_copy):
            b.setEnabled(True)
        self.b_rev.setEnabled(R.doc.kind == "word")
        self.b_resp.setEnabled(bool(R.points))
        self.tabs.setCurrentIndex(0)
        QTimer.singleShot(0, self._fit_rows)

    def _fit_rows(self):
        for t in (self.issues, self.replies):
            t.resizeRowsToContents()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        QTimer.singleShot(0, self._fit_rows)

    def _sync(self):
        R = self.R
        R.methods = self.e_methods.toPlainText().strip(); R.legend = self.e_legend.toPlainText().strip()
        R.footnote = self.e_foot.toPlainText().strip(); R.software = self.e_sw.toPlainText().strip()
        for i, p in enumerate(R.points):
            if self.replies.item(i, 1):
                p.response = self.replies.item(i, 1).text()
            if self.replies.item(i, 2):
                p.changes = self.replies.item(i, 2).text()

    def _target(self, suffix, title):
        base = os.path.splitext(self.R.doc.path)[0]
        p, _ = QFileDialog.getSaveFileName(self, title, base + suffix, "Word (*.docx)")
        return p

    def save_report(self):
        self._sync()
        p = self._target("_statistical_review.docx", T("Save the review report", "حفظ تقرير المراجعة"))
        if p:
            E.save_report(self.R, p); self._done(p)

    def save_response(self):
        self._sync()
        p = self._target("_response_to_reviewers.docx", T("Save the response letter", "حفظ خطاب الرد"))
        if p:
            E.save_response(self.R, p); self._done(p)

    def save_revised(self):
        self._sync()
        p = self._target("_revised_tracked.docx", T("Save the revised manuscript", "حفظ البحث المعدّل"))
        if not p:
            return
        try:
            s = E.save_revised(self.R, p)
        except Exception as e:        # noqa: BLE001
            QMessageBox.warning(self, "", str(e)); return
        self._done(p, T(f"{s['changes']} tracked changes and {s['comments']} comments. In Word: Review → Accept or Reject.",
                        f"{s['changes']} تعديلًا متتبَّعًا و{s['comments']} تعليقًا. في Word: مراجعة ← قبول أو رفض."))

    def _done(self, p, extra=""):
        QMessageBox.information(self, "", T("Saved:\n", "تم الحفظ:\n") + p + ("\n\n" + extra if extra else ""))

    def copy_methods(self):
        QGuiApplication.clipboard().setText(self.e_methods.toPlainText())
