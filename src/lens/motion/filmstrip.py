"""A motion's filmstrip: one frame per phase (its middle), then the worst moment of each finding, every region outlined
and the finding's region in red. Look at it before trusting a verdict (a check can pass a motion that never played)."""
from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from ..report.annotate import _font
from . import video as V
from .recording import Recording

WIDTH = 300            # each frame's width in the strip, in pixels
RED, GREY, INK = (220, 40, 40), (120, 120, 120), (20, 20, 20)


def frame_at(rec: Recording, t: float) -> Image.Image:
    """The whole screen as it was at t: the last frame drawn by then."""
    step = max(1, rec.width // WIDTH)
    last = None
    for back in (0.5, 3.0, t):
        for ts, f in V.frames(rec.path, None, step, max(0.0, t - back), t + 1e-3, gray=False):
            last = f
        if last is not None:
            break
    if last is None:
        last = np.zeros((rec.height // step, rec.width // step, 3), np.uint8)
    return Image.fromarray(np.ascontiguousarray(last))


def write(rec: Recording, result: dict, out: Path) -> Path:
    shots: list[tuple[str, float, str | None]] = []          # (label, time, region in red)
    for phase in rec.spec.phases:
        t0, t1 = rec.span(phase)
        if t1 > t0:
            shots.append((phase, (t0 + t1) / 2, None))
    for f in result.get("findings", []):
        at = f.get("measured", {}).get("worst_at_s") or (f["span"][1] - 0.05 if f.get("span") else None)
        if at is not None:
            shots.append((f"{f['rule'].split('.')[-1]}: {f['measured'].get('phase', '')}", at, f["elements"][0]))
    if not shots:
        shots.append(("start", 0.0, None))
    font, small = _font(15), _font(12)
    tiles = []
    for label, t, red in shots:
        img = frame_at(rec, t).convert("RGB")
        k = img.width / rec.width                              # strip pixels per recording pixel
        d = ImageDraw.Draw(img)
        for name, w in rec.spec.regions.items():
            x, y, bw, bh = (v * rec.spec.scale * k for v in w.box)
            d.rectangle([x, y, x + bw, y + bh], outline=RED if name == red else GREY, width=3 if name == red else 1)
        tile = Image.new("RGB", (img.width, img.height + 44), "white")
        tile.paste(img, (0, 44))
        td = ImageDraw.Draw(tile)
        td.text((6, 4), label[:38], fill=RED if red else INK, font=font)
        td.text((6, 24), f"{t:.2f} s", fill=GREY, font=small)
        tiles.append(tile)
    gap = 8
    sheet = Image.new("RGB", (sum(t.width for t in tiles) + gap * (len(tiles) + 1), max(t.height for t in tiles) + 2 * gap + 30),
                      (245, 245, 245))
    ImageDraw.Draw(sheet).text((gap, gap), f"{result['motion']}: {result['verdict']}  ({Path(result['video']).name})",
                               fill=RED if result["verdict"] != "pass" else INK, font=font)
    x = gap
    for t in tiles:
        sheet.paste(t, (x, gap + 30))
        x += t.width + gap
    sheet.save(out)
    return out
