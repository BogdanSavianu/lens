"""What a motion is: when its phases start, the regions to watch, and the checks to run. Written in lens.yml under
`motions:`, and as motion.json in a motion fixture.

    motions:
      cup-lean:
        scene: today                          # opens like this scene (its args, env, url, steps, ready)
        args: [-cupScript, "YES"]             # more launch arguments: the app scripts the motion itself
        seconds: 28                           # how long to record
        phases: {rest: 2.7, lean: 4.7, end: 26.7}    # seconds into the recording; each runs to the next
        phase_log:                            # or when the app says so: lines in its log, timed by their clock
          file: Documents/log/app.log         # in the app's data container
          pattern: "cup script: (?P<phase>.+?) at"
        regions:
          drink: {box: [127, 333, 220, 147], colours: ["#CB6560", "#A3BD6A"], within: 25}
        checks:
          motion.edge-jitter: {region: drink, phases: [lean]}
          motion.settles: {region: drink, phases: [end]}
          motion.truth-holes: {region: drink}
        truth:                                # the app's truth render: in the same frame as the real drawing, from the
          args: [-cupTruth, "YES"]            # same state, each pixel's kind in a flat colour; checks of what was
          region: cup-truth                   # drawn where need it. `region` holds the copy, drawn at `scale`
          scale: 0.42
          classes: {strawberry: "#FF0000", matcha: "#00FF00", glass: "#0000FF", lid: "#FFFF00"}
"""
from __future__ import annotations

import copy
import re
from dataclasses import dataclass, field

from ..errors import ConfigError
from ..model.colour import hex_rgb


@dataclass
class Watch:
    """A region a motion watches, in points; `colours` is what it tracks (any of them, within ΔE `within`)."""
    name: str
    box: tuple[float, float, float, float]
    colours: list[str] = field(default_factory=list)
    within: float = 25.0


@dataclass
class MotionSpec:
    name: str
    phases: dict[str, float]
    regions: dict[str, Watch]
    checks: dict[str, dict]
    scale: float = 3.0                    # the recording's pixels per point (3 on today's iPhones)
    min_frame_rate: float = 20.0          # new frames a second while moving fast, below which a run can't be judged
                                          # (a loaded Mac: 10; healthy 50–60; an app animating at 30 on purpose: ~30)
    expect_movement: bool = True          # false: a motion that is meant to be still (a clip of a resting drink)
    scene: str | None = None
    args: list[str] = field(default_factory=list)
    seconds: float = 10.0
    look: str | None = None
    screen: str | None = None
    note: str = ""
    phase_log: dict | None = None         # {file, pattern}: phases from the app's log instead of fixed times
    truth: dict | None = None             # {args, region, scale, classes: {name: "#RRGGBB"}, within}: the truth render

    def to_json(self) -> dict:
        return {"phases": self.phases, "scale": self.scale, "min_frame_rate": self.min_frame_rate, "truth": self.truth,
                "expect_movement": self.expect_movement,
                "regions": {n: {"box": list(w.box), "colours": w.colours, "within": w.within} for n, w in self.regions.items()},
                "checks": self.checks}


