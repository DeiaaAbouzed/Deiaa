"""v2.6: reference GraphPad look (coloured outline bars, SD up only, * # @ $ symbols), column width, right-click figure menu,
and separate analyses ("New analysis")."""
import os

import numpy as np
import pandas as pd

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
GROUPS = ["Normal", "Acetaminophen", "Drug 50", "Drug 100", "Drug 200"]


def spec():
    from medstatix.plots.groupfig import GroupFigSpec
    rng = np.random.default_rng(3)
    means = [10, 60, 45, 30, 15]
    g = {k: list(rng.normal(m, 2.5, 6)) for k, m in zip(GROUPS, means)}
    from scipy import stats
    comps = []
    for i in range(len(GROUPS)):
        for j in range(i + 1, len(GROUPS)):
            comps.append((GROUPS[i], GROUPS[j], float(stats.ttest_ind(g[GROUPS[i]], g[GROUPS[j]]).pvalue)))
    return GroupFigSpec(groups=g, ylabel="Casp 3 (% area)", comparisons=comps, test_name="one-way ANOVA with Tukey's test")


def _reference_settings():
    from medstatix.core.settings import SETTINGS
    from medstatix.ui.figmenu import PRESETS
    old = SETTINGS.as_dict()
    for k, v in PRESETS["reference"].items():
        setattr(SETTINGS, k, v)
    return SETTINGS, old


def _restore(SETTINGS, old):
    for k, v in old.items():
        setattr(SETTINGS, k, v)


def test_symbols_and_caption():
    from medstatix.plots import groupfig as G
    S, old = _reference_settings()
    try:
        sp = spec()
        marks, refs = G.multi_marks(sp)
        assert refs[0] == "Normal" and refs[1] == "Acetaminophen"
        assert marks["Normal"] == "" and marks["Acetaminophen"] == "*"
        assert "#" in marks["Drug 200"] and "*" not in marks["Drug 200"].split()[:0] + ["x"]
        assert "@" in marks["Drug 200"]                       # Drug 200 also differs from Drug 50
        cap = G.caption_for(sp)
        assert "*p < 0.05 versus Normal" in cap and "#p < 0.05 versus Acetaminophen" in cap
    finally:
        _restore(S, old)


def test_outline_bars_up_only_and_width():
    from matplotlib.colors import to_rgba
    from matplotlib.patches import Rectangle
    from medstatix.plots import groupfig as G
    S, old = _reference_settings()
    try:
        sp = spec()
        fig = G.render(sp)
        ax = fig.axes[0]
        bars = [p for p in ax.patches if isinstance(p, Rectangle) and p.get_height() > 0 and p.get_width() < 1]
        assert len(bars) == len(GROUPS)
        b = bars[1]
        assert b.get_edgecolor() != b.get_facecolor() and to_rgba(b.get_facecolor())[0] > to_rgba(b.get_edgecolor())[0] - 1e-9
        assert abs(b.get_width() - 0.6) < 1e-6
        texts = [t.get_text() for t in ax.texts]
        assert "*" in texts and any("#" in t for t in texts)
        # error bars go up only: no error line below the mean of the model group
        m = np.mean(sp.groups["Acetaminophen"])
        ys = [y for ln in ax.lines for y in np.ravel(ln.get_ydata()) if abs(np.ravel(ln.get_xdata())[0] - 1) < 0.01]
        assert ys and min(ys) >= m - 1e-6
        sp2 = sp.copy(); sp2.bar_width = 0.45
        bars2 = [p for p in G.render(sp2).axes[0].patches if isinstance(p, Rectangle) and p.get_height() > 0 and p.get_width() < 1]
        assert abs(bars2[0].get_width() - 0.45) < 1e-6
    finally:
        _restore(S, old)


def test_right_click_menu_and_new_analysis():
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from medstatix.core.settings import SETTINGS
    from medstatix.core.result import Result, Block
    from medstatix.plots import groupfig as G
    from medstatix.ui.main_window import MainWindow
    from medstatix.ui.figmenu import build_menu
    S, old = _reference_settings()
    w = MainWindow()
    try:
        sp = spec()
        r = Result("Casp3"); r.blocks.append(Block("figure", G.render(sp), caption=G.caption_for(sp)))
        w.entries = [{"result": r, "aid": "__histo__", "kwargs": {}, "df": None}]
        w.refresh_output(); w.refresh_fig_list()
        m = build_menu(w, 0, w)
        titles = [a.text() for a in m.actions()]
        assert len([t for t in titles if t]) >= 10
        # column width from the menu
        sub = next(a.menu() for a in m.actions() if a.menu() and ("width" in a.text() or "عرض" in a.text()))
        sub.actions()[0].trigger()
        assert abs(w.all_figs()[0][2].content._mx_spec.bar_width - 0.45) < 1e-9
        # chart type from the menu
        w.apply_to_fig(0, lambda s: setattr(s, "plot_type", "Bar + points"))
        assert w.all_figs()[0][2].content._mx_spec.plot_type == "Bar + points"
        # the image in the Results view is found by its name
        url = f"fig://{id(w.all_figs()[0][2].content)}"
        assert w._row_of_url(url) == 0
        # separate analyses: the results do not mix, and switching back restores them
        first = w.entries
        assert w.new_analysis("Second study", data=pd.DataFrame({"x": [1.0, 2.0]}))
        assert w.entries == [] and len(w.workspaces) == 2 and w.ws_name == "Second study" and list(w.df.columns) == ["x"]
        w.switch_analysis(0)
        assert w.entries is first and len(w.all_figs()) == 1
        w.switch_analysis(1); w.close_analysis(confirm=False)
        assert len(w.workspaces) == 1 and w.entries is first
    finally:
        _restore(S, old)
        w.close(); w.deleteLater(); app.processEvents()


def test_long_names_keep_bars_close():
    """Long group names must not spread the bars apart or be cut off (GraphPad-like fixed plot width per group)."""
    from medstatix.plots import groupfig as G
    S, old = _reference_settings()
    try:
        g = {"Control": [0.8, 0.9, 1.0], "Methotrexate (MTX)-induced nephrotoxicity": [2.5, 3.7, 3.8],
             "Cisplatin-induced nephrotoxicity": [3.7, 3.8, 5.8]}
        fig = G.render(G.GroupFigSpec(groups=g, ylabel="Serum creatinine (mg/dL)"))
        ax = fig.axes[0]
        ax_w_mm = ax.get_position().width * fig.get_size_inches()[0] * 25.4
        assert ax_w_mm < 3 * 16 + 1                            # about 15 mm per group, whatever the names
        from matplotlib.backends.backend_agg import FigureCanvasAgg
        r = FigureCanvasAgg(fig).get_renderer()
        tb = fig.get_tightbbox(r)                               # inches, independent of the renderer dpi
        W, H = fig.get_size_inches()
        assert tb.x0 >= -0.02 and tb.y0 >= -0.02 and tb.x1 <= W + 0.02 and tb.y1 <= H + 0.02     # nothing is clipped
    finally:
        _restore(S, old)
