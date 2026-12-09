"""v2.5: Excel sheets with one column per group (Prism column tables) and the GraphPad Prism figure look."""
import os

import numpy as np
import pandas as pd

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
G = ["Normal control", "Disease group", "Disease+treatment low", "Disease+treatment high"]


def workbook(path):
    """Two marker sheets with groups as columns (n = 3–5, values that repeat), and a sheet with titled blocks,
    '-----' for missing animals, a 'Rat n' label column and L / R kidney sub-columns."""
    rng = np.random.default_rng(1)
    with pd.ExcelWriter(path) as xw:
        u = pd.DataFrame([[np.nan] * 4], columns=G)
        cols = {g: list(np.round(rng.normal(m, 4, 4))) for g, m in zip(G, (30, 65, 60, 40))}
        cols[G[0]] = [30, 42, 30, 30]
        pd.DataFrame(cols).to_excel(xw, sheet_name="Urea", index=False, startrow=2, startcol=3)
        c = pd.DataFrame({G[0]: [0.40, 0.41, 0.40, 0.40, None], G[1]: [0.53, 0.40, 0.48, 0.54, None],
                          G[2]: [0.43, 0.41, 0.50, 0.45, None], G[3]: [0.40, 0.40, 0.36, 0.39, 0.44]})
        c.to_excel(xw, sheet_name="creatinine", index=False)
        grid = [[None] * 6 for _ in range(16)]
        grid[0][2] = "Rats' weight at the beginning of experiment (by g)"
        grid[2][1:6] = ["Group 2", "Group 1", "R/G", None, None][:5]
        grid[2] = [None, "Group 2", "Group 1", "R/G", None, None]
        for i, (a, b) in enumerate([(182, 189), (198, 192), (202, "-----")]):
            grid[3 + i] = [None, a, b, f"Rat {i + 1}", None, None]
        grid[8][2] = "Rats' kidney weight after experiment (by g)"
        grid[10] = [None, "Group 2", None, "Group 1", None, "R/G"]
        grid[11] = [None, "L", "R", "L", "R", "Rat 1"]
        grid[12] = [None, 1.3, 1.3, 0.8, 0.8, None]
        grid[13] = [None, "L", "R", "L", "R", "Rat 2"]
        grid[14] = [None, 1.3, 1.4, 0.8, 0.7, None]
        pd.DataFrame(grid).to_excel(xw, sheet_name="weight", index=False, header=False)
    return path


def test_column_per_group_sheets(tmp_path):
    from medstatix.core import smartimport as SI
    p = workbook(str(tmp_path / "w.xlsx"))
    d, rep = SI.smart_read_excel(p, "Urea")
    assert list(d.columns) == ["ID", "Group", "Subject", "Urea"] and list(d["Group"].cat.categories) == G
    assert len(d) == 16 and "Each column was a group" in rep[0]["en"]
    d, _ = SI.smart_read_excel(p, "creatinine")
    assert d.groupby("Group", observed=True).size().tolist() == [4, 4, 4, 5]
    both, rep, sheets = SI.read_all_group_sheets(p)
    assert sheets == ["Urea", "creatinine"] and {"Urea", "Creatinine"} <= set(both.columns)
    w, _ = SI.smart_read_excel(p, "weight")
    assert list(w["Group"].cat.categories) == ["Group 1", "Group 2"]
    first = "Weight at the beginning of experiment (g)"
    assert w.loc[w.Group == "Group 1", first].dropna().tolist() == [189, 192]       # '-----' is a missing animal
    assert w.loc[w.Group == "Group 2", "Kidney weight after experiment (g) (R)"].tolist()[:2] == [1.3, 1.4]


def test_decimal_columns_are_not_groups():
    from medstatix.core.smartimport import guess_roles
    df = pd.DataFrame({"A": [0.40, 0.41, 0.40], "B": [1, 2, 1], "C": [3.1, 2.2, 5.0]})
    r = guess_roles(df)
    assert "A" in r["measure"] and "B" in r["group"]


def test_prism_look(tmp_path):
    from medstatix.core.settings import SETTINGS
    from medstatix.core import smartimport as SI
    from medstatix.core.advisor import auto_analyze
    from medstatix.plots.figures import group_colours
    old = (SETTINGS.fig_style, SETTINGS.palette, SETTINGS.group_plot)
    SETTINGS.fig_style, SETTINGS.palette, SETTINGS.group_plot = "Prism", "Prism", "Bar + points"
    try:
        assert group_colours(G)[0] == "#FFFFFF" and len(set(group_colours(G))) == 4
        both, _, _ = SI.read_all_group_sheets(workbook(str(tmp_path / "w.xlsx")))
        res, aid = auto_analyze(both, "Urea", "Group")
        fig = next(b.content for b in res.blocks if b.kind == "figure")
        ax = fig.axes[0]
        assert ax.spines["left"].get_linewidth() >= 1.5 and not ax.xaxis._major_tick_kw.get("gridOn", False)
        markers = {c.get_paths()[0].vertices.shape[0] for c in ax.collections if c.get_offsets().shape[0]}
        assert len(markers) >= 3                               # a different symbol for each group, as in Prism
        assert ax.get_xlabel() == ""                            # no "Group" axis title
        fig.savefig(str(tmp_path / "f.png"))
    finally:
        SETTINGS.fig_style, SETTINGS.palette, SETTINGS.group_plot = old
