"""What Lens needs on the Mac, how to check each thing, and how to install it.

`lens doctor` checks every requirement; at a terminal it offers to install what's missing, one by one. `lens setup`
installs what's missing (asking at a terminal, or all at once with --yes, which is how an agent or a script runs it).
A requirement whose own requirement is missing waits for it (AXe waits for Homebrew). Steps a program can't do alone
(installing Xcode from the App Store, switching on Accessibility) open the right place and say what to do.
"""
from __future__ import annotations

import json
import os
import shlex
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

XCODE_STORE = "macappstore://apps.apple.com/app/id497799835"
BREW_INSTALL = '/bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"'


# Every program Lens runs, and the requirement that provides it. tests/test_setup.py fails when the code runs a
# program missing from here: a new tool means a new line here and, unless macOS ships it, a Requirement below.
MACOS = "macOS"
PROGRAMS = {
    "xcrun": "Xcode", "xcodebuild": "Xcode", "xcode-select": "Xcode", "git": "Xcode", "strings": "Xcode",
    "codesign": MACOS, "open": MACOS, "osascript": MACOS, "pgrep": MACOS,
    "axe": "AXe",
}


def _ok(cmd: list[str], timeout: float = 60) -> tuple[bool, str]:
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except (FileNotFoundError, subprocess.TimeoutExpired) as e:
        return False, str(e)
    return p.returncode == 0, (p.stdout or p.stderr).strip()


@dataclass
class Requirement:
    name: str
    why: str                                   # what Lens uses it for, in a sentence
    check: Callable[[], tuple[bool, str]]      # (present, detail)
    fix: list[str] | None = None               # the command that installs it
    fix_note: str = ""                         # what the fix costs (a download size, a password)
    manual: str = ""                           # what a person has to do, when no command can
    open_for_manual: Callable[[], None] | None = None
    after: list[str] = field(default_factory=list)   # requirements that must be present first
    optional: bool = False                     # a warning, not a failure
    # at a terminal, asks which variant to install instead of yes/no (the simulator's iOS version); returns the
    # command, or None to skip
    choose: Callable[[], list[str] | None] | None = None

    def command(self) -> str:
        if not self.fix:
            return ""
        return self.fix[2] if self.fix[:2] == ["/bin/bash", "-c"] else shlex.join(self.fix)


def _xcode() -> tuple[bool, str]:
    ok, path = _ok(["xcode-select", "-p"])
    if not ok:
        return False, "no developer tools"
    if "CommandLineTools" in path:
        apps = sorted(Path("/Applications").glob("Xcode*.app"))
        return False, (f"the developer folder is the Command Line Tools, not Xcode ({apps[0]} is installed)" if apps
                       else "only the Command Line Tools are installed; the simulator needs Xcode")
    ok, v = _ok(["xcodebuild", "-version"])
    return ok, v.splitlines()[0] if ok else v[-200:]


def _xcode_fix() -> tuple[list[str] | None, str, str]:
    apps = sorted(Path("/Applications").glob("Xcode*.app"))
    ok, path = _ok(["xcode-select", "-p"])
    if apps and (not ok or "CommandLineTools" in path):
        return ["sudo", "xcode-select", "-s", str(apps[-1])], "asks for your password", ""
    return None, "", "install Xcode from the App Store (it opens), then run `lens setup` again"


def _first_launch() -> tuple[bool, str]:
    ok, out = _ok(["xcodebuild", "-checkFirstLaunchStatus"])
    return ok, "done" if ok else "Xcode's first-launch setup (licence, components) hasn't run"


def _runtimes() -> list[dict]:
    ok, out = _ok(["xcrun", "simctl", "list", "runtimes", "-j"])
    return [r for r in json.loads(out).get("runtimes", []) if r.get("platform") == "iOS" and r.get("isAvailable")] \
        if ok else []


def _names(runtimes: list[dict]) -> str:
    return ", ".join(f"{r['name']} ({r.get('buildversion', '?')})" for r in runtimes)


def _device(name_or_udid: str) -> dict | None:
    ok, out = _ok(["xcrun", "simctl", "list", "devices", "-j"])
    if not ok:
        return None
    for rt, ds in json.loads(out).get("devices", {}).items():
        for d in ds:
            if d.get("isAvailable", True) and name_or_udid in (d["udid"], d["name"]):
                return {**d, "runtime": rt.rsplit(".", 1)[-1]}
    return None


def _device_types() -> list[str]:
    ok, out = _ok(["xcrun", "simctl", "list", "devicetypes", "-j"])
    return [t["name"] for t in json.loads(out).get("devicetypes", [])] if ok else []


def _sdk_version() -> str:
    ok, v = _ok(["xcrun", "--sdk", "iphonesimulator", "--show-sdk-version"])
    return v if ok else "the latest"


