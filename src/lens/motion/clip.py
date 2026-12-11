"""Part of a recording as a motion fixture: the region cut out at half size, its phases moved to the clip's start,
and an expect.json to fill in (which checks must flag it, stay quiet, or refuse it)."""
from __future__ import annotations

import json
from pathlib import Path

from ..errors import ConfigError
from . import video as V
from .spec import MotionSpec


def make(video: Path, spec: MotionSpec, region: str, start: float, end: float, dest: Path,
         truth: Path | None = None, truth_marks: dict | None = None) -> Path:
    """`truth` (with its own marks) is cut too, at the same moment of the motion: the phase under way at `start`, as
    far into it, in the truth render's own timeline."""
    if region not in spec.regions:
        raise ConfigError(f"`{region}` isn't a region of {spec.name} ({', '.join(spec.regions)})")
    if end <= start:
        raise ConfigError("--to must come after --from")
    w = spec.regions[region]
    step = max(1, round(spec.scale / 1.5))            # the resolution the rules measure at
    x, y, bw, bh = (round(v * spec.scale) for v in w.box)
    dest.mkdir(parents=True, exist_ok=True)
    V.cut(video, dest / "clip.mp4", V.Box(x, y, bw, bh), step, start, end)
    info = V.info(dest / "clip.mp4")
    scale = spec.scale / step
    phases = shift_phases(spec.phases, start, end)
    checks = {rid: {**o, "phases": [p for p in o.get("phases", []) if p in phases]}
              for rid, o in spec.checks.items() if o.get("region") == region}
    motion = {"source": {"video": str(video), "from": start, "to": end, "motion": spec.name},
              "scale": scale, "min_frame_rate": spec.min_frame_rate, "phases": phases,
              "regions": {region: {"box": [0, 0, round(info["width"] / scale, 2), round(info["height"] / scale, 2)],
                                   "colours": w.colours, "within": w.within}},
              "checks": checks}
    if truth is not None:
        if not spec.truth:
            raise ConfigError(f"{spec.name} names no truth render (truth: in lens.yml)")
        marks = truth_marks or spec.phases
        under = [n for n, t in spec.phases.items() if t <= start and n in marks]
        offset = marks[under[-1]] - spec.phases[under[-1]] if under else 0.0
        V.cut(truth, dest / "truth.mp4", V.Box(x, y, bw, bh), step, start + offset, end + offset)
        motion["truth"] = spec.truth
        motion["truth_phases"] = shift_phases(dict(sorted(marks.items(), key=lambda kv: kv[1])), start + offset, end + offset)
        motion["source"]["truth"] = str(truth)
        motion["source"]["truth_offset"] = round(offset, 3)
    (dest / "motion.json").write_text(json.dumps(motion, indent=1, ensure_ascii=False))
    if not (dest / "expect.json").exists():
        (dest / "expect.json").write_text(json.dumps(
            {"why": "", "flags": {}, "quiet": sorted(checks), "cannot_judge": False}, indent=1))
    return dest


def shift_phases(phases: dict[str, float], start: float, end: float, min_s: float = 0.05) -> dict[str, float]:
    """The phases as a clip of [start, end) sees them: the one under way at its start begins at 0, earlier ones are
    dropped, later ones move with it, those after its end are gone, and so is any with under `min_s` inside the clip
    (a cut a few milliseconds off a mark would otherwise keep a sliver of the phase before it)."""
    names = list(phases)
    out = {}
    for i, n in enumerate(names):
        t0 = max(phases[n], start)
        t1 = min(phases[names[i + 1]] if i + 1 < len(names) else end, end)
        if t1 - t0 >= min_s:
            out[n] = round(t0 - start, 3)
    return out
