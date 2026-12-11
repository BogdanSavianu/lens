"""A recording's frames, decoded by Lens's video tool (video.swift) with their real timestamps.

simctl's recordings have a variable frame rate: a frame is written when the screen changes, so a still screen leaves a
gap, and the timestamps (not a nominal fps) say when each frame was drawn.
"""
from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator

import numpy as np

from ..errors import CannotJudge, EnvironmentProblem
from ..swifttool import compiled

SOURCE = Path(__file__).with_name("video.swift")


def binary() -> Path:
    return compiled(SOURCE, "video", "video tool")


@dataclass(frozen=True)
class Box:
    """A region in the recording's pixels."""
    x: int
    y: int
    w: int
    h: int

    def arg(self) -> str:
        return f"{self.x},{self.y},{self.w},{self.h}"


def info(path: Path) -> dict:
    if not path.exists():
        raise CannotJudge(f"no recording at {path}")
    p = subprocess.run([str(binary()), "info", str(path)], capture_output=True, text=True, timeout=60)
    if p.returncode != 0:
        raise CannotJudge(f"can't read {path.name}: {p.stderr.strip()[-300:]}")
    return json.loads(p.stdout)


def frames(path: Path, box: Box | None = None, step: int = 1, start: float = 0, end: float | None = None,
           gray: bool = True) -> Iterator[tuple[float, np.ndarray]]:
    """(seconds, frame) for every frame in [start, end): uint8, h × w (gray) or h × w × 3, `step` × `step` averaged."""
    cmd = [str(binary()), "frames", str(path), "--step", str(step), "--from", str(start)]
    cmd += ["--crop", box.arg()] if box else []
    cmd += ["--to", str(end)] if end is not None else []
    cmd += ["--gray"] if gray else []
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        head = p.stdout.readline()
        if not head:
            raise CannotJudge(f"can't decode {path.name}: {p.stderr.read().decode().strip()[-300:]}")
        h = json.loads(head)
        shape = (h["height"], h["width"]) + (() if h["channels"] == 1 else (h["channels"],))
        size = 8 + int(np.prod(shape))
        while True:
            chunk = p.stdout.read(size)
            if len(chunk) < size:
                break
            yield float(np.frombuffer(chunk[:8], "<f8")[0]), np.frombuffer(chunk[8:], np.uint8).reshape(shape)
    finally:
        p.stdout.close()
        p.kill() if p.poll() is None else None
        p.wait()
        err = p.stderr.read().decode().strip()
        p.stderr.close()
    if p.returncode not in (0, -9) and err:
        raise EnvironmentProblem(f"the video tool failed on {path.name}: {err[-300:]}")


def cut(path: Path, out: Path, box: Box | None = None, step: int = 1, start: float = 0, end: float | None = None) -> Path:
    """A short clip of the recording, timestamps kept (a fixture's video)."""
    cmd = [str(binary()), "cut", str(path), str(out), "--step", str(step), "--from", str(start)]
    cmd += ["--crop", box.arg()] if box else []
    cmd += ["--to", str(end)] if end is not None else []
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    if p.returncode != 0:
        raise EnvironmentProblem(f"couldn't cut {path.name}: {p.stderr.strip()[-300:]}")
    return out
