"""Motion checks across situations no single app shows: variable frame rates, repeated frames, a loaded Mac, a still
screen, other scales, regions off the screen, a missing colour, and one-frame flaws at every timing offset. Each
recording is drawn, encoded to H.264 and judged by the real pipeline (synth.py)."""
import copy

import numpy as np
import pytest

from lens import rules as R
from lens.motion.judge import judge
from lens.motion.spec import parse

from synth import GREEN, SPEC, T_BLUE, T_RED, lean_then_hold, liquid, times, write


@pytest.fixture(autouse=True)
def _rules():
    R.load_builtins()


def spec(**changes):
    d = copy.deepcopy(SPEC)
    for k, v in changes.items():
        d[k] = v
    return parse("synthetic", d, "synthetic")


def recording(tmp_path, name, ts, frame_at, write_at=None):
    """Frames written at `write_at` (default `ts`), each showing the content of the latest content time in `ts`."""
    write_at = write_at or ts
    content = {t: frame_at(t) for t in ts}
    order = sorted(content)
    frames = []
    for t in write_at:
        latest = order[max(0, np.searchsorted(order, t, side="right") - 1)]
        frames.append((t, content[latest]))
    return write(tmp_path / f"{name}.mp4", frames)


def jitter_of(r):
    return [m for m in r["measured"] if m["rule"] == "motion.edge-jitter" and m.get("judged")]


# ---- edge jitter: how big a jump counts, at several frame rates and timings ----

@pytest.mark.parametrize("fps,wobble", [(60, 0.0), (120, 0.0), (60, 0.6), (30, 0.0)])
@pytest.mark.parametrize("jitter,ripple,flags", [
    (0.0, 0.0, False),     # held still
    (0.0, 1.0, False),     # a slow 1 Hz ripple of 1 px: a real surface settling
    (1.0, 0.0, False),     # a shimmer averaging 0.3 px a frame: under what the check is for (its floor, 0.6 %)
    (4.0, 0.0, True),      # jumping 1.3 px a frame on average, like the column-built edge (1–2 % of the area)
    (8.0, 0.0, True),
])
def test_edge_jitter_tells_jumps_from_ripples_at_any_frame_rate(tmp_path, fps, wobble, jitter, ripple, flags):
    rng = np.random.default_rng(1)
    ts = times(3.0, fps, wobble)
    path = recording(tmp_path, "j", ts, lambda t: liquid(*lean_then_hold(t, jitter, ripple, rng)))
    r = judge(path, spec())
    assert r["verdict"] in ("pass", "fail"), r.get("reason")
    assert (r["verdict"] == "fail") == flags, jitter_of(r)


def test_repeated_frames_dont_change_the_verdict(tmp_path):
    """simctl writes many frames repeating the last; judged at a fixed clock they mean nothing."""
    rng = np.random.default_rng(2)
    content = times(3.0, 60)
    written = times(3.0, 240, 0.3, seed=3)           # four writes per drawn frame, unevenly
    for jitter, want in ((0.0, "pass"), (6.0, "fail")):
        path = recording(tmp_path, f"r{jitter}", content, lambda t: liquid(*lean_then_hold(t, jitter, 0, rng)), written)
        assert judge(path, spec())["verdict"] == want


# ---- runs that can't be judged ----

def test_a_run_drawn_too_slowly_is_refused_not_passed(tmp_path):
    """The app draws 10 new frames a second (a loaded Mac) while the recorder writes 60: refused, even though the
    edge never jitters."""
    sweep = lambda t: liquid(60 + 100 * (0.5 - 0.5 * np.cos(2 * np.pi * t / 1.5)), 0)
    path = recording(tmp_path, "slow", times(3.0, 10), sweep, times(3.0, 60))
    r = judge(path, spec())
    assert r["verdict"] == "cannot-judge" and "too few frames" in r["reason"]
    healthy = recording(tmp_path, "fast", times(3.0, 60), sweep)
    assert judge(healthy, spec())["verdict"] != "cannot-judge"


def test_a_still_screen_is_refused(tmp_path):
    path = recording(tmp_path, "still", times(3.0, 60), lambda t: liquid(120, 0))
    r = judge(path, spec())
    assert r["verdict"] == "cannot-judge" and "nothing moved" in r["reason"]


def test_phases_past_the_end_leave_nothing_to_judge(tmp_path):
    path = recording(tmp_path, "short", times(1.5, 60), lambda t: liquid(*lean_then_hold(t)))
    r = judge(path, spec(phases={"lean": 0.0, "held": 4.0}))
    assert r["verdict"] == "cannot-judge" and "no check could judge" in r["reason"]


def test_a_colour_the_region_never_shows_is_not_a_pass(tmp_path):
    path = recording(tmp_path, "green", times(3.0, 60), lambda t: liquid(*lean_then_hold(t), colour=GREEN))
    r = judge(path, spec())
    assert r["verdict"] == "cannot-judge"
    assert any("px of the tracked colours" in str(m.get("why")) for m in r["measured"])


