"""Text as it's drawn, from the pixels: Apple's Vision on macOS through a small Swift tool, compiled once.

The tree says what VoiceOver reads; OCR says what a person sees. Rules compare the two (truncation, text the tree
doesn't expose, "null" on screen) and use OCR's tight boxes to measure contrast on the glyphs themselves.
Vision's accurate model was reported to regress on iOS 27 (research §4); `lens prove` checks it on known fixtures.
"""
from __future__ import annotations

import hashlib
import json
import subprocess
from dataclasses import dataclass
from pathlib import Path

from ..errors import EnvironmentProblem

SOURCE = Path(__file__).with_name("ocr.swift")
CACHE = Path.home() / ".cache" / "lens" / "bin"


@dataclass
class TextBox:
    text: str
    confidence: float
    box: tuple[float, float, float, float]   # points, top-left origin

    def to_json(self) -> dict:
        return {"text": self.text, "confidence": round(self.confidence, 3), "box": [round(v, 1) for v in self.box]}


def binary() -> Path:
    """The compiled tool, rebuilt when ocr.swift changes."""
    digest = hashlib.sha1(SOURCE.read_bytes()).hexdigest()[:10]
    exe = CACHE / f"lens-ocr-{digest}"
    if not exe.exists():
        CACHE.mkdir(parents=True, exist_ok=True)
        p = subprocess.run(["xcrun", "swiftc", "-O", "-o", str(exe), str(SOURCE)], capture_output=True, text=True)
        if p.returncode != 0:
            raise EnvironmentProblem(f"couldn't compile the OCR tool: {p.stderr.strip()[-400:]}",
                                     hint="Lens needs Xcode's swiftc (xcode-select -p)")
    return exe


def read(image: Path, scale: float) -> list[TextBox]:
    """OCR one image; boxes come back in points (pixels / scale)."""
    p = subprocess.run([str(binary()), str(image)], capture_output=True, text=True, timeout=120)
    if p.returncode != 0:
        raise EnvironmentProblem(f"OCR failed on {image.name}: {p.stderr.strip()[-300:]}")
    return [TextBox(r["text"], r["confidence"], tuple(v / scale for v in r["box"])) for r in json.loads(p.stdout)]
