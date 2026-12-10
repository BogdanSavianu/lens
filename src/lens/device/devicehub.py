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
    """The program macOS checks for Accessibility: the process responsible for Lens, as macOS itself counts it (the
    terminal app, e.g. Rex Server or iTerm, not the shell or Claude Code inside it). An app bundle when there is one."""
    import ctypes
    try:
        f = ctypes.CDLL("/usr/lib/libSystem.B.dylib").responsibility_get_pid_responsible_for_pid
        f.restype, f.argtypes = ctypes.c_int, [ctypes.c_int]
        exe = _exe(f(os.getpid()))
    except (AttributeError, OSError):
        exe = ""
    return exe[: exe.index(".app/") + 4] if ".app/" in exe else exe


def _grant_hint() -> str:
    who = responsible_program() or "the app that runs Lens"
    extra = " (if + can't pick it, drag it from the Finder window `lens device grant` opens into the list)"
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
            ask_for_access()
            raise EnvironmentProblem("Device Hub can't be driven: Lens isn't allowed to use Accessibility yet",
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


WHY = ("Lens folds and rotates the simulator by pressing the Fold and Rotate buttons in Xcode's Device Hub, the "
       "way you would with the mouse. macOS only lets a program press another app's buttons once you allow it under "
       "Accessibility. Lens uses this for Device Hub alone: it never reads or presses anything in other apps.")
ASKED = CACHE.parent / "accessibility-asked"
QUIET_FOR = 600      # seconds between asks, so repeated runs don't keep opening windows


def _open_settings(who: str) -> None:
    name = Path(who).name if who else "the app that runs Lens"
    subprocess.run(["osascript", "-e", "on run argv", "-e",
                    'display notification (item 1 of argv) with title "Lens needs Accessibility" '
                    'subtitle ("Switch on " & item 2 of argv)', "-e", "end run", WHY, name],
                   capture_output=True, timeout=10)
    subprocess.run(["open", PANE])
    if who:
        subprocess.run(["open", "-R", who])        # show it in Finder, to drag into the list if + can't pick it


def ask_for_access(force: bool = False, log=None) -> bool:
    """Explains why Lens needs Accessibility and opens the place to allow it: a notification with the reason, the
    Accessibility pane, and the app to switch on shown in Finder. Asked at most once every ten minutes, and never in
    CI or with LENS_NO_OPEN=1. Returns whether it opened anything."""
    import sys
    if not force and (os.environ.get("CI") or os.environ.get("LENS_NO_OPEN")):
        return False
    if not force and ASKED.exists() and time.time() - ASKED.stat().st_mtime < QUIET_FOR:
        return False
    subprocess.run([str(binary()), "grant"], capture_output=True, text=True, timeout=30, env=_env())  # lists it
    who = responsible_program()
    (log or (lambda m: print(m, file=sys.stderr)))(
        f"lens: {WHY}\n  Opening System Settings → Privacy & Security → Accessibility: switch on "
        f"{Path(who).name if who else 'the app that runs Lens'}"
        + (f" ({who}, shown in Finder: drag it into the list if + can't pick it)" if who else "")
        + ". Then run again.")
    _open_settings(who)
    ASKED.parent.mkdir(parents=True, exist_ok=True)
    ASKED.touch()
    return True


def grant() -> dict:
    """`lens device grant`: always explains and opens, whatever the last ask."""
    p = subprocess.run([str(binary()), "status"], capture_output=True, text=True, timeout=30, env=_env())
    res = json.loads(p.stdout or "{}")
    if not res.get("trusted"):
        ask_for_access(force=True)
    res["hint"] = _grant_hint()
    res["why"] = WHY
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
        # Device Hub has only "Rotate Right" (Xcode 27.2): every turn is a quarter clockwise, so going back upright
        # from right takes three more
        target = TURNS[rotate or "none"] % 4
        while self.turns % 4 != target:
            self.log("device: Rotate Right")
            press("Rotate Right")
            self.turns += 1
            time.sleep(3)

    def rest(self) -> None:
        self.go(None, None)
