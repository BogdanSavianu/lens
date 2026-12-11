"""Text rules: contrast measured on the glyphs, text cut short, "null" on screen, text VoiceOver can't reach, and a
number shown twice."""
from __future__ import annotations

import re
from collections import defaultdict

from ..model.colour import glyph_contrast
from ..model.scene import area, intersect, norm_text, contains as contains_box
from . import Finding, rule

WORDY = re.compile(r"[A-Za-z0-9]{2,}")


def _font_pt(box_h: float) -> float:
    """Vision's line boxes run about 1.2× the font size."""
    return box_h / 1.2


@rule("text.contrast", severity="error",
      summary="Text must stand out from what's right behind it",
      why="Measured on the screenshot's own pixels, so it catches text over maps, photos, glass and gradients that "
          "the accessibility tree can't see behind. The ratio of the glyphs' core colour to the ring of pixels around "
          "them counts any halo or shadow drawn to help it read. The limits, 2.3:1 under 18 pt and 1.8:1 from 18 pt, "
          "are where a person's own reading of 30 texts split (fitness-app, Bogdan's labels, 2026-12-11: WCAG 2's "
          "4.5:1 and 3:1 flagged text he reads easily). Set min_ratio 4.5 and min_ratio_large 3.0 for WCAG AA "
          "conformance.",
      options={"min_ratio": 2.3, "min_ratio_large": 1.8, "large_pt": 18.0})
def contrast(scene, opts):
    judged: set[int] = set()
    # innermost elements first, so a text is judged for the element that draws it, not a container around it
    for e in sorted(scene.visible(), key=lambda e: -e.depth):
        if not e.reads or not WORDY.search(e.text):
            continue
        boxes = [t for t in scene.texts_in(e.frame) if WORDY.search(t.text) and id(t) not in judged]
        judged.update(id(t) for t in boxes)
        if boxes:
            worst = None
            for t in boxes:
                m = glyph_contrast(scene.crop(t.box, pad=1.0))
                if m is None:
                    continue
                need = opts["min_ratio_large"] if _font_pt(t.box[3]) >= opts["large_pt"] else opts["min_ratio"]
                if worst is None or m["ratio"] / need < worst[0]["ratio"] / worst[1]:
                    worst = (m, need, t)
            if worst and worst[0]["ratio"] < worst[1]:
                m, need, t = worst
                # name it by what the app says it shows when that's this text (OCR misreads big poster type:
                # "08SES" for "6,842 steps"), so the same text in light and dark is one problem
                label = e.text if (_similar(norm_text(t.text), norm_text(e.text), 0.5)
                                   or (len(boxes) == 1 and len(e.text) <= 40)) else ""
                shown = label[:60] or t.text
                yield Finding(message=f'"{shown}" is {m["ratio"]}:1 against what\'s behind it (needs {need}:1)',
                              box=t.box, elements=[f'"{shown}"'] + ([e.identifier] if e.identifier else []),
                              measured={**m, "needs": need, "font_pt": round(_font_pt(t.box[3]), 1), "source": "ocr",
                                        "ocr_text": t.text},
                              hint="darken or lighten the text, or give it a halo, shadow or backing that separates it")
        elif scene.texts_in(e.frame):
            continue   # its text was judged for an element inside it
        elif e.type in ("StaticText", "Heading") and not e.is_control and e.frame[3] < 80:
            # The tree says text is drawn here but OCR can't read any: measure the element's own box. Controls are
            # left out: their label is for VoiceOver and is often drawn as an icon or a bar, not as text (a month's
            # empty bar labelled "July: 0 workouts"); so are tall boxes, which hold art rather than a line of text.
            m = glyph_contrast(scene.crop(e.frame))
            if m is None:
                continue
            limit = opts["min_ratio"]
            if m["ratio"] < limit:
                yield Finding(message=f'"{e.text[:60]}" can\'t be read off the screen (OCR found no text; '
                                      f'{m["ratio"]}:1 in its box)', box=e.frame, elements=[e.name()],
                              measured={**m, "needs": limit, "source": "element box"},
                              hint="the text may be the same colour as its background, hidden, or drawn elsewhere")


