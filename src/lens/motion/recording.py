"""A recording as motion rules see it: its phases, its regions, and measures over them.

Measures are taken at about 1.5 pixels a point (a 3x recording averaged in 2 × 2 blocks), and those that compare one
moment with the next sample the recording at a fixed rate (30 a second): simctl writes a frame whenever the screen
changes, often one repeating the last, so raw frame-to-frame steps depend on how busy the Mac was.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np

from ..errors import CannotJudge
from ..model.colour import hex_rgb, lab
from . import video as V
from .spec import MotionSpec

NEW_PX = 0.001         # a frame is new when over 0.1 % of the region changes by more than 6 levels in a channel (a repeat,
                       # re-encoded, still differs by 2–4: codec noise)
FAST = 1.0             # mean colour change across 100 ms from which a region moves fast enough that every frame drawn
                       # shows (slow drift changes too little a frame to tell a new frame from a repeat)
MIN_WINDOWS = 10       # pacing is judged on at least 1 s of fast movement
MOVED = 0.002          # share of the region's pixels changing by over 12 levels in 100 ms that counts as movement
                       # (codec noise stays under 12; a ripple moving an edge doesn't)
MIN_MOVED_S = 0.5      # a motion where every region moves less than this didn't play


NOISE = 4              # levels a channel: H.264's own noise, re-encoded more (a still clip read 0.09 a tick, 0.006 raw)


def quiet(diff: np.ndarray) -> np.ndarray:
    """A change with compression noise taken off each channel."""
    return np.maximum(diff - NOISE, 0)


class Recording:
    def __init__(self, path: Path, spec: MotionSpec):
        self.path, self.spec = path, spec
        meta = V.info(path)
        self.width, self.height, self.duration = meta["width"], meta["height"], meta["duration"]
        self.step = max(1, round(spec.scale / 1.5))
        self.measured: list[dict] = []        # what each rule measured, pass or fail (the report shows it)
        # the app's truth copy, drawn in the same frames (spec.truth's region), when the motion has one
        self.truth: Recording | None = self if spec.truth else None

    # ---- where and when ----
    def box(self, region: str) -> V.Box:
        x, y, w, h = (round(v * self.spec.scale) for v in self.spec.regions[region].box)
        x, y = max(0, min(x, self.width - 1)), max(0, min(y, self.height - 1))
        return V.Box(x, y, min(w, self.width - x), min(h, self.height - y))

    def span(self, phase: str) -> tuple[float, float]:
        names = list(self.spec.phases)
        t0 = self.spec.phases[phase]
        i = names.index(phase)
        t1 = self.spec.phases[names[i + 1]] if i + 1 < len(names) else self.duration
        return min(t0, self.duration), min(t1, self.duration)     # a phase past the recording's end is empty

    # ---- frames ----
    def frames(self, region: str, t0: float, t1: float, gray: bool = True) -> tuple[np.ndarray, np.ndarray]:
        """Every frame drawn in [t0, t1), led by the one on screen at t0: a still screen writes no frames, so the
        state at a moment is the last frame drawn before it (looked for 2 s back, then from the start)."""
        for back in (0.0, 2.0, t0):
            fr = list(V.frames(self.path, self.box(region), self.step, max(0.0, t0 - back), t1, gray))
            if fr and (fr[0][0] <= t0 + 1e-3 or back == t0):
                break
        if not fr:
            raise CannotJudge(f"{self.path.name} has no frames up to {t1:.1f} s")
        lead = max(0, int(np.searchsorted([t for t, _ in fr], t0, side="right")) - 1)
        fr = fr[lead:]
        return np.array([t for t, _ in fr]), np.stack([f for _, f in fr])

    def sampled(self, region: str, t0: float, t1: float, hz: float = 30, gray: bool = True) -> tuple[np.ndarray, np.ndarray]:
        """The frame on screen at each tick of a fixed clock (the last one drawn by then)."""
        ts, f = self.frames(region, t0, t1, gray)
        ticks = np.arange(max(t0, ts[0]), t1, 1 / hz)
        return ticks, f[np.searchsorted(ts, ticks, side="right") - 1]

    # ---- measures ----
    def coverage(self, region: str, t0: float, t1: float, hz: float = 30) -> tuple[np.ndarray, np.ndarray]:
        """How many pixels of the region show its colours, at each tick."""
        w = self.spec.regions[region]
        if not w.colours:
            raise CannotJudge(f"region `{region}` names no colours to track")
        ref = lab(np.stack([hex_rgb(c) for c in w.colours]))
        ticks, f = self.sampled(region, t0, t1, hz, gray=False)
        out = np.empty(len(f))
        for i, frame in enumerate(f):
            d = np.linalg.norm(lab(frame)[:, :, None, :] - ref[None, None], axis=-1).min(-1)
            out[i] = (d < w.within).sum()
        return ticks, out

    def classes(self, region: str, t0: float, t1: float) -> tuple[np.ndarray, np.ndarray, list[str]]:
        """A truth render's pixels as kinds, in every frame drawn in [t0, t1) (a flaw can last a single frame: sampled
        ten times a second, a sheet of drink over glass for under 0.1 s was caught or missed by where the ticks
        fell): the index of the nearest of `truth.classes` within RGB distance `truth.within`, or -1 (anti-aliased
        edges, the page behind). Frames that repeat the last are skipped."""
        names = list(self.spec.truth["classes"])
        ref = np.stack([hex_rgb(self.spec.truth["classes"][n]) for n in names]).astype(np.float32)
        ts, f = self.frames(region, t0, t1, gray=False)
        keep = [0] + [i for i in range(1, len(f)) if not np.array_equal(f[i], f[i - 1])]
        out = np.empty((len(keep),) + f.shape[1:3], np.int8)
        for j, i in enumerate(keep):
            d = ((f[i].astype(np.float32)[:, :, None, :] - ref[None, None]) ** 2).sum(-1)
            k = d.argmin(-1)
            out[j] = np.where(d.min(-1) < self.spec.truth["within"] ** 2, k, -1)
        return ts[keep], out, names

    def change(self, region: str, t0: float, t1: float, hz: float = 30) -> tuple[np.ndarray, np.ndarray]:
        """The mean colour change from one tick to the next (0–255, averaged over the channels: a change of hue at
        the same brightness counts)."""
        ticks, f = self.sampled(region, t0, t1, hz, gray=False)
        return ticks[1:], quiet(np.abs(np.diff(f.astype(np.int16), axis=0))).mean(axis=(1, 2, 3))

    def phases_span(self) -> tuple[float, float]:
        """From the first phase's start to the end of the recording (the launch before it isn't the motion)."""
        return min(self.spec.phases.values(), default=0.0), self.duration

    def pacing(self) -> dict:
        """Per region: how long it moved from the first phase on, and new frames a second while it moved fast over the
        whole recording. A loaded Mac draws few (fitness-app's i78, 2026-12-10: a median of 10 against 50–60 on an
        idle Mac), and a frozen frame never jitters or flickers, so such a run can't be judged.

        Movement compares what was on screen at two moments 100 ms apart, in colour: frames inside a window are as far
        apart as the frame rate makes them (at 30 a second a lean read as "nothing moved"), and a red drink over an
        equally bright lilac barely changes in grey."""
        c0, c1 = self.phases_span()
        out = {}
        for name in self.spec.regions:
            ts, f = self.frames(name, 0, self.duration, gray=False)
            f = f.astype(np.int16)
            new = np.r_[True, (np.abs(np.diff(f, axis=0)) > 6).any(-1).mean(axis=(1, 2)) > NEW_PX]
            rates, moved = [], 0
            for w0 in np.arange(ts[0], ts[-1] - 0.1, 0.1):
                i = int(np.searchsorted(ts, w0, side="right")) - 1
                j = int(np.searchsorted(ts, w0 + 0.1, side="right")) - 1
                d = np.abs(f[j] - f[i]) if j > i else np.zeros((1, 1, 3), np.int16)
                change = float(quiet(d).mean())
                moved += float((d > 12).any(-1).mean()) >= MOVED and c0 <= w0 < c1
                if change >= FAST:
                    rates.append(new[i + 1:j + 1].sum() / 0.1)
            out[name] = {"moved_s": round(float(moved) / 10, 1), "fast_s": round(len(rates) / 10, 1),
                         "new_frames_per_s": round(float(np.median(rates)), 1) if len(rates) >= MIN_WINDOWS else None}
        return out

    def check_pacing(self) -> dict:
        """Refuses a run Lens can't judge: one where nothing moved from the first phase on (the motion didn't play:
        wrong arguments, an app stalled at launch), or one drawn too slowly."""
        p = self.pacing()
        if self.spec.expect_movement and all(v["moved_s"] < MIN_MOVED_S for v in p.values()):
            c0, c1 = self.phases_span()
            raise CannotJudge(
                f"nothing moved in {', '.join(p)} between {c0:.1f} and {c1:.1f} s: {self.spec.name} didn't play",
                hint="check the motion's launch arguments and the app's log; an app that stalls at launch (a "
                     "just-booted simulator, a loaded Mac) can run its script before it draws")
        slow = {n: v["new_frames_per_s"] for n, v in p.items()
                if v["new_frames_per_s"] is not None and v["new_frames_per_s"] < self.spec.min_frame_rate}
        if slow:
            raise CannotJudge(
                f"the app drew too few frames to judge {self.spec.name}: "
                + ", ".join(f"{n} {r:.0f} new frames a second while moving" for n, r in slow.items())
                + f" (below {self.spec.min_frame_rate:.0f}): a loaded Mac, or a slow build",
                hint="record a Release build on an idle Mac (just after a simulator boot it often isn't); how fast the "
                     "app draws is the device's to judge, not the simulator's")
        return p

    def pt_box(self, region: str) -> tuple[float, float, float, float]:
        return self.spec.regions[region].box
