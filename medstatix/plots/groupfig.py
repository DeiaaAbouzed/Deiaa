"""Prism-style group comparison figure with a fully editable specification.

Every figure made by ``render`` keeps its ``GroupFigSpec`` on ``fig._mx_spec``, so the
figure editor can change chart type, colours, points, fonts, axes and significance marks,
then redraw instantly without re-running the analysis.
"""
from __future__ import annotations

import copy
import math
import textwrap
from dataclasses import dataclass, field

import matplotlib as mpl
import numpy as np
from scipy import stats

from ..core.settings import SETTINGS

MM = 1 / 25.4

PLOT_TYPES = ["Scatter + mean ± SD", "Bar + points", "Bar (no points)", "Box + points", "Violin + points", "Mean ± error only"]
PLOT_TYPES_AR = ["نقاط + المتوسط ± الخطأ", "أعمدة + نقاط", "أعمدة فقط", "صندوق + نقاط", "كمان + نقاط", "المتوسط ± الخطأ فقط"]
ERROR_TYPES = ["SD", "SEM", "95% CI", "Range", "None"]
MARKERS = {"Circle ●": "o", "Square ■": "s", "Triangle ▲": "^", "Diamond ◆": "D", "Inverted ▼": "v", "Hexagon ⬢": "h"}
SIG_MODES = ["Significant pairs", "All pairs (with ns)", "Versus reference group", "Custom selection", "None"]
SIG_MODES_AR = ["الأزواج الدالة فقط", "كل الأزواج (مع ns)", "مقارنة بمجموعة مرجعية", "اختيار يدوي", "بدون"]
SIG_STYLES = ["Stars", "Exact p", "Stars + exact p"]
SIG_STYLES_AR = ["نجوم", "قيمة p الفعلية", "نجوم + قيمة p"]
MULTI = "Symbols vs each group (* # @ $)"
SIG_LAYOUTS = ["Brackets", "Symbols above groups", MULTI]
SIG_LAYOUTS_AR = ["أقواس", "رموز فوق المجموعات (* و#)", "رموز مقارنة بكل مجموعة (* # @ $)"]
REF_SYMBOLS = ["*", "#", "@", "$", "&", "§", "¶", "¥"]
BAR_STYLES = ["Outline + light fill", "Solid fill"]
BAR_STYLES_AR = ["إطار ملوّن وتعبئة فاتحة", "تعبئة كاملة"]
ERR_DIRS = ["Up", "Both"]
ERR_DIRS_AR = ["لأعلى فقط", "لأعلى ولأسفل"]
STAR_SCHEMES = ["Standard: 0.05 / 0.01 / 0.001 / 0.0001", "GraphPad: 0.0332 / 0.0021 / 0.0002 / 0.0001"]
LABEL_MODES = ["Wrap", "Rotate 45°", "Horizontal"]
LABEL_MODES_AR = ["التفاف السطر", "مائل 45°", "أفقي"]


@dataclass
class GroupFigSpec:
    groups: dict
    ylabel: str = ""
    xlabel: str = ""
    title: str = ""
    comparisons: list = field(default_factory=list)       # [(a, b, p)] — ALL computed pairs, including ns
    test_name: str = ""                                    # e.g. "one-way ANOVA with Tukey's test"
    paired: bool = False
    center: str = "mean"
    # appearance
    plot_type: str = ""
    error_bar: str = ""
    colors: dict = field(default_factory=dict)             # label -> hex
    fill_alpha: float = 0.30
    point_size: float = 6.0                                # points (diameter)
    marker: str = "o"
    point_edge: bool = True
    line_width: float = 1.3
    bar_width: float = field(default_factory=lambda: SETTINGS.bar_width)
    bar_style: str = ""                                    # "" = the global setting
    err_dir: str = ""                                      # "" = the global setting
    layout_locked: bool = False                            # True once the user chose the significance layout
    font_family: str = ""
    font_size: float = 0.0
    width_mm: float = 0.0                                  # 0 = automatic
    height_mm: float = 0.0
    y_min: float | None = None
    y_max: float | None = None
    y_log: bool = False
    label_mode: str = "Wrap"
    # significance
    sig_mode: str = "Significant pairs"
    sig_style: str = "Stars"
    sig_layout: str = "Brackets"
    star_scheme: str = STAR_SCHEMES[0]
    show_ns: bool = False
    ref1: str = ""                                         # reference group for symbols "*"
    ref2: str = ""                                         # second reference group for symbols "#"
    selected: list = field(default_factory=list)           # custom selection: ["a|||b", ...]
    caption: str = ""                                      # user-edited caption ("" = automatic)

    def copy(self):
        return copy.deepcopy(self)


