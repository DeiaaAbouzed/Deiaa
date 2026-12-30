"""v2.7 enhancement toolkit for research images: more automatic modes and more manual controls.

Every operation is still global (the same mapping or filter over the whole image), logged and written into the methods
text. Nothing is painted, cloned or synthesised. The operations are registered in ``general.OPS`` so the existing
pipeline (apply / process / FigureLog / batch) uses them unchanged.

Automatic modes (``MODES``) are built from measurements of the image (noise level, brightness, haze, uneven lighting,
colour cast), so "Smart" adapts to each picture, and the other modes give clearly different, named looks the user can
compare side by side. ``score`` ranks the candidates for the ⭐ recommendation."""
from __future__ import annotations

import math
import warnings

import numpy as np
from scipy import ndimage as ndi
from skimage import color, restoration

# ----------------------------------------------------------------------------- helpers


def _L(f):
    """Lightness 0–1 (CIE L*/100) and the Lab image."""
    lab = color.rgb2lab(np.clip(f, 0, 1))
    return lab[..., 0] / 100.0, lab


def _lab2rgb(lab):
    with warnings.catch_warnings():          # tiny out-of-gamut values are clipped, which is what we want
        warnings.simplefilter("ignore")
        return np.clip(color.lab2rgb(lab), 0, 1)


def _from_L(lab, L):
    lab = lab.copy()
    lab[..., 0] = np.clip(L, 0, 1) * 100.0
    return _lab2rgb(lab)


def _blur(x, sigma):
    if x.ndim == 3:
        return np.stack([ndi.gaussian_filter(x[..., c], sigma) for c in range(x.shape[2])], -1)
    return ndi.gaussian_filter(x, sigma)


def _size(f):
    return max(f.shape[:2])


def noise_sigma(f):
    from .core import noise_sigma as ns
    return ns(f)


def haze_level(f):
    """Mean of the dark channel (He et al., 2009) on a 15-px window: high in hazy / washed-out photographs."""
    dark = ndi.minimum_filter(f.min(2), size=max(3, int(_size(f) / 60)))
    return float(dark.mean())


def unevenness(f):
    """Spread of the large-scale lighting (vignetting, one bright side) relative to its mean."""
    L, _ = _L(f)
    bg = ndi.gaussian_filter(L, _size(f) / 8)
    return float((np.percentile(bg, 95) - np.percentile(bg, 5)) / max(bg.mean(), 1e-3))


def colour_cast(f):
    """How far the average colour of mid-tones is from neutral (Lab a*, b* distance)."""
    L, lab = _L(f)
    m = (L > 0.2) & (L < 0.9)
    if m.mean() < 0.05:
        return 0.0
    return float(np.hypot(lab[..., 1][m].mean(), lab[..., 2][m].mean()))


def measure(f) -> dict:
    L, _ = _L(f)
    return {"noise": noise_sigma(f), "median": float(np.median(L)), "haze": haze_level(f), "uneven": unevenness(f),
            "cast": colour_cast(f), "contrast": float(L.std()),
            "dark_frac": float((L < 0.25).mean()), "bright_frac": float((L > 0.9).mean())}


# ----------------------------------------------------------------------------- light


def op_exposure(f, ev=0.0):
    """Exposure in stops with a soft shoulder, so highlights roll off instead of clipping."""
    if not ev:
        return f, {"ev": 0.0}
    g = 2.0 ** float(ev)
    x = f * g
    if ev > 0:      # soft knee above 0.8: highlights compress instead of clipping
        k = np.maximum(x - 0.8, 0)
        x = np.where(x > 0.8, 0.8 + 0.2 * (1 - np.exp(-k / 0.2)), x)
    return np.clip(x, 0, 1), {"ev": round(float(ev), 2)}


