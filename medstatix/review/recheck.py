"""Re-check the significance reported in a table from the published mean, SD (or SEM) and n alone.

With only summary statistics the parametric procedures can be recomputed exactly: one-way ANOVA, Welch's ANOVA,
Tukey-Kramer and Games-Howell comparisons, and Bartlett's test of equal variances. Non-parametric tests need the raw
values, so a marker the authors analysed with Kruskal-Wallis is re-checked parametrically and the report says so."""
from __future__ import annotations

import itertools
import math
import re
from dataclasses import dataclass, field

import numpy as np
from scipy import stats

from ..plots.figures import is_control


@dataclass
class Recheck:
    marker: str
    groups: list
    mean: dict
    sd: dict
    n: dict
    test: str = ""
    stat: str = ""
    p: float = float("nan")
    bartlett_p: float = float("nan")
    sd_ratio: float = float("nan")
    posthoc: str = ""
    pairs: dict = field(default_factory=dict)        # (a, b) → p
    control: str = ""
    model: str = ""
    mismatches: list = field(default_factory=list)   # (group, versus, reported, recomputed p)
    notes: list = field(default_factory=list)
    revised: dict = field(default_factory=dict)      # group → corrected cell text


def anova_summary(m, s, n):
    m, s, n = map(np.asarray, (m, s, n))
    k, N = len(m), n.sum()
    gm = (n * m).sum() / N
    ssb = (n * (m - gm) ** 2).sum(); ssw = ((n - 1) * s ** 2).sum()
    dfb, dfw = k - 1, N - k
    F = (ssb / dfb) / (ssw / dfw) if ssw > 0 else float("inf")
    return F, dfb, dfw, stats.f.sf(F, dfb, dfw), ssw / dfw


def welch_summary(m, s, n):
    m, s, n = map(np.asarray, (m, s, n))
    k = len(m)
    w = n / s ** 2
    mw = (w * m).sum() / w.sum()
    lam = ((1 - w / w.sum()) ** 2 / (n - 1)).sum()
    F = ((w * (m - mw) ** 2).sum() / (k - 1)) / (1 + 2 * (k - 2) / (k ** 2 - 1) * lam)
    df2 = (k ** 2 - 1) / (3 * lam)
    return F, k - 1, df2, stats.f.sf(F, k - 1, df2)


def bartlett_summary(s, n):
    s, n = np.asarray(s, float), np.asarray(n, float)
    k, N = len(s), n.sum()
    sp2 = ((n - 1) * s ** 2).sum() / (N - k)
    num = (N - k) * math.log(sp2) - ((n - 1) * np.log(s ** 2)).sum()
    den = 1 + (1 / (3 * (k - 1))) * ((1 / (n - 1)).sum() - 1 / (N - k))
    T = num / den
    return T, stats.chi2.sf(T, k - 1)


def tukey_kramer(m, n, mse, dfw):
    k = len(m)
    out = {}
    for i, j in itertools.combinations(range(k), 2):
        se = math.sqrt(mse / 2 * (1 / n[i] + 1 / n[j]))
        q = abs(m[i] - m[j]) / se if se > 0 else float("inf")
        out[(i, j)] = float(stats.studentized_range.sf(q, k, dfw))
    return out


def games_howell(m, s, n):
    k = len(m)
    out = {}
    for i, j in itertools.combinations(range(k), 2):
        vi, vj = s[i] ** 2 / n[i], s[j] ** 2 / n[j]
        se = math.sqrt((vi + vj) / 2)
        q = abs(m[i] - m[j]) / se if se > 0 else float("inf")
        df = (vi + vj) ** 2 / (vi ** 2 / (n[i] - 1) + vj ** 2 / (n[j] - 1))
        out[(i, j)] = float(stats.studentized_range.sf(q, k, df))
    return out


def _sym(p, c, levels=True):
    if p is None or not np.isfinite(p) or p >= 0.05:
        return ""
    if not levels:
        return c
    return c * (4 if p < 0.0001 else 3 if p < 0.001 else 2 if p < 0.01 else 1)


def _model_word(model):
    w = re.split(r"[\s+/(),-]+", model.strip())
    return w[0].lower() if w and len(w[0]) > 2 else model.lower()


