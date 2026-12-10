"""Layout rules: things on top of each other, things cut off at the screen's edge, edges that almost line up."""
from __future__ import annotations

from ..model.scene import area, contains, intersect
from . import Finding, rule


def _subjects(scene):
    """What a person reads or touches, on the screen."""
    return [e for e in scene.visible() if e.reads or e.is_control]


@rule("layout.overlap", severity="error",
      summary="Readable things and controls don't overlap",
      why="Component occlusion and text overlap are the two commonest display bugs in real apps (Owl Eyes: 47 % "
          "and 21 %). Two elements overlapping without one holding the other means one covers the other. A sliver "
          "(under a quarter of the smaller) is two hit areas meeting, as a tab bar's items do, and isn't counted; nor "
          "is an element that holds others (a backdrop).",
      options={"min_overlap_pt2": 6.0, "min_share": 0.25})
def overlap(scene, opts):
    # only elements that hold nothing: a text or control with children is a backdrop others sit on (a poster's type
    # behind the cup), and a container overlapping its neighbours isn't one thing covering another
    parents = {e.parent for e in scene.elements if e.parent is not None}
    items = [e for e in _subjects(scene) if e.index not in parents]
    for i, a in enumerate(items):
        anc_a = {x.index for x in scene.ancestors(a)}
        for b in items[i + 1:]:
            if b.index in anc_a or a.index in {x.index for x in scene.ancestors(b)}:
                continue
            if contains(a.frame, b.frame) or contains(b.frame, a.frame):
                continue
            inter = intersect(a.frame, b.frame)
            ov = area(inter)
            if ov < opts["min_overlap_pt2"] or ov < opts["min_share"] * min(area(a.frame), area(b.frame)):
                continue
            yield Finding(message=f"{a.name()} and {b.name()} overlap by {inter[2]:.0f} × {inter[3]:.0f} pt",
                          box=inter, elements=[a.name(), b.name()],
                          measured={"overlap_pt": [round(inter[2], 1), round(inter[3], 1)],
                                    "share_of_smaller": round(ov / min(area(a.frame), area(b.frame)), 2)},
                          hint="move one, or make the space they share explicit (one inside the other)")


@rule("layout.clipped", severity="error",
      summary="Nothing readable runs off the left or right edge",
      why="Content wider than the window is cut off; on a phone that changes width (a fold, a rotation) it's the "
          "commonest layout break. Scroll content past the top or bottom is normal and isn't counted.",
      options={"slack_pt": 1.0})
def clipped(scene, opts):
    w = scene.size[0]
    for e in _subjects(scene):
        if any(a.type == "ScrollArea" for a in scene.ancestors(e)):
            continue   # a scroller's content runs past its edge by design (a row of splits); it scrolls into view
        x, y, fw, fh = e.frame
        left, right = -x, x + fw - w
        if left > opts["slack_pt"] or right > opts["slack_pt"]:
            side = "left" if left > right else "right"
            yield Finding(message=f"{e.name()} runs {max(left, right):.0f} pt past the {side} edge",
                          box=intersect(e.frame, scene.screen_box), elements=[e.name()],
                          measured={"past_pt": round(max(left, right), 1), "side": side, "frame": list(e.frame)},
                          hint="let it shrink with the window (no fixed widths), wrap it, or scroll it")


@rule("layout.near-miss", severity="info",
      summary="Left edges that almost line up should line up",
      why="Edges 1–3 pt apart read as a mistake; 0 or 8+ read as a choice (the eye catches small misalignments "
          "between rows).",
      options={"min_pt": 0.75, "max_pt": 3.0, "limit": 8})
def near_miss(scene, opts):
    items = [e for e in _subjects(scene) if e.frame[2] < scene.size[0] * 0.9]
    shown = 0
    seen = set()
    for i, a in enumerate(items):
        for b in items[i + 1:]:
            ay0, ay1 = a.frame[1], a.frame[1] + a.frame[3]
            by0, by1 = b.frame[1], b.frame[1] + b.frame[3]
            if ay0 < by1 and by0 < ay1:
                continue   # side by side, not a column
            d = abs(a.frame[0] - b.frame[0])
            if opts["min_pt"] <= d <= opts["max_pt"]:
                key = (round(a.frame[0]), round(b.frame[0]))
                if key in seen:
                    continue
                seen.add(key)
                x0 = min(a.frame[0], b.frame[0])
                y0 = min(ay0, by0)
                yield Finding(message=f"{a.name()} and {b.name()} start {d:.1f} pt apart",
                              box=(x0 - 2, y0, d + 4, max(ay1, by1) - y0), elements=[a.name(), b.name()],
                              measured={"x": [round(a.frame[0], 1), round(b.frame[0], 1)], "delta_pt": round(d, 1)})
                shown += 1
                if shown >= opts["limit"]:
                    return
