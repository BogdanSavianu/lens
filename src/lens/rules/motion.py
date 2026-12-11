"""Motion rules: judged on a recording (lens.yml `motions:`), each at the regions and phases a motion lists.

Proven on fitness-app's kept cup recordings (fixtures/motion-*): the drink's edge built from simulation columns
jittered (Bogdan, 2026-12-10: "very very jittery even though I try to hold my phone still"); the plane's held still.
"""
from __future__ import annotations

import numpy as np

from . import Finding, rule


def _phases(rec, opts) -> list[str]:
    return list(opts.get("phases") or list(rec.spec.phases))


def _unmarked(rec, rule: str, phase: str) -> bool:
    if phase in rec.spec.phases:
        return False
    rec.measured.append({"rule": rule, "phase": phase, "judged": False, "why": "the app didn't mark this phase"})
    return True


@rule("motion.edge-jitter", kind="motion", severity="error", summary="A held shape's edges hold still",
      why="An edge that jumps while the thing is held reads as a glitch, however small: a drink's surface drawn "
          "from simulation cells stepped a cell at a time with the phone still (fitness-app, 2026-12-10). Measured "
          "as how much the region's tracked colour grows or shrinks from one 30th of a second to the next, on average "
          "over the held phase: a jumping edge moves it by a lot on many ticks, a still or gently rippling one by a "
          "little. The mean, not the median: an edge that jumps on fewer than half the ticks has a median step of zero "
          "(synthetic recordings, 2026-12-11).",
      options={"region": None, "phases": [], "skip_s": 1.0, "hz": 30, "max_mean_step": 0.006, "min_px": 300})
def edge_jitter(rec, opts):
    region = opts["region"]
    for phase in _phases(rec, opts):
        if _unmarked(rec, "motion.edge-jitter", phase):
            continue
        t0, t1 = rec.span(phase)
        t0 += opts["skip_s"]                       # the shape arrives at its new pose first
        if t1 - t0 < 0.5:
            rec.measured.append({"rule": "motion.edge-jitter", "phase": phase, "judged": False,
                                 "why": f"only {max(0.0, t1 - t0):.2f} s held and recorded"})
            continue
        ticks, area = rec.coverage(region, t0, t1, opts["hz"])
        mean = float(area.mean())
        if mean < opts["min_px"]:
            rec.measured.append({"rule": "motion.edge-jitter", "phase": phase, "judged": False,
                                 "why": f"only {mean:.0f} px of the tracked colours"})
            continue
        steps = np.abs(np.diff(area)) / mean
        avg, worst = float(steps.mean()), float(steps.max())
        at = float(ticks[1 + int(steps.argmax())])
        m = {"phase": phase, "ticks": len(area), "area_px": round(mean), "mean_step": round(avg, 4),
             "median_step": round(float(np.median(steps)), 4), "jumping_share": round(float((steps > 0.002).mean()), 3),
             "worst_step": round(worst, 4), "worst_at_s": round(at, 2), "limit": opts["max_mean_step"]}
        rec.measured.append({"rule": "motion.edge-jitter", "judged": True, **m})
        if avg > opts["max_mean_step"]:
            yield Finding(message=f"`{region}` jitters while held in {phase}: its colour's area steps "
                                  f"{avg * 100:.2f} % a tick on average (limit {opts['max_mean_step'] * 100:.2f} %), "
                                  f"worst {worst * 100:.1f} % at {at:.2f} s",
                          box=rec.pt_box(region), elements=[region, phase], measured=m, span=(t0, t1),
                          hint="draw the edge from something continuous (a fitted plane, an interpolated height), "
                               "not from the last cell that holds the thing")


@rule("motion.settles", kind="motion", severity="error", summary="A motion comes to rest",
      why="Something that should be still and keeps moving (a drink that never sleeps, a loop that won't stop) "
          "costs frames and battery, and reads as a fidget. Measured as the region's median grey change from one "
          "30th of a second to the next over the last second of each phase listed (the median, so one stray tick "
          "doesn't count): a resting drink 0.03 or less, one still sloshing 0.14 or more (fitness-app's cup, "
          "2026-12-10). Without `phases`, the last phase.",
      options={"region": None, "phases": [], "window_s": 1.0, "hz": 30, "max_change": 0.08})
def settles(rec, opts):
    region = opts["region"]
    for phase in _phases(rec, opts)[-1:] if not opts.get("phases") else _phases(rec, opts):
        if _unmarked(rec, "motion.settles", phase):
            continue
        p0, p1 = rec.span(phase)
        t0 = max(p0, p1 - opts["window_s"])
        if p1 - t0 < 4 / opts["hz"]:
            rec.measured.append({"rule": "motion.settles", "phase": phase, "judged": False,
                                 "why": f"only {max(0.0, p1 - t0):.2f} s of it is recorded"})
            continue
        ticks, ch = rec.change(region, t0, p1, opts["hz"])
        med = float(np.median(ch))
        m = {"phase": phase, "window": [round(t0, 2), round(p1, 2)], "median_change": round(med, 3),
             "mean_change": round(float(ch.mean()), 3), "max_change": round(float(ch.max()), 3), "limit": opts["max_change"]}
        rec.measured.append({"rule": "motion.settles", "judged": True, **m})
        if med > opts["max_change"]:
            yield Finding(message=f"`{region}` is still moving at the end of {phase}: median change {med:.3f} a tick "
                                  f"over its last {p1 - t0:.1f} s (limit {opts['max_change']})",
                          box=rec.pt_box(region), elements=[region, phase], measured=m, span=(t0, p1),
                          hint="let the simulation sleep when its energy falls under a floor, or stop the loop")
