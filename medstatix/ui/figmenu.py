"""Right-click menu for figures (Figures tab canvas, thumbnails and the Results view).

Every choice edits that figure's own spec and re-draws it at once; "presets" change the house style of all figures."""
from __future__ import annotations

from PySide6.QtGui import QAction, QActionGroup, QImage
from PySide6.QtWidgets import QApplication, QInputDialog, QMenu

from ..core.settings import SETTINGS
from ..plots import groupfig as G

# the look of the user's reference GraphPad figure (coloured outline, light fill, SD up only, * # @ $ symbols)
PRESETS = {
    "reference": dict(fig_style="Prism", palette="Prism vivid", group_plot="Bar (no points)", sig_layout=G.MULTI,
                      bar_style="Outline + light fill", err_dir="Up", error_bar="SD"),
    "prism_points": dict(fig_style="Prism", palette="Prism", group_plot="Bar + points", sig_layout=G.MULTI,
                         bar_style="Solid fill", err_dir="Up", error_bar="SD"),
    "prism_brackets": dict(fig_style="Prism", palette="Prism vivid", group_plot="Bar + points", sig_layout="Brackets",
                           bar_style="Outline + light fill", err_dir="Up", error_bar="SD"),
    "signature": dict(fig_style="Signature", palette="MedStatix Signature", group_plot="Scatter + mean ± SD",
                      sig_layout="Brackets", bar_style="Solid fill", err_dir="Both", error_bar="SD"),
}
PRESET_NAMES = {
    "reference": ("Like the reference figure (coloured outline, * # @ $)", "مثل الصورة المرجعية (إطار ملوّن، * # @ $)"),
    "prism_points": ("Prism: filled bars + points", "Prism: أعمدة ملوّنة + نقاط"),
    "prism_brackets": ("Prism: outline bars + brackets", "Prism: أعمدة بإطار + أقواس دلالة"),
    "signature": ("MedStatix Signature (scatter)", "نمط MedStatix (نقاط + متوسط)"),
}
WIDTHS = [(0.45, "Narrow", "نحيف"), (0.6, "Medium", "متوسط"), (0.75, "Wide", "عريض"), (0.9, "Very wide", "عريض جدًا")]
SIZES = [(0, "Automatic", "تلقائي"), (60, "Small (60 mm)", "صغير (60 مم)"), (85, "One journal column (85 mm)", "عمود مجلة واحد (85 مم)"),
         (120, "Large (120 mm)", "كبير (120 مم)"), (175, "Full page width (175 mm)", "عرض الصفحة كاملة (175 مم)")]
# appearance fields copied by "apply this look to all figures" (data, labels, colours per group and captions stay)
LOOK_FIELDS = ("plot_type", "error_bar", "err_dir", "bar_style", "bar_width", "sig_layout", "layout_locked", "sig_mode",
               "sig_style", "fill_alpha", "point_size", "line_width", "font_family", "font_size", "width_mm", "height_mm", "label_mode")


def T(en, ar):
    return ar if SETTINGS.language == "ar" else en


def spec_of(fig):
    """The editable spec of a figure: a GroupFigSpec, a list of them (multi-panel figure) or None."""
    s = getattr(fig, "_mx_spec", None)
    if s is not None:
        return s
    p = getattr(fig, "_mx_panels", None)
    return list(p) if p else None


def edit_spec(spec, fn):
    """Apply fn to a copy of the spec (or to each panel) and return the copy."""
    if isinstance(spec, list):
        out = [s.copy() for s in spec]
        for s in out:
            fn(s)
        return out
    s = spec.copy()
    fn(s)
    return s


def palette_colours(name, labels):
    from ..plots.figures import group_colours
    old = SETTINGS.palette
    try:
        SETTINGS.palette = name
        return dict(zip(labels, group_colours(labels)))
    finally:
        SETTINGS.palette = old


def apply_preset(win, key):
    for k, v in PRESETS[key].items():
        setattr(SETTINGS, k, v)
    # the preset decides the look: per-figure choices that would override it are cleared
    for e in win.entries:
        for fi, sp in list((e.get("edited") or {}).items()):
            def reset(s):
                s.plot_type = ""; s.bar_style = ""; s.err_dir = ""; s.error_bar = ""; s.colors = {}; s.layout_locked = False
            e["edited"][fi] = edit_spec(sp, reset)
    win._save_settings()
    win.sync_quick_panel()
    win.restyle_all()


def _first(spec):
    return spec[0] if isinstance(spec, list) else spec