# --------------------------------------------------------------------------- helpers
def pair_key(a, b):
    return f"{a}|||{b}"


def star_text(p, scheme=STAR_SCHEMES[0]):
    if p is None or (isinstance(p, float) and math.isnan(p)):
        return "ns"
    if scheme.startswith("GraphPad"):
        cuts = [(0.0001, "****"), (0.0002, "***"), (0.0021, "**"), (0.0332, "*")]
    else:
        cuts = [(0.0001, "****"), (0.001, "***"), (0.01, "**"), (0.05, "*")]
    for c, s in cuts:
        if p < c:
            return s
    return "ns"


def p_text(p):
    if p < 0.0001:
        return "p < 0.0001"
    if p < 0.001:
        return f"p = {p:.4f}"
    return f"p = {p:.3f}"


def sig_label(p, spec: GroupFigSpec, symbol="*"):
    st = star_text(p, spec.star_scheme)
    if symbol != "*" and st != "ns":
        st = symbol * len(st)
    if spec.sig_style == "Exact p":
        return p_text(p)
    if spec.sig_style == "Stars + exact p":
        return f"{st}\n{p_text(p)}" if st != "ns" else f"ns\n{p_text(p)}"
    return st


def _err(v, kind):
    n = len(v)
    if n < 2 or kind == "None":
        return 0.0, 0.0
    sd = np.std(v, ddof=1)
    if kind == "SEM":
        e = sd / math.sqrt(n)
    elif kind == "95% CI":
        e = stats.t.ppf(0.975, n - 1) * sd / math.sqrt(n)
    elif kind == "Range":
        m = v.mean()
        return m - v.min(), v.max() - m
    else:
        e = sd
    return e, e


def _tint(c, f=0.5):
    r, g, b, _ = mpl.colors.to_rgba(c)
    return (r + (1 - r) * f, g + (1 - g) * f, b + (1 - b) * f, 1.0)


def _darker(c, f=0.65):
    r, g, b, a = mpl.colors.to_rgba(c)
    return (r * f, g * f, b * f, 1)


def swarm_offsets(values, y_range, max_width=0.32, point_frac=0.035):
    """Deterministic bee-swarm: spread points with similar values sideways so none overlap."""
    v = np.asarray(values, float)
    n = len(v)
    if n == 0:
        return np.zeros(0)
    order = np.argsort(v)
    dy = point_frac * (y_range or 1.0)
    dx = 0.075
    placed_x, placed_y = [], []
    xs = np.zeros(n)
    for idx in order:
        y = v[idx]
        cands = [0.0]
        for k in range(1, 40):
            cands += [k * dx, -k * dx]
        for c in cands:
            if abs(c) > max_width:
                c = (np.random.default_rng(idx).uniform(-1, 1)) * max_width
                break
            ok = True
            for px, py in zip(placed_x, placed_y):
                if abs(px - c) < dx * 0.98 and abs(py - y) < dy:
                    ok = False
                    break
            if ok:
                break
        xs[idx] = c
        placed_x.append(c); placed_y.append(y)
    return xs


def stack_levels(intervals):
    """Assign each [x1, x2] interval to the lowest level where it does not overlap another (greedy, short spans first)."""
    order = sorted(range(len(intervals)), key=lambda i: (intervals[i][1] - intervals[i][0], intervals[i][0]))
    levels = [0] * len(intervals)
    occupied = {}
    for i in order:
        a, b = intervals[i]
        lvl = 0
        while any(not (b + 0.08 < c or a - 0.08 > d) for c, d in occupied.get(lvl, [])):
            lvl += 1
        occupied.setdefault(lvl, []).append((a, b))
        levels[i] = lvl
    return levels