def op_shadows_highlights(f, shadows=0.0, highlights=0.0, radius=0.02):
    """Lift dark regions and recover bright ones using a smooth (large-radius) lightness mask, colour preserved."""
    if not shadows and not highlights:
        return f, {}
    L, lab = _L(f)
    base = ndi.gaussian_filter(L, max(2.0, radius * _size(f)))
    sm = np.clip(1 - base / 0.5, 0, 1) ** 1.5           # 1 in the shadows, 0 above mid-grey
    hm = np.clip((base - 0.5) / 0.5, 0, 1) ** 1.5       # 1 in the highlights
    L2 = L + shadows * 0.55 * sm * (1 - L) * L ** 0.35 - highlights * 0.45 * hm * L
    return _from_L(lab, L2), {"shadows": round(shadows, 2), "highlights": round(highlights, 2)}


def op_curve(f, midtones=0.0, blacks=0.0, whites=0.0):
    """Tone curve: black / white points and a mid-tone (gamma-like) lift, the same for every channel."""
    lo, hi = 0.12 * blacks, 1 - 0.12 * whites
    x = np.clip((f - lo) / max(hi - lo, 0.2), 0, 1)
    if midtones:
        x = x ** (2.0 ** (-midtones))
    return x, {"midtones": midtones, "blacks": blacks, "whites": whites}


def op_clarity(f, amount=0.3, radius=0.015):
    """Mid-tone local contrast (large-radius unsharp on lightness, weighted away from shadows and highlights)."""
    if not amount:
        return f, {}
    L, lab = _L(f)
    base = ndi.gaussian_filter(L, max(2.0, radius * _size(f)))
    w = 1 - np.abs(L - 0.5) * 2 * 0.8
    return _from_L(lab, L + amount * w * (L - base)), {"amount": round(amount, 2)}


def op_dehaze(f, strength=0.5):
    """Haze / veil removal with the dark-channel prior (He, Sun & Tang 2009), transmission smoothed, blended."""
    if not strength:
        return f, {}
    win = max(3, int(_size(f) / 60))
    dark = ndi.minimum_filter(f.min(2), size=win)
    n = max(1, int(dark.size * 0.001))
    idx = np.argpartition(dark.ravel(), -n)[-n:]
    A = np.clip(f.reshape(-1, 3)[idx].mean(0), 0.5, 1.0)
    t = 1 - 0.95 * ndi.minimum_filter((f / A).min(2), size=win)
    t = ndi.gaussian_filter(t, win)
    t = np.clip(t, 0.35, 1)[..., None]
    J = (f - A) / t + A
    out = (1 - strength) * f + strength * J
    return np.clip(out, 0, 1), {"strength": round(strength, 2), "airlight": [round(float(a), 3) for a in A]}


def op_even_light(f, strength=0.8, size=0.12):
    """Uneven illumination / vignetting correction: divide lightness by its very-large-scale background."""
    if not strength:
        return f, {}
    L, lab = _L(f)
    bg = ndi.gaussian_filter(L, max(5.0, size * _size(f)))
    corr = L / np.maximum(bg, 0.05) * bg.mean()
    return _from_L(lab, (1 - strength) * L + strength * corr), {"strength": round(strength, 2)}


# ----------------------------------------------------------------------------- colour


def op_temperature(f, temperature=0.0, tint=0.0):
    """Warm (+) / cool (−) and magenta (+) / green (−) shift, as channel gains."""
    if not temperature and not tint:
        return f, {}
    gain = np.array([1 + 0.12 * temperature, 1 - 0.10 * tint, 1 - 0.12 * temperature])
    gain = gain / gain.mean()
    return np.clip(f * gain, 0, 1), {"temperature": temperature, "tint": tint}


def op_vibrance(f, amount=0.3):
    """Saturation boost that favours muted colours and protects already-saturated ones."""
    if not amount:
        return f, {}
    hsv = color.rgb2hsv(f)
    s = hsv[..., 1]
    hsv[..., 1] = np.clip(s + amount * (1 - s) * s * 1.6, 0, 1)
    return color.hsv2rgb(hsv), {"amount": round(amount, 2)}


