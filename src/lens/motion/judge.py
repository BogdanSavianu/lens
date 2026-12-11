"""Judging one recording against its motion: pacing first (a run drawn too slowly can't be judged), then the checks,
then (when asked) the filmstrip."""
from __future__ import annotations

import time
from pathlib import Path

from .. import rules as R
from ..errors import CannotJudge
from .recording import Recording
from .spec import MotionSpec


def judge(path: Path, spec: MotionSpec, config_rules: dict | None = None, fail_on: str = "error",
          filmstrip: Path | None = None, truth: Path | None = None, truth_marks: dict | None = None) -> dict:
    """`truth` is the app's truth render of the same motion (spec.truth), with its own phase marks when the app logs
    them: the two runs are separate launches, so each is timed by its own."""
    t = time.monotonic()
    rec = Recording(path, spec)
    if truth is not None:
        from .spec import with_phases
        rec.truth = Recording(truth, with_phases(spec, truth_marks) if truth_marks else spec)
    r = _verdict(rec, spec, config_rules, fail_on)
    r["seconds"] = round(time.monotonic() - t, 1)
    if filmstrip:
        from .filmstrip import write
        r["filmstrip"] = str(write(rec, r, filmstrip))
    return r


def _verdict(rec: Recording, spec: MotionSpec, config_rules: dict | None, fail_on: str) -> dict:
    out = {"motion": spec.name, "video": str(rec.path), "duration": round(rec.duration, 2),
           "phases": {p: [round(v, 2) for v in rec.span(p)] for p in spec.phases}}
    try:
        out["pacing"] = rec.check_pacing()
    except CannotJudge as e:
        return {**out, "verdict": "cannot-judge", "reason": e.message, "hint": e.hint, "findings": [], "measured": []}
    findings, crashed = R.run_motion_rules(rec, spec.checks, config_rules)
    if not findings and not crashed and not any(m.get("judged") for m in rec.measured):
        why = "; ".join(f"{m['rule']} · {m.get('phase')}: {m.get('why')}" for m in rec.measured) or "no phase to check"
        return {**out, "verdict": "cannot-judge", "reason": f"no check could judge {spec.name}: {why}",
                "hint": "are the phases where the motion is? (the app's log, or the motion's phases in lens.yml)",
                "findings": [], "measured": rec.measured}
    failing = [f for f in findings if R.SEVERITY_ORDER[f.severity] <= R.SEVERITY_ORDER[fail_on]]
    return {**out, "verdict": "fail" if failing or crashed else "pass",
            "findings": [f.to_json() for f in findings], "crashed": crashed, "measured": rec.measured}