NULLISH = re.compile(r"(?<![A-Za-z])(null|nil|NaN|undefined|\(null\)|Optional\(|<null>|nan%?)(?![A-Za-z])")


@rule("text.null", severity="error",
      summary="No null, nil, NaN or Optional(…) on screen",
      why="A missing value printed as text (Owl Eyes' 'null value' class, 6 % of display bugs in real apps).")
def null_text(scene, opts):
    seen = set()
    for t in scene.texts:
        m = NULLISH.search(t.text)
        if m:
            seen.add(norm_text(t.text))
            yield Finding(message=f'"{t.text}" shows a missing value ({m.group(1)})', box=t.box,
                          measured={"source": "ocr"})
    for e in scene.visible():
        m = NULLISH.search(e.text)
        if m and norm_text(e.text) not in seen:
            yield Finding(message=f'VoiceOver reads {e.name()} as "{e.text[:60]}" ({m.group(1)}); it isn\'t drawn on screen',
                          box=e.frame, elements=[e.name()], measured={"source": "tree"},
                          hint="the accessibility label or value is built from a missing number: give it a fallback")


ELLIPSIS = re.compile(r"(…|\.\.\.)\s*$")


@rule("text.truncated", severity="error",
      summary="Text isn't cut short with an ellipsis",
      why="The tree keeps the whole string while the screen shows 'Wednesd…'; comparing the two finds it "
          "(UIS-Hunter's text truncation; Apple: text should grow to 200 % without truncating).")
def truncated(scene, opts):
    for t in scene.texts:
        if not ELLIPSIS.search(t.text):
            continue
        shown = norm_text(ELLIPSIS.sub("", t.text))
        owner = next((e for e in scene.elements_at(t.box) if e.text and shown and norm_text(e.text).startswith(shown)
                      and not ELLIPSIS.search(e.text)), None)
        if owner:
            yield Finding(message=f'"{t.text}" is cut short; the whole text is "{owner.text[:80]}"', box=t.box,
                          elements=[owner.name()], measured={"shown": t.text, "full": owner.text},
                          hint="let it wrap, shorten it, or give it more room")


@rule("text.unexposed", severity="warn",
      summary="Text a person sees is also in the accessibility tree",
      why="Text drawn as art or in a canvas is invisible to VoiceOver (Google ATF's UnexposedTextCheck, by OCR).",
      options={"min_confidence": 0.5, "min_chars": 3})
def unexposed(scene, opts):
    exposed = [norm_text(e.text) for e in scene.elements if e.text]
    clock = scene.meta.get("status_bar_clean") and "941"
    for t in scene.texts:
        n = norm_text(t.text)
        if t.confidence < opts["min_confidence"] or len(n) < opts["min_chars"] and not n.isdigit() or len(n) < 2:
            continue
        if n == clock:
            continue   # the status bar's time, which Lens itself set to 9:41
        under = [e for e in scene.elements_at(t.box) if e.text]
        here = [norm_text(e.text) for e in under]
        if any(n in x or (len(x) >= 3 and x in n) or _similar(n, x) for x in here):
            continue
        # a heading or a line of text the tree exposes is that text, whatever OCR made of its display type
        # ("SEU" for the "SETTINGS" headline, labelled "SET TINGS", fitness-app 2026-12-11)
        if any(e.type in ("StaticText", "Heading") and contains_box(e.frame, t.box) for e in under):
            continue
        elsewhere = any(n in x for x in exposed)
        # inside a labelled graphic (an image, a drawn view, a button) lettering is part of the art, and VoiceOver
        # reads the graphic's label (the cup's "you're gonna need this"); a number or measurement it shows that
        # neither its label nor anything else on screen gives is still missing ("= 0.5 L" on the water bottle)
        graphic = [e for e in under if e.type not in ("StaticText", "Heading", "Application", "Window", "Group",
                                                       "ScrollArea", "Other") and contains_box(e.frame, t.box)]
        if graphic and (not re.search(r"\d", t.text) or elsewhere):
            continue
        yield Finding(message=f'"{t.text}" is on screen but not in the accessibility tree'
                              + (" here (another element elsewhere reads it)" if elsewhere else ""),
                      box=t.box, measured={"confidence": round(t.confidence, 2), "elsewhere": elsewhere},
                      hint="give the view an accessibility label, or mark the art as decorative if it adds nothing")


