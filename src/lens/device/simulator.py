"""The simulator, through simctl and AXe: boot, install, looks, launch into a scene, screenshots, the element tree.

Everything happens from outside the app (research §2): no test target and no code in the app beyond its launch
arguments. AXe reads the accessibility tree as JSON; simctl does the rest.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

from ..errors import CannotJudge, EnvironmentProblem


def _run(cmd: list[str], timeout: float = 120, check: bool = True, env: dict | None = None) -> subprocess.CompletedProcess:
    import os
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout,
                           env={**os.environ, **env} if env else None)
    except FileNotFoundError:
        raise EnvironmentProblem(f"`{cmd[0]}` isn't installed", hint=TOOL_HINTS.get(cmd[0]))
    except subprocess.TimeoutExpired:
        raise CannotJudge(f"`{' '.join(cmd[:4])}…` took over {timeout:.0f} s")
    if check and p.returncode != 0:
        raise EnvironmentProblem(f"`{' '.join(cmd[:5])}` failed: {(p.stderr or p.stdout).strip()[-400:]}")
    return p


TOOL_HINTS = {
    "xcrun": "install Xcode and run `sudo xcode-select -s /Applications/Xcode.app`",
    "axe": "install AXe: `brew install cameroncooke/axe/axe`",
}

# simctl's content size names, for looks.<name>.content_size
CONTENT_SIZES = ["extra-small", "small", "medium", "large", "extra-large", "extra-extra-large",
                 "extra-extra-extra-large", "accessibility-medium", "accessibility-large",
                 "accessibility-extra-large", "accessibility-extra-extra-large",
                 "accessibility-extra-extra-extra-large"]


@dataclass
class Simulator:
    udid: str
    name: str
    runtime: str
    state: str

    # ---- finding and booting ----
    @classmethod
    def find(cls, name_or_udid: str) -> "Simulator":
        devices = json.loads(_run(["xcrun", "simctl", "list", "devices", "--json"]).stdout)["devices"]
        hits = [cls(d["udid"], d["name"], rt.rsplit(".", 1)[-1], d["state"])
                for rt, ds in devices.items() for d in ds
                if d.get("isAvailable", True) and name_or_udid in (d["udid"], d["name"])]
        if not hits:
            raise EnvironmentProblem(f"no simulator named or with UDID `{name_or_udid}`",
                                     hint="`xcrun simctl list devices` lists them; put a name or UDID in device.simulator")
        booted = [h for h in hits if h.state == "Booted"]
        return (booted or hits)[0]

    def boot(self, timeout: float = 240) -> None:
        if self.state != "Booted":
            _run(["xcrun", "simctl", "boot", self.udid], check=False)
            _run(["xcrun", "simctl", "bootstatus", self.udid, "-b"], timeout=timeout)
            self.state = "Booted"
            time.sleep(8)   # SpringBoard keeps loading after bootstatus; launches fail for a few seconds

    # ---- the app ----
    def install(self, app: Path) -> None:
        if not app.exists():
            raise EnvironmentProblem(f"the app isn't built at {app}",
                                     hint="build it first, or set app.build and run with --build")
        _run(["xcrun", "simctl", "install", self.udid, str(app)], timeout=300)

    def launch(self, bundle: str, args: list[str], tries: int = 3, env: dict[str, str] | None = None) -> int:
        """Launches with arguments, and environment variables for the app (simctl passes SIMCTL_CHILD_X as X)."""
        last = ""
        child = {f"SIMCTL_CHILD_{k}": v for k, v in (env or {}).items()}
        for i in range(tries):
            p = _run(["xcrun", "simctl", "launch", "--terminate-running-process", self.udid, bundle, *args],
                     timeout=60, check=False, env=child)
            m = re.search(r":\s*(\d+)\s*$", p.stdout.strip())
            if p.returncode == 0 and m:
                return int(m.group(1))
            last = (p.stderr or p.stdout).strip()[-300:]
            time.sleep(4 + 4 * i)
        raise CannotJudge(f"the app didn't launch: {last}")

    def terminate(self, bundle: str) -> None:
        _run(["xcrun", "simctl", "terminate", self.udid, bundle], check=False)

    # ---- looks ----
    def set_look(self, appearance: str | None, contrast: bool | None, content_size: str | None) -> None:
        _run(["xcrun", "simctl", "ui", self.udid, "appearance", appearance or "light"], check=False)
        _run(["xcrun", "simctl", "ui", self.udid, "increase_contrast", "enabled" if contrast else "disabled"],
             check=False)
        size = content_size or "large"
        if size not in CONTENT_SIZES:
            raise EnvironmentProblem(f"content_size `{size}` isn't one of: {', '.join(CONTENT_SIZES)}")
        _run(["xcrun", "simctl", "ui", self.udid, "content_size", size], check=False)

    def clean_status_bar(self) -> bool:
        """9:41, full bars and battery, so shots compare. It has been broken on some runtimes: report, don't fail."""
        p = _run(["xcrun", "simctl", "status_bar", self.udid, "override", "--time", "9:41", "--dataNetwork", "wifi",
                  "--wifiBars", "3", "--cellularBars", "4", "--batteryState", "charged", "--batteryLevel", "100"],
                 check=False)
        return p.returncode == 0

    def container(self, bundle: str) -> Path:
        return Path(_run(["xcrun", "simctl", "get_app_container", self.udid, bundle, "data"]).stdout.strip())

    def open_url(self, url: str) -> None:
        _run(["xcrun", "simctl", "openurl", self.udid, url], timeout=30)

    def step(self, st: dict) -> None:
        """One scene step through AXe (taps find their element by identifier or label, as VoiceOver would)."""
        (k, v), = st.items()
        u = ["--udid", self.udid]
        if k == "tap":
            cmd = ["axe", "tap", "--id", v, "--wait-timeout", "10", *u]
        elif k == "tap_label":
            cmd = ["axe", "tap", "--label", v, "--wait-timeout", "10", *u]
        elif k == "swipe":
            x0, y0, x1, y1 = map(str, v)
            cmd = ["axe", "swipe", "--start-x", x0, "--start-y", y0, "--end-x", x1, "--end-y", y1, *u]
        elif k == "type":
            cmd = ["axe", "type", v, *u]
        elif k == "wait_for":
            self.wait_for(v)
            return
        else:  # sleep
            time.sleep(float(v))
            return
        p = _run(cmd, timeout=60, check=False)
        if p.returncode != 0:
            raise CannotJudge(f"step {k}: {v} failed: {(p.stderr or p.stdout).strip()[-200:]}")
        time.sleep(0.6)   # let the tap's transition start before the next step

    # ---- capture ----
    def display_arg(self, display: str | None) -> list[str]:
        """simctl's --display for a screen: a number, or `class:N` for the port of that display class
        (the iPhone Duo's inner screen is class 0 and has to be named by its UUID)."""
        if not display:
            return []
        if display.startswith("class:"):
            want = display.split(":", 1)[1]
            out = _run(["xcrun", "simctl", "io", self.udid, "enumerate"]).stdout
            for block in out.split("Port:")[1:]:
                uuid = re.search(r"UUID:\s*(\S+)", block)
                cls_ = re.search(r"Display class:\s*(\d+)", block)
                if uuid and cls_ and cls_.group(1) == want:
                    return [f"--display={uuid.group(1)}"]
            raise CannotJudge(f"no display of class {want} on {self.name} (is the device folded the right way?)")
        return [f"--display={display}"]

    def screenshot(self, out: Path, display: str | None = None) -> Path:
        _run(["xcrun", "simctl", "io", self.udid, "screenshot", *self.display_arg(display), "--type=png", str(out)],
             timeout=60)
        return out

    def wait_still(self, out: Path, display: str | None, timeout: float = 10.0, changed_share: float = 0.003,
                   level: int = 12) -> dict:
        """Shoots until two shots in a row differ in under `changed_share` of their pixels (a falling confetti or a
        fade would otherwise be judged mid-air). Small loops (a pulsing pin) stay under the share. Returns how long
        it took and how much was still moving; the last shot is left at `out`."""
        import numpy as np
        from PIL import Image
        t0 = time.monotonic()
        prev, share, shots = None, 1.0, 0
        while True:
            self.screenshot(out, display)
            shots += 1
            cur = np.asarray(Image.open(out).convert("L"), dtype=np.int16)
            if prev is not None and prev.shape == cur.shape:
                share = float((np.abs(cur - prev) > level).mean())
                if share < changed_share:
                    return {"still": True, "seconds": round(time.monotonic() - t0, 2), "moving_share": round(share, 5),
                            "shots": shots}
            if time.monotonic() - t0 > timeout:
                return {"still": False, "seconds": round(time.monotonic() - t0, 2), "moving_share": round(share, 5),
                        "shots": shots}
            prev = cur
            time.sleep(0.25)

    def tree(self) -> list[dict]:
        p = _run(["axe", "describe-ui", "--udid", self.udid], timeout=60, check=False)
        if p.returncode != 0 or not p.stdout.strip().startswith("["):
            raise CannotJudge(f"AXe couldn't read the element tree: {(p.stderr or p.stdout).strip()[-300:]}")
        return json.loads(p.stdout)

    def wait_for(self, identifier: str, timeout: float = 25) -> tuple[list[dict], float]:
        """Polls the tree until an element with this identifier is on it. Returns the tree and the seconds it took."""
        t0 = time.monotonic()
        last_err = None
        while time.monotonic() - t0 < timeout:
            try:
                tree = self.tree()
                if _has_id(tree, identifier):
                    return tree, time.monotonic() - t0
            except CannotJudge as e:
                last_err = e
            time.sleep(0.7)
        raise CannotJudge(f"`{identifier}` never appeared in {timeout:.0f} s"
                          + (f" (last error: {last_err.message})" if last_err else ""),
                          hint="check the scene's args open the screen, and that `ready` is an identifier on it")


