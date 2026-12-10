"""Device Hub: Xcode's controls for the simulator's fold and rotation, driven through the Accessibility API.

Screens in lens.yml name a device state (`rotate: right`, `fold: open`); Lens presses Device Hub's buttons to get
there before a screen's captures, and back to rest after the run. Rotation buttons turn the device a quarter at a
time from wherever it is, so Lens counts the turns it made and undoes them.
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import time
from pathlib import Path

from ..errors import EnvironmentProblem

SOURCE = Path(__file__).with_name("devicehub.swift")
CACHE = Path.home() / ".cache" / "lens" / "bin"
FOLDS = {"open": "Open", "closed": "Closed", "partial": "Partially Open", "partially-open": "Partially Open"}
TURNS = {"none": 0, "portrait": 0, "right": 1, "upside-down": 2, "left": -1}


def binary() -> Path:
    digest = hashlib.sha1(SOURCE.read_bytes()).hexdigest()[:10]
    exe = CACHE / f"lens-devicehub-{digest}"
    if not exe.exists():
        CACHE.mkdir(parents=True, exist_ok=True)
        p = subprocess.run(["xcrun", "swiftc", "-O", "-o", str(exe), str(SOURCE)], capture_output=True, text=True)
        if p.returncode != 0:
            raise EnvironmentProblem(f"couldn't compile the Device Hub tool: {p.stderr.strip()[-400:]}")
    return exe


def _exe(pid: int) -> str:
    import ctypes
    buf = ctypes.create_string_buffer(4096)
    n = ctypes.CDLL("/usr/lib/libproc.dylib").proc_pidpath(pid, buf, 4096)
    return buf.value.decode() if n > 0 else ""


def responsible_program() -> str:
    """The program macOS checks for Accessibility: walking up from Lens, the first app bundle or Claude Code binary.
    A background Claude Code session keeps the version it started with (2.1.339 while 2.1.340 was the newest)."""
    pid, last = os.getppid(), ""
    for _ in range(30):
        if pid <= 1:
            break
        exe = _exe(pid)
        if ".app/" in exe:
            return exe[: exe.index(".app/") + 4]
        if "/claude/versions/" in exe:
            return exe
        last = exe or last
        p = subprocess.run(["ps", "-o", "ppid=", "-p", str(pid)], capture_output=True, text=True)
        pid = int(p.stdout.strip() or 0)
    return last


def _grant_hint() -> str:
    who = responsible_program() or "the app that runs Lens"
    extra = (" (a plain program, not an app: the + dialog may grey it out, so drag it from the Finder window "
             "`lens device grant` opens into the list; each Claude Code version is a new file)") \
        if "/claude/versions/" in who else ""
    return (f"System Settings → Privacy & Security → Accessibility: switch on {who}{extra}")


def _env() -> dict:
    p = subprocess.run(["pgrep", "-f", "DeviceHub.app/Contents/MacOS/DeviceHub"], capture_output=True, text=True)
    pid = (p.stdout.split() or [""])[0]
    return {**os.environ, "LENS_DH_PID": pid} if pid else dict(os.environ)


def run(*args: str, timeout: float = 30) -> dict:
    p = subprocess.run([str(binary()), *args], capture_output=True, text=True, timeout=timeout, env=_env())
    try:
        out = json.loads(p.stdout or "{}")
    except json.JSONDecodeError:
        out = {"error": (p.stderr or p.stdout).strip()[-300:]}
    if p.returncode != 0 or out.get("error"):
        err = out.get("error", f"exit {p.returncode}")
        if "not trusted" in err:
            raise EnvironmentProblem("Device Hub can't be driven: this process isn't trusted for Accessibility",
                                     hint=_grant_hint())
        if "locked" in err:
            raise EnvironmentProblem("Device Hub can't be driven while the Mac's screen is locked",
                                     hint="unlock the Mac, then run again")
        if "isn't running" in err:
            raise EnvironmentProblem("Device Hub isn't running", hint="open it from Xcode (Window → Device Hub)")
        raise EnvironmentProblem(f"Device Hub: {err}",
                                 hint=f"its buttons: {', '.join(out.get('buttons', [])) or 'none found'}")
    return out


def status() -> dict:
    p = subprocess.run([str(binary()), "status"], capture_output=True, text=True, timeout=30, env=_env())
    try:
        return json.loads(p.stdout)
    except json.JSONDecodeError:
        return {"error": p.stderr.strip()}


PANE = "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility"


def grant() -> dict:
    """Asks macOS to add whatever runs Lens to Accessibility (switched off), opens that pane, and returns what to
    switch on. A program in a hidden folder (Claude Code's) can't be picked from the + dialog without ⌘⇧G."""
    p = subprocess.run([str(binary()), "grant"], capture_output=True, text=True, timeout=30, env=_env())
    res = json.loads(p.stdout or "{}")
    if not res.get("trusted"):
        subprocess.run(["open", PANE])
        who = responsible_program()
        if who and ".app" not in who:
            subprocess.run(["open", "-R", who])    # show it in Finder, to drag into the list
    res["hint"] = _grant_hint()
    return res


def press(button: str) -> dict:
    return run("press", button)


class DeviceState:
    """Moves the device between screens' states and back to rest, counting quarter turns."""

    def __init__(self, log, rest_fold: str = "closed"):
        self.log = log
        self.turns = 0
        self.fold = None          # unknown until Lens sets it
        self.rest_fold = rest_fold

    def go(self, fold: str | None, rotate: str | None) -> None:
        want_fold = fold or (self.rest_fold if self.fold not in (None, self.rest_fold) else None)
        if want_fold and want_fold != self.fold:
            self.log(f"device: {FOLDS[want_fold]}")
            press(FOLDS[want_fold])
            self.fold = want_fold
            time.sleep(4)          # the window resizes and the app lays out again
        target = TURNS[rotate or "none"]
        while self.turns != target:
            step = 1 if (target - self.turns) % 4 in (1, 2) else -1
            button = "Rotate Right" if step == 1 else "Rotate Left"
            self.log(f"device: {button}")
            press(button)
            self.turns += step
            time.sleep(3)

    def rest(self) -> None:
        self.go(None, None)
