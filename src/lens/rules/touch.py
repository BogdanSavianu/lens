"""Touch rules."""
from __future__ import annotations

from . import Finding, rule


@rule("touch.target", severity="warn",
      summary="Controls are at least 44 × 44 pt",
      why="Apple's HIG: every control's hit target measures at least 44 × 44 pt; people with limited mobility need "
          "them larger. The tree gives the element's frame, which can be smaller than a hit area enlarged with "
          "contentShape, so this warns rather than fails.",
      options={"min_pt": 44.0})
def target(scene, opts):
    m = opts["min_pt"]
    for e in scene.visible():
        if not e.is_control or not e.enabled:
            continue
        w, h = e.frame[2], e.frame[3]
        if w < m - 0.5 or h < m - 0.5:
            yield Finding(message=f"{e.name()} is {w:.0f} × {h:.0f} pt (needs {m:.0f} × {m:.0f})", box=e.frame,
                          elements=[e.name()], measured={"size_pt": [round(w, 1), round(h, 1)]},
                          hint="enlarge the hit area (padding + contentShape) even if the drawing stays small")
