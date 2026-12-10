"""`lens app`: builds the Mac app (src/lens/app, SwiftUI) once per version of its sources, wraps it in Lens.app and
opens it on a project. Like the OCR and Device Hub helpers, it's built on the user's Mac with the Swift that comes with
Xcode, and cached under ~/.cache/lens."""
from __future__ import annotations

import hashlib
import plistlib
import shutil
import subprocess
import sys
from pathlib import Path

from .errors import EnvironmentProblem

PACKAGE = Path(__file__).with_name("app")
CACHE = Path.home() / ".cache" / "lens"
BUNDLE_ID = "dev.lens.app"


def _digest() -> str:
    h = hashlib.sha1()
    for f in sorted(PACKAGE.rglob("*.swift")):
        if "/.build/" not in str(f):
            h.update(f.relative_to(PACKAGE).as_posix().encode())
            h.update(f.read_bytes())
    return h.hexdigest()[:10]


def bundle(log) -> Path:
    """Lens.app for the current sources, building it if they changed."""
    app = CACHE / "Lens.app"
    stamp = app / "Contents" / "Resources" / "sources.sha"
    digest = _digest()
    if stamp.exists() and stamp.read_text() == digest:
        return app
    log("building the Lens app (once per version, about a minute)…")
    scratch = CACHE / "app-build"
    p = subprocess.run(["xcrun", "swift", "build", "-c", "release", "--package-path", str(PACKAGE),
                        "--scratch-path", str(scratch), "--product", "LensApp"], capture_output=True, text=True)
    if p.returncode != 0:
        raise EnvironmentProblem("couldn't build the Lens app", hint=(p.stderr or p.stdout).strip()[-600:])
    binary = scratch / "release" / "LensApp"
    if app.exists():
        shutil.rmtree(app)
    (app / "Contents" / "MacOS").mkdir(parents=True)
    (app / "Contents" / "Resources").mkdir()
    shutil.copy2(binary, app / "Contents" / "MacOS" / "Lens")
    from . import __version__
    plistlib.dump({
        "CFBundleName": "Lens", "CFBundleDisplayName": "Lens", "CFBundleIdentifier": BUNDLE_ID,
        "CFBundleExecutable": "Lens", "CFBundlePackageType": "APPL", "CFBundleShortVersionString": __version__,
        "CFBundleVersion": digest, "LSMinimumSystemVersion": "15.0", "NSHighResolutionCapable": True,
        "NSPrincipalClass": "NSApplication",
    }, (app / "Contents" / "Info.plist").open("wb"))
    stamp.write_text(digest)
    subprocess.run(["codesign", "--force", "--sign", "-", str(app)], capture_output=True)
    return app


def lens_executable() -> str:
    """The CLI the app should call back: this very lens."""
    exe = shutil.which("lens")
    argv0 = Path(sys.argv[0]).resolve()
    return str(argv0) if argv0.name == "lens" and argv0.exists() else exe or str(argv0)


def open_app(config_path: Path, log) -> Path:
    app = bundle(log)
    subprocess.run(["open", "-n", str(app), "--args", "--config", str(config_path.resolve()),
                    "--lens", lens_executable()], check=True)
    return app