def _similar(a: str, b: str, at_least: float = 0.6) -> bool:
    """OCR misreads handwriting and text under confetti ('up Soutnp sach' for 'up South Beach'): close enough counts.
    Compares `a` with the part of `b` that best lines up with it."""
    from difflib import SequenceMatcher
    if len(a) < 4 or not b:
        return False
    m = SequenceMatcher(None, a, b, autojunk=False)
    return sum(bl.size for bl in m.get_matching_blocks()) / len(a) >= at_least and len(a) <= len(b) * 1.3


NUMBER = re.compile(r"(?<![\d.,:])(\d{1,3}(?:[,.]\d{3})+|\d+(?:[.,]\d+)?)(?![\d:])")


@rule("text.repeated-number", severity="warn", default_on=False,
      summary="Each number shows once per screen",
      why="The same figure in two places wastes room and makes a person wonder whether they differ "
          "(fitness-app, 2026-12-03: 'the same exact info in the header and the first tile').",
      options={"min_digits": 2, "min_gap_pt": 24})
def repeated_number(scene, opts):
    where = defaultdict(list)
    for t in scene.texts:
        for m in NUMBER.finditer(t.text):
            v = m.group(1)
            if sum(c.isdigit() for c in v) >= opts["min_digits"]:
                where[v.replace(",", "")].append(t)
    for v, ts in where.items():
        if len(ts) < 2:
            continue
        a, b = ts[0], ts[1]
        if area(intersect(a.box, b.box)) > 0:
            continue
        gap = abs((a.box[1] + a.box[3] / 2) - (b.box[1] + b.box[3] / 2)) + abs(a.box[0] - b.box[0])
        if gap < opts["min_gap_pt"]:
            continue
        x0, y0 = min(a.box[0], b.box[0]), min(a.box[1], b.box[1])
        x1 = max(a.box[0] + a.box[2], b.box[0] + b.box[2])
        y1 = max(a.box[1] + a.box[3], b.box[1] + b.box[3])
        yield Finding(message=f"{v} shows {len(ts)} times: " + ", ".join(f'"{t.text}"' for t in ts[:4]),
                      box=(x0, y0, x1 - x0, y1 - y0), measured={"value": v, "count": len(ts)},
                      hint="keep it where it means most and give the other place its own job")


DASH = "[-‐‑‒–—―−]"
UNITS = r"(bpm|km|mi|kcal|cal|min|mins|h|hr|hrs|s|sec|steps|L|ml|mL|m|ft|%|/km|/mi|a km|kg|lb|oz|°)"
PLACEHOLDER = [
    re.compile(rf"^\s*({DASH}{{1,3}}|{DASH}{{1,2}}:{DASH}{{2}})\s*$"),                 # "–", "--", "--:--"
    re.compile(rf"^\s*{DASH}{{1,3}}\s*,"),                                             # "–, since last drink"
    re.compile(rf"(?<=[A-Za-z%)\]])\s*:?\s+{DASH}{{1,3}}\s*$"),                        # "Move –", "Pace: –"
    re.compile(rf"^\s*{DASH}{{1,3}}\s*{UNITS}\b"),                                     # "– bpm", "-- km"
    re.compile(rf":\s*{DASH}{{1,3}}\s*(,|\.|$)"),                                      # "Heart: –, avg"
]


def _placeholder(s: str) -> bool:
    return any(p.search(s) for p in PLACEHOLDER)


@rule("text.placeholder-dash", severity="warn",
      summary="No value shown as a dash",
      why="A dash where a number belongs ('–', '– bpm', 'Move –') usually means the value is missing or zero and "
          "the screen shows a placeholder; one that never fills in is a broken read. Dashes in ranges "
          "('9 AM – 8 PM'), between words, and drawn legends ('- - usual') aren't counted. Turn it off "
          "(`text.placeholder-dash: off`) where a dash is the intended way to show nothing.")