def _download(build: str | None) -> list[str]:
    return ["xcodebuild", "-downloadPlatform", "iOS", *(["-buildVersion", build] if build else [])]


def _simulator(config) -> Requirement:
    """The simulator lens.yml names, or (without a lens.yml) any iOS runtime. Which iOS matters: an app may need an
    older one, and some devices have a runtime of their own (the iPhone Duo's is a separate build), so at a terminal
    Lens asks; `device.runtime` in lens.yml answers for agents and scripts."""
    name = config.device.simulator if config is not None else None
    wanted = getattr(config.device, "runtime", None) if config is not None else None

    def check() -> tuple[bool, str]:
        runtimes = _runtimes()
        if name is None:
            return bool(runtimes), _names(runtimes) or "no iOS simulator runtime"
        d = _device(name)
        if d:
            return True, f"{d['name']} ({d['runtime']})"
        detail = f"no simulator named `{name}`; iOS runtimes here: " + (_names(runtimes) or "none")
        if runtimes and name not in _device_types():
            detail += (f". `{name}` isn't a device model, so Lens can't create it: add it in Xcode (Window → Devices and "
                       "Simulators), or `xcrun simctl create <name> <model>`, or put an existing simulator in lens.yml")
        return False, detail

    def have(runtimes: list[dict]) -> bool:
        return any(wanted in (r.get("version"), r.get("buildversion")) for r in runtimes) if wanted else bool(runtimes)

    def fix() -> list[str] | None:
        """Download the runtime when it's missing; create the device when its name is a device model; else nothing
        a command can do (a custom name needs a model chosen by a person)."""
        runtimes = _runtimes()
        if not have(runtimes):
            return _download(wanted)
        if name and name in _device_types():
            match = [r["identifier"] for r in runtimes if wanted in (r.get("version"), r.get("buildversion"))]
            return ["xcrun", "simctl", "create", name, name, *match[:1]]
        return None

    def choose() -> list[str] | None:
        cmd = fix()
        if cmd is None:
            return None
        if cmd[:3] == ["xcrun", "simctl", "create"] or wanted:
            return cmd if _ask(f"Run `{shlex.join(cmd)}` now?") else None
        sdk = _sdk_version()
        print(f"Which iOS simulator should Lens download? (about 8 GB)\n"
              f"  1. iOS {sdk}, the one this Xcode builds for (recommended)\n"
              f"  2. Another iOS version or build: for an app that needs an older iOS, or a device with its own "
              f"runtime\n  3. Not now\nChoice [1]: ", end="", file=sys.stderr, flush=True)
        try:
            pick = input().strip() or "1"
            if pick == "2":
                print("Version or build (e.g. 26.4, or 24B91016s): ", end="", file=sys.stderr, flush=True)
                build = input().strip()
                if build:
                    print(f"  To keep this choice, add `runtime: {build}` under device: in lens.yml.", file=sys.stderr)
                    return _download(build)
                return None
        except EOFError:
            return None
        return _download(None) if pick == "1" else None

    cmd = fix()
    what = (f"build {wanted}" if wanted and any(c.isalpha() for c in wanted) else f"iOS {wanted or _sdk_version()}")
    note = ("" if cmd is None else "creates the simulator" if cmd[:3] == ["xcrun", "simctl", "create"] else
            f"downloads about 8 GB: {what}"
            + ("" if wanted else "; set device.runtime in lens.yml for another version or a device's own build"))
    return Requirement("iOS simulator", "Lens runs the app on an iOS simulator" + (f" (lens.yml names `{name}`)" if name else ""),
                       check, cmd, note,
                       manual="" if cmd or not name else (f"add a simulator named `{name}` in Xcode (Window → Devices and "
                                              "Simulators) or with `xcrun simctl create <name> <model>`, or name an "
                                              "existing one in lens.yml (`xcrun simctl list devices`)"),
                       after=["Xcode first launch"], choose=choose)


def _which(tool: str) -> Callable[[], tuple[bool, str]]:
    return lambda: (bool(shutil.which(tool)), shutil.which(tool) or "not found")


def _xcrun_find(tool: str) -> Callable[[], tuple[bool, str]]:
    return lambda: _ok(["xcrun", "--find", tool])


def _device_hub_app() -> Path | None:
    ok, dev = _ok(["xcode-select", "-p"])
    if ok and "Xcode" in dev:
        p = Path(dev).parent / "Applications" / "DeviceHub.app"
        if p.exists():
            return p
    return None


def _device_hub_running() -> tuple[bool, str]:
    if not _device_hub_app():
        return False, "this Xcode has no Device Hub (folding and rotating need Xcode 27 or later)"
    ok, _ = _ok(["pgrep", "-f", "DeviceHub.app/Contents/MacOS/DeviceHub"])
    return ok, "running" if ok else "not running"