def parse(name: str, d: dict, where: str) -> MotionSpec:
    if not isinstance(d, dict):
        raise ConfigError(f"{where}: expected a mapping (scene, args, seconds, phases, regions, checks)")
    phases = d.get("phases") or {"all": 0.0}
    if not isinstance(phases, dict) or not all(isinstance(v, (int, float)) for v in phases.values()):
        raise ConfigError(f"{where}.phases: a mapping of phase name → seconds into the recording")
    phases = dict(sorted(((str(k), float(v)) for k, v in phases.items()), key=lambda kv: kv[1]))
    regions = {}
    for rn, r in (d.get("regions") or {}).items():
        box = (r or {}).get("box")
        if not (isinstance(box, list) and len(box) == 4 and all(isinstance(v, (int, float)) for v in box)):
            raise ConfigError(f"{where}.regions.{rn}.box: [x, y, width, height] in points")
        colours = [str(c) for c in r.get("colours") or []]
        for c in colours:
            try:
                hex_rgb(c)
            except ValueError as e:
                raise ConfigError(f"{where}.regions.{rn}.colours: {e}")
        regions[str(rn)] = Watch(str(rn), tuple(float(v) for v in box), colours, float(r.get("within", 25.0)))
    if not regions:
        raise ConfigError(f"{where}.regions: name at least one region to watch")
    checks = d.get("checks") or {}
    if not isinstance(checks, dict) or not checks:
        raise ConfigError(f"{where}.checks: a mapping of motion rule → its options (lens rules lists them)")
    for rid, o in checks.items():
        o = o or {}
        if o.get("region") not in regions:
            raise ConfigError(f"{where}.checks.{rid}.region: one of {', '.join(regions)}")
        for ph in o.get("phases") or []:
            if ph not in phases:
                raise ConfigError(f"{where}.checks.{rid}.phases: `{ph}` isn't a phase ({', '.join(phases)})")
    return MotionSpec(name=name, phases=phases, regions=regions, checks={k: dict(v or {}) for k, v in checks.items()},
                      scale=float(d.get("scale", 3.0)), min_frame_rate=float(d.get("min_frame_rate", 20.0)),
                      expect_movement=bool(d.get("expect_movement", True)),
                      scene=d.get("scene"), args=[str(a) for a in d.get("args") or []],
                      seconds=float(d.get("seconds", 10.0)), look=d.get("look"), screen=d.get("screen"),
                      note=str(d.get("note", "")), phase_log=_phase_log(d.get("phase_log"), f"{where}.phase_log"),
                      truth=_truth(d.get("truth"), f"{where}.truth", regions))


def _truth(d, where: str, regions: dict) -> dict | None:
    """The truth render is drawn by the app in the same frame as the real drawing, from the same state (a copy beside
    it, in `region`, at `scale`): a second launch would show another state, and a chaotic motion (a shake) diverges
    between launches (2026-12-11)."""
    if d is None:
        return None
    if not isinstance(d, dict) or not isinstance(d.get("classes"), dict) or len(d["classes"]) < 2:
        raise ConfigError(f"{where}: {{args: [launch arguments that turn the truth copy on], region: <where it's drawn>, "
                          "scale: <its size against the real drawing>, classes: {name: \"#RRGGBB\", …} (two or more)}")
    if d.get("region") not in regions:
        raise ConfigError(f"{where}.region: the region the app draws its truth copy in, in the same frame "
                          f"(one of {', '.join(regions)})", hint="lens docs/motion.md, \"Truth renders\"")
    for name, c in d["classes"].items():
        try:
            hex_rgb(str(c))
        except ValueError as e:
            raise ConfigError(f"{where}.classes.{name}: {e}")
    return {"args": [str(a) for a in d.get("args") or []], "region": str(d["region"]), "scale": float(d.get("scale", 1.0)),
            "classes": {str(k): str(v) for k, v in d["classes"].items()},
            "within": float(d.get("within", 100.0))}     # RGB distance: flat colours sit 255 apart


def _phase_log(d, where: str) -> dict | None:
    if d is None:
        return None
    if not isinstance(d, dict) or not d.get("file") or not d.get("pattern"):
        raise ConfigError(f"{where}: {{file: <path in the app's data container>, pattern: <regex with (?P<phase>…)>}}")
    try:
        rx = re.compile(str(d["pattern"]))
    except re.error as e:
        raise ConfigError(f"{where}.pattern: {e}")
    if "phase" not in rx.groupindex:
        raise ConfigError(f"{where}.pattern: name the phase's group: (?P<phase>…)")
    return {"file": str(d["file"]), "pattern": str(d["pattern"])}


def with_phases(spec: MotionSpec, marks: dict) -> MotionSpec:
    """The motion with its phases taken from marks ({phase: seconds into the recording}); a phase a check names
    that isn't marked is dropped, and that check then says it couldn't judge it."""
    out = copy.copy(spec)
    out.phases = dict(sorted(((str(k), float(v)) for k, v in marks.items()), key=lambda kv: kv[1]))
    out.checks = {rid: {**o, "phases": [p for p in o.get("phases") or [] if p in out.phases] or ["(none marked)"]}
                  if o.get("phases") else o for rid, o in spec.checks.items()}
    return out
