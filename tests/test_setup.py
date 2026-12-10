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