def _accessibility() -> tuple[bool, str]:
    from .device import devicehub as DH
    st = DH.status()
    if st.get("trusted"):
        return True, f"{Path(DH.responsible_program()).name or 'Lens'} is allowed"
    return False, f"{Path(DH.responsible_program()).name or 'the app running Lens'} isn't allowed yet"


def requirements(config=None) -> list[Requirement]:
    """Everything Lens needs for this project, in install order."""
    fix, note, manual = _xcode_fix()
    reqs = [
        Requirement("Xcode", "the simulator, simctl and the Swift compiler come with it", _xcode, fix, note, manual,
                    open_for_manual=lambda: subprocess.run(["open", XCODE_STORE])),
        Requirement("Xcode first launch", "simctl and xcodebuild refuse to run until Xcode's licence and components "
                    "are set up", _first_launch, ["sudo", "xcodebuild", "-runFirstLaunch"], "asks for your password",
                    after=["Xcode"]),
        _simulator(config),
        Requirement("Swift compiler", "Lens builds two small helpers: text reading (Vision) and the Device Hub driver",
                    _xcrun_find("swiftc"), after=["Xcode"]),
        Requirement("Homebrew", "installs AXe", _which("brew"), ["/bin/bash", "-c", BREW_INSTALL],
                    "Homebrew's own installer; asks for your password"),
        Requirement("AXe", "reads the simulator's accessibility tree and taps, swipes and types for scenes' steps",
                    _which("axe"), ["brew", "install", "cameroncooke/axe/axe"], after=["Homebrew"]),
    ]
    if config is not None and config.device.uses_devicehub:
        hub = _device_hub_app()
        reqs += [
            Requirement("Device Hub", "folds and rotates the simulator for screens with `fold` or `rotate`",
                        _device_hub_running, ["open", str(hub)] if hub else None,
                        manual="" if hub else "install Xcode 27 or later", after=["Xcode"]),
            Requirement("Accessibility", "Lens presses Device Hub's fold and rotate buttons, which macOS allows only "
                        "to an app you switch on in Privacy & Security → Accessibility; nothing in other apps is touched",
                        _accessibility,
                        manual="switch on the app named above in Accessibility (it opens), then run again",
                        open_for_manual=lambda: __import__("lens.device.devicehub", fromlist=["x"]).ask_for_access(True),
                        after=["Device Hub"]),
        ]
    return reqs


def check(reqs: list[Requirement]) -> list[dict]:
    rows = []
    for r in reqs:
        ok, detail = r.check()
        rows.append({"check": r.name, "ok": ok, "detail": detail, "why": r.why, "optional": r.optional,
                     **({} if ok else {"install": r.command() or None, "install_note": r.fix_note or None,
                                       "manual": r.manual or None})})
    return rows


def _ask(question: str) -> bool:
    print(question + " [Y/n] ", end="", file=sys.stderr, flush=True)
    try:
        return input().strip().lower() in ("", "y", "yes")
    except EOFError:
        return False


def can_ask() -> bool:
    return sys.stdin.isatty() and sys.stderr.isatty() and not os.environ.get("CI")


def install(reqs: list[Requirement], log, assume_yes: bool, ask: bool) -> list[dict]:
    """Installs what's missing, in order. Returns one row per requirement that was missing: what happened."""
    done: dict[str, bool] = {}
    results = []
    for r in reqs:
        ok, detail = r.check()
        if ok:
            done[r.name] = True
            continue
        waiting = [a for a in r.after if not done.get(a, True)]
        if waiting:
            results.append({"check": r.name, "result": "waiting", "detail": f"needs {', '.join(waiting)} first"})
            done[r.name] = False
            continue
        if not r.fix:
            log(f"{r.name}: {detail}. {r.why}.\n  {r.manual}")
            if r.open_for_manual and (assume_yes or (ask and _ask(f"Open it now?"))):
                r.open_for_manual()
            results.append({"check": r.name, "result": "needs you", "detail": r.manual})
            done[r.name] = False
            continue
        cost = f" ({r.fix_note})" if r.fix_note else ""
        log(f"{r.name} is missing: {detail}.\n  Why: {r.why}.\n"
            f"  Install: {r.command()}{cost}")
        if r.choose and ask and not assume_yes:
            picked = r.choose()                 # which variant (the simulator's iOS), or None to skip
            if picked:
                r.fix = picked
        else:
            picked = r.fix if (assume_yes or (ask and _ask(f"Install {r.name} now?"))) else None
        if not picked:
            results.append({"check": r.name, "result": "skipped", "detail": r.command()})
            done[r.name] = False
            continue
        p = subprocess.run(r.fix)               # in the foreground: installers print progress and may ask
        ok, detail = r.check()
        done[r.name] = ok
        results.append({"check": r.name, "result": "installed" if ok else "failed",
                        "detail": detail if ok else f"exit {p.returncode}: {detail}"})
        log(f"  {'✓ installed' if ok else '✗ still missing'}: {detail}")
    return results