def _has_id(nodes: list[dict], identifier: str) -> bool:
    for n in nodes:
        if n.get("AXUniqueId") == identifier or _has_id(n.get("children") or [], identifier):
            return True
    return False


TRACE_SOURCE = Path(__file__).with_name("trace.m")


def trace_dylib() -> Path:
    """lens-trace.dylib for the simulator, compiled once (rebuilt when trace.m changes)."""
    import hashlib
    digest = hashlib.sha1(TRACE_SOURCE.read_bytes()).hexdigest()[:10]
    out = Path.home() / ".cache" / "lens" / "bin" / f"lens-trace-{digest}.dylib"
    if not out.exists():
        out.parent.mkdir(parents=True, exist_ok=True)
        _run(["xcrun", "-sdk", "iphonesimulator", "clang", "-dynamiclib", "-fobjc-arc", "-arch", "arm64",
              "-mios-simulator-version-min=17.0", "-framework", "Foundation", "-O2", "-o", str(out), str(TRACE_SOURCE)],
             timeout=180)
        _run(["codesign", "-f", "-s", "-", str(out)], check=False)
    return out


def tools() -> dict[str, str | None]:
    """Where each tool Lens needs is, or None."""
    return {"xcrun": shutil.which("xcrun"), "axe": shutil.which("axe"), "swiftc": shutil.which("swiftc"),
            "ffmpeg": shutil.which("ffmpeg")}


def run_hook(command: str, cwd: Path, timeout: float = 90) -> None:
    """A project's shell command (folding the device, building the app)."""
    p = subprocess.run(command, shell=True, cwd=cwd, capture_output=True, text=True, timeout=timeout)
    if p.returncode != 0:
        raise EnvironmentProblem(f"`{command}` failed ({p.returncode}): {(p.stderr or p.stdout).strip()[-400:]}")