def op_auto_colour(f, strength=0.8):
    """Removes a global colour cast by moving the mean a*, b* of the mid-tones toward neutral (grey-world in Lab)."""
    L, lab = _L(f)
    m = (L > 0.2) & (L < 0.9)
    if m.mean() < 0.05:
        return f, {"skipped": "no mid-tones"}
    da, db = lab[..., 1][m].mean(), lab[..., 2][m].mean()
    # warm or green scenes are often genuinely so: remove only part of the cast, at most 8 units of a*/b*
    k = strength * min(1.0, 8.0 / max(math.hypot(da, db), 1e-6))
    da, db = da * k / max(strength, 1e-6), db * k / max(strength, 1e-6)
    lab = lab.copy(); lab[..., 1] -= strength * da; lab[..., 2] -= strength * db
    return _lab2rgb(lab), {"shift_ab": [round(float(-strength * da), 2), round(float(-strength * db), 2)]}


# ----------------------------------------------------------------------------- noise


DENOISE_METHODS = {
    "nlm": ("Non-local means (best detail)", "Non-local means (أفضل حفاظ على التفاصيل)"),
    "bilateral": ("Bilateral (edge-preserving, fast)", "Bilateral (يحافظ على الحواف، سريع)"),
    "tv": ("Total variation (smooth areas)", "Total variation (للمساحات الناعمة)"),
    "median": ("Median (specks, salt & pepper)", "Median (النقط والحبيبات)"),
    "gaussian": ("Gaussian (soft)", "Gaussian (ناعم)"),
}


def op_denoise2(f, method="nlm", strength=0.5):
    """Luminance-and-colour noise reduction with a choice of filter; strength 0–1."""
    if not strength:
        return f, {}
    sig = max(noise_sigma(f), 0.004)
    if method == "nlm":
        h = (0.6 + 0.9 * strength) * sig
        out = restoration.denoise_nl_means(f, h=h, sigma=sig, patch_size=5, patch_distance=6, channel_axis=-1, fast_mode=True)
    elif method == "bilateral":
        out = restoration.denoise_bilateral(f, sigma_color=0.02 + 0.10 * strength, sigma_spatial=1 + 3 * strength, channel_axis=-1)
    elif method == "tv":
        out = restoration.denoise_tv_chambolle(f, weight=0.02 + 0.15 * strength, channel_axis=-1)
    elif method == "median":
        k = 3 if strength < 0.6 else 5
        out = np.stack([ndi.median_filter(f[..., c], size=k) for c in range(3)], -1)
        out = (1 - min(1, strength * 1.4)) * f + min(1, strength * 1.4) * out
    elif method == "gaussian":
        out = _blur(f, 0.4 + 1.6 * strength)
    else:
        raise ValueError(method)
    return np.clip(out, 0, 1), {"method": method, "strength": round(strength, 2), "noise_sigma": round(sig, 4)}


def op_colour_noise(f, strength=0.5):
    """Removes coloured speckle (typical of phone and microscope cameras) by smoothing only the a*, b* channels."""
    if not strength:
        return f, {}
    L, lab = _L(f)
    lab = lab.copy()
    s = 0.8 + 3.2 * strength
    lab[..., 1] = ndi.gaussian_filter(lab[..., 1], s); lab[..., 2] = ndi.gaussian_filter(lab[..., 2], s)
    return _lab2rgb(lab), {"strength": round(strength, 2)}


# ----------------------------------------------------------------------------- detail


def op_sharpen2(f, amount=0.6, radius=1.0, threshold=0.02):
    """Unsharp mask on lightness only (no colour fringes) with a threshold so flat, noisy areas are not sharpened."""
    if not amount:
        return f, {}
    L, lab = _L(f)
    d = L - ndi.gaussian_filter(L, radius)
    if threshold:
        d = d * np.clip((np.abs(d) - threshold) / max(threshold, 1e-3) + 1, 0, 1) * (np.abs(d) > threshold * 0.5)
    return _from_L(lab, L + amount * d), {"amount": round(amount, 2), "radius_px": round(radius, 2), "threshold": threshold}


# ----------------------------------------------------------------------------- geometry


def op_rotate90(f, k=1):
    return np.ascontiguousarray(np.rot90(f, -int(k) % 4)), {"degrees": 90 * (int(k) % 4)}


def op_flip(f, horizontal=True):
    return np.ascontiguousarray(f[:, ::-1] if horizontal else f[::-1]), {"horizontal": horizontal}