# ---- geometry: other scales, regions off the screen ----

def test_a_2x_recording_judges_like_a_3x_one(tmp_path):
    """An iPad records at 2 pixels a point: the same scene drawn at 2x gives the same verdicts."""
    rng = np.random.default_rng(4)
    for jitter, want in ((0.0, "pass"), (6.0, "fail")):
        path = recording(tmp_path, f"x2-{jitter}", times(3.0, 60),
                         lambda t: liquid(*lean_then_hold(t, jitter, 0, rng)))
        assert judge(path, spec(scale=2.0, regions={"liquid": {"box": [0, 0, 150, 120], "colours": ["#CB6560"]}}))["verdict"] == want


def test_a_region_past_the_screens_edge_is_clipped_not_a_crash(tmp_path):
    path = recording(tmp_path, "edge", times(3.0, 60), lambda t: liquid(*lean_then_hold(t)))
    r = judge(path, spec(regions={"liquid": {"box": [100, 80, 400, 400], "colours": ["#CB6560"]}}))
    assert r["verdict"] == "pass" and not r.get("crashed")


# ---- settling ----

@pytest.mark.parametrize("decay,flags", [(3.0, False), (0.0, True)])
def test_settles_tells_a_dying_slosh_from_one_that_never_stops(tmp_path, decay, flags):
    def slosh(t):
        amp = 30 * (np.exp(-decay * t) if decay else 1.0)
        return liquid(120, amp * np.sin(2 * np.pi * 1.5 * t))
    path = recording(tmp_path, f"s{decay}", times(4.0, 60), slosh)
    r = judge(path, spec(phases={"slosh": 0.0, "end": 3.0},
                         checks={"motion.settles": {"region": "liquid", "phases": ["end"]}}))
    assert (r["verdict"] == "fail") == flags, r["measured"]


# ---- truth copies: read from their own region of the same frames ----

TRUTH = {"args": [], "region": "truth", "scale": 1.0,
         "classes": {"strawberry": "#FF0000", "matcha": "#00FF00", "glass": "#0000FF"}}
BOTH = {"liquid": {"box": [0, 0, 200, 160], "colours": ["#CB6560"]}, "truth": {"box": [200, 0, 200, 160]}}
SEEN = []


@R.rule("test.truth-shares", kind="motion", needs=("truth",), summary="test only: the truth copy's class shares",
        why="exercises reading a truth copy", options={"region": None})
def _truth_shares(rec, opts):
    t0, t1 = rec.span(list(rec.spec.phases)[-1])
    _, kinds, names = rec.truth.classes(rec.spec.truth["region"], t0, t1)
    SEEN.append({n: float((kinds == i).mean()) for i, n in enumerate(names)})
    return []


def test_a_truth_copy_is_read_from_its_own_region_of_the_same_frames(tmp_path):
    """The drawing and its truth copy side by side in the same frames, as the app draws them: the copy's classes are
    read from its region (the drink's share of it, not the drawing's colours)."""
    SEEN.clear()
    both = lambda t: np.concatenate([liquid(*lean_then_hold(t)), liquid(*lean_then_hold(t), colour=T_RED, bg=T_BLUE)], axis=1)
    path = recording(tmp_path, "both", times(3.0, 60), both)
    judge(path, spec(checks={"test.truth-shares": {"region": "liquid"}}, truth=TRUTH, regions=BOTH))
    shares = SEEN[-1]
    assert 0.45 < shares["strawberry"] < 0.55 and 0.4 < shares["glass"] < 0.55 and shares["matcha"] < 0.01, shares


def test_a_truth_copy_must_be_in_the_same_frames():
    """Lens never pairs a drawing with a truth render from another launch: a chaotic motion differs between launches."""
    with pytest.raises(Exception, match="same frame"):
        spec(truth={"args": [], "classes": TRUTH["classes"]})


def test_an_app_animating_at_30_a_second_is_judged_not_refused(tmp_path):
    """Some apps draw 30 frames a second on purpose: Lens judges them; only a run far slower (a loaded Mac's 10) is
    refused."""
    sweep = lambda t: liquid(60 + 100 * (0.5 - 0.5 * np.cos(2 * np.pi * t / 1.5)), 0)
    r = judge(recording(tmp_path, "thirty", times(3.0, 30), sweep, times(3.0, 60)), spec())
    assert r["verdict"] != "cannot-judge", r.get("reason")
    assert 25 <= r["pacing"]["liquid"]["new_frames_per_s"] <= 35


def test_a_motion_meant_to_be_still_is_judged(tmp_path):
    path = recording(tmp_path, "rest", times(3.0, 60), lambda t: liquid(120, 0))
    r = judge(path, spec(expect_movement=False, checks={"motion.settles": {"region": "liquid"}}))
    assert r["verdict"] == "pass", r.get("reason")
