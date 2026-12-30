"""Research-image studio: enhance any figure of the paper (photographs, blots/gels, graphs, scans, fluorescence) and
export it at the size and dpi the journal asks for. Global, logged operations only (imaging.general)."""
from __future__ import annotations

import os

import numpy as np
from PySide6.QtCore import Qt, QTimer, QSize, QSettings
from PySide6.QtGui import QPixmap, QIcon
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QFormLayout, QGroupBox,
                               QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QListView, QMessageBox, QTabWidget, QInputDialog, QPushButton, QScrollArea, QSlider,
                               QSplitter, QVBoxLayout, QWidget)

from ..core.settings import SETTINGS
from ..imaging import general as GN
from ..imaging import enhance as EN
from .histology import np_to_qimage

PREVIEW_SIDE = 1200


def T(en, ar):
    return ar if SETTINGS.language == "ar" else en


def _small(img, side=PREVIEW_SIDE):
    s = min(1.0, side / max(img.shape[:2]))
    if s >= 1:
        return img
    from PIL import Image
    return np.asarray(Image.fromarray(img).resize((round(img.shape[1] * s), round(img.shape[0] * s)), Image.LANCZOS))


class FigureStudio(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.paths, self.images = [], {}
        self.cur = None            # path
        self.preview_in = self.preview_out = None
        self.log = None
        self._timer = QTimer(self); self._timer.setSingleShot(True); self._timer.timeout.connect(self._update)
        root = QHBoxLayout(self)
        split = QSplitter(Qt.Horizontal); root.addWidget(split)
        # ---- left: list
        left = QWidget(); ll = QVBoxLayout(left)
        b = QPushButton("📂 " + T("Open images…", "فتح صور…")); b.setObjectName("primary"); b.clicked.connect(self.open); ll.addWidget(b)
        self.list = QListWidget(); self.list.currentRowChanged.connect(self._select); ll.addWidget(self.list, 1)
        hint = QLabel(T("For photographs, blots and gels, graphs, scans and fluorescence images. Histology and IHC slides "
                        "have their own studio.", "للصور الفوتوغرافية والبلوت والجل والرسوم البيانية والصفحات الممسوحة "
                        "وصور الفلورسنت. شرائح الهستو والمناعية لها قسمها الخاص."))
        hint.setWordWrap(True); hint.setObjectName("hint"); ll.addWidget(hint)
        split.addWidget(left)
        # ---- centre: before/after
        mid = QWidget(); ml = QVBoxLayout(mid)
        mid.setLayoutDirection(Qt.LeftToRight)       # before is always on the left of the comparison
        self.view = QLabel(T("Open an image to begin.", "افتح صورة للبدء.")); self.view.setAlignment(Qt.AlignCenter)
        self.view.setMinimumSize(500, 400); self.view.setStyleSheet("background:#1E2330; color:#C9D1E0;")
        ml.addWidget(self.view, 1)
        r = QHBoxLayout()
        self.cmp = QComboBox()
        for k, en, ar in [("split", "Before | after slider", "قبل | بعد بالمنزلق"), ("side", "Side by side", "جنبًا إلى جنب"),
                          ("after", "Result only", "النتيجة فقط"), ("before", "Original only", "الأصل فقط")]:
            self.cmp.addItem(T(en, ar), k)
        self.cmp.currentIndexChanged.connect(self._show); r.addWidget(self.cmp)
        r.addWidget(QLabel(T("Before", "قبل")))
        self.split = QSlider(Qt.Horizontal); self.split.setRange(0, 100); self.split.setValue(50)
        self.split.valueChanged.connect(self._show); r.addWidget(self.split, 1); r.addWidget(QLabel(T("After", "بعد")))
        ml.addLayout(r)
        self.qual = QLabel(""); self.qual.setTextFormat(Qt.RichText); ml.addWidget(self.qual)
        split.addWidget(mid)
        # ---- right: controls
        panel = QWidget(); pl = QVBoxLayout(panel)
        g = QGroupBox(T("1 · Image type and automatic enhancement", "١ · نوع الصورة والتحسين التلقائي")); f = QFormLayout(g)
        self.kind = QComboBox(); self.kind.addItem(T("Detect automatically", "تحديد تلقائي"), "auto")
        for k, (en, ar) in GN.KINDS.items():
            self.kind.addItem(T(en, ar), k)
        self.kind.currentIndexChanged.connect(lambda *_: (self._thumbs(), self._changed())); f.addRow(T("Type", "النوع"), self.kind)
        self.kind_note = QLabel(""); self.kind_note.setWordWrap(True); self.kind_note.setObjectName("hint")
        self.kind_note.setMinimumHeight(self.kind_note.fontMetrics().height() * 3); f.addRow(self.kind_note)
        hint = QLabel(T("Pick an automatic look (⭐ = best measured result for this image):", "اختر شكلًا تلقائيًا (⭐ = أفضل نتيجة مقاسة لهذه الصورة):"))
        hint.setWordWrap(True); f.addRow(hint)
        self.modes = QListWidget(); self.modes.setViewMode(QListView.IconMode); self.modes.setIconSize(QSize(104, 78))
        self.modes.setResizeMode(QListView.Adjust); self.modes.setMovement(QListView.Static); self.modes.setSpacing(4)
        self.modes.setWordWrap(True); self.modes.setGridSize(QSize(118, 118)); self.modes.setMinimumHeight(250)
        self.modes.currentRowChanged.connect(lambda *_: self._changed()); f.addRow(self.modes)
        self.mode_keys = []
        self.strength = QSlider(Qt.Horizontal); self.strength.setRange(0, 150); self.strength.setValue(100)
        self.strength_lbl = QLabel("100%")
        self.strength.valueChanged.connect(lambda v: (self.strength_lbl.setText(f"{v}%"), self._changed()))
        rs_ = QHBoxLayout(); rs_.addWidget(self.strength, 1); rs_.addWidget(self.strength_lbl)
        f.addRow(T("Strength", "قوة التحسين"), rs_)
        pl.addWidget(g)
        g = QGroupBox(T("2 · Manual adjustments (whole image)", "٢ · تعديلات يدوية (للصورة كلها)")); gl = QVBoxLayout(g)
        self.tabs = QTabWidget(); gl.addWidget(self.tabs)
        self.sl, self.sl_lbl = {}, {}
        tabs = [
            (T("Light", "الإضاءة"), [("exposure", "Exposure", "التعريض", -100, 100, 0), ("contrast", "Contrast", "التباين", 60, 150, 100),
                                     ("brightness", "Brightness", "السطوع", -25, 25, 0),
                                     ("shadows", "Shadows (lift)", "الظلال (تفتيح)", 0, 100, 0), ("highlights", "Highlights (recover)", "الإضاءات العالية (استرجاع)", 0, 100, 0),
                                     ("midtones", "Mid-tones", "الدرجات المتوسطة", -100, 100, 0), ("blacks", "Deeper blacks", "تعميق الأسود", 0, 100, 0),
                                     ("whites", "Brighter whites", "تفتيح الأبيض", 0, 100, 0)]),
            (T("Clarity", "الوضوح"), [("clarity", "Clarity", "الوضوح", 0, 100, 0), ("clahe", "Local contrast (CLAHE)", "تباين موضعي (CLAHE)", 0, 60, 0),
                                      ("dehaze", "Remove haze", "إزالة الضباب", 0, 100, 0), ("even", "Even out lighting", "توحيد الإضاءة", 0, 100, 0)]),
            (T("Colour", "الألوان"), [("temperature", "Temperature (cool ↔ warm)", "الحرارة (بارد ↔ دافئ)", -100, 100, 0),
                                      ("tint", "Tint (green ↔ magenta)", "الصبغة (أخضر ↔ أرجواني)", -100, 100, 0),
                                      ("saturation", "Saturation", "التشبع", 0, 160, 100), ("vibrance", "Vibrance", "الحيوية", 0, 100, 0),
                                      ("cast", "Remove colour cast", "إزالة الصبغة اللونية", 0, 100, 0)]),
            (T("Noise", "الشوشرة"), [("denoise", "Noise reduction", "تقليل الشوشرة", 0, 100, 0),
                                     ("cnoise", "Colour noise", "الشوشرة اللونية", 0, 100, 0), ("dejpeg", "JPEG artefacts", "تشوهات JPEG", 0, 100, 0)]),
            (T("Sharpness", "الحدة"), [("sharpen", "Amount", "المقدار", 0, 150, 0), ("radius", "Radius (×0.1 px)", "نصف القطر (×0.1 بكسل)", 4, 40, 10),
                                       ("threshold", "Threshold (protects flat areas)", "العتبة (تحمي المساحات الناعمة)", 0, 60, 15)]),
        ]
        for name, rows in tabs:
            w = QWidget(); fl = QFormLayout(w)
            for key, en, ar, lo, hi, v in rows:
                sl = QSlider(Qt.Horizontal); sl.setRange(lo, hi); sl.setValue(v); sl.setProperty("default", v)
                lb = QLabel(str(v)); lb.setMinimumWidth(32)
                sl.valueChanged.connect(lambda val, l=lb: (l.setText(str(val)), self._changed()))
                h = QHBoxLayout(); h.addWidget(sl, 1); h.addWidget(lb)
                self.sl[key] = sl; self.sl_lbl[key] = lb; fl.addRow(T(en, ar), h)
            if name == T("Noise", "الشوشرة"):
                self.dn_method = QComboBox()
                for k, (en, ar) in EN.DENOISE_METHODS.items():
                    self.dn_method.addItem(T(en, ar), k)
                self.dn_method.currentIndexChanged.connect(lambda *_: self._changed())
                fl.insertRow(0, T("Method", "الطريقة"), self.dn_method)
                nb = QPushButton(T("Measure noise and set automatically", "قِس الشوشرة واضبط تلقائيًا")); nb.clicked.connect(self.auto_noise)
                fl.addRow(nb)
            self.tabs.addTab(w, name)
        w = QWidget(); fl = QFormLayout(w)
        self.cb = {}
        for key, en, ar in [("straighten", "Straighten automatically", "تعديل الميل تلقائيًا"), ("autocrop", "Remove empty borders", "إزالة الحواف الفارغة"),
                            ("flip", "Mirror (left ↔ right)", "انعكاس (يمين ↔ يسار)"),
                            ("grayscale", "Greyscale", "رمادي"), ("invert", "Invert (dark bands on light)", "عكس الألوان")]:
            c = QCheckBox(T(en, ar)); c.toggled.connect(self._changed); self.cb[key] = c; fl.addRow(c)
        self.rot = QComboBox()
        for k, t_ in enumerate(["0°", "90°", "180°", "270°"]):
            self.rot.addItem(t_, k)
        self.rot.currentIndexChanged.connect(lambda *_: self._changed()); fl.addRow(T("Rotate", "تدوير"), self.rot)
        self.tabs.addTab(w, T("Geometry", "الهندسة"))
        r = QHBoxLayout()
        rs = QPushButton(T("Reset manual", "تصفير اليدوي")); rs.clicked.connect(self.reset); r.addWidget(rs)
        sp_ = QPushButton("💾 " + T("Save as my preset", "حفظ كإعداد خاص")); sp_.clicked.connect(self.save_preset); r.addWidget(sp_)
        gl.addLayout(r)
        r = QHBoxLayout()
        self.presets = QComboBox(); self.presets.setMinimumWidth(150); r.addWidget(QLabel(T("My presets", "إعداداتي"))); r.addWidget(self.presets, 1)
        lp = QPushButton(T("Apply", "تطبيق")); lp.clicked.connect(self.load_preset); r.addWidget(lp)
        gl.addLayout(r)
        self._fill_presets()
        pl.addWidget(g)
        g = QGroupBox(T("3 · Size in print and resolution (dpi)", "٣ · المقاس في الطباعة والدقة (dpi)")); f = QFormLayout(g)
        self.width = QComboBox()
        for k, (en, ar) in GN.WIDTH_UI.items():
            self.width.addItem(T(en, ar), GN.WIDTHS_MM[k])
        self.width.addItem(T("Custom width", "عرض مخصص"), 0.0)
        self.width.currentIndexChanged.connect(self._plan)
        self.custom = QDoubleSpinBox(); self.custom.setRange(10, 500); self.custom.setValue(85); self.custom.setSuffix(" mm")
        self.custom.valueChanged.connect(self._plan)
        rw = QHBoxLayout(); rw.addWidget(self.width, 1); rw.addWidget(self.custom); f.addRow(T("Width", "العرض"), rw)
        self.dpi = QComboBox()
        for d, en, ar in [(300, "300 dpi (photographs)", "300 (صور فوتوغرافية)"), (600, "600 dpi (combination, blots)", "600 (صور مع نص، بلوت)"),
                          (1000, "1000 dpi (line art, graphs)", "1000 (رسوم خطية وبيانية)"), (1200, "1200 dpi", "1200")]:
            self.dpi.addItem(T(en, ar), d)
        self.dpi_auto = QCheckBox(T("choose for the image type", "اختر حسب نوع الصورة")); self.dpi_auto.setChecked(True)
        self.dpi_auto.toggled.connect(lambda on: (self.dpi.setEnabled(not on), self._plan()))
        self.dpi.setEnabled(False); self.dpi.currentIndexChanged.connect(self._plan)
        rd = QHBoxLayout(); rd.addWidget(self.dpi, 1); rd.addWidget(self.dpi_auto); f.addRow("DPI", rd)
        self.up = QComboBox()
        self.up.addItem(T("Sharp enlargement (faithful to the original)", "تكبير حاد (أمين على الأصل)"), "sharp")
        self.up.addItem(T("Smooth enlargement (Lanczos)", "تكبير ناعم (Lanczos)"), "lanczos")
        self.up.addItem(T("Pixel-exact (masks, pixel art)", "بكسل بكسل (أقنعة)"), "pixel")
        self.up.currentIndexChanged.connect(self._plan)
        f.addRow(T("Enlarging", "التكبير"), self.up)
        self.allow_up = QCheckBox(T("Enlarge when the image has fewer pixels than needed", "كبّر الصورة إذا كانت بكسلاتها أقل من المطلوب"))
        self.allow_up.setChecked(True); self.allow_up.toggled.connect(self._plan); f.addRow(self.allow_up)
        self.tag_only = QCheckBox(T("Only write the dpi value (keep the pixels; the print size follows from them)",
                                    "اكتب قيمة الـ dpi فقط (تبقى البكسلات كما هي ويتحدد مقاس الطباعة منها)"))
        self.tag_only.toggled.connect(self._plan); f.addRow(self.tag_only)
        self.expert = QCheckBox("🔓 " + T("Expert mode: all tools on every image type, enlargement up to ×8 (every edit is still "
                                          "logged and disclosed)", "وضع الخبير: كل الأدوات على كل الأنواع وتكبير حتى ×8 (كل تعديل "
                                          "يظل مسجلًا ومذكورًا في الطرق)"))
        self.expert.setChecked(getattr(SETTINGS, "expert_mode", False))
        self.expert.toggled.connect(self._expert); f.addRow(self.expert)
        self.plan_lbl = QLabel(""); self.plan_lbl.setWordWrap(True); self.plan_lbl.setTextFormat(Qt.RichText); f.addRow(self.plan_lbl)
        pl.addWidget(g)
        g = QGroupBox(T("4 · Save", "٤ · الحفظ")); f = QFormLayout(g)
        self.fmt = QComboBox(); [self.fmt.addItem(x) for x in ("TIFF", "PNG", "JPEG", "PDF")]; f.addRow(T("Format", "الصيغة"), self.fmt)
        self.mode = QComboBox()
        self.mode.addItem("RGB", "RGB"); self.mode.addItem(T("Greyscale", "رمادي"), "L"); self.mode.addItem("CMYK", "CMYK")
        f.addRow(T("Colour", "الألوان"), self.mode)
        for txt, fn in [("💾 " + T("Save this image…", "حفظ هذه الصورة…"), self.save_one),
                        ("🗂 " + T("Process all images into a folder…", "معالجة كل الصور إلى مجلد…"), self.save_all),
                        ("📋 " + T("Copy the methods text", "نسخ فقرة الطرق"), self.copy_methods)]:
            b = QPushButton(txt); b.clicked.connect(fn); f.addRow(b)
        pl.addWidget(g)
        pl.addStretch(1)
        sc = QScrollArea(); sc.setWidget(panel); sc.setWidgetResizable(True); sc.setMinimumWidth(580)
        split.addWidget(sc)
        split.setSizes([180, 760, 600])

    # ------------------------------------------------------------------ data
    def open(self):
        paths, _ = QFileDialog.getOpenFileNames(self, T("Open images", "فتح صور"), "",
                                                "Images (*.png *.jpg *.jpeg *.tif *.tiff *.bmp *.webp)")
        self.add_paths(paths)

    def add_paths(self, paths):
        from ..imaging.core import load_image
        for p in paths:
            if p in self.images:
                continue
            try:
                self.images[p] = load_image(p)
            except Exception as e:
                QMessageBox.warning(self, "", f"{os.path.basename(p)}: {e}"); continue
            self.paths.append(p); self.list.addItem(os.path.basename(p))
        if self.paths and self.list.currentRow() < 0:
            self.list.setCurrentRow(0)

    def _select(self, i):
        if 0 <= i < len(self.paths):
            self.cur = self.paths[i]
            self._thumbs()
            self._changed(immediate=True)

    def reset(self):
        for k, s in self.sl.items():
            s.blockSignals(True); s.setValue(s.property("default")); s.blockSignals(False); self.sl_lbl[k].setText(str(s.value()))
        for c in self.cb.values():
            c.blockSignals(True); c.setChecked(False); c.blockSignals(False)
        self.rot.blockSignals(True); self.rot.setCurrentIndex(0); self.rot.blockSignals(False)
        self._changed()

    # ------------------------------------------------------------------ automatic modes (thumbnails)
    def _mode_list(self, kind):
        if kind == "photo":     # the photo recipe is the Smart mode itself
            keys = [("type", T("Smart (adapts to this image)", "ذكي (يتكيّف مع الصورة)"))]
        else:
            keys = [("type", T("Recommended for this type", "المقترح لهذا النوع"))]
        if kind in ("photo", "fluorescence", "scan") or self.expert.isChecked():
            keys += [(k, T(en, ar)) for k, (en, ar) in EN.MODES.items() if not (kind == "photo" and k == "smart")]
        return keys + [("none", T("None (manual only)", "بدون (يدوي فقط)"))]

    def _auto_steps(self, img, kind, key):
        if key == "none":
            return []
        if key == "type":
            return GN.preset(kind, img)
        return EN.mode_steps(key, GN.to_f(img), kind)

    def _thumbs(self):
        """Small previews of every automatic mode, with a star on the best measured one."""
        if not self.cur:
            return
        img = self.images[self.cur]
        kind = self.kind_of(img)
        tiny = _small(img, 260)
        prev = self.mode_keys[self.modes.currentRow()] if 0 <= self.modes.currentRow() < len(self.mode_keys) else "type"
        self.modes.blockSignals(True); self.modes.clear(); self.mode_keys = []
        QApplication.setOverrideCursor(Qt.WaitCursor)
        best, best_score = None, -1e9
        try:
            for key, name in self._mode_list(kind):
                try:
                    out, _ = GN.apply(tiny, self._auto_steps(tiny, kind, key), kind, self.expert.isChecked())
                except Exception:
                    continue
                if key not in ("none", "bw") and out.ndim == 3:
                    sc = EN.score(GN.to_f(out))
                    if sc > best_score:
                        best, best_score = key, sc
                it = QListWidgetItem(QIcon(QPixmap.fromImage(np_to_qimage(np.ascontiguousarray(out)))), name)
                it.setToolTip(name); self.modes.addItem(it); self.mode_keys.append(key)
        finally:
            QApplication.restoreOverrideCursor()
        if best is not None:
            i = self.mode_keys.index(best)
            self.modes.item(i).setText("⭐ " + self.modes.item(i).text())
        self.best_mode = best
        self.modes.setCurrentRow(self.mode_keys.index(prev) if prev in self.mode_keys else 0)
        self.modes.blockSignals(False)

    def auto_noise(self):
        if not self.cur:
            return
        nz = EN.noise_sigma(GN.to_f(_small(self.images[self.cur])))
        self.sl["denoise"].setValue(int(min(100, nz * 3500)))
        self.sl["cnoise"].setValue(int(min(100, nz * 4000)))
        self.dn_method.setCurrentIndex(max(0, self.dn_method.findData("nlm")))

    # ------------------------------------------------------------------ user presets
    def _qs(self):
        return QSettings("MedStatix", "MedStatixPro")

    def _fill_presets(self):
        import json
        self.presets.clear()
        try:
            d = json.loads(self._qs().value("image_presets", "{}") or "{}")
        except Exception:
            d = {}
        for name in d:
            self.presets.addItem(name)

    def current_settings(self):
        return {"sliders": {k: s.value() for k, s in self.sl.items()}, "checks": {k: c.isChecked() for k, c in self.cb.items()},
                "rotate": self.rot.currentIndex(), "method": self.dn_method.currentData(),
                "mode": self.mode_keys[self.modes.currentRow()] if 0 <= self.modes.currentRow() < len(self.mode_keys) else "type",
                "strength": self.strength.value()}

    def apply_settings(self, d):
        for k, v in d.get("sliders", {}).items():
            if k in self.sl:
                self.sl[k].blockSignals(True); self.sl[k].setValue(int(v)); self.sl[k].blockSignals(False); self.sl_lbl[k].setText(str(int(v)))
        for k, v in d.get("checks", {}).items():
            if k in self.cb:
                self.cb[k].blockSignals(True); self.cb[k].setChecked(bool(v)); self.cb[k].blockSignals(False)
        self.rot.setCurrentIndex(int(d.get("rotate", 0)))
        self.dn_method.setCurrentIndex(max(0, self.dn_method.findData(d.get("method", "nlm"))))
        self.strength.setValue(int(d.get("strength", 100)))
        if d.get("mode") in self.mode_keys:
            self.modes.setCurrentRow(self.mode_keys.index(d["mode"]))
        self._changed()

    def save_preset(self):
        import json
        name, ok = QInputDialog.getText(self, "MedStatix", T("Name of this preset", "اسم هذا الإعداد"))
        if not ok or not name.strip():
            return
        qs = self._qs()
        try:
            d = json.loads(qs.value("image_presets", "{}") or "{}")
        except Exception:
            d = {}
        d[name.strip()] = self.current_settings()
        qs.setValue("image_presets", json.dumps(d, ensure_ascii=False))
        self._fill_presets(); self.presets.setCurrentText(name.strip())

    def load_preset(self):
        import json
        try:
            d = json.loads(self._qs().value("image_presets", "{}") or "{}")
        except Exception:
            d = {}
        if self.presets.currentText() in d:
            self.apply_settings(d[self.presets.currentText()])

    # ------------------------------------------------------------------ recipe
    def kind_of(self, img):
        k = self.kind.currentData()
        return GN.detect_kind(img) if k == "auto" else k

    def steps_for(self, img, kind):
        """Geometry → (automatic mode, mixed at the chosen strength) → manual noise → light → colour → sharpening."""
        v = {k: s.value() for k, s in self.sl.items()}
        st = []
        if self.rot.currentIndex():
            st.append({"op": "rotate90", "params": {"k": self.rot.currentIndex()}})
        if self.cb["flip"].isChecked():
            st.append({"op": "flip", "params": {"horizontal": True}})
        key = self.mode_keys[self.modes.currentRow()] if 0 <= self.modes.currentRow() < len(self.mode_keys) else "type"
        auto = self._auto_steps(img, kind, key)
        have = {s["op"] for s in auto}
        for k in ("straighten", "autocrop"):
            if self.cb[k].isChecked() and k not in have:
                st.append({"op": k, "params": {}})
        geo = [s for s in auto if s["op"] in ("straighten", "autocrop")]
        st += geo
        st.append({"op": "mark", "params": {}})
        st += [s for s in auto if s["op"] not in ("straighten", "autocrop")]
        if self.strength.value() != 100:
            st.append({"op": "mix", "params": {"strength": self.strength.value() / 100}})
        if v["dejpeg"]:
            st.append({"op": "dejpeg", "params": {"strength": v["dejpeg"] / 100}})
        if v["cnoise"]:
            st.append({"op": "colour_noise", "params": {"strength": v["cnoise"] / 100}})
        if v["denoise"]:
            st.append({"op": "denoise2", "params": {"method": self.dn_method.currentData(), "strength": v["denoise"] / 100}})
        if v["cast"]:
            st.append({"op": "auto_colour", "params": {"strength": v["cast"] / 100}})
        if v["even"]:
            st.append({"op": "even_light", "params": {"strength": v["even"] / 100}})
        if v["dehaze"]:
            st.append({"op": "dehaze", "params": {"strength": v["dehaze"] / 100}})
        if v["exposure"]:
            st.append({"op": "exposure", "params": {"ev": v["exposure"] / 100}})
        if v["shadows"] or v["highlights"]:
            st.append({"op": "shadows_highlights", "params": {"shadows": v["shadows"] / 100, "highlights": v["highlights"] / 100}})
        if v["midtones"] or v["blacks"] or v["whites"]:
            st.append({"op": "curve", "params": {"midtones": v["midtones"] / 100, "blacks": v["blacks"] / 100, "whites": v["whites"] / 100}})
        b, c = v["brightness"] / 100, v["contrast"] / 100
        if b or c != 1:
            st.append({"op": "brightness_contrast", "params": {"brightness": b, "contrast": c}})
        if v["clahe"]:
            st.append({"op": "clahe", "params": {"strength": v["clahe"] / 100}})
        if v["clarity"]:
            st.append({"op": "clarity", "params": {"amount": v["clarity"] / 100}})
        if v["temperature"] or v["tint"]:
            st.append({"op": "temperature", "params": {"temperature": v["temperature"] / 100, "tint": v["tint"] / 100}})
        if v["saturation"] != 100:
            st.append({"op": "saturation", "params": {"factor": v["saturation"] / 100}})
        if v["vibrance"]:
            st.append({"op": "vibrance", "params": {"amount": v["vibrance"] / 100}})
        if v["sharpen"]:
            st.append({"op": "sharpen2", "params": {"amount": v["sharpen"] / 100, "radius": v["radius"] / 10,
                                                     "threshold": v["threshold"] / 1000}})
        if self.cb["grayscale"].isChecked() and "grayscale" not in have:
            st.append({"op": "grayscale", "params": {}})
        if self.cb["invert"].isChecked():
            st.append({"op": "invert", "params": {}})
        return st

    def width_mm(self):
        w = self.width.currentData()
        return self.custom.value() if not w else w

    def dpi_value(self, kind):
        return GN.DPI_FOR[kind] if self.dpi_auto.isChecked() else self.dpi.currentData()

    # ------------------------------------------------------------------ preview
    def _changed(self, *a, immediate=False):
        if immediate:
            self._update()
        else:
            self._timer.start(350)

    def _update(self):
        if not self.cur:
            return
        img = self.images[self.cur]
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            small = _small(img)
            kind = self.kind_of(img)
            out, done = GN.apply(small, self.steps_for(small, kind), kind, self.expert.isChecked())
            self.preview_in, self.preview_out, self.cur_kind = small, out, kind
            self.log = GN.FigureLog(source=os.path.basename(self.cur), kind=kind, steps=done)
        finally:
            QApplication.restoreOverrideCursor()
        notes = {"blot": T("Blots and gels: only linear changes are allowed (greyscale, rotation, levels); keep the raw file for "
                           "quantification.", "البلوت والجل: يُسمح بالتعديلات الخطية فقط (رمادي، تدوير، مستويات)، واحتفظ بالملف "
                           "الأصلي للقياس الكمي."),
                 "chart": T("Best: re-export the graph from its source program as vector (PDF/SVG/EMF) or at 1000 dpi; "
                            "this cleans and enlarges a bitmap copy.", "الأفضل: صدّر الرسم من برنامجه الأصلي كملف متجهي أو بدقة 1000؛ "
                            "هنا تُنظَّف النسخة النقطية وتُكبَّر."),
                 "photo": "", "scan": "", "fluorescence": T("Levels are applied identically to all channels.", "تُطبَّق المستويات بالتساوي على كل القنوات.")}
        self.kind_note.setText(T("Detected: ", "النوع: ") + T(*GN.KINDS[kind]) + (" — " + notes[kind] if notes[kind] else ""))
        q0, q1 = GN.quality(self.preview_in), GN.quality(self.preview_out)
        names = {"sharpness": T("Edge detail", "وضوح الحواف"), "noise": T("Noise", "الشوشرة"), "contrast (SD)": T("Contrast", "التباين"),
                 "clipped bright %": T("Burnt highlights %", "إضاءة محروقة %"), "clipped dark %": T("Crushed shadows %", "ظلال مطموسة %")}
        rows = "".join(f"<td style='padding:0 8px'>{names[k]}<br>&#x2066;<b>{q0[k]}</b> → <b>{q1[k]}</b>&#x2069;</td>"
                       for k in ("sharpness", "noise", "contrast (SD)", "clipped bright %", "clipped dark %"))
        self.qual.setText(f"<table><tr>{rows}</tr></table>")
        self._show(); self._plan()

    def _show(self, *a):
        if self.preview_out is None:
            return
        a, b = self.preview_in, self.preview_out
        if a.shape[:2] != b.shape[:2]:          # cropped / rotated: bring the original to the same size for the comparison
            from PIL import Image
            a = np.asarray(Image.fromarray(a).resize((b.shape[1], b.shape[0])))
        mode = self.cmp.currentData() if hasattr(self, "cmp") else "split"
        if mode == "after":
            comp = b
        elif mode == "before":
            comp = a
        elif mode == "side":
            gap = np.full((b.shape[0], max(4, b.shape[1] // 100), 3), 255, np.uint8)
            comp = np.concatenate([a, gap, b], 1)
        else:
            x = int(b.shape[1] * self.split.value() / 100)
            comp = b.copy(); comp[:, :x] = a[:, :x]
            if 0 < x < b.shape[1]:
                comp[:, max(0, x - 1):x + 1] = (200, 54, 75)
        self.split.setEnabled(mode == "split")
        pm = QPixmap.fromImage(np_to_qimage(np.ascontiguousarray(comp)))
        dpr = self.view.devicePixelRatioF()
        pm = pm.scaled(self.view.size() * dpr, Qt.KeepAspectRatio, Qt.SmoothTransformation); pm.setDevicePixelRatio(dpr)
        self.view.setPixmap(pm)

    def resizeEvent(self, e):
        super().resizeEvent(e); self._show()

    def _plan(self, *a):
        if not self.cur or self.preview_out is None:
            return
        img = self.images[self.cur]
        # cropping changes the size: scale the full-resolution size by what the preview lost
        shape = (round(img.shape[0] * self.preview_out.shape[0] / self.preview_in.shape[0]),
                 round(img.shape[1] * self.preview_out.shape[1] / self.preview_in.shape[1]))
        if self.dpi_auto.isChecked():
            i = self.dpi.findData(GN.DPI_FOR[self.cur_kind])
            self.dpi.blockSignals(True); self.dpi.setCurrentIndex(max(i, 0)); self.dpi.blockSignals(False)
        p = GN.print_plan(shape, self.width_mm(), self.dpi_value(self.cur_kind))
        cap = 8 if self.expert.isChecked() else 4
        if self.tag_only.isChecked():
            w = p["have_px"][0] / p["dpi"] * 25.4
            self.plan_lbl.setText(T(f"The file will say {p['dpi']} dpi; with {p['have_px'][0]} px it prints <b>{w:.0f} mm</b> wide.",
                                    f"سيُكتب في الملف {p['dpi']} dpi؛ وبعدد {p['have_px'][0]} بكسل يُطبع بعرض <b>{w:.0f} مم</b>."))
            return
        if p["verdict"] == "low" and p["factor"] <= cap:
            p["verdict"] = "upscale"
        col = {"ok": "#1B7F3B", "upscale": "#B26A00", "low": "#C8364B"}[p["verdict"]]
        msg = {"ok": T("Enough pixels: the image will be saved at this size without enlarging.",
                       "البكسلات كافية: ستُحفظ الصورة بهذا المقاس دون تكبير."),
               "upscale": T(f"Needs enlarging ×{p['factor']}. This is acceptable for print, but no new detail is created.",
                            f"تحتاج تكبيرًا ×{p['factor']}، وهذا مقبول للطباعة لكنه لا يضيف تفاصيل جديدة."),
               "low": T(f"Needs ×{p['factor']}: the original is small for this size. Use a narrower width or the original "
                        f"file/camera image if you have it; enlargement is limited to ×{cap}.",
                        f"تحتاج ×{p['factor']}: الأصل صغير على هذا المقاس. استخدم عرضًا أصغر أو الملف الأصلي من الكاميرا إن وُجد؛ "
                        f"أقصى تكبير ×{cap}.")}[p["verdict"]]
        self.plan_lbl.setText(
            f"{T('Now', 'الآن')}: {p['have_px'][0]} × {p['have_px'][1]} px = <b>{p['effective_dpi']} dpi</b> "
            f"{T('at', 'عند')} {p['width_mm']:.0f} mm · {T('needed', 'المطلوب')}: {p['need_px'][0]} × {p['need_px'][1]} px "
            f"({p['dpi']} dpi, {p['width_mm']:.0f} × {p['height_mm']} mm)<br><span style='color:{col}'><b>{msg}</b></span>")

    def _expert(self, on):
        SETTINGS.expert_mode = bool(on)
        self._thumbs(); self._changed()

    # ------------------------------------------------------------------ export
    def render_full(self, path):
        img = self.images[path]
        kind = self.kind_of(img)
        dpi = self.dpi_value(kind)
        out, log, plan = GN.process(img, kind, self.steps_for(img, kind), self.width_mm(), dpi,
                                    self.up.currentData(), self.allow_up.isChecked(), expert=self.expert.isChecked(),
                                    tag_only=self.tag_only.isChecked())
        log.source = os.path.basename(path)
        return out, log, log.output.get("dpi", dpi)

    def _ext(self):
        return {"TIFF": "tif", "PNG": "png", "JPEG": "jpg", "PDF": "pdf"}[self.fmt.currentText()]

    def save_one(self):
        if not self.cur:
            return
        base = os.path.splitext(os.path.basename(self.cur))[0] + "_enhanced." + self._ext()
        path, _ = QFileDialog.getSaveFileName(self, T("Save image", "حفظ الصورة"), base)
        if not path:
            return
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            out, log, dpi = self.render_full(self.cur)
            GN.save(out, path, dpi, self.mode.currentData())
            with open(os.path.splitext(path)[0] + "_edit-log.json", "w", encoding="utf-8") as fh:
                fh.write(log.to_json())
        finally:
            QApplication.restoreOverrideCursor()
        self.log = log
        QMessageBox.information(self, "", T(f"Saved {out.shape[1]} × {out.shape[0]} px at {dpi} dpi.\n\n{log.methods_text()}",
                                            f"حُفظت الصورة {out.shape[1]} × {out.shape[0]} بكسل بدقة {dpi} dpi.\n\n{log.methods_text()}"))

    def save_all(self):
        if not self.paths:
            return
        d = QFileDialog.getExistingDirectory(self, T("Output folder", "مجلد الحفظ"))
        if not d:
            return
        texts = []
        for i, p in enumerate(self.paths):
            QApplication.processEvents()
            out, log, dpi = self.render_full(p)
            name = os.path.splitext(os.path.basename(p))[0]
            GN.save(out, os.path.join(d, f"{name}_enhanced.{self._ext()}"), dpi, self.mode.currentData())
            with open(os.path.join(d, f"{name}_edit-log.json"), "w", encoding="utf-8") as fh:
                fh.write(log.to_json())
            texts.append(f"{name}: {log.methods_text()}")
        with open(os.path.join(d, "methods.txt"), "w", encoding="utf-8") as fh:
            fh.write("\n\n".join(texts))
        QMessageBox.information(self, "", T(f"{len(self.paths)} images saved with their edit logs and methods.txt.",
                                            f"حُفظت {len(self.paths)} صورة مع سجلات التعديل وملف methods.txt."))

    def copy_methods(self):
        if self.log is None:
            return
        log = self.log
        log.output = {"dpi": self.dpi_value(log.kind), "width_mm": self.width_mm()}
        QApplication.clipboard().setText(log.methods_text())