NEW_OPS = {
    "exposure": (op_exposure, "Exposure", "التعريض"),
    "shadows_highlights": (op_shadows_highlights, "Shadows / highlights", "الظلال / الإضاءات العالية"),
    "curve": (op_curve, "Tone curve", "منحنى الدرجات"),
    "clarity": (op_clarity, "Clarity (mid-tone local contrast)", "الوضوح (تباين الدرجات المتوسطة)"),
    "dehaze": (op_dehaze, "Dehaze (dark-channel prior)", "إزالة الضباب"),
    "even_light": (op_even_light, "Uneven-lighting correction", "تصحيح الإضاءة غير المتساوية"),
    "temperature": (op_temperature, "Colour temperature / tint", "حرارة اللون / الصبغة"),
    "vibrance": (op_vibrance, "Vibrance", "حيوية الألوان"),
    "auto_colour": (op_auto_colour, "Colour-cast removal", "إزالة الصبغة اللونية"),
    "denoise2": (op_denoise2, "Noise reduction", "تقليل الشوشرة"),
    "colour_noise": (op_colour_noise, "Colour-noise reduction", "تقليل الشوشرة اللونية"),
    "sharpen2": (op_sharpen2, "Sharpening (lightness, thresholded)", "زيادة الحدة"),
    "rotate90": (op_rotate90, "Rotated by 90°", "تدوير 90°"),
    "flip": (op_flip, "Mirrored", "انعكاس"),
}
NONLINEAR = {"exposure", "shadows_highlights", "curve", "clarity", "dehaze", "even_light", "temperature", "vibrance",
             "auto_colour", "denoise2", "colour_noise", "sharpen2"}


# ----------------------------------------------------------------------------- automatic modes


def _smart(m, kind):
    st = []
    if m["noise"] > 0.006:             # denoise first, before contrast and sharpening amplify the noise
        st.append(("colour_noise", {"strength": min(0.8, m["noise"] * 40)}))
        st.append(("denoise2", {"method": "nlm", "strength": min(1.0, m["noise"] * 35)}))
    if m["cast"] > 6:
        st.append(("auto_colour", {"strength": 0.7}))
    else:
        st.append(("white_balance", {"strength": 0.8}))
    if m["uneven"] > 0.18:
        st.append(("even_light", {"strength": min(0.7, 0.3 + m["uneven"] * 0.6)}))
    if m["haze"] > 0.28 and kind == "photo":
        st.append(("dehaze", {"strength": min(0.7, (m["haze"] - 0.2) * 2)}))
    st.append(("levels", {"low": 0.3, "high": 99.7}))
    if m["median"] < 0.35:
        st.append(("shadows_highlights", {"shadows": min(0.6, (0.45 - m["median"]) * 2.0), "highlights": 0.1}))
    elif m["bright_frac"] > 0.25:
        st.append(("shadows_highlights", {"shadows": 0.0, "highlights": 0.4}))
    st.append(("gamma", {}))
    st.append(("clarity", {"amount": 0.25}))
    st.append(("vibrance", {"amount": 0.15}))
    st.append(("sharpen2", {"amount": 0.5 if m["noise"] < 0.01 else 0.4, "radius": 1.0, "threshold": 0.015 + m["noise"] * 0.5}))
    return st


MODES = {
    "smart": ("Smart (adapts to this image)", "ذكي (يتكيّف مع الصورة)"),
    "natural": ("Natural (gentle)", "طبيعي (خفيف)"),
    "vivid": ("Vivid", "ألوان حيّة"),
    "clean": ("Clean (strong noise reduction)", "نظيف (تقليل قوي للشوشرة)"),
    "detail": ("Crisp detail", "تفاصيل حادة"),
    "lowlight": ("Low-light rescue", "إنقاذ الصور المظلمة"),
    "dehaze": ("Clear (remove haze)", "صافٍ (إزالة الضباب)"),
    "even": ("Even lighting (microscope / phone)", "إضاءة متساوية (مجهر / موبايل)"),
    "bw": ("Black & white publication", "أبيض وأسود للنشر"),
}


