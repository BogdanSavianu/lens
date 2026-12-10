"""`lens tasks`: grouping findings into tasks, picking them, and saying where on the screen they are."""
from lens import tasks as T


def finding(scene, rule="text.contrast", msg='"Route" is 2.1:1 against what\'s behind it (needs 4.5:1)',
            elements=('"Route"', "workout.style.route"), severity="error", ratio=2.1):
    return {"scene": scene, "rule": rule, "severity": severity, "message": msg, "elements": list(elements),
            "box": [300, 20, 40, 16], "measured": {"ratio": ratio}}


REPORT = {"findings": [
    finding("workout--light--closed", ratio=2.4),
    finding("workout--dark--closed", ratio=2.1),
    finding("workout--light--closed", rule="touch.target", msg="workout.delete is 30 × 30 pt (needs 44 × 44)",
            elements=("workout.delete",), severity="warn"),
]}


def test_the_same_text_in_light_and_dark_is_one_task_worst_first():
    tasks = T.build_tasks(REPORT)
    assert [(t.rule, t.subject, len(t.findings)) for t in tasks] == [
        ("text.contrast", "“Route”", 2), ("touch.target", "workout.delete", 1)]
    assert tasks[0].findings[0]["ref"] == "workout--dark--closed#1"     # the worse ratio leads
    assert tasks[0].id == T.build_tasks(REPORT)[0].id                    # ids are stable


def test_picking_by_task_id_or_by_any_of_its_findings():
    tasks = T.build_tasks(REPORT)
    assert [t.rule for t in T.pick(tasks, ["workout--light--closed#1"])] == ["text.contrast"]
    assert [t.rule for t in T.pick(tasks, [tasks[1].id])] == ["touch.target"]
    assert T.pick(tasks, ["nothing#9"]) == []


def test_the_area_of_the_screen_in_words():
    size = (400, 800)
    assert T._area((300, 20, 40, 16), size) == "top right"
    assert T._area((180, 390, 40, 20), size) == "centre"
    assert T._area((10, 700, 40, 20), size) == "bottom left"
