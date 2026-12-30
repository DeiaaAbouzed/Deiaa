"""v2.7: more automatic modes and manual tools in the research-image studio, sharper statistics figures, exact export."""
import os

import numpy as np

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def noisy_photo(seed=0):
    from skimage import data
    rng = np.random.default_rng(seed)
    img = data.coffee()[::2, ::2].astype(float) / 255
    H, W = img.shape[:2]
    yy, xx = np.mgrid[:H, :W]
    vig = 1 - 1.1 * (((yy - H / 2) / H) ** 2 + ((xx - W / 2) / W) ** 2)
    bad = np.clip(img * vig[..., None] * 0.6 + 0.1 + rng.normal(0, 0.05, img.shape), 0, 1)
    return (bad * 255).astype(np.uint8)


def test_modes_and_manual_ops():
    from medstatix.imaging import general as GN, enhance as EN
    img = noisy_photo()
    f = GN.to_f(img)
    n0 = EN.noise_sigma(f)
    for mode in EN.MODES:
        out, done = GN.apply(img, EN.mode_steps(mode, f, "photo"), "photo")
        assert out.shape == img.shape and out.dtype == np.uint8 and done
    out, _ = GN.apply(img, EN.mode_steps("clean", f), "photo")
    assert EN.noise_sigma(GN.to_f(out)) < n0 * 0.4                       # strong noise reduction
    out, _ = GN.apply(img, EN.mode_steps("smart", f), "photo")
    assert EN.score(GN.to_f(out)) > EN.score(f)                          # better by the ranking measure
    for m in EN.DENOISE_METHODS:
        o, _ = EN.op_denoise2(f, m, 0.7)
        assert EN.noise_sigma(o) < n0
    lift, _ = EN.op_shadows_highlights(f, shadows=0.8)
    assert np.median(lift) > np.median(f)
    warm, _ = EN.op_temperature(f, temperature=0.8)
    assert warm[..., 0].mean() - warm[..., 2].mean() > f[..., 0].mean() - f[..., 2].mean()
    rot, _ = EN.op_rotate90(f, 1)
    assert rot.shape[:2] == f.shape[1::-1]


def test_strength_and_blots():
    from medstatix.imaging import general as GN, enhance as EN
    img = noisy_photo(1)
    f = GN.to_f(img)
    auto = EN.mode_steps("vivid", f)
    zero, _ = GN.apply(img, [{"op": "mark", "params": {}}] + auto + [{"op": "mix", "params": {"strength": 0.0}}], "photo")
    assert np.abs(zero.astype(int) - img.astype(int)).max() <= 1        # 0 % = the original
    half, log = GN.apply(img, [{"op": "mark", "params": {}}] + auto + [{"op": "mix", "params": {"strength": 0.5}}], "photo")
    full, _ = GN.apply(img, auto, "photo")
    assert 0 < np.abs(half.astype(int) - img.astype(int)).mean() < np.abs(full.astype(int) - img.astype(int)).mean()
    text = GN.FigureLog(kind="photo", steps=log).methods_text()
    assert "50% strength" in text and "No local editing" in text
    # blots: the new non-linear tools are refused unless expert mode
    out, done = GN.apply(img, [{"op": "dehaze", "params": {"strength": 0.5}}, {"op": "levels", "params": {}}], "blot")
    assert [d["op"] for d in done] == ["levels"]


def test_statistics_figure_export(tmp_path):
    from PIL import Image
    from medstatix.plots.groupfig import GroupFigSpec, render
    from medstatix.report.export import export_figure
    g = {"Control": [1, 1.2, 0.9, 1.1], "Model": [3, 3.4, 2.8, 3.1], "Drug": [2, 2.1, 1.8, 2.3]}
    fig = render(GroupFigSpec(groups=g, ylabel="MDA (nmol/mg)", comparisons=[("Control", "Model", 0.001)]))
    p = str(tmp_path / "f.tif")
    export_figure(fig, p, 600, 85)
    im = Image.open(p)
    assert im.size[0] == round(85 / 25.4 * 600) and im.mode == "RGB" and round(im.info["dpi"][0]) == 600
    export_figure(fig, str(tmp_path / "f.svg"), 600, 85)
    assert "<text" in open(tmp_path / "f.svg", encoding="utf-8").read()     # editable text, not outlines
    export_figure(fig, str(tmp_path / "f.pdf"), 600)
    assert b"TrueType" in open(tmp_path / "f.pdf", "rb").read() or b"FontFile2" in open(tmp_path / "f.pdf", "rb").read()


def test_studio_ui(tmp_path):
    from PIL import Image
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from medstatix.ui.figure_studio import FigureStudio
    p = str(tmp_path / "photo.png")
    Image.fromarray(noisy_photo(2)).save(p)
    w = FigureStudio()
    qs = QSettings("MedStatix", "MedStatixPro"); old = qs.value("image_presets")
    try:
        w.add_paths([p]); w._update()
        assert len(w.mode_keys) >= 9 and w.modes.count() == len(w.mode_keys)
        assert any(w.modes.item(i).text().startswith("⭐") for i in range(w.modes.count()))
        w.modes.setCurrentRow(w.mode_keys.index("clean")); w.sl["shadows"].setValue(40); w.sl["temperature"].setValue(20)
        w._update()
        ops = [s["op"] for s in w.log.steps]
        assert "shadows_highlights" in ops and "temperature" in ops and "denoise2" in ops
        w.auto_noise(); assert w.sl["denoise"].value() > 0
        st = w.current_settings()
        w.reset(); assert w.sl["shadows"].value() == 0
        w.apply_settings(st); assert w.sl["shadows"].value() == 40
        for i in range(w.cmp.count()):
            w.cmp.setCurrentIndex(i); w._show()
        out, log, dpi = w.render_full(p)
        assert out.ndim == 3 and dpi
    finally:
        if old is None:
            qs.remove("image_presets")
        w.close(); w.deleteLater(); app.processEvents()
