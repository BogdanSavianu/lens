"""Synthetic recordings for Lens's motion tests: frames drawn with numpy, encoded to H.264 by Lens's own video tool,
each at its own time, so a test can build any situation a real app might produce (variable frame rates, repeats,
a loaded Mac, a still screen, a flaw for one frame) and run the real pipeline on it."""
from __future__ import annotations

import struct
import subprocess
from pathlib import Path

import numpy as np

from lens.motion import video as V

W, H = 300, 240                      # pixels; at scale 1.5 that's 200 × 160 pt
BG = (160, 148, 222)                 # the poster's lilac
RED, GREEN = (203, 101, 96), (163, 189, 106)
T_RED, T_GREEN, T_BLUE = (255, 0, 0), (0, 255, 0), (0, 0, 255)


def liquid(level: float, lean: float = 0.0, colour=RED, bg=BG, hole=None, hole_colour=T_BLUE,
           w: int = W, h: int = H) -> np.ndarray:
    """A frame: a liquid filling below `level` (px from the top at the middle), its surface tilted by `lean` px across,
    anti-aliased; `hole` (x0, y0, x1, y1) paints a patch of `hole_colour` inside it."""
    xs = np.arange(w) + 0.5
    top = level + lean * (xs - w / 2) / w
    cover = np.clip(np.arange(h)[:, None] + 0.5 - top[None, :] + 0.5, 0, 1)[..., None]
    f = np.asarray(bg, np.float32) * (1 - cover) + np.asarray(colour, np.float32) * cover
    if hole:
        x0, y0, x1, y1 = hole
        f[y0:y1, x0:x1] = hole_colour
    return np.clip(f + 0.5, 0, 255).astype(np.uint8)


def write(path: Path, frames: list[tuple[float, np.ndarray]]) -> Path:
    h, w = frames[0][1].shape[:2]
    data = b"".join(struct.pack("<d", t) + np.ascontiguousarray(f).tobytes() for t, f in frames)
    p = subprocess.run([str(V.binary()), "encode", str(path), str(w), str(h)], input=data, capture_output=True)
    assert p.returncode == 0, p.stderr.decode()
    return path


def times(duration: float, fps: float = 60.0, wobble: float = 0.0, seed: int = 0) -> list[float]:
    """When frames are written: `fps` a second, each interval off by up to ±`wobble` of itself (variable rate)."""
    rng = np.random.default_rng(seed)
    out, t = [], 0.0
    while t < duration:
        out.append(round(t, 5))
        t += (1 / fps) * (1 + rng.uniform(-wobble, wobble))
    return out


def lean_then_hold(t: float, jitter: float = 0.0, ripple: float = 0.0, rng=None, start: float = 1.0) -> tuple[float, float]:
    """The scripted motion most tests use: a level drink leans over the first second, then is held. `jitter` jumps
    the surface by up to that many px at random each frame while held (an edge drawn cell by cell); `ripple` is a slow
    1 Hz wave of that amplitude (a real surface settling)."""
    k = min(t / start, 1.0)
    lean = 60.0 * (0.5 - 0.5 * np.cos(np.pi * k))
    level = 120.0
    if t > start:
        level += ripple * np.sin(2 * np.pi * (t - start))
        if jitter and rng is not None:
            level += rng.uniform(0.0, jitter)      # a new place every frame: a repeat would look like a dropped frame
    return level, lean


SPEC = {"scale": 1.5, "phases": {"lean": 0.0, "held": 1.0},
        "regions": {"liquid": {"box": [0, 0, 200, 160], "colours": ["#CB6560"], "within": 25}},
        "checks": {"motion.edge-jitter": {"region": "liquid", "phases": ["held"], "skip_s": 0.3}}}
