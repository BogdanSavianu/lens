"""Every program Lens runs is listed in setup.PROGRAMS and provided by a requirement `lens setup` can check."""
import re
from pathlib import Path

from lens import setup as S

SRC = Path(__file__).parent.parent / "src" / "lens"
CALL = re.compile(r'(?:subprocess\.(?:run|Popen|check_output|call)|_run|_ok)\(\s*\[\s*"([^"]+)"|cmd = \[\s*"([^"]+)"')


def programs_in_source() -> dict[str, str]:
    found = {}
    for f in SRC.rglob("*.py"):
        for m in CALL.finditer(f.read_text()):
            found.setdefault(m.group(1) or m.group(2), str(f.relative_to(SRC)))
    return found


def test_every_program_lens_runs_has_a_requirement():
    names = {r.name for r in S.requirements()} | {S.MACOS}
    unlisted = {p: f for p, f in programs_in_source().items() if p not in S.PROGRAMS}
    assert not unlisted, f"add these to setup.PROGRAMS (and a Requirement unless macOS ships them): {unlisted}"
    assert {S.PROGRAMS[p] for p in programs_in_source()} <= names


def test_the_scan_sees_calls():
    found = programs_in_source()
    assert {"xcrun", "axe", "git"} <= set(found)        # the guard above is only as good as this


def test_install_waits_for_what_a_requirement_needs_and_never_asks_without_a_terminal(monkeypatch):
    ran = []
    monkeypatch.setattr(S.subprocess, "run", lambda cmd, *a, **k: ran.append(cmd) or type("P", (), {"returncode": 1})())
    reqs = [S.Requirement("Brew", "installs things", lambda: (False, "missing"), ["brew-install"]),
            S.Requirement("Tool", "does things", lambda: (False, "missing"), ["brew", "install", "tool"],
                          after=["Brew"])]
    asked = []
    monkeypatch.setattr(S, "_ask", lambda q: asked.append(q) or True)
    out = S.install(reqs, lambda m: None, assume_yes=False, ask=False)
    assert asked == [] and ran == [] and [r["result"] for r in out] == ["skipped", "waiting"]
    out = S.install(reqs, lambda m: None, assume_yes=True, ask=False)
    assert ran == [["brew-install"]] and [r["result"] for r in out] == ["failed", "waiting"]


def test_the_simulator_question_downloads_what_the_person_picks(monkeypatch):
    """At a terminal Lens asks which iOS to download; option 2 takes a version or build."""
    from types import SimpleNamespace as NS
    from lens import setup as S
    monkeypatch.setattr(S, "_runtimes", lambda: [])
    monkeypatch.setattr(S, "_device", lambda n: None)
    monkeypatch.setattr(S, "_device_types", lambda: ["iPhone 17 Pro"])
    monkeypatch.setattr(S, "_sdk_version", lambda: "27.2")
    cfg = NS(device=NS(simulator="iPhone 17 Pro", runtime=None, uses_devicehub=False))
    answers = iter(["2", "26.4"])
    monkeypatch.setattr("builtins.input", lambda: next(answers))
    assert S._simulator(cfg).choose() == ["xcodebuild", "-downloadPlatform", "iOS", "-buildVersion", "26.4"]
    answers = iter([""])                       # Enter: the recommended one
    assert S._simulator(cfg).choose() == ["xcodebuild", "-downloadPlatform", "iOS"]
    answers = iter(["3"])
    assert S._simulator(cfg).choose() is None
    # lens.yml's device.runtime answers for agents: no question, that build
    cfg.device.runtime = "24B91016s"
    assert S._simulator(cfg).fix == ["xcodebuild", "-downloadPlatform", "iOS", "-buildVersion", "24B91016s"]
