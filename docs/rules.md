# Rules

A rule is a small function over a **scene model**: the screenshot's pixels, the element tree (type, label,
identifier, value, frame, nesting) and the text read off the pixels by Apple's Vision OCR. It returns findings,
each with a box, the elements involved, the numbers it measured and a hint. `lens rules` lists them with their
settings; `lens rules <id>` explains one.

| Rule | Default | What it checks | How it measures |
|---|---|---|---|
| `text.contrast` | error | Text stands out from what's right behind it: 2.3:1 under 18 pt, 1.8:1 from 18 pt (where a person's reading of 30 texts split; `min_ratio: 4.5, min_ratio_large: 3.0` for WCAG AA) | On the pixels: OCR's tight box around the text splits into glyphs and background (Otsu on lightness); glyph colour from their core, background from a ring round them, so a halo or shadow counts. Also reports the 10th percentile against single ring pixels (text over a busy map) and APCA Lc |
| `text.null` | error | No `null`, `nil`, `NaN`, `Optional(…)` on screen, or in what VoiceOver reads | OCR text and the tree, as whole words; a tree-only finding says VoiceOver reads it and it isn't drawn |
| `text.truncated` | error | Text isn't cut short with "…" | OCR shows "Wednes…" where the element's label is "Wednesday" |
| `motion.edge-jitter` | error | A held shape's edges hold still (motions only) | On a recording: how much a region's tracked colours grow or shrink from one 30th of a second to the next while held; flags a median step over 0.35 % ([motion.md](motion.md)) |
| `motion.settles` | error | A motion comes to rest (motions only) | The region's median grey change a 30th of a second over the last second of a phase; flags over 0.08 |
| `text.label-not-drawn` | error | A button's label is drawn on it | Controls shaped to hold text (20–64 pt tall, at least 1.8× as wide) with a label in the tree, where OCR reads nothing inside and under 2 % of the inside (between the rounded ends) differs from its median colour. An icon button draws its icon and passes |
| `text.unexposed` | warn | Text a person sees is also in the accessibility tree | OCR text no element under it reads. Exposed: text inside a heading or text element, whatever OCR made of it (display type misreads); lettering inside a labelled graphic (an image, a drawn view), which VoiceOver reads by the graphic's label. Still flagged: a number or measurement in a graphic that neither its label nor anything else on screen gives |
| `text.repeated-number` | warn, off | Each number shows once per screen | OCR numbers of 2+ digits appearing twice, apart |
| `layout.overlap` | error | Readable things and controls don't overlap | Two elements, neither holding the other, overlapping by a quarter of the smaller or more (less is two hit areas meeting) |
| `layout.clipped` | error | Nothing readable runs off the left or right edge | Frames past the screen's width, except inside a scroll area |
| `layout.near-miss` | info | Left edges 0.75–3 pt apart should line up | Frames in a column |
| `touch.target` | warn | Controls are 24 × 24 pt, or spaced so a 24 pt circle on their centre meets no other target (WCAG 2.2, 2.5.8). Apple's 44 × 44 flagged 20 controls a person found fine | The element's frame, which can be smaller than a hit area, so it warns |

## text.placeholder-dash (warn)

A dash where a value belongs: "–", "--:--", "– bpm", "Move –", "–, since last drink". It usually means the value is
missing or zero and the screen shows a placeholder, and one that stays a dash is a broken read. Ranges ("9 AM – 8
PM"), dashes between words ("WED — 11 min") and drawn legends ("- goal", "- - usual") aren't counted. It reads the
accessibility tree, and from the pixels only the unmistakable "dash + unit" form. Off with `text.placeholder-dash:
off`, or per scene where a dash is the honest way to show nothing.

## Proofs

Every rule should have a fixture it must flag and one it must pass (`lens prove`). A fixture is a capture folder
with `expect.json`:

```json
{"why": "the route switch's labels white over the light map",
 "flags": {"text.contrast": ["Heart", "Route"]},
 "quiet": ["layout.clipped"],
 "not_flags": {"text.contrast": ["Pace"]}}
```

`flags`: strings that must each appear in one of the rule's findings. `quiet`: the rule must find nothing.
`not_flags`: none of its findings may mention these (for a busy screen with other, real findings). Make a fixture
from any capture: `lens fixture workout-map--light--closed switch-white-labels`, then write its `expect.json`.
Prefer real captures of real bugs; `tests/` holds synthetic screens for rules without one yet.

## Writing a rule

Put a `.py` file in a folder listed under `rule_paths` in lens.yml:

```python
from lens.rules import Finding, rule

@rule("myapp.no-lorem", severity="error", summary="No placeholder text on screen",
      why="Lorem ipsum shipped once.", options={"words": ["lorem", "ipsum"]})
def no_lorem(scene, opts):
    for t in scene.texts:                     # OCR: .text, .confidence, .box (points)
        if any(w in t.text.lower() for w in opts["words"]):
            yield Finding(message=f'placeholder text "{t.text}"', box=t.box)
```

The scene gives `elements` (all), `visible()` (on screen, with size), `texts` (OCR), `crop(box)` (pixels),
`texts_in(box)`, `elements_at(box)`, `ancestors(element)`, `size` (points) and `scale`. A rule that raises is
reported as crashed and the run can't pass. Options are overridable per project and per scene in lens.yml.
