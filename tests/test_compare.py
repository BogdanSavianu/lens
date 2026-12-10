"""`lens compare` on a real fix (the route switch's labels, before and after) and on the cases that must not count
as fixed: a text that changed at the same spot, and a screen the newer run didn't capture."""
import json
import shutil
from pathlib import Path

from lens import compare as C
from lens import rules as R
from lens.judge import judge_folder
from lens.report import run as RR

R.load_builtins()
FIXTURES = Path(__file__).parent.parent / "fixtures"


def make_run(root: Path, name: str, fixture: str) -> Path:
    """A run folder holding one fixture's capture, judged by the built-in rules."""
    run = root / name
    meta = json.loads((FIXTURES / fixture / "meta.json").read_text())
    cap = run / meta["id"]
    cap.mkdir(parents=True)
    for f in ("shot.png", "tree.json", "ocr.json", "meta.json"):
        shutil.copy(FIXTURES / fixture / f, cap / f)
    result = judge_folder(cap, None)
    RR.build(run, "test", [result], [{"id": meta["id"], "ok": True}], "error", {})
    return run


def test_the_route_switch_fix_shows_as_fixed_and_the_picked_tasks_as_done(tmp_path):
    before = make_run(tmp_path, "20261210-000000", "switch-white-labels-on-day-map")
    after = make_run(tmp_path, "20261211-000000", "switch-ink-labels-on-day-map")
    report = json.loads((before / "run.json").read_text())
    switch = [f"{f['scene']}#{i}" for i, f in enumerate(report["findings"], 1)
              if f["rule"] == "text.contrast" and any(w in f["message"] for w in ("Heart", "Route"))]
    assert switch, "the white labels must be flagged before the fix"
    (before / "selection.json").write_text(json.dumps({"picked": switch}))

    d = C.compare(before, after)
    fixed = {t["subject"] for t in d["fixed"]}
    assert {"“Heart”", "“Route”"} <= fixed, d["fixed"]
    assert d["new_issues"] == []
    assert d["picked"]["total"] == len(d["picked"]["fixed"]) and not d["picked"]["still"]
    assert C.previous(tmp_path, after) == before


def report(findings, captured):
    return {"scenes": [{"id": c, "ok": True} for c in captured], "findings": findings}


def f(scene, text, box, ident=None):
    return {"scene": scene, "rule": "text.contrast", "severity": "error", "box": box,
            "message": f'"{text}" is 2:1 against what\'s behind it (needs 4.5:1)',
            "elements": [f'"{text}"'] + ([ident] if ident else []), "measured": {"ratio": 2}}


def write(root, name, rep):
    (root / name).mkdir()
    (root / name / "run.json").write_text(json.dumps(rep))
    return root / name


def test_a_text_that_changed_at_the_same_spot_is_still_there(tmp_path):
    old = write(tmp_path, "a", report([f("w--light", "THIS MORNING, 7:42", [20, 53, 257, 14])], ["w--light"]))
    new = write(tmp_path, "b", report([f("w--light", "YESTERDAY MORNING, 7:42", [20, 52, 302, 16])], ["w--light"]))
    d = C.compare(old, new)
    assert (len(d["fixed"]), len(d["new_issues"]), len(d["still"])) == (0, 0, 1)


def test_a_screen_not_captured_again_is_not_fixed(tmp_path):
    old = write(tmp_path, "a", report([f("w--light", "Route", [300, 20, 40, 16]),
                                       f("w--dark", "Route", [300, 20, 40, 16])], ["w--light", "w--dark"]))
    new = write(tmp_path, "b", report([], ["w--light"]))
    d = C.compare(old, new)
    assert [t["where"] for t in d["fixed"]] == [["w--light"]]
    assert [t["where"] for t in d["not_checked_again"]] == [["w--dark"]]
