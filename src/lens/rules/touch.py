"""Touch rules."""
from __future__ import annotations

from . import Finding, rule


@rule("touch.target", severity="warn",
      summary="Controls are at least 24 × 24 pt, or spaced so they can't be mistaken",
      why="WCAG 2.2's Target Size (Minimum), 2.5.8: a target at least 24 × 24, or an undersized one whose 24 pt circle "
          "touches no other target. Apple's 44 × 44 pt flagged 20 controls a person found fine and none he didn't "
          "(fitness-app, Bogdan's labels, 2026-12-11: \"not everything needs to be 44 x 44\", switches, segment "
          "buttons, a sheet's grabber). The tree gives the element's frame, which can be smaller than a hit area "
          "enlarged with contentShape, so this warns rather than fails.",
      options={"min_pt": 24.0})
def target(scene, opts):
    m = opts["min_pt"]
    controls = [e for e in scene.visible() if e.is_control and e.enabled]
    for e in controls:
        w, h = e.frame[2], e.frame[3]
        if w >= m - 0.5 and h >= m - 0.5:
            continue
        # the spacing exception: a circle of the minimum's diameter on its centre meets no other target
        cx, cy = e.frame[0] + w / 2, e.frame[1] + h / 2
        crowded = [o for o in controls if o is not e and _distance_to_box(cx, cy, o.frame) < m / 2]
        if not crowded:
            continue
        yield Finding(message=f"{e.name()} is {w:.0f} × {h:.0f} pt (needs {m:.0f} × {m:.0f}) and {crowded[0].name()} is "
                              f"within {m / 2:.0f} pt of its centre", box=e.frame,
                      elements=[e.name()], measured={"size_pt": [round(w, 1), round(h, 1)], "nearest": crowded[0].name()},
                      hint="enlarge the hit area (padding + contentShape) even if the drawing stays small")


def _distance_to_box(x: float, y: float, b) -> float:
    dx = max(b[0] - x, 0, x - (b[0] + b[2]))
    dy = max(b[1] - y, 0, y - (b[1] + b[3]))
    return (dx * dx + dy * dy) ** 0.5
