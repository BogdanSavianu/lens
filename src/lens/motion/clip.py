"""Part of a recording as a motion fixture: the region cut out at half size, its phases moved to the clip's start,
and an expect.json to fill in (which checks must flag it, stay quiet, or refuse it)."""
from __future__ import annotations

import json
from pathlib import Path

from ..errors import ConfigError
from . import video as V
from .spec import MotionSpec


def make(video: Path, spec: MotionSpec, region: str, start: float, end: float, dest: Path) -> Path:
    """Cuts the region (and the truth copy's region, when the motion has one: it's drawn in the same frames) at half
    size, keeping where each sits in the cut."""
    if region not in spec.regions:
        raise ConfigError(f"`{region}` isn't a region of {spec.name} ({', '.join(spec.regions)})")
    if end <= start:
        raise ConfigError("--to must come after --from")
    keep = [region] + ([spec.truth["region"]] if spec.truth and spec.truth["region"] != region else [])
    boxes = {n: spec.regions[n].box for n in keep}
    x0, y0 = min(b[0] for b in boxes.values()), min(b[1] for b in boxes.values())
    x1, y1 = max(b[0] + b[2] for b in boxes.values()), max(b[1] + b[3] for b in boxes.values())
    step = max(1, round(spec.scale / 1.5))            # the resolution the rules measure at
    dest.mkdir(parents=True, exist_ok=True)
    V.cut(video, dest / "clip.mp4", V.Box(*(round(v * spec.scale) for v in (x0, y0, x1 - x0, y1 - y0))), step, start, end)
    scale = spec.scale / step
    phases = shift_phases(spec.phases, start, end)
    checks = {rid: {**o, "phases": [p for p in o.get("phases", []) if p in phases]}
              for rid, o in spec.checks.items() if o.get("region") == region}
    motion = {"source": {"video": str(video), "from": start, "to": end, "motion": spec.name},
              "scale": scale, "min_frame_rate": spec.min_frame_rate, "phases": phases,
              "regions": {n: {"box": [round(b[0] - x0, 2), round(b[1] - y0, 2), b[2], b[3]],
                              "colours": spec.regions[n].colours, "within": spec.regions[n].within}
                          for n, b in boxes.items()},
              "checks": checks}
    if spec.truth:
        motion["truth"] = spec.truth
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