def mode_steps(mode: str, img_f, kind="photo") -> list[dict]:
    """Recipe for an automatic mode, tuned from measurements of the image."""
    m = measure(img_f)
    nz = m["noise"]
    if mode == "smart":
        st = _smart(m, kind)
    elif mode == "natural":
        st = [("white_balance", {"strength": 0.6}), ("levels", {"low": 0.3, "high": 99.8}), ("gamma", {}),
              ("sharpen2", {"amount": 0.3, "radius": 1.0, "threshold": 0.02})]
    elif mode == "vivid":
        st = _smart(m, kind) + [("vibrance", {"amount": 0.45}), ("clarity", {"amount": 0.25})]
    elif mode == "clean":
        st = [("colour_noise", {"strength": 0.9}), ("denoise2", {"method": "nlm", "strength": 0.9}),
              ("white_balance", {"strength": 0.7}), ("levels", {"low": 0.3, "high": 99.7}),
              ("sharpen2", {"amount": 0.25, "radius": 1.2, "threshold": 0.03})]
    elif mode == "detail":
        st = [("denoise2", {"method": "bilateral", "strength": 0.35})] if nz > 0.006 else []
        st += [("white_balance", {"strength": 0.7}), ("levels", {"low": 0.2, "high": 99.8})]
        st += [("clarity", {"amount": 0.45}), ("sharpen2", {"amount": 0.9, "radius": 1.0, "threshold": 0.012 + nz})]
    elif mode == "lowlight":
        st = [("colour_noise", {"strength": 0.9}), ("denoise2", {"method": "nlm", "strength": 0.8}),
              ("auto_colour", {"strength": 0.6}),
              ("exposure", {"ev": float(np.clip(math.log2(0.42 / max(m["median"], 0.03)), 0, 1.6))}),
              ("shadows_highlights", {"shadows": 0.7, "highlights": 0.3}), ("levels", {"low": 0.2, "high": 99.8}),
              ("sharpen2", {"amount": 0.3, "radius": 1.2, "threshold": 0.03})]
    elif mode == "dehaze":
        st = [("dehaze", {"strength": 0.75}), ("levels", {"low": 0.3, "high": 99.7}), ("vibrance", {"amount": 0.2}),
              ("sharpen2", {"amount": 0.4, "radius": 1.0, "threshold": 0.02})]
    elif mode == "even":
        st = [("colour_noise", {"strength": 0.5 if nz > 0.005 else 0.0}), ("even_light", {"strength": 0.9}),
              ("white_balance", {"strength": 0.8}), ("levels", {"low": 0.3, "high": 99.7}), ("sharpen2", {"amount": 0.4, "radius": 1.0, "threshold": 0.02})]
    elif mode == "bw":
        st = [("denoise2", {"method": "nlm", "strength": 0.6})] if nz > 0.006 else []
        st += [("grayscale", {}), ("levels", {"low": 0.3, "high": 99.7}), ("clarity", {"amount": 0.3})]
        st.append(("sharpen2", {"amount": 0.5, "radius": 1.0, "threshold": 0.02}))
    else:
        raise ValueError(mode)
    return [{"op": o, "params": p} for o, p in st if not (isinstance(p, dict) and p.get("strength") == 0.0)]


def score(f) -> float:
    """Higher is better: visible contrast and crisp edges relative to noise, penalising clipping and colour cast."""
    L, _ = _L(f)
    nz = noise_sigma(f) + 0.003
    g = ndi.gaussian_filter(L, 1.0)
    edge = float(np.percentile(np.hypot(ndi.sobel(g, 0), ndi.sobel(g, 1)), 95)) + 1e-3
    clip = float(((L < 0.005).mean() + (L > 0.995).mean()) * 100)
    expo = abs(float(np.median(L)) - 0.5)
    return (math.log(edge / nz) + 6 * min(float(L.std()), 0.28) - 0.25 * clip - 3 * expo - 0.03 * colour_cast(f))


def blend(a, b, strength):
    """Mix of the original and the processed image (0 = original, 1 = processed, >1 = stronger)."""
    if a.shape != b.shape or strength == 1:
        return b
    x = a.astype(np.float64) + strength * (b.astype(np.float64) - a.astype(np.float64))
    return np.clip(x + 0.5, 0, 255).astype(np.uint8)