def recheck(marker, n_default: int, err: str = "SD", control: str = "", model: str = "") -> Recheck | None:
    """marker: extract.Marker. err: what the ± value is (SD or SEM)."""
    groups = [g for g in marker.groups if marker.cells.get(g) is not None]
    if len(groups) < 2:
        return None
    n = {g: int(marker.n.get(g) or n_default or 0) for g in groups}
    if any(v < 2 for v in n.values()):
        return None
    mean = {g: marker.cells[g].mean for g in groups}
    sd = {g: marker.cells[g].err * (math.sqrt(n[g]) if err == "SEM" else 1.0) for g in groups}
    R = Recheck(marker.name, groups, mean, sd, n)
    if any(v <= 0 for v in sd.values()):
        R.notes.append("A group has an SD of zero, which is not possible for biological measurements with n > 1; "
                       "check the value (perhaps rounding, or SEM written as SD).")
        return R
    m = [mean[g] for g in groups]; s = [sd[g] for g in groups]; nn = [n[g] for g in groups]
    R.sd_ratio = max(s) / min(s)
    if len(groups) >= 3:
        T, R.bartlett_p = bartlett_summary(s, nn)
    hetero = (len(groups) >= 3 and R.bartlett_p < 0.05) or R.sd_ratio > 3
    if len(groups) == 2:
        if hetero:
            t, p = stats.ttest_ind_from_stats(m[0], s[0], nn[0], m[1], s[1], nn[1], equal_var=False)
            R.test, R.stat = "Welch's t-test", f"t = {t:.2f}"
        else:
            t, p = stats.ttest_ind_from_stats(m[0], s[0], nn[0], m[1], s[1], nn[1], equal_var=True)
            R.test, R.stat = "Student's t-test", f"t({nn[0] + nn[1] - 2}) = {t:.2f}"
        R.p = float(p); R.pairs = {(groups[0], groups[1]): float(p), (groups[1], groups[0]): float(p)}
    else:
        if hetero:
            F, d1, d2, p = welch_summary(m, s, nn)
            R.test, R.stat, R.posthoc = "Welch's ANOVA", f"F({d1}, {d2:.1f}) = {F:.2f}", "Games-Howell"
            raw = games_howell(m, s, nn)
        else:
            F, d1, d2, p, mse = anova_summary(m, s, nn)
            R.test, R.stat, R.posthoc = "one-way ANOVA", f"F({d1}, {d2}) = {F:.2f}", "Tukey-Kramer"
            raw = tukey_kramer(m, nn, mse, d2)
        R.p = float(p)
        for (i, j), pv in raw.items():
            R.pairs[(groups[i], groups[j])] = R.pairs[(groups[j], groups[i])] = pv
    for g in groups:      # CV check: a CV above ~50–100 % in a positive measure points to skewed data
        if mean[g] > 0 and sd[g] / mean[g] > 0.75:
            R.notes.append(f"{g}: SD is {100 * sd[g] / mean[g]:.0f} % of the mean, so the data are probably skewed; "
                           "median (IQR) with a non-parametric test may suit this marker better.")
            break
    # control and model groups, and the symbols the authors wrote
    R.control = control if control in groups else next((g for g in groups if is_control(g)), groups[0])
    marked = [g for g in groups if "*" in marker.cells[g].marks]
    hashed = any("#" in marker.cells[g].marks for g in groups)
    if model in groups:
        R.model = model
    elif hashed:
        cands = [g for g in marked if "#" not in marker.cells[g].marks] or [g for g in groups if g != R.control]
        c_sd = sd[R.control] or 1
        R.model = max(cands, key=lambda g: abs(mean[g] - mean[R.control]) / c_sd) if cands else ""
    levels = any(len(m) > 1 for g in groups for m in re.findall(r"\*+|#+", marker.cells[g].marks))
    mw = _model_word(R.model) if R.model else ""
    with_model = [g for g in groups if mw and mw in g.lower() and g != R.model]
    for g in groups:
        cell = marker.cells[g]
        txt = cell.text
        star = _sym(R.pairs.get((g, R.control)), "*", levels) if g != R.control else ""
        check_hash = bool(R.model) and g not in (R.control, R.model) and (not with_model or g in with_model)
        hsh = _sym(R.pairs.get((g, R.model)), "#", levels) if check_hash else ""
        has_letters = bool(cell.marks) and cell.marks.isalpha()
        if not has_letters:
            if g != R.control and (("*" in cell.marks) != bool(star)):
                R.mismatches.append((g, R.control, "significant" if "*" in cell.marks else "not significant",
                                     R.pairs.get((g, R.control))))
            if check_hash and (("#" in cell.marks) != bool(hsh)):
                R.mismatches.append((g, R.model, "significant" if "#" in cell.marks else "not significant",
                                     R.pairs.get((g, R.model))))
        base = re.sub(r"[\s*#$@†‡§a-e,^]*$", "", txt) if cell.marks else txt.rstrip()
        keep = "" if check_hash or not R.model else "".join(ch for ch in cell.marks if ch == "#")
        R.revised[g] = base + star + (hsh or keep)
    if any(marker.cells[g].marks.isalpha() for g in groups if marker.cells[g].marks):
        R.notes.append("The table uses letters (a, b, c) for significance; compare the pairwise p values below with them.")
    return R


def fmt(p):
    if p is None or not np.isfinite(p):
        return "—"
    return "< 0.001" if p < 0.001 else f"{p:.3f}"
