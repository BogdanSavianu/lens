"""Capturing: every scene × look × screen opened by launch arguments, waited for, and saved as a capture folder.

A capture folder holds shot.png (the screen), tree.json (AXe's element tree), meta.json (what was asked and how
long it took). Judging reads only these files, so `lens judge` can re-run rules on old captures without the
simulator, and fixtures are just capture folders.
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from .config import Config, Look, Scene
from .device.simulator import Simulator, run_hook
from .errors import CannotJudge, LensError


@dataclass
class Job:
    scene: Scene
    look: Look
    screen: str

    @property
    def id(self) -> str:
        parts = [self.scene.name, self.look.name]
        if self.screen != "main":
            parts.append(self.screen)
        return "--".join(parts)


def plan(config: Config, scenes: list[str] | None, looks: list[str] | None, screens: list[str] | None) -> list[Job]:
    """The captures a run needs, grouped by screen then look so the device folds and restyles as little as possible."""
    jobs = []
    for screen in config.device.screens:
        if screen not in (screens or config.device.default_screens or config.device.screens):
            continue
        for look in config.looks.values():
            if looks and look.name not in looks:
                continue
            for s in config.scenes.values():
                if scenes and s.name not in scenes:
                    continue
                if s.screens and screen not in s.screens:
                    continue
                if s.looks and look.name not in s.looks:
                    continue
                jobs.append(Job(s, look, screen))
    return jobs


def capture(config: Config, jobs: list[Job], out: Path, log: Callable[[str], None], install: bool = False) -> list[dict]:
    """Captures each job into out/<job id>/. Returns one record per job: ok, or the reason it couldn't be judged."""
    sim = Simulator.find(config.device.simulator)
    log(f"simulator {sim.name} ({sim.runtime}, {sim.state.lower()})")
    sim.boot()
    if install and config.app.path:
        log(f"installing {config.app.path}")
        sim.install(config.root / config.app.path)
    status_bar = sim.clean_status_bar()
    device = None
    if any((config.device.states.get(j.screen) or {}).get("fold") or (config.device.states.get(j.screen) or {}).get("rotate")
           for j in jobs):   # only when this run visits a screen that needs Device Hub
        from .device.devicehub import DeviceState, run as hub
        hub("status")                       # fail before capturing anything if Device Hub can't be driven
        device = DeviceState(log)
    records = []
    current_screen, current_look = None, None
    for i, job in enumerate(jobs, 1):
        folder = out / job.id
        folder.mkdir(parents=True, exist_ok=True)
        t0 = time.monotonic()
        try:
            if job.screen != current_screen:
                _switch(config, current_screen, job.screen, log, device)
                current_screen = job.screen
            if job.look is not current_look:
                sim.set_look(job.look.appearance, job.look.contrast, job.look.content_size)
                current_look = job.look
            args = [*config.app.base_args, *job.look.args, *job.scene.args]
            log(f"[{i}/{len(jobs)}] {job.id}")
            sim.launch(config.app.bundle, args, env=job.scene.env)
            if job.scene.url:
                sim.open_url(job.scene.url)
            for st in job.scene.steps:
                sim.step(st)
            ready_s = None
            if job.scene.ready:
                _, ready_s = sim.wait_for(job.scene.ready)
            time.sleep(job.scene.wait)
            display = config.device.displays.get(job.screen)
            if job.scene.still > 0:
                stillness = sim.wait_still(folder / "shot.png", display, job.scene.still)
                if not stillness["still"]:
                    log(f"  still moving after {stillness['seconds']} s ({stillness['moving_share']:.1%} of pixels)")
            else:
                sim.screenshot(folder / "shot.png", display)
                stillness = None
            tree = sim.tree()
            (folder / "tree.json").write_text(json.dumps(tree))
            (folder / "ocr.json").unlink(missing_ok=True)
            meta = {"id": job.id, "scene": job.scene.name, "look": job.look.name, "screen": job.screen,
                    "args": args, "ready": job.scene.ready, "ready_s": round(ready_s, 2) if ready_s else None,
                    "status_bar_clean": status_bar, "stillness": stillness, "simulator": sim.name, "runtime": sim.runtime,
                    "captured_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "seconds": round(time.monotonic() - t0, 1)}
            (folder / "meta.json").write_text(json.dumps(meta, indent=1))
            records.append({"id": job.id, "ok": True})
        except LensError as e:
            (folder / "error.json").write_text(json.dumps(e.to_json(), indent=1))
            log(f"  couldn't capture {job.id}: {e.message}")
            records.append({"id": job.id, "ok": False, "error": e.to_json()})
            if not isinstance(e, CannotJudge):
                raise
    sim.terminate(config.app.bundle)
    _switch(config, current_screen, None, log, device)
    return records


def _switch(config: Config, old: str | None, new: str | None, log: Callable[[str], None], device=None) -> None:
    """Leaves the old screen (its leave command), puts the device in the new one's state through Device Hub (or
    back to rest after the last), then runs the new one's enter command."""
    if old and old in config.device.leave:
        log(f"leaving {old}: {config.device.leave[old]}")
        run_hook(config.device.leave[old], config.root)
        time.sleep(3)
    if device:
        st = config.device.states.get(new, {}) if new else {}
        device.go(st.get("fold"), st.get("rotate")) if new else device.rest()
    if new and new in config.device.enter:
        log(f"entering {new}: {config.device.enter[new]}")
        run_hook(config.device.enter[new], config.root)
        time.sleep(3)
