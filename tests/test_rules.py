"""Each rule on a synthetic screen with its flaw, and on one without it."""
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from conftest import SCALE, node
from lens import rules as R
from lens.model.colour import glyph_contrast, wcag
from lens.model.scene import SceneModel

R.load_builtins()


def run(folder, rule):
    scene = SceneModel.load(folder)
    findings, crashed = R.run_rules(scene, {rule: {"enabled": True}}, {}, only={rule})
    assert not crashed, crashed
    return findings


def test_overlap_flags_a_covered_button_and_ignores_touching_hit_areas(capture):
    covered = capture([node("Button", (20, 100, 120, 44), "Save", "save"),
                       node("Button", (60, 110, 120, 44), "Cancel", "cancel")], name="covered")
    assert [f.elements for f in run(covered, "layout.overlap")] == [["save", "cancel"]]
    tabs = capture([node("Button", (340, 100, 44, 58), "A"), node("Button", (340, 150, 44, 58), "B")], name="tabs")
    assert run(tabs, "layout.overlap") == []   # 8 pt of 58: two hit areas meeting


def test_clipped_flags_text_past_the_edge_but_not_inside_a_scroller(capture):
    past = capture([node("StaticText", (300, 50, 160, 20), "A long label")], name="past")
    f = run(past, "layout.clipped")
    assert len(f) == 1 and f[0].measured["side"] == "right" and f[0].measured["past_pt"] == 60
    scroller = capture([node("ScrollArea", (0, 0, 400, 100), children=[
        node("Button", (300, 50, 160, 40), "km 6")])], name="scroller")
    assert run(scroller, "layout.clipped") == []


def test_truncated_compares_the_drawn_text_with_the_tree(capture):
    cut = capture([node("StaticText", (20, 40, 80, 20), "Wednesday")], texts=[("Wednes…", (20, 40, 80, 20))], name="cut")
    f = run(cut, "text.truncated")
    assert len(f) == 1 and f[0].measured["full"] == "Wednesday"
    whole = capture([node("StaticText", (20, 40, 80, 20), "Wednesday")], texts=[("Wednesday", (20, 40, 80, 20))],
                    name="whole")
    assert run(whole, "text.truncated") == []


def test_null_finds_missing_values_in_the_tree_and_on_screen(capture):
    bad = capture([node("StaticText", (20, 40, 200, 20), "Pace along the run nan")],
                  texts=[("Distance: null", (20, 80, 200, 20))], name="bad")
    assert len(run(bad, "text.null")) == 2
    good = capture([node("StaticText", (20, 40, 200, 20), "Finance plan nanny")], texts=[("annul", (20, 80, 50, 20))],
                   name="good")
    assert run(good, "text.null") == []   # words containing 'nan' or 'null' aren't missing values


def test_unexposed_flags_drawn_text_without_an_element_and_allows_ocr_misreads(capture):
    drawn = capture([node("Image", (20, 40, 200, 40))], texts=[("300m! 4:57", (20, 40, 100, 20))], name="drawn")
    assert len(run(drawn, "text.unexposed")) == 1
    misread = capture([node("StaticText", (20, 40, 350, 24), "up South Beach and back, before breakfast")],
                      texts=[("up Soutnp sach o id back befare breakfast", (20, 40, 350, 24)),
                             ("9:41", (340, 2, 30, 12))], name="misread")
    assert run(misread, "text.unexposed") == []


def test_touch_target_size(capture):
    """WCAG 2.2's 24 × 24 minimum, with its spacing exception: a small target is fine when a 24 pt circle on its centre
    meets no other target (Bogdan's labels, 2026-12-11: 44 × 44 flagged 20 controls he found fine)."""
    crowded = capture([node("Button", (20, 40, 18, 18), "Close", "close"), node("Button", (40, 40, 18, 18), "Share", "share"),
                       node("Button", (20, 100, 61, 29), "Pace", "pace")], name="crowded")
    assert sorted(x.elements[0] for x in run(crowded, "touch.target")) == ["close", "share"]
    alone = capture([node("Button", (20, 40, 18, 18), "Close", "close"), node("Button", (200, 300, 44, 44), "Ok")],
                    name="alone")
    assert run(alone, "touch.target") == []


