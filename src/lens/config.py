"""lens.yml: the project's adapter. Loads it, fills defaults, and explains every mistake by its path in the file.

A project describes its app, the simulator, the looks to check in (light, dark, big type…), the scenes (a name, the
launch arguments that open the app there, an identifier that says it's ready), regions to ignore, and the rules to
turn on, off or re-grade. See docs/config.md for every key.
"""
from __future__ import annotations

import fnmatch
import os
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from .errors import ConfigError

FILENAME = "lens.yml"
SEVERITIES = ("error", "warn", "info")


@dataclass
class App:
    bundle: str
    path: str | None = None        # the built .app to install (relative to the project root)
    build: str | None = None       # a shell command that builds it; run by `lens run --build`
    base_args: list[str] = field(default_factory=list)
    motion_path: str | None = None   # a Release build for motions (Debug can run the app's work several times slower)
    motion_build: str | None = None  # the command that builds it; run by `lens run --motion … --build`


@dataclass
class Device:
    simulator: str                 # a name or a UDID
    runtime: str | None = None     # the iOS version or build `lens setup` downloads if the simulator is missing
    screens: list[str] = field(default_factory=lambda: ["main"])
    displays: dict[str, str] = field(default_factory=dict)   # screen name → simctl --display value
    enter: dict[str, str] = field(default_factory=dict)      # screen name → shell command run before its captures
    leave: dict[str, str] = field(default_factory=dict)      # screen name → shell command run after them
    default_screens: list[str] | None = None                 # screens a run uses unless --screen says otherwise
    states: dict[str, dict] = field(default_factory=dict)    # screen name → {fold, rotate} through Device Hub

    @property
    def uses_devicehub(self) -> bool:
        return any(st.get("fold") or st.get("rotate") for st in self.states.values())


@dataclass
class Look:
    name: str
    appearance: str | None = None       # light | dark
    contrast: bool | None = None        # Increase Contrast
    content_size: str | None = None     # a UIContentSizeCategory name, e.g. accessibility-extra-large
    args: list[str] = field(default_factory=list)


@dataclass
class Region:
    """A rectangle in points; rules ignore findings inside it (things that change by themselves)."""
    x: float
    y: float
    w: float
    h: float
    why: str = ""

    def contains(self, box: tuple[float, float, float, float]) -> bool:
        x, y, w, h = box
        cx, cy = x + w / 2, y + h / 2
        return self.x <= cx <= self.x + self.w and self.y <= cy <= self.y + self.h


@dataclass
class Scene:
    name: str
    args: list[str] = field(default_factory=list)
    ready: str | None = None           # an accessibility identifier that shows the scene is up
    wait: float = 1.0                  # seconds to let it settle after ready
    still: float = 10.0                # then up to this long for the screen to stop moving (0: don't wait)
    screens: list[str] | None = None   # only these screens (default: all the device's)
    looks: list[str] | None = None     # only these looks (default: the mode's)
    files: list[str] = field(default_factory=list)   # globs: a change here re-checks this scene (--changed)
    ignore: list[Region] = field(default_factory=list)
    rules: dict[str, dict] = field(default_factory=dict)  # per-scene rule settings
    url: str | None = None             # a deep link opened after launch (simctl openurl)
    env: dict[str, str] = field(default_factory=dict)     # environment variables for the app
    steps: list[dict] = field(default_factory=list)       # taps, swipes, typing and waits after launch
    note: str = ""

    def touched_by(self, paths: list[str]) -> bool:
        return any(fnmatch.fnmatch(p, g) for p in paths for g in self.files)


@dataclass
class Config:
    root: Path
    name: str
    app: App
    device: Device
    looks: dict[str, Look]
    scenes: dict[str, Scene]
    rules: dict[str, dict]            # rule id → {severity, enabled, options…}
    rule_paths: list[Path]            # the project's own rule files
    ignore: list[dict]                # [{scene?, rule?, contains?, region?}]
    fail_on: str = "error"
    modes: dict[str, dict] = field(default_factory=dict)
    out: Path | None = None
    motions: dict = field(default_factory=dict)    # name → lens.motion.spec.MotionSpec

    @property
    def runs_dir(self) -> Path:
        return self.out or self.root / ".lens" / "runs"


def find(start: Path | None = None) -> Path:
    """The nearest lens.yml from `start` (default: the working directory) upwards."""
    here = (start or Path.cwd()).resolve()
    for d in [here, *here.parents]:
        if (d / FILENAME).is_file():
            return d / FILENAME
    raise ConfigError(f"no {FILENAME} in {here} or above it",
                      hint="run `lens init` in the project's root to write one")


def _need(d: dict, key: str, where: str, kind=None):
    if key not in d:
        raise ConfigError(f"{where}: `{key}` is required")
    v = d[key]
    if kind and not isinstance(v, kind):
        raise ConfigError(f"{where}.{key}: expected {kind.__name__}, got {type(v).__name__}")
    return v


def _strs(v, where: str) -> list[str]:
    if v is None:
        return []
    if not isinstance(v, list) or not all(isinstance(x, (str, int, float)) for x in v):
        raise ConfigError(f"{where}: expected a list of strings")
    return [str(x) for x in v]


