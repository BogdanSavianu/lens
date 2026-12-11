"""Recording a motion on the simulator: start simctl's recorder, launch the app into the motion's scene with its
arguments (the app scripts the motion itself: the simulator has no motion sensor), stop after `seconds`.

Phases are seconds into the recording, and the app is launched as soon as the recorder says it has started, so they
line up with the app's own timeline give or take the launch (about half a second); an app that logs its phases can
be judged against its own marks instead (`lens judge-video --marks`).
"""
from __future__ import annotations

import datetime
import json
import os
import re
import signal
import subprocess
import time
from pathlib import Path
from typing import Callable

from ..config import Config
from ..device.simulator import Simulator
from ..errors import CannotJudge, ConfigError
from .spec import MotionSpec


def folder(config: Config, name: str) -> Path:
    d = config.root / ".lens" / "motions" / f"{time.strftime('%Y%m%d-%H%M%S')}-{name}"
    d.mkdir(parents=True, exist_ok=True)
    return d


def record(config: Config, spec: MotionSpec, out: Path, log: Callable[[str], None], install: bool = False) -> Path:
    scene = config.scenes.get(spec.scene) if spec.scene else None
    look = config.looks[spec.look] if spec.look else next(iter(config.looks.values()))
    screen = spec.screen or (config.device.default_screens or config.device.screens)[0]
    st = config.device.states.get(screen) or {}
    if st.get("fold") or st.get("rotate"):
        raise ConfigError(f"motions.{spec.name}: screen `{screen}` needs Device Hub (fold or rotate), "
                          "which recording doesn't drive yet", hint="record on a screen without fold or rotate")
    display = config.device.displays.get(screen)
    sim = Simulator.find(config.device.simulator)
    log(f"simulator {sim.name} ({sim.runtime}, {sim.state.lower()})")
    sim.boot()
    app = config.app.motion_path or config.app.path
    if install and app:
        log(f"installing {app}")
        sim.install(config.root / app)
    sim.clean_status_bar()
    sim.set_look(look.appearance, look.contrast, look.content_size)
    args = [*config.app.base_args, *look.args, *(scene.args if scene else []), *spec.args]
    warm_up(sim, config.app.bundle, args, scene, log)
    meta = {"motion": spec.name, "args": args, "screen": screen, "look": look.name, "simulator": sim.name,
            "runtime": sim.runtime, "recorded_at": time.strftime("%Y-%m-%dT%H:%M:%S")}
    meta["run"] = _take(sim, config, spec, scene, display, args, out / "video.mp4", out / "marks.json", log)
    if spec.truth:   # the same motion again, drawn as the app's truth render
        meta["truth"] = _take(sim, config, spec, scene, display, [*args, *spec.truth["args"]], out / "truth.mp4",
                              out / "truth-marks.json", log, label="truth render")
    (out / "meta.json").write_text(json.dumps(meta, indent=1))
    return out / "video.mp4"


def _take(sim: Simulator, config: Config, spec: MotionSpec, scene, display, args: list[str], video: Path, marks_file: Path,
          log: Callable[[str], None], label: str = "") -> dict:
    """One recording: start the recorder, launch, wait out `seconds`, stop; then the phases from the app's log."""
    cmd = ["xcrun", "simctl", "io", sim.udid, "recordVideo", *sim.display_arg(display), "--codec=h264", "--force", str(video)]
    rec = subprocess.Popen(cmd, stderr=subprocess.PIPE, text=True)
    started = None
    deadline = time.monotonic() + 30
    for line in rec.stderr:
        if "Recording started" in line:
            started = time.time()
            break
        if time.monotonic() > deadline:
            break
    if started is None:
        rec.kill()
        raise CannotJudge(f"simctl's recorder didn't start: {' '.join(cmd)}")
    try:
        log(f"recording {spec.name}{f' ({label})' if label else ''} for {spec.seconds:.0f} s: {' '.join(args)}")
        pid = sim.launch(config.app.bundle, args, env=scene.env if scene else None)
        launched = time.time() - started
        if scene and scene.url:
            sim.open_url(scene.url)
        for step in scene.steps if scene else []:
            sim.step(step)
        time.sleep(max(0.0, spec.seconds - (time.time() - started)))
    finally:
        rec.send_signal(signal.SIGINT)
        try:
            rec.wait(timeout=60)
        except subprocess.TimeoutExpired:
            rec.kill()
    if not video.exists() or video.stat().st_size == 0:
        raise CannotJudge(f"simctl's recorder wrote nothing to {video}")
    if spec.phase_log:
        marks = phases_from_log(sim, config.app.bundle, spec, started)
        marks_file.write_text(json.dumps(marks, indent=1, ensure_ascii=False))
        log("phases from the app's log: " + (", ".join(f"{k} {v:.2f} s" for k, v in marks.items()) or "none"))
    return {"args": args, "launched_at_s": round(launched, 2), "pid": pid, "started_epoch": started}


def warm_up(sim: Simulator, bundle: str, args: list[str], scene, log: Callable[[str], None], seconds: float = 8.0) -> None:
    """Launches the app once before recording, then waits for the Mac to calm down. A first launch on a just-booted
    simulator stalled fitness-app's main thread for 30 s, and its scripted motion ran all at once before it drew
    (2026-12-11); a loaded Mac draws one frame in four (2026-12-10)."""
    log("warming up: one launch before recording")
    sim.launch(bundle, args, env=scene.env if scene else None)
    if scene and scene.ready:
        try:
            sim.wait_for(scene.ready, timeout=60)
        except CannotJudge:
            pass
    time.sleep(seconds)
    sim.terminate(bundle)
    cpus = os.cpu_count() or 8
    # up to 30 s for the load to fall under the core count (a booted simulator alone keeps it near 9 on 11 cores;
    # the pacing check is what refuses a run drawn too slowly, this only avoids recording straight after a build)
    for _ in range(15):
        if os.getloadavg()[0] < cpus:
            log(f"load {os.getloadavg()[0]:.1f} on {cpus} cores")
            return
        time.sleep(2)
    log(f"load still {os.getloadavg()[0]:.1f} on {cpus} cores after 30 s (a build just ran?); recording anyway: "
        "the pacing check refuses the run if the app drew too few frames")


def phases_from_log(sim: Simulator, bundle: str, spec: MotionSpec, started: float) -> dict[str, float]:
    """Each phase's time in the recording from the app's log lines (`phase_log`), read by the clock at each line's
    start (HH:MM:SS.fff, the Mac's local time, as the simulator shares it). Lines from before the recording are an
    earlier run's."""
    path = sim.container(bundle) / spec.phase_log["file"]
    if not path.exists():
        return {}
    rx = re.compile(spec.phase_log["pattern"])
    day = datetime.date.fromtimestamp(started)
    found: dict[str, float] = {}
    for line in path.read_text(errors="replace").splitlines():
        m, clock = rx.search(line), re.match(r"(\d\d:\d\d:\d\d(?:\.\d+)?)", line)
        if not (m and clock):
            continue
        t = datetime.datetime.combine(day, datetime.time.fromisoformat(clock.group(1))).timestamp() - started
        if t >= 0:
            found[m.group("phase")] = round(t, 3)
    return found
