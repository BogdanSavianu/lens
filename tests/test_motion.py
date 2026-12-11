"""Motion: the spec, clips' phases, and the proofs on fitness-app's kept cup recordings (fixtures/motion-*)."""
import json
from pathlib import Path

import pytest

from lens import rules as R
from lens.errors import ConfigError
from lens.motion.clip import shift_phases
from lens.motion.judge import judge
from lens.motion.spec import parse, with_phases
from lens.prove import fixture_folders, prove

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
REGION = {"drink": {"box": [0, 0, 220, 146.67], "colours": ["#CB6560"]}}


def test_the_spec_says_what_is_wrong():
    with pytest.raises(ConfigError, match="regions.drink.box"):
        parse("m", {"regions": {"drink": {"box": [1, 2]}}, "checks": {"motion.settles": {"region": "drink"}}}, "motions.m")
    with pytest.raises(ConfigError, match="isn't a phase"):
        parse("m", {"phases": {"a": 0}, "regions": REGION,
                    "checks": {"motion.settles": {"region": "drink", "phases": ["b"]}}}, "motions.m")
    with pytest.raises(ConfigError, match=r"\(\?P<phase>"):
        parse("m", {"regions": REGION, "checks": {"motion.settles": {"region": "drink"}},
                    "phase_log": {"file": "log.txt", "pattern": "phase (.+)"}}, "motions.m")
    with pytest.raises(ConfigError, match="#RRGGBB"):
        parse("m", {"regions": {"drink": {"box": [0, 0, 1, 1], "colours": ["red"]}},
                    "checks": {"motion.settles": {"region": "drink"}}}, "motions.m")


def test_a_clip_keeps_the_phase_under_way_at_its_start():
    phases = {"rest": 2.0, "lean": 4.0, "upright": 8.0, "end": 20.0}
    assert shift_phases(phases, 5.0, 9.0) == {"lean": 0.0, "upright": 3.0}
    assert shift_phases(phases, 4.0, 30.0) == {"lean": 0.0, "upright": 4.0, "end": 16.0}
    assert shift_phases(phases, 0.0, 3.0) == {"rest": 2.0}


def test_every_motion_proof_holds():
    """Each motion check flags the recording it was built for, passes the fixed one, and a loaded run is refused."""
    R.load_builtins()
    res = prove([f for f in fixture_folders([FIXTURES]) if f.name.startswith("motion-")])
    bad = {f["fixture"]: [c for c in f["checks"] if not c["ok"]] for f in res["fixtures"] if not f["ok"]}
    assert not bad, bad
    assert "motion.edge-jitter" in res["rules"]["proven_to_catch"]                  # Bogdan called the jitter
    assert "motion.settles" in res["rules"]["caught_only_on_lens_own_call"]         # a natural slosh: not proof


def test_phases_the_app_never_marked_are_not_a_pass():
    """An app that stalls at launch runs its script before it draws: its phases fall outside the recording, and a
    motion with nothing left to judge can't be judged (fitness-app, 2026-12-11), never passed."""
    R.load_builtins()
    folder = FIXTURES / "motion-drink-at-rest"
    spec = parse("m", json.loads((folder / "motion.json").read_text()), "motion.json")
    spec.checks = {"motion.settles": {"region": "drink", "phases": ["end"]}}
    r = judge(folder / "clip.mp4", with_phases(spec, {"shake": 0.0}))   # "end" never marked
    assert r["verdict"] == "cannot-judge" and "didn't mark" in r["reason"]


def test_the_filmstrip_shows_each_phase_and_the_worst_moment(tmp_path):
    from PIL import Image
    R.load_builtins()
    folder = FIXTURES / "motion-drink-edge-from-columns"
    spec = parse("m", json.loads((folder / "motion.json").read_text()), "motion.json")
    spec.checks = {"motion.edge-jitter": spec.checks["motion.edge-jitter"]}
    r = judge(folder / "clip.mp4", spec, filmstrip=tmp_path / "strip.png")
    assert r["verdict"] == "fail" and len(spec.phases) == 1 and len(r["findings"]) == 1
    strip = Image.open(r["filmstrip"])
    assert strip.width > 2 * 200 and strip.height > 200     # two tiles: the phase, then the jitter's worst moment


def test_a_check_of_what_was_drawn_where_requires_the_apps_truth_render():
    """Lens never guesses from the art what was drawn where: a motion without a truth copy is refused, with what the
    app must expose."""
    R.load_builtins()
    folder = FIXTURES / "motion-drink-edge-plane"
    m = json.loads((folder / "motion.json").read_text())
    from test_motion_synthetic import _truth_shares  # noqa: F401  (registers test.truth-shares, which needs a truth copy)
    m["checks"] = {"test.truth-shares": {"region": "drink"}}
    with pytest.raises(ConfigError, match="needs the app's truth render") as e:
        judge(folder / "clip.mp4", parse("m", m, "motion.json"))
    assert "same frame" in e.value.hint