def _region(r, where: str) -> Region:
    if isinstance(r, list) and len(r) == 4:
        return Region(*map(float, r))
    if isinstance(r, dict):
        try:
            return Region(float(r["x"]), float(r["y"]), float(r["w"]), float(r["h"]), str(r.get("why", "")))
        except KeyError as e:
            raise ConfigError(f"{where}: a region needs x, y, w, h (missing {e})")
    raise ConfigError(f"{where}: a region is [x, y, w, h] in points or {{x, y, w, h, why}}")


STEP_KINDS = {"tap": str, "tap_label": str, "swipe": list, "type": str, "wait_for": str, "sleep": (int, float)}


def _steps(v, where: str) -> list[dict]:
    """Scene steps: [{tap: id}, {tap_label: "Settings"}, {swipe: [x0, y0, x1, y1]}, {type: "text"},
    {wait_for: id}, {sleep: 1.5}], run in order after launch. For apps without launch arguments for their screens."""
    out = []
    for i, st in enumerate(v or []):
        if not isinstance(st, dict) or len(st) != 1:
            raise ConfigError(f"{where}[{i}]: one of {', '.join(STEP_KINDS)} per step, e.g. {{tap: settings.button}}")
        (k, val), = st.items()
        if k not in STEP_KINDS or not isinstance(val, STEP_KINDS[k]):
            raise ConfigError(f"{where}[{i}]: `{k}` isn't a step, or its value is the wrong kind",
                              hint="tap/tap_label/type/wait_for take text, swipe [x0, y0, x1, y1] in points, sleep seconds")
        if k == "swipe" and len(val) != 4:
            raise ConfigError(f"{where}[{i}].swipe: [x0, y0, x1, y1] in points")
        out.append({k: val})
    return out


def _rules(d, where: str) -> dict[str, dict]:
    out = {}
    for rid, v in (d or {}).items():
        if v in ("off", False):
            out[rid] = {"enabled": False}
        elif v in SEVERITIES:
            out[rid] = {"enabled": True, "severity": v}
        elif v in ("on", True):
            out[rid] = {"enabled": True}
        elif isinstance(v, dict):
            sev = v.get("severity")
            if sev is not None and sev not in SEVERITIES:
                raise ConfigError(f"{where}.{rid}.severity: one of {', '.join(SEVERITIES)}")
            out[rid] = {"enabled": v.get("enabled", True), **v}
        else:
            raise ConfigError(f"{where}.{rid}: off | on | error | warn | info | {{severity, options…}}")
    return out