def build_menu(win, row, parent=None) -> QMenu:
    figs = win.all_figs()
    m = QMenu(parent or win)
    if not (0 <= row < len(figs)):
        return m
    fig = figs[row][2].content
    spec = spec_of(fig)
    A = SETTINGS.language == "ar"

    def choose(fn):
        return lambda: win.apply_to_fig(row, fn)

    def radio(sub, items, current, setter):
        grp = QActionGroup(sub); grp.setExclusive(True)
        for value, text in items:
            a = QAction(text, sub); a.setCheckable(True); a.setChecked(value == current)
            a.triggered.connect(choose(lambda s, v=value: setter(s, v)))
            grp.addAction(a); sub.addAction(a)

    if spec is not None:
        s0 = _first(spec)
        pm = m.addMenu("🎯  " + T("Ready-made look (all figures)", "شكل جاهز (كل الرسوم)"))
        for key, (en, ar) in PRESET_NAMES.items():
            pm.addAction(ar if A else en, lambda k=key: apply_preset(win, k))
        m.addSeparator()

        plot = s0.plot_type or SETTINGS.group_plot
        sub = m.addMenu("📊  " + T("Chart type", "نوع الرسم"))
        names = G.PLOT_TYPES_AR if A else G.PLOT_TYPES
        radio(sub, list(zip(G.PLOT_TYPES, names)), plot, lambda s, v: setattr(s, "plot_type", v))

        sub = m.addMenu("▮  " + T("Bar style", "شكل العمود"))
        radio(sub, list(zip(G.BAR_STYLES, G.BAR_STYLES_AR if A else G.BAR_STYLES)), s0.bar_style or SETTINGS.bar_style,
              lambda s, v: setattr(s, "bar_style", v))

        sub = m.addMenu("↔  " + T("Column width", "عرض العمود"))
        radio(sub, [(w, f"{ar if A else en}  ({w:g})") for w, en, ar in WIDTHS], round(s0.bar_width, 2),
              lambda s, v: setattr(s, "bar_width", v))
        sub.addSeparator()
        sub.addAction(T("Custom width…", "عرض مخصّص…"), lambda: _custom_width(win, row, s0.bar_width))

        sub = m.addMenu("┬  " + T("Error bars", "خطوط الخطأ"))
        radio(sub, [(e, e) for e in ("SD", "SEM", "95% CI", "None")], s0.error_bar or SETTINGS.error_bar,
              lambda s, v: setattr(s, "error_bar", v))
        sub.addSeparator()
        radio(sub, list(zip(G.ERR_DIRS, G.ERR_DIRS_AR if A else G.ERR_DIRS)), s0.err_dir or SETTINGS.err_dir,
              lambda s, v: setattr(s, "err_dir", v))

        sub = m.addMenu("✱  " + T("Significance marks", "علامات الدلالة"))
        cur = "None" if s0.sig_mode == "None" else G.layout_of(s0)
        items = list(zip(G.SIG_LAYOUTS, G.SIG_LAYOUTS_AR if A else G.SIG_LAYOUTS)) + [("None", T("None", "بدون"))]

        def set_layout(s, v):
            if v == "None":
                s.sig_mode = "None"
            else:
                s.sig_layout = v; s.layout_locked = True
                if s.sig_mode == "None":
                    s.sig_mode = "Significant pairs"
        radio(sub, items, cur, set_layout)

        from ..plots.figures import PALETTES
        sub = m.addMenu("🎨  " + T("Colours", "الألوان"))
        for name in PALETTES:
            sub.addAction(name, choose(lambda s, n=name: setattr(s, "colors", palette_colours(n, list(s.groups)))))
        sub.addSeparator()
        sub.addAction(T("Black & white (white control, grey groups)", "أبيض وأسود"),
                      choose(lambda s: setattr(s, "colors", palette_colours("Prism classic (black & grey)", list(s.groups)))))

        sub = m.addMenu("📐  " + T("Figure size", "حجم الشكل"))
        radio(sub, [(w, ar if A else en) for w, en, ar in SIZES], s0.width_mm or 0,
              lambda s, v: (setattr(s, "width_mm", float(v)), setattr(s, "height_mm", 0.0)))

        m.addSeparator()
        if not isinstance(spec, list):
            m.addAction("✏️  " + T("Full figure editor…", "المحرر الكامل للرسم…"), lambda: win.edit_fig_row(row))
        m.addAction("⧉  " + T("Apply this look to all figures", "تطبيق هذا الشكل على كل الرسوم"), lambda: win.apply_look_to_all(row))
    else:
        a = m.addAction(T("Full style control is for group-comparison figures", "التحكم الكامل متاح لرسوم مقارنة المجموعات"))
        a.setEnabled(False)
    m.addSeparator()
    m.addAction("📋  " + T("Copy image", "نسخ الصورة"), lambda: copy_fig(win, fig))
    m.addAction("💾  " + T("Save image…", "حفظ الصورة…"), lambda: win.export_fig_row(row))
    return m


def _custom_width(win, row, cur):
    v, ok = QInputDialog.getDouble(win, "MedStatix", T("Column width (0.2 – 0.95 of the space per group)",
                                                       "عرض العمود (0.2 – 0.95 من المسافة المخصصة لكل مجموعة)"), cur, 0.2, 0.95, 2)
    if ok:
        win.apply_to_fig(row, lambda s: setattr(s, "bar_width", v))


def copy_fig(win, fig):
    QApplication.clipboard().setImage(QImage.fromData(win._png(fig)))
    win.statusBar().showMessage(T("Figure copied — paste it in Word or PowerPoint", "تم نسخ الرسم — الصقه في Word أو PowerPoint"), 5000)
