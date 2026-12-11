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


@rule("motion.truth-holes", kind="motion", needs=("truth",), severity="error", summary="Nothing shows through the drink",
      why="A hole in a drawn liquid shows what's behind it: a thin blue line of glass along the strawberry's edge at a lean "
          "(fitness-app, 2026-12-09: \"you can still see the cup behind\"). Judged on the app's truth copy, drawn in the "
          "same frame from the same state, where each pixel says what it is: the background class (dry glass) completely "
          "enclosed by the liquids is a hole, its size given in the real drawing's points. Pixel guesses from the real "
          "render flagged every run, good or bad (cup-review.py's glass check, 2026-12-11).",
      options={"region": None, "phases": [], "liquids": [], "background": "glass", "min_pt2": 2.0})
def truth_holes(rec, opts):
    from scipy import ndimage
    truth, region = rec.truth, opts["region"]
    where, k = truth.spec.truth["region"], truth.spec.truth["scale"]      # the copy, and its size against the drawing
    names = list(truth.spec.truth["classes"])
    if opts["background"] not in names:
        raise ValueError(f"background `{opts['background']}` isn't one of the truth classes ({', '.join(names)})")
    bg = names.index(opts["background"])
    liquids = [names.index(n) for n in (opts["liquids"] or [n for n in names if n != opts["background"]])]
    px_per_pt2 = (truth.spec.scale / truth.step * k) ** 2      # copy pixels per point of the real drawing, squared
    for phase in _phases(rec, opts):
        if phase not in truth.spec.phases:
            rec.measured.append({"rule": "motion.truth-holes", "phase": phase, "judged": False,
                                 "why": "the app didn't mark this phase"})
            continue
        t0, t1 = truth.span(phase)
        if t1 - t0 < 0.1:
            rec.measured.append({"rule": "motion.truth-holes", "phase": phase, "judged": False,
                                 "why": f"only {max(0.0, t1 - t0):.2f} s of it is recorded"})
            continue
        ticks, kinds, _ = truth.classes(where, t0, t1)
        holed, worst, worst_at, liquid_px = [], 0.0, None, 0
        for t, k in zip(ticks, kinds):
            liquid = np.isin(k, liquids)
            liquid_px += int(liquid.sum())
            hole = ndimage.binary_fill_holes(liquid) & (k == bg)
            lab, n = ndimage.label(hole)
            if n:
                sizes = ndimage.sum(hole, lab, range(1, n + 1)) / px_per_pt2
                big = sizes[sizes >= opts["min_pt2"]]
                if len(big):
                    holed.append(float(t))
                    if big.sum() > worst:
                        worst, worst_at = float(big.sum()), float(t)
        m = {"phase": phase, "frames": len(ticks), "liquid_pt2": round(liquid_px / max(len(ticks), 1) / px_per_pt2),
             "frames_with_holes": len(holed), "worst_pt2": round(worst, 1),
             "worst_at_s": round(worst_at, 2) if worst_at is not None else None}
        if m["liquid_pt2"] < 10:
            rec.measured.append({"rule": "motion.truth-holes", "judged": False, **m,
                                 "why": "hardly any liquid in the truth render (is it drawing?)"})
            continue
        rec.measured.append({"rule": "motion.truth-holes", "judged": True, **m})
        if holed:
            yield Finding(message=f"glass shows through `{region}` in {phase}: holes in {len(holed)} of {len(ticks)} drawn frames, "
                                  f"worst {worst:.0f} pt² at {worst_at:.2f} s",
                          box=rec.pt_box(region), elements=[region, phase], measured=m, span=(t0, t1),
                          hint="the liquid's coverage has a gap where it should be whole; look at that frame: the "
                               "truth copy beside the drawing shows where")
