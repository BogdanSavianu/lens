"""Judging one recording against its motion: pacing first (a run drawn too slowly can't be judged), then the checks."""
from __future__ import annotations

import time
from pathlib import Path

from .. import rules as R
from ..errors import CannotJudge
from .recording import Recording
from .spec import MotionSpec


def judge(path: Path, spec: MotionSpec, config_rules: dict | None = None, fail_on: str = "error") -> dict:
    t = time.monotonic()
    rec = Recording(path, spec)
    out = {"motion": spec.name, "video": str(path), "duration": round(rec.duration, 2),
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
            "findings": [f.to_json() for f in findings], "crashed": crashed, "measured": rec.measured,
            "seconds": round(time.monotonic() - t, 1)}
