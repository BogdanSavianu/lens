"""Lens's small Swift tools (OCR, Device Hub, video), compiled on first use and again when their source changes."""
from __future__ import annotations

import hashlib
import subprocess
from pathlib import Path

from .errors import EnvironmentProblem

CACHE = Path.home() / ".cache" / "lens" / "bin"


def compiled(source: Path, name: str, what: str) -> Path:
    digest = hashlib.sha1(source.read_bytes()).hexdigest()[:10]
    exe = CACHE / f"lens-{name}-{digest}"
    if not exe.exists():
        CACHE.mkdir(parents=True, exist_ok=True)
        p = subprocess.run(["xcrun", "swiftc", "-O", "-suppress-warnings", "-o", str(exe), str(source)],
                           capture_output=True, text=True)
        if p.returncode != 0:
            raise EnvironmentProblem(f"couldn't compile the {what}: {p.stderr.strip()[-400:]}",
                                     hint="Lens needs Xcode's swiftc (xcode-select -p)")
    return exe
