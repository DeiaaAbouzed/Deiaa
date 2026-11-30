"""Word tracked changes (w:del / w:ins) and margin comments, so the authors accept or reject each correction in Word."""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone

from docx.oxml.ns import qn
from docx.oxml import OxmlElement

AUTHOR = "MedStatix Pro"


class Tracker:
    def __init__(self, author=AUTHOR):
        self.author = author
        self.date = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        self.next_id = 9000
        self.count = 0

    def _wrap(self, tag):
        el = OxmlElement(tag)
        el.set(qn("w:id"), str(self.next_id)); self.next_id += 1
        el.set(qn("w:author"), self.author); el.set(qn("w:date"), self.date)
        return el

    @staticmethod
    def _set_text(r, text, deleted=False):
        for t in r.findall(qn("w:t")) + r.findall(qn("w:delText")):
            r.remove(t)
        for tab in r.findall(qn("w:tab")) + r.findall(qn("w:br")):
            r.remove(tab)
        t = OxmlElement("w:delText" if deleted else "w:t")
        t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
        t.text = text
        r.append(t)

    def replace(self, paragraph, start, end, new):
        """Replace characters [start, end) of the paragraph (its direct runs) with new, as a tracked change."""
        runs = paragraph.runs
        pos, last_mid, proto = 0, None, None
        for run in runs:
            t = run.text
            a, b = pos, pos + len(t)
            pos = b
            if b <= start or a >= end or not t:
                continue
            s0, s1 = max(start, a) - a, min(end, b) - a
            r = run._r
            proto = proto if proto is not None else r
            pre, mid, post = t[:s0], t[s0:s1], t[s1:]
            anchor = r
            if pre:
                rp = deepcopy(r); self._set_text(rp, pre); r.addprevious(rp)
            dl = self._wrap("w:del")
            rm = deepcopy(r); self._set_text(rm, mid, deleted=True); dl.append(rm)
            r.addprevious(dl)
            last_mid = dl
            if post:
                rq = deepcopy(r); self._set_text(rq, post); r.addprevious(rq)
            r.getparent().remove(r)
        if proto is None:       # nothing to replace (empty paragraph): append
            ins = self._wrap("w:ins"); r = OxmlElement("w:r"); self._set_text(r, new); ins.append(r)
            paragraph._p.append(ins); self.count += 1
            return
        if new:
            ins = self._wrap("w:ins"); rn = deepcopy(proto); self._set_text(rn, new); ins.append(rn)
            last_mid.addnext(ins)
        self.count += 1

    def replace_text(self, paragraph, old, new, count=0):
        """Replace occurrences of old (exact text) inside the paragraph; returns how many were replaced."""
        done = 0
        while True:
            txt = "".join(r.text for r in paragraph.runs)
            i = txt.find(old)
            if i < 0 or (count and done >= count):
                return done
            self.replace(paragraph, i, i + len(old), new)
            done += 1
            if old in new:
                return done

    def replace_all(self, paragraph, new):
        txt = "".join(r.text for r in paragraph.runs)
        self.replace(paragraph, 0, len(txt), new)

    def insert_paragraph_after(self, paragraph, text, style=None, bold=False):
        """A new paragraph, marked as inserted."""
        from docx.text.paragraph import Paragraph
        p = OxmlElement("w:p")
        paragraph._p.addnext(p)
        para = Paragraph(p, paragraph._parent)
        if style is not None:
            try:
                para.style = style
            except (KeyError, ValueError):
                pass
        ppr = p.get_or_add_pPr()
        rpr = OxmlElement("w:rPr"); rpr.append(self._wrap("w:ins")); ppr.append(rpr)
        ins = self._wrap("w:ins"); r = OxmlElement("w:r")
        if bold:
            rp = OxmlElement("w:rPr"); rp.append(OxmlElement("w:b")); r.append(rp)
        self._set_text(r, text); ins.append(r); p.append(ins)
        self.count += 1
        return para


def comment(doc, paragraph, text, author=AUTHOR):
    runs = [r for r in paragraph.runs if r.text]
    if not runs:
        return False
    try:
        doc.add_comment(runs, text=text, author=author, initials="MSX")
        return True
    except Exception:     # noqa: BLE001 — older python-docx
        return False