def test_repeated_number(capture):
    twice = capture([], texts=[("12,480 steps", (20, 40, 150, 30)), ("12,480", (20, 400, 80, 20))], name="twice")
    assert len(run(twice, "text.repeated-number")) == 1
    once = capture([], texts=[("12,480 steps", (20, 40, 150, 30)), ("8,000 goal", (20, 400, 80, 20))], name="once")
    assert run(once, "text.repeated-number") == []


def _text_crop(fg, bg, halo=None):
    img = Image.new("RGB", (240, 60), bg)
    d = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("/System/Library/Fonts/Helvetica.ttc", 40)
    except OSError:
        font = ImageFont.load_default()
    if halo:
        d.text((10, 8), "Route", fill=fg, font=font, stroke_width=3, stroke_fill=halo)
    else:
        d.text((10, 8), "Route", fill=fg, font=font)
    return np.asarray(img)


def test_glyph_contrast_measures_the_text_against_what_is_behind_it():
    white_on_light = glyph_contrast(_text_crop((255, 255, 255), (200, 215, 225)))
    ink_on_light = glyph_contrast(_text_crop((29, 26, 22), (200, 215, 225)))
    expected = wcag(1.0, float(np.mean([0.578, 0.672, 0.753])))   # rough luminance of the ground
    assert white_on_light["ratio"] < 1.6 and ink_on_light["ratio"] > 9
    assert abs(white_on_light["ratio"] - expected) < 0.4
    # a halo is what the eye compares the glyphs with
    haloed = glyph_contrast(_text_crop((255, 255, 255), (200, 215, 225), halo=(20, 20, 20)))
    assert haloed["ratio"] > 8


def test_contrast_rule_on_a_drawn_screen(capture, tmp_path):
    folder = capture([node("Button", (20, 40, 100, 30), "Route", "route")], texts=[("Route", (24, 44, 70, 20))],
                     fills=[((0, 0, 400, 800), (200, 215, 225))], name="map")
    img = Image.open(folder / "shot.png")
    ImageDraw.Draw(img).text((26 * SCALE, 42 * SCALE), "Route", fill=(255, 255, 255),
                             font=ImageFont.truetype("/System/Library/Fonts/Helvetica.ttc", 18 * SCALE))
    img.save(folder / "shot.png")
    f = run(folder, "text.contrast")
    assert len(f) == 1 and f[0].measured["ratio"] < 2


def test_placeholder_dash_flags_missing_values_but_not_ranges_separators_or_legends(capture):
    bad = capture([node("StaticText", (20, 40, 80, 20), "–"),
                   node("StaticText", (20, 80, 200, 20), "–, since last drink"),
                   node("StaticText", (20, 120, 120, 20), "Move –"),
                   node("StaticText", (20, 160, 120, 20), "-- bpm")], name="dashes")
    assert len(run(bad, "text.placeholder-dash")) == 4
    good = capture([node("StaticText", (20, 40, 300, 20), "asleep 11:48 PM – 7:39 AM · 36 min short"),
                    node("StaticText", (20, 80, 200, 20), "longest 7 · Dec 4 – 10"),
                    node("StaticText", (20, 120, 200, 20), "WED — 11 min"),
                    node("StaticText", (20, 160, 200, 20), "- - usual"),
                    node("StaticText", (20, 200, 200, 20), "- goal"),
                    node("StaticText", (20, 240, 200, 20), "rings come from Fitness — change them there")],
                   name="not-dashes")
    assert run(good, "text.placeholder-dash") == []


def test_a_sliders_numeric_position_is_not_text(capture):
    """The simulator reports a slider's AXValue as its position (0.5) and an adjustable view with a text value as NaN;
    VoiceOver says neither. Lens read the route chart as "Pace along the run nan" (fitness-app, 2026-12-11)."""
    chart = capture([node("Slider", (20, 40, 300, 120), "Pace along the run", "chart", value="nan")], name="chart")
    assert run(chart, "text.null") == []
    named = capture([node("Button", (20, 40, 100, 44), "Total", "total", value="nan")], name="named")
    assert len(run(named, "text.null")) == 1          # a nan a button reads is still a missing value