def visible_comparisons(spec: GroupFigSpec):
    """Return list of (a, b, p) to draw as brackets according to the significance settings."""
    labels = list(spec.groups)
    comps = [(a, b, p) for a, b, p in spec.comparisons if a in labels and b in labels and p is not None and not np.isnan(p)]
    m = spec.sig_mode
    if m == "None" or not SETTINGS.show_significance:
        return []
    if m == "Custom selection":
        sel = set(spec.selected)
        return [c for c in comps if pair_key(c[0], c[1]) in sel or pair_key(c[1], c[0]) in sel]
    if m == "Versus reference group":
        refs = [r for r in (spec.ref1 or labels[0], spec.ref2) if r]
        comps = [c for c in comps if c[0] in refs or c[1] in refs]
    if m == "All pairs (with ns)" or spec.show_ns:
        return comps
    return [c for c in comps if star_text(c[2], spec.star_scheme) != "ns"]


def layout_of(spec):
    if SETTINGS.sig_layout in SIG_LAYOUTS and not getattr(spec, "layout_locked", False):
        return SETTINGS.sig_layout
    return spec.sig_layout


def reference_order(spec):
    """Reference groups for the symbol layout: * the control, # the disease model, then @, $ … each treatment in order."""
    from .figures import is_control
    labels = list(spec.groups)
    r1 = spec.ref1 if spec.ref1 in labels else next((l for l in labels if is_control(l)), labels[0])
    means = {l: np.nanmean(np.asarray(v, float)) if len(v) else np.nan for l, v in spec.groups.items()}
    if spec.ref2 in labels and spec.ref2 != r1:
        r2 = spec.ref2
    else:
        cand = [l for l in labels if l != r1 and not is_control(l)]
        sd = np.nanstd(np.asarray(spec.groups[r1], float), ddof=1) if len(spec.groups[r1]) > 1 else 1.0
        sd = sd if sd and np.isfinite(sd) else 1.0
        r2 = max(cand, key=lambda l: abs(means[l] - means[r1]) / sd if np.isfinite(means[l]) else -1) if cand else ""
    rest = [l for l in labels if l not in (r1, r2) and not is_control(l) and (not r2 or labels.index(l) > labels.index(r2))]
    return [r for r in [r1, r2] + rest if r]


def multi_marks(spec):
    """{group: "* # @"} — one symbol per reference the group differs from (p < alpha), as in GraphPad figures."""
    labels = list(spec.groups)
    refs = reference_order(spec)
    P = {}
    for a, b, p in spec.comparisons:
        if p is not None and np.isfinite(p):
            P[(a, b)] = P[(b, a)] = p
    out = {l: [] for l in labels}
    for k, ref in enumerate(refs):
        sym = REF_SYMBOLS[k % len(REF_SYMBOLS)]
        for l in labels:
            if l == ref or (k >= 1 and l == refs[0]):
                continue
            if k >= 2 and labels.index(l) < labels.index(ref):          # treatments: only the groups after them
                continue
            if k == 1 and labels.index(l) < labels.index(ref) and l not in refs:
                continue
            p = P.get((l, ref))
            if p is not None and p < SETTINGS.alpha:
                out[l].append(sym)
    return {l: " ".join(v) for l, v in out.items()}, refs