def placeholder_dash(scene, opts):
    found = list(_dashes(scene))
    flagged = {f.measured.get("index") for f in found}
    for f in found:
        # one finding per dash: a combined label ("–, since last drink") whose child "–" is flagged too goes
        idx = f.measured.pop("index", None)
        if idx is not None and any(x.parent == idx or idx in {a.index for a in scene.ancestors(x)}
                                   for x in scene.elements if x.index in flagged and x.index != idx):
            continue
        yield f


def _dashes(scene):
    seen: set[int] = set()
    for e in scene.visible():
        for field in (e.label, e.value):
            if field and _placeholder(field) and e.index not in seen:
                seen.add(e.index)
                # where it is: the nearest ancestor with words, so "–" alone says which tile it's on
                ctx = next((x.text for x in scene.elements if x.parent == e.parent and x.index != e.index
                            and x.text and not _placeholder(x.text)), "")
                ctx = ctx or next((a.label for a in scene.ancestors(e) if a.label and not _placeholder(a.label)
                                   and a.type not in ("Application", "Window")), "")
                yield Finding(message=f'{e.name()} shows a dash for a value: "{field[:60]}"'
                                      + (f' (beside "{ctx[:50]}")' if ctx else ""),
                              box=e.frame, elements=[e.name()],
                              measured={"text": field, "context": ctx[:80], "index": e.index},
                              hint="check the value arrives; if nothing is the honest answer, say so in words "
                                   "('no drinks yet') or show 0")
    for t in scene.texts:   # drawn but not in the tree: only the unmistakable "dash + unit" form
        if PLACEHOLDER[3].search(t.text) and not any(e.index in seen for e in scene.elements_at(t.box)):
            yield Finding(message=f'"{t.text}" shows a dash for a value', box=t.box,
                          measured={"text": t.text, "source": "ocr"})


@rule("text.label-not-drawn", severity="error",
      summary="A button's label is drawn",
      why="A control whose accessibility label says 'Connect Health' but whose shape on screen is blank can't be "
          "understood by anyone who sees it (fitness-app, 2026-12-11: the Connect Health button, a black capsule in "
          "light and dark). Only controls shaped to hold text are checked, and only when nothing is drawn inside: "
          "an icon button draws its icon and passes.",
      options={"min_height_pt": 20, "max_height_pt": 64, "min_aspect": 1.8, "max_detail": 0.02})
def label_not_drawn(scene, opts):
    import numpy as np
    for e in scene.visible():
        x, y, w, h = e.frame
        if not e.is_control or sum(c.isalpha() for c in e.label) < 3:
            continue
        if not (opts["min_height_pt"] <= h <= opts["max_height_pt"] and w >= opts["min_aspect"] * h):
            continue   # not shaped like a button that holds text
        if scene.texts_in(e.frame, share=0.5):
            continue   # OCR read something inside: drawn (contrast is text.contrast's job)
        inner = scene.crop((x + 0.3 * h, y + 0.25 * h, w - 0.6 * h, h * 0.5))   # inside the rounded ends
        if inner.size == 0:
            continue
        lum = inner.astype(float) @ [0.2126, 0.7152, 0.0722]
        detail = float((np.abs(lum - np.median(lum)) > 40).mean())
        if detail > opts["max_detail"]:
            continue   # something is drawn (an icon, a picture): not blank
        yield Finding(message=f'{e.name()} is labelled "{e.label[:50]}" but nothing is drawn on it',
                      box=e.frame, elements=[e.name()] + ([f'"{e.label[:50]}"'] if e.identifier else []),
                      measured={"detail_share": round(detail, 4), "colour": [round(v) for v in np.median(inner.reshape(-1, 3), axis=0)]},
                      hint="draw the label in a colour that stands out from the button (it may be the same colour as "
                           "its background), or check it isn't hidden, clipped or faded out")