def load(path: Path | None = None) -> Config:
    path = path or find()
    try:
        raw = yaml.safe_load(path.read_text()) or {}
    except yaml.YAMLError as e:
        raise ConfigError(f"{path}: not valid YAML: {e}")
    if not isinstance(raw, dict):
        raise ConfigError(f"{path}: the top level must be a mapping")
    root = path.parent

    a = _need(raw, "app", "lens.yml", dict)
    app = App(bundle=str(_need(a, "bundle", "app")), path=a.get("path"), build=a.get("build"),
              base_args=_strs(a.get("base_args"), "app.base_args"),
              motion_path=a.get("motion_path"), motion_build=a.get("motion_build"))

    d = _need(raw, "device", "lens.yml", dict)
    from .device.devicehub import FOLDS, TURNS
    displays = {str(k): str(v) for k, v in (d.get("displays") or {}).items()}
    states: dict[str, dict] = {}
    raw_screens = d.get("screens")
    if isinstance(raw_screens, dict):
        # screens: {closed: {display: "1"}, sideways: {display: "1", rotate: right}, open: {fold: open, display: class:0}}
        screens = []
        for name, sc in raw_screens.items():
            sc = sc or {}
            where = f"device.screens.{name}"
            if not isinstance(sc, dict) or set(sc) - {"display", "fold", "rotate"}:
                raise ConfigError(f"{where}: takes display, fold and rotate")
            if sc.get("fold") is not None and sc["fold"] not in FOLDS:
                raise ConfigError(f"{where}.fold: one of {', '.join(FOLDS)}")
            if sc.get("rotate") is not None and sc["rotate"] not in TURNS:
                raise ConfigError(f"{where}.rotate: one of {', '.join(TURNS)}")
            screens.append(str(name))
            if sc.get("display") is not None:
                displays[str(name)] = str(sc["display"])
            states[str(name)] = {"fold": sc.get("fold"), "rotate": sc.get("rotate")}
    else:
        screens = _strs(raw_screens, "device.screens") or ["main"]
    enter = {str(k): str(v) for k, v in (d.get("enter") or {}).items()}
    leave = {str(k): str(v) for k, v in (d.get("leave") or {}).items()}
    default_screens = _strs(d.get("default_screens"), "device.default_screens") or None
    for s in [*displays, *enter, *leave, *(default_screens or [])]:
        if s not in screens:
            raise ConfigError(f"device: `{s}` isn't one of device.screens ({', '.join(screens)})")
    device = Device(simulator=str(_need(d, "simulator", "device")),
                    runtime=str(d["runtime"]) if d.get("runtime") is not None else None, screens=screens, displays=displays,
                    enter=enter, leave=leave, default_screens=default_screens, states=states)

    looks: dict[str, Look] = {}
    for name, l in (raw.get("looks") or {"light": {"appearance": "light"}}).items():
        l = l or {}
        if not isinstance(l, dict):
            raise ConfigError(f"looks.{name}: expected a mapping (appearance, contrast, content_size, args)")
        if l.get("appearance") not in (None, "light", "dark"):
            raise ConfigError(f"looks.{name}.appearance: light or dark")
        looks[name] = Look(name=name, appearance=l.get("appearance"), contrast=l.get("contrast"),
                           content_size=l.get("content_size"), args=_strs(l.get("args"), f"looks.{name}.args"))

    scenes: dict[str, Scene] = {}
    for name, s in (_need(raw, "scenes", "lens.yml", dict)).items():
        s = s or {}
        where = f"scenes.{name}"
        if not isinstance(s, dict):
            raise ConfigError(f"{where}: expected a mapping (args, ready, …)")
        unknown = set(s) - {"args", "ready", "wait", "screens", "looks", "files", "ignore", "rules", "note", "url", "steps", "still", "env"}
        if unknown:
            raise ConfigError(f"{where}: unknown key(s) {', '.join(sorted(unknown))}",
                              hint="see docs/config.md#scenes for the keys a scene takes")
        for key, known in (("screens", screens), ("looks", list(looks))):
            for v in s.get(key) or []:
                if v not in known:
                    raise ConfigError(f"{where}.{key}: `{v}` isn't defined (known: {', '.join(known)})")
        scenes[name] = Scene(name=name, args=_strs(s.get("args"), f"{where}.args"), ready=s.get("ready"),
                             wait=float(s.get("wait", 1.0)), still=float(s.get("still", 10.0)), screens=s.get("screens"), looks=s.get("looks"),
                             files=_strs(s.get("files"), f"{where}.files"),
                             ignore=[_region(r, f"{where}.ignore[{i}]") for i, r in enumerate(s.get("ignore") or [])],
                             rules=_rules(s.get("rules"), f"{where}.rules"), note=str(s.get("note", "")),
                             url=s.get("url"), env={str(k): str(v) for k, v in (s.get("env") or {}).items()}, steps=_steps(s.get("steps"), f"{where}.steps"))
    if not scenes:
        raise ConfigError("scenes: add at least one scene")

    fail_on = raw.get("fail_on", "error")
    if fail_on not in SEVERITIES:
        raise ConfigError(f"fail_on: one of {', '.join(SEVERITIES)}")
    rule_paths = [root / p for p in _strs(raw.get("rule_paths"), "rule_paths")]
    for p in rule_paths:
        if not p.exists():
            raise ConfigError(f"rule_paths: {p} doesn't exist")
    from .motion.spec import parse as parse_motion
    motions = {}
    for mname, m in (raw.get("motions") or {}).items():
        where = f"motions.{mname}"
        spec = parse_motion(str(mname), m, where)
        for key, known in (("scene", scenes), ("look", looks), ("screen", screens)):
            v = getattr(spec, key)
            if v is not None and v not in known:
                raise ConfigError(f"{where}.{key}: `{v}` isn't defined (known: {', '.join(known)})")
        motions[str(mname)] = spec
    out = raw.get("out")
    return Config(root=root, name=str(raw.get("name") or root.name), app=app, device=device, looks=looks,
                  scenes=scenes, rules=_rules(raw.get("rules"), "rules"), rule_paths=rule_paths,
                  ignore=list(raw.get("ignore") or []), fail_on=fail_on, modes=dict(raw.get("modes") or {}),
                  out=(root / out) if out else None, motions=motions)


STARTER = """\
# Lens: what to check in this app. Every key is explained in lens's docs/config.md.
name: {name}
app:
  bundle: com.example.app                 # the app's bundle identifier
  path: build/Debug-iphonesimulator/App.app
  # build: xcodebuild -scheme App -destination 'platform=iOS Simulator,name=iPhone 17' -derivedDataPath build build
  base_args: []                           # launch arguments every scene gets (fake data, no onboarding…)
device:
  simulator: iPhone 17                    # a simulator's name or UDID
  screens: [main]
looks:
  light: {{appearance: light}}
  dark: {{appearance: dark}}
scenes:
  home:
    args: []                              # the launch arguments that open the app here
    ready: home.screen                    # an accessibility identifier on screen once it's up
    files: ["Sources/Home/**"]            # a change in these files re-checks this scene (lens run --changed)
rules: {{}}                               # e.g. touch.target: warn, text.unexposed: off
"""


def write_starter(root: Path) -> Path:
    path = root / FILENAME
    if path.exists():
        raise ConfigError(f"{path} already exists", hint="edit it, or delete it to start again")
    path.write_text(STARTER.format(name=root.name))
    return path


def env_flag(name: str) -> bool:
    return os.environ.get(name, "").lower() in ("1", "true", "yes")