# --------------------------------------------------------------------------- render
def render(spec: GroupFigSpec, ax=None):
    """Draw the figure; with `ax` the plot is drawn into an existing axes (multi-panel figures)."""
    from matplotlib.figure import Figure
    from .figures import style_rc, group_colours

    labels = list(spec.groups)
    k = len(labels)
    pal = group_colours(labels)
    colors = [spec.colors.get(l, pal[i]) for i, l in enumerate(labels)]
    plot_type = spec.plot_type or SETTINGS.group_plot
    err_kind = spec.error_bar or SETTINGS.error_bar
    fs = spec.font_size or SETTINGS.font_size
    rc = style_rc()
    rc["font.size"] = fs
    if spec.font_family:
        rc["font.family"] = [spec.font_family, "DejaVu Sans"]
    arrs = [np.asarray(spec.groups[l], float) for l in labels]
    arrs = [a[~np.isnan(a)] for a in arrs]
    allv = np.concatenate([a for a in arrs if len(a)]) if any(len(a) for a in arrs) else np.array([0.0])
    vmin, vmax = float(allv.min()), float(allv.max())
    rng = (vmax - vmin) or abs(vmax) or 1.0

    width = spec.width_mm or (max(62.0, 30 + 14 * k * spec.bar_width / 0.6) if SETTINGS.fig_style == "Prism"
                              else max(SETTINGS.fig_width_mm, 26 + 22 * k))
    comps_vis = visible_comparisons(spec)
    n_levels = 0
    if comps_vis and layout_of(spec) == "Brackets":
        _idx = {l: i for i, l in enumerate(labels)}
        n_levels = max(stack_levels([(min(_idx[a], _idx[b]), max(_idx[a], _idx[b])) for a, b, _ in comps_vis])) + 1
    text_lines = 2 if spec.sig_style == "Stars + exact p" else 1
    level_mm = (fs * 0.3528) * (1.25 + 0.95 * (text_lines - 1)) + 1.2      # text height + gap, in mm
    height = spec.height_mm or max(SETTINGS.fig_height_mm, 70, width * (0.9 if SETTINGS.fig_style == "Prism" else 0.62),
                                   55 + n_levels * level_mm * 1.15)
    if not spec.height_mm and SETTINGS.fig_style == "Prism" and spec.label_mode in ("Wrap", "Rotate 45°") and \
            (spec.label_mode == "Rotate 45°" or max(len(str(l)) for l in labels) > 9):
        # rotated group names take room below the axis: keep the plot itself as tall as it would be without them
        height += max(len(str(l)) for l in labels) * fs * 0.3528 * 0.58 * 0.71 + (6 if spec.xlabel else 0)
    external = ax is not None
    with mpl.rc_context(rc):
        if external:
            fig = ax.figure
            height = ax.get_position().height * fig.get_size_inches()[1] / MM / 0.62   # so that axis_mm = axes height
        else:
            fig = Figure(figsize=(width * MM, height * MM))
            ax = fig.add_subplot(111)
        tops = []
        show_points = plot_type not in ("Bar (no points)", "Mean ± error only")
        prism = SETTINGS.fig_style == "Prism"
        outline = prism and (getattr(spec, "bar_style", "") or SETTINGS.bar_style).startswith("Outline")
        layout = layout_of(spec)
        P_MARKERS = ["o", "s", "^", "v", "D", "p", "h", "<"]
        for i, (lab, v, c) in enumerate(zip(labels, arrs, colors)):
            if not len(v):
                tops.append(np.nan)
                continue
            m = np.median(v) if spec.center == "median" else v.mean()
            lo_e, hi_e = _err(v, err_kind)
            if spec.center == "median" and err_kind != "None" and len(v) >= 2:   # a median goes with its IQR, never SD
                q1, q3 = np.percentile(v, [25, 75]); lo_e, hi_e = m - q1, q3 - m
            top = max(v.max() if show_points else m + hi_e, m + hi_e)
            if not show_points and err_kind == "None":
                top = m
            if plot_type.startswith("Bar") and prism:
                up_only = (getattr(spec, "err_dir", "") or SETTINGS.err_dir) == "Up"
                if outline:     # coloured outline, light fill, error bar in the same colour (GraphPad colour schemes)
                    edge = _darker(c, 0.92) if mpl.colors.to_hex(c).lower() != "#ffffff" else "black"
                    ax.bar(i, m, width=spec.bar_width, color=_tint(edge, 0.5), edgecolor=edge, linewidth=2.2, zorder=1)
                    ecol = edge
                else:
                    face = mpl.colors.to_rgba(c, 1.0) if not show_points else _tint(c, 0.55)
                    ax.bar(i, m, width=spec.bar_width, color=face, edgecolor="black", linewidth=1.6, zorder=1)
                    ecol = "black"
                if err_kind != "None":
                    ax.errorbar(i, m, yerr=[[0 if up_only else lo_e], [hi_e]], fmt="none", ecolor=ecol, capsize=6,
                                elinewidth=2.0 if outline else 1.6, capthick=2.0 if outline else 1.6, zorder=0.9 if up_only else 4)
            elif plot_type.startswith("Bar"):
                ax.bar(i, m, width=spec.bar_width, color=mpl.colors.to_rgba(c, spec.fill_alpha if show_points else 0.85),
                       edgecolor=_darker(c, 0.8), linewidth=spec.line_width, zorder=1)
                if err_kind != "None":
                    ax.errorbar(i, m, yerr=[[0 if not show_points else lo_e], [hi_e]], fmt="none", ecolor="black",
                                capsize=5, elinewidth=spec.line_width, capthick=spec.line_width, zorder=4)
            elif plot_type.startswith("Box"):
                bp = ax.boxplot(v, positions=[i], widths=spec.bar_width * 0.85, patch_artist=True, showfliers=not show_points,
                                medianprops=dict(color="black", lw=spec.line_width * 1.4),
                                whiskerprops=dict(lw=spec.line_width), capprops=dict(lw=spec.line_width),
                                boxprops=dict(lw=spec.line_width))
                bp["boxes"][0].set_facecolor(mpl.colors.to_rgba(c, spec.fill_alpha))
                bp["boxes"][0].set_edgecolor(_darker(c, 0.8))
                top = max(top, v.max())
            elif plot_type.startswith("Violin") and len(v) > 2:
                vp = ax.violinplot(v, positions=[i], widths=spec.bar_width * 1.1, showextrema=False)
                for b in vp["bodies"]:
                    b.set_facecolor(mpl.colors.to_rgba(c, spec.fill_alpha)); b.set_edgecolor(_darker(c, 0.8)); b.set_alpha(None)
                q1, med, q3 = np.percentile(v, [25, 50, 75])
                ax.plot([i, i], [q1, q3], c="black", lw=spec.line_width * 3, solid_capstyle="butt", zorder=4)
                ax.scatter([i], [med], c="white", s=20, zorder=5, edgecolor="black", linewidth=0.8)
                top = max(top, v.max())
            else:  # scatter / mean ± error
                ax.hlines(m, i - 0.26, i + 0.26, color="black", lw=spec.line_width * 1.5, zorder=5)
                if err_kind != "None":
                    ax.errorbar(i, m, yerr=[[lo_e], [hi_e]], fmt="none", ecolor="black", capsize=5,
                                elinewidth=spec.line_width, capthick=spec.line_width, zorder=5)
            if show_points:
                xo = swarm_offsets(v, rng, max_width=min(0.34, spec.bar_width * 0.55),
                                   point_frac=0.022 * spec.point_size / 6)
                sig = SETTINGS.fig_style == "Signature"
                if prism:
                    pc = c if mpl.colors.to_hex(c).lower() not in ("#ffffff", "#fff") else "black"
                    ax.scatter(i + xo, v, s=(spec.point_size * 1.05) ** 2, marker=P_MARKERS[i % len(P_MARKERS)]
                               if spec.marker == "o" else spec.marker, color=pc, edgecolor="black", linewidth=1.0,
                               zorder=3)
                    tops.append(top)
                    continue
                ax.scatter(i + xo, v, s=spec.point_size ** 2, marker=spec.marker, color=c,
                           edgecolor=("white" if sig else _darker(c)) if spec.point_edge else "none",
                           linewidth=0.8 if sig else 0.7, zorder=3, alpha=1.0 if sig else 0.95)
            tops.append(top)
        if spec.paired and k >= 2 and len({len(a) for a in arrs}) == 1:
            for row in zip(*[np.asarray(spec.groups[l], float) for l in labels]):
                ax.plot(range(k), row, color="#9AA5B1", lw=0.7, zorder=2)

        # axes / labels
        ax.set_xticks(range(k))
        if spec.label_mode == "Rotate 45°" or (prism and spec.label_mode == "Wrap" and max(len(str(l)) for l in labels) > 9):
            labs = labels       # one line each: slanted names stay parallel and never overlap (as in GraphPad)
            ax.set_xticklabels(labs, rotation=45, ha="right", rotation_mode="anchor", multialignment="right",
                               linespacing=1.0)
        elif spec.label_mode == "Horizontal":
            ax.set_xticklabels(labels)
        else:
            wrap = max(6, int((width - 20) / max(k, 1) / (fs * 0.24)))
            ax.set_xticklabels(["\n".join(textwrap.wrap(str(l), wrap, break_long_words=False, break_on_hyphens=False)) or str(l) for l in labels])
        ax.set_xlim(-0.6, k - 0.4)
        ax.set_ylabel(spec.ylabel)
        if spec.xlabel and not (prism and spec.xlabel.strip().lower() in ("group", "groups", "المجموعة", "المجموعات")):
            ax.set_xlabel(spec.xlabel)
        if spec.title:
            ax.set_title(spec.title, fontweight="bold")
        if spec.y_log:
            ax.set_yscale("log")
        bottom = 0 if (plot_type.startswith("Bar") and vmin >= 0) else None
        if bottom is not None:
            ax.set_ylim(bottom=0)

        # significance
        comps = visible_comparisons(spec)
        top_needed = (np.nanmax(tops) if np.isfinite(np.nanmax(tops)) else vmax) + 0.06 * rng
        if layout == MULTI and spec.sig_mode != "None" and SETTINGS.show_significance:
            marks, _ = multi_marks(spec)
            for i, l in enumerate(labels):
                if not marks[l] or np.isnan(tops[i]):
                    continue
                ax.text(i, tops[i] + 0.035 * rng, marks[l], ha="center", va="bottom", fontsize=fs * (1.12 if prism else 0.95),
                        fontweight="bold" if not prism else "normal")
                top_needed = max(top_needed, tops[i] + 0.13 * rng)
            comps = []
        if comps and layout == "Symbols above groups":
            refs = [(spec.ref1 or labels[0], "*")] + ([(spec.ref2, "#")] if spec.ref2 and spec.ref2 != (spec.ref1 or labels[0]) else [])
            marks = {l: [] for l in labels}
            for a, b, p in comps:
                for ref, sym in refs:
                    if ref in (a, b):
                        other = b if a == ref else a
                        if sym == "#" and other == (spec.ref1 or labels[0]):
                            continue
                        txt = sig_label(p, spec, sym)
                        if txt != "ns" or spec.show_ns:
                            marks[other].append((sym, txt))
            for i, l in enumerate(labels):
                if not marks[l] or np.isnan(tops[i]):
                    continue
                txt = "\n".join(t for _, t in sorted(marks[l]))
                ax.text(i, tops[i] + 0.03 * rng, txt, ha="center", va="bottom", fontsize=fs * (1.1 if prism else 0.95),
                        linespacing=1.0, fontweight="bold")
                top_needed = max(top_needed, tops[i] + (0.09 + 0.07 * (txt.count("\n"))) * rng)
        elif comps and layout == "Brackets":
            idx = {l: i for i, l in enumerate(labels)}
            ints = [(min(idx[a], idx[b]), max(idx[a], idx[b])) for a, b, _ in comps]
            levels = stack_levels(ints)
            axis_mm = height * 0.62
            step = level_mm * 1.0 * rng / max(axis_mm - level_mm * len(set(levels)), axis_mm * 0.25)
            base = vmax + 0.07 * rng
            h = 0.018 * rng
            level_y = {}
            prev = None
            for lvl in sorted(set(levels)):
                local = max(np.nanmax(tops[x1:x2 + 1]) for (x1, x2), l in zip(ints, levels) if l == lvl)
                y_l = max(local + 0.07 * rng, base)
                if prev is not None:
                    y_l = max(y_l, prev + step)
                level_y[lvl] = prev = y_l
            for (a, b, p), (x1, x2), lvl in zip(comps, ints, levels):
                y = level_y[lvl]
                ax.plot([x1 + 0.04, x1 + 0.04, x2 - 0.04, x2 - 0.04], [y, y + h, y + h, y],
                        lw=1.4 if prism else spec.line_width * 0.85,
                        c="black", clip_on=False, solid_capstyle="butt")
                txt = sig_label(p, spec)
                is_star = spec.sig_style == "Stars" and txt != "ns"
                ax.text((x1 + x2) / 2, y + h * (0.2 if is_star else 1.3), txt, ha="center", va="bottom",
                        fontsize=fs * (1.05 if is_star else 0.78), linespacing=0.95)
                top_needed = max(top_needed, y + step * 0.9)
        lo, hi = ax.get_ylim()
        new_hi = max(hi, top_needed)
        ax.set_ylim(lo if bottom is None else 0, new_hi)
        if spec.y_min is not None or spec.y_max is not None:
            ax.set_ylim(spec.y_min if spec.y_min is not None else ax.get_ylim()[0],
                        spec.y_max if spec.y_max is not None else ax.get_ylim()[1])
        if external:
            return ax
        if prism and not spec.width_mm and not spec.height_mm:
            _fit_axes(fig, ax, k, spec.bar_width, 52 + n_levels * level_mm * 1.15)
        else:
            fig.tight_layout()
    fig._mx_spec = spec
    return fig


