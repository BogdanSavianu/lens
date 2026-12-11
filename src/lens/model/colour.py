"""Colour maths: luminance, WCAG 2 contrast, APCA lightness contrast, and contrast measured on real glyph pixels."""
from __future__ import annotations

import numpy as np


def linear(srgb: np.ndarray) -> np.ndarray:
    c = np.asarray(srgb, dtype=np.float64) / 255.0
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def luminance(rgb: np.ndarray) -> np.ndarray:
    """WCAG relative luminance of sRGB pixels (…, 3) in 0–255."""
    l = linear(rgb)
    return 0.2126 * l[..., 0] + 0.7152 * l[..., 1] + 0.0722 * l[..., 2]


def wcag(l1: float, l2: float) -> float:
    hi, lo = max(l1, l2), min(l1, l2)
    return (hi + 0.05) / (lo + 0.05)


def apca(text_rgb, bg_rgb) -> float:
    """APCA-W3 0.0.98G lightness contrast Lc (polarity-aware; ~60 ≈ WCAG AA body text). Reported, not graded."""
    def y(rgb):
        r, g, b = (np.asarray(rgb, dtype=np.float64) / 255.0) ** 2.4
        return 0.2126729 * r + 0.7151522 * g + 0.0721750 * b
    ty, by = y(text_rgb), y(bg_rgb)
    clamp = lambda v: v if v > 0.022 else v + (0.022 - v) ** 1.414
    ty, by = clamp(ty), clamp(by)
    if abs(by - ty) < 0.0005:
        return 0.0
    if by > ty:   # dark text on light
        s = (by ** 0.56 - ty ** 0.57) * 1.14
        return 0.0 if s < 0.1 else (s - 0.027) * 100
    s = (by ** 0.65 - ty ** 0.62) * 1.14
    return 0.0 if s > -0.1 else (s + 0.027) * 100


def otsu(values: np.ndarray) -> float:
    """The threshold that best splits values in 0–1 into two classes."""
    hist, edges = np.histogram(values, bins=256, range=(0.0, 1.0))
    w = hist.cumsum()
    total = w[-1]
    mids = (edges[:-1] + edges[1:]) / 2
    m = (hist * mids).cumsum()
    w0, w1 = w[:-1], total - w[:-1]
    valid = (w0 > 0) & (w1 > 0)
    between = np.zeros_like(w0, dtype=np.float64)
    mu0 = np.divide(m[:-1], w0, out=np.zeros_like(between), where=valid)
    mu1 = np.divide(m[-1] - m[:-1], w1, out=np.zeros_like(between), where=valid)
    between[valid] = w0[valid] * w1[valid] * (mu0[valid] - mu1[valid]) ** 2
    return float(mids[int(np.argmax(between))])


def glyph_contrast(crop: np.ndarray) -> dict | None:
    """Contrast of text against what's right behind it, measured on the pixels of a tight crop around the text.

    The crop splits into two classes by luminance (Otsu, on a perceptual L* scale). The glyphs are the smaller class;
    their colour is the median of their core (the half farthest from the split, past anti-aliasing). The background is
    the median of the pixels in a thin ring around the glyphs — what the eye compares them with, including any halo
    or shadow drawn to help them read. The ratio's 10th percentile against single ring pixels is reported too: text
    over a busy map can pass on the median and fail where it crosses a light street.
    """
    from scipy import ndimage

    rgb = crop[..., :3].astype(np.float64)
    if rgb.shape[0] < 4 or rgb.shape[1] < 4:
        return None
    lum = luminance(rgb)
    lstar = np.cbrt(lum)                       # closer to perceived lightness, so the split lands between them
    if lstar.max() - lstar.min() < 0.02:
        # one flat colour: the text is invisible (or the crop missed it)
        return {"ratio": 1.0, "p10": 1.0, "text": rgb.reshape(-1, 3).mean(0).round().tolist(),
                "background": rgb.reshape(-1, 3).mean(0).round().tolist(), "glyph_share": 0.0, "apca": 0.0}
    t = otsu(lstar)
    hi = lstar > t
    glyph = hi if hi.mean() < 0.5 else ~hi
    share = float(glyph.mean())
    if share < 0.01:
        return None
    dist = np.abs(lstar - t)
    core = glyph & (dist >= np.median(dist[glyph]))
    text_rgb = np.median(rgb[core], axis=0)
    ring = ndimage.binary_dilation(glyph, iterations=max(2, round(min(rgb.shape[:2]) * 0.08))) & ~glyph
    if ring.sum() < 10:
        ring = ~glyph
    bg_rgb = np.median(rgb[ring], axis=0)
    lt = float(luminance(text_rgb))
    ratio = wcag(lt, float(luminance(bg_rgb)))
    per_px = (np.maximum(lt, lum[ring]) + 0.05) / (np.minimum(lt, lum[ring]) + 0.05)
    return {"ratio": round(ratio, 2), "p10": round(float(np.percentile(per_px, 10)), 2),
            "text": text_rgb.round().tolist(), "background": bg_rgb.round().tolist(),
            "glyph_share": round(share, 3), "apca": round(apca(text_rgb, bg_rgb), 1)}


_XYZ = np.array([[0.4124, 0.3576, 0.1805], [0.2126, 0.7152, 0.0722], [0.0193, 0.1192, 0.9505]])
_WHITE = np.array([0.9505, 1.0, 1.089])


def lab(rgb: np.ndarray) -> np.ndarray:
    """CIELAB (D65) of sRGB pixels (…, 3) in 0–255; distances between them are ΔE 1976."""
    xyz = linear(rgb) @ _XYZ.T / _WHITE
    f = np.where(xyz > 0.008856, np.cbrt(xyz), 7.787 * xyz + 16 / 116)
    return np.stack([116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]), 200 * (f[..., 1] - f[..., 2])], -1)


def hex_rgb(h: str) -> np.ndarray:
    h = h.lstrip("#")
    if len(h) != 6:
        raise ValueError(f"`{h}` isn't a #RRGGBB colour")
    return np.array([int(h[i:i + 2], 16) for i in (0, 2, 4)], np.float64)