def _fit_axes(fig, ax, k, bar_width, plot_h_mm):
    """GraphPad-like layout: the plot area has a fixed size per group (so bars sit close together whatever the length
    of the group names), and the figure grows around it to fit the axis title, the slanted names and the marks."""
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    slot = max(11.0, 15.0 * bar_width / 0.6)            # mm per group
    ax_w, ax_h = k * slot * MM, plot_h_mm * MM           # inches
    canvas = fig.canvas if hasattr(fig.canvas, "get_renderer") else FigureCanvasAgg(fig)
    pad = 2.5 * MM
    left = bottom = right = top = 3.0                    # provisional margins (inches), refined by measuring
    for _ in range(3):                                   # re-measure: text metrics can shift once the size changes
        Wn, Hn = left + ax_w + right, bottom + ax_h + top
        fig.set_size_inches(Wn, Hn)
        ax.set_position([left / Wn, bottom / Hn, ax_w / Wn, ax_h / Hn])
        r = canvas.get_renderer()
        bbs = [ax.get_tightbbox(r)] + [t.get_window_extent(r) for t in fig.texts]
        x0 = min(b.x0 for b in bbs) / fig.dpi; y0 = min(b.y0 for b in bbs) / fig.dpi
        x1 = max(b.x1 for b in bbs) / fig.dpi; y1 = max(b.y1 for b in bbs) / fig.dpi
        need = (left - x0 + pad, bottom - y0 + pad, x1 - (left + ax_w) + pad, y1 - (bottom + ax_h) + pad)
        need = tuple(max(v, pad) for v in need)
        if all(abs(n - o) < 0.01 for n, o in zip(need, (left, bottom, right, top))):
            break
        left, bottom, right, top = need


def render_panels(specs: list, ncols=None, letters=True):
    """Several group figures side by side in one publication figure, labelled A, B, C… (vector, editable fonts)."""
    from matplotlib.figure import Figure
    from .figures import style_rc
    n = len(specs)
    ncols = ncols or min(3, n)
    nrows = math.ceil(n / ncols)
    k = max(len(sp.groups) for sp in specs)
    w_panel = max(62.0, 24 + 15 * k)
    longest = max(len(str(l)) for sp in specs for l in sp.groups)
    fs0 = max((sp.font_size or SETTINGS.font_size) for sp in specs)
    char_mm = fs0 * 0.3528 * (0.74 if SETTINGS.fig_style == "Prism" else 0.6)      # bold labels are wider
    if longest <= 12:      # short names (Group 1…): widen the panel so they fit side by side
        w_panel = max(w_panel, 26 + k * (longest * char_mm + 3))
    rot = k > 3 and longest > 12 or (k > 1 and longest * char_mm + 3 > (w_panel - 26) / k)
    h_panel = max(62.0, w_panel * 0.85) + (min(longest, 30) * 1.3 if rot else 8)   # room for slanted group names
    with mpl.rc_context(style_rc()):
        fig = Figure(figsize=(w_panel * ncols * MM, h_panel * nrows * MM))
        axes = fig.subplots(nrows, ncols, squeeze=False)
        for i, sp in enumerate(specs):
            ax = axes[i // ncols][i % ncols]
            sp2 = sp.copy(); sp2.xlabel = ""; sp2.label_mode = "Rotate 45°" if rot else sp2.label_mode
            if len(sp2.ylabel) > 24:       # long measurement names: two lines on the y axis
                sp2.ylabel = "\n".join(textwrap.wrap(sp2.ylabel, max(18, len(sp2.ylabel) // 2 + 2), break_long_words=False))
            render(sp2, ax=ax)
        for j in range(n, nrows * ncols):
            axes[j // ncols][j % ncols].axis("off")
        fig.tight_layout(w_pad=2.5, h_pad=2.5, rect=(0, 0, 1, 0.97))
        if letters:   # panel letters above the y-axis label, aligned on the left edge of each panel
            from matplotlib.backends.backend_agg import FigureCanvasAgg
            canvas = fig.canvas if hasattr(fig.canvas, "get_renderer") else FigureCanvasAgg(fig)
            canvas.draw()
            r = canvas.get_renderer()
            for i in range(n):
                ax = axes[i // ncols][i % ncols]
                x0 = min(ax.yaxis.label.get_window_extent(r).x0, ax.get_window_extent(r).x0) / fig.bbox.width
                y1 = ax.get_position().y1
                fig.text(max(x0 - 0.005, 0.002), min(y1 + 0.03, 0.995), chr(65 + i), fontsize=(specs[i].font_size or SETTINGS.font_size) + 5,
                         fontweight="bold", va="top", ha="left")
    fig._mx_panels = specs
    return fig


# --------------------------------------------------------------------------- caption
def auto_caption(spec: GroupFigSpec, lang="en"):
    labels = list(spec.groups)
    ns = [int(np.sum(~np.isnan(np.asarray(spec.groups[l], float)))) for l in labels]
    n_txt = f"n = {ns[0]} per group" if len(set(ns)) == 1 else "n = " + ", ".join(map(str, ns))
    pt = spec.plot_type or SETTINGS.group_plot
    err = spec.error_bar or SETTINGS.error_bar
    center = "median" if spec.center == "median" else "mean"
    comps = visible_comparisons(spec)
    scheme = spec.star_scheme
    cuts = ("*p < 0.0332, **p < 0.0021, ***p < 0.0002, ****p < 0.0001" if scheme.startswith("GraphPad")
            else "*p < 0.05, **p < 0.01, ***p < 0.001, ****p < 0.0001")
    if lang == "ar":
        what = {"Box + points": "الصندوق يمثل الوسيط والمدى الربيعي", "Violin + points": "شكل الكمان يمثل توزيع القيم مع الوسيط والمدى الربيعي"}.get(
            pt, f"{'الأعمدة' if pt.startswith('Bar') else 'الخط الأفقي'} = {'الوسيط' if center == 'median' else 'المتوسط'}"
                + ("" if err == "None" else " مع المدى الربيعي" if center == "median" else f" ± {err}"))
        s = f"{spec.ylabel} في المجموعات ({len(labels)}). {what}"
        if pt not in ("Bar (no points)", "Mean ± error only"):
            s += "، والنقاط قيم فردية"
        s += f" ({n_txt})."
        if spec.test_name:
            s += f" الاختبار: {spec.test_name}."
        if layout_of(spec) == MULTI:
            marks, refs = multi_marks(spec)
            used = {x for v in marks.values() for x in v.split()}
            pairs = [(REF_SYMBOLS[k], r) for k, r in enumerate(refs) if REF_SYMBOLS[k] in used]
            s += " " + "، ".join(f"{y} p < {SETTINGS.alpha:g} مقارنة بـ {r}" for y, r in pairs) + "."
            return s
        if comps:
            if layout_of(spec) == "Symbols above groups":
                r1 = spec.ref1 or labels[0]
                s += f" * مقارنة بـ {r1}" + (f"، # مقارنة بـ {spec.ref2}" if spec.ref2 and spec.ref2 != r1 else "") + "."
            s += f" {cuts}; ns غير دال."
        return s
    if pt == "Box + points":
        what = "Boxes show median and interquartile range, whiskers 1.5 × IQR"
    elif pt == "Violin + points":
        what = "Violins show the distribution with median and interquartile range"
    else:
        what = f"{'Bars' if pt.startswith('Bar') else 'Horizontal lines'} show the {center}" + (
            "" if err == "None" else " with interquartile range" if center == "median" else f" ± {err}")
    s = f"{spec.ylabel} across the {len(labels)} groups. {what}"
    if pt not in ("Bar (no points)", "Mean ± error only"):
        s += "; dots are individual values"
    s += f" ({n_txt})."
    if spec.test_name:
        s += f" {spec.test_name[0].upper() + spec.test_name[1:]}."
    if layout_of(spec) == MULTI:
        marks, allrefs = multi_marks(spec)
        used = {x for v in marks.values() for x in v.split()}
        pairs = [(REF_SYMBOLS[k], r) for k, r in enumerate(allrefs) if REF_SYMBOLS[k] in used]
        s += " " + "; ".join(f"{y}p < {SETTINGS.alpha:g} versus {r}" for y, r in pairs) + "."
        return s
    if comps:
        if layout_of(spec) == "Symbols above groups":
            r1 = spec.ref1 or labels[0]
            s += f" * versus {r1}" + (f"; # versus {spec.ref2}" if spec.ref2 and spec.ref2 != r1 else "") + "."
        if spec.sig_style != "Exact p":
            s += f" {cuts}" + ("; ns, not significant." if spec.show_ns or spec.sig_mode == "All pairs (with ns)" else ".")
    return s


def caption_for(spec: GroupFigSpec):
    return spec.caption or auto_caption(spec, "en")
