"""Rules: small predicates over a scene model that return findings (research §4: guidelines as logic over the screen).

A rule is a function decorated with `@rule(...)`. Built-in rules live beside this file; a project adds its own in
the files listed under `rule_paths` in lens.yml, with the same decorator. Each rule names its default severity and
cost, explains why it exists, and has fixtures that prove it (`lens prove`): a bad case it must flag and a good one it
must pass.

    from lens.rules import rule, Finding

    @rule("myapp.no-lorem", severity="error", summary="No placeholder text on screen",
          why="Lorem ipsum shipped once.")
    def no_lorem(scene, opts):
        for t in scene.texts:
            if "lorem" in t.text.lower():
                yield Finding(message=f'placeholder text "{t.text}"', box=t.box)
"""
from __future__ import annotations

import importlib.util
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterable

from ..errors import ConfigError

SEVERITY_ORDER = {"error": 0, "warn": 1, "info": 2}


@dataclass
class Finding:
    message: str
    box: tuple[float, float, float, float] | None = None    # points on the screen
    elements: list[str] = field(default_factory=list)          # element names (identifier or label)
    measured: dict = field(default_factory=dict)               # the numbers behind the verdict
    hint: str | None = None
    rule: str = ""
    severity: str = ""
    span: tuple[float, float] | None = None                    # motion findings: seconds into the recording

    def to_json(self) -> dict:
        return {"rule": self.rule, "severity": self.severity, "message": self.message,
                "box": [round(v, 1) for v in self.box] if self.box else None, "elements": self.elements,
                "measured": self.measured, "hint": self.hint,
                **({"span": [round(v, 2) for v in self.span]} if self.span else {})}


@dataclass
class Rule:
    id: str
    severity: str
    summary: str
    why: str
    fn: Callable
    default_on: bool = True
    options: dict = field(default_factory=dict)
    source: str = "built-in"
    kind: str = "screen"          # screen: judges one capture; motion: judges a recording (lens.yml motions)
    needs: tuple = ()             # motion rules: what the app must expose ("truth": its truth render)

    def to_json(self) -> dict:
        return {"id": self.id, "kind": self.kind, "needs": list(self.needs), "severity": self.severity, "summary": self.summary, "why": self.why,
                "default_on": self.default_on, "options": self.options, "source": self.source}


RULES: dict[str, Rule] = {}
_loading_source = "built-in"


def rule(id: str, *, severity: str = "error", summary: str, why: str, default_on: bool = True,
         options: dict | None = None, kind: str = "screen", needs: tuple = ()):
    """Registers a rule. `options` are its tunable numbers, overridable in lens.yml. A motion rule (`kind="motion"`)
    takes a `lens.motion.recording.Recording` instead of a scene and runs only where a motion lists it."""
    if severity not in SEVERITY_ORDER:
        raise ValueError(f"rule {id}: severity must be error, warn or info")
    if kind not in ("screen", "motion"):
        raise ValueError(f"rule {id}: kind must be screen or motion")

    def deco(fn: Callable[..., Iterable[Finding]]):
        if id in RULES and RULES[id].source != _loading_source:
            raise ConfigError(f"rule `{id}` is defined twice ({RULES[id].source} and {_loading_source})")
        RULES[id] = Rule(id, severity, summary, why, fn, default_on, dict(options or {}), _loading_source, kind,
                         tuple(needs))
        return fn
    return deco


def load_builtins() -> None:
    from . import layout, motion, text, touch  # noqa: F401  (registering is the import's effect)


def load_project(paths: list[Path]) -> None:
    """Imports the project's rule files (each file, or every .py in a folder)."""
    global _loading_source
    files = [f for p in paths for f in (sorted(p.glob("*.py")) if p.is_dir() else [p])]
    for f in files:
        _loading_source = str(f)
        spec = importlib.util.spec_from_file_location(f"lens_project_rules.{f.stem}", f)
        mod = importlib.util.module_from_spec(spec)
        try:
            spec.loader.exec_module(mod)
        except ConfigError:
            raise
        except Exception as e:
            raise ConfigError(f"{f}: the rule file failed to load: {type(e).__name__}: {e}")
        finally:
            _loading_source = "built-in"


def settings(rule_id: str, *layers: dict) -> tuple[bool, str, dict]:
    """A rule's enabled flag, severity and options after lens.yml's rules and the scene's own rules."""
    r = RULES[rule_id]
    enabled, severity, opts = r.default_on, r.severity, dict(r.options)
    for layer in layers:
        s = layer.get(rule_id)
        if not s:
            continue
        enabled = s.get("enabled", enabled)
        severity = s.get("severity", severity)
        opts.update({k: v for k, v in s.items() if k not in ("enabled", "severity")})
    return enabled, severity, opts


def run_rules(scene, config_rules: dict, scene_rules: dict, only: set[str] | None = None) -> tuple[list[Finding], list[dict]]:
    """Every enabled rule on one scene. Returns the findings and any rule that crashed (reported, never hidden)."""
    findings, crashed = [], []
    for rid in sorted(RULES):
        if (only and rid not in only) or RULES[rid].kind != "screen":
            continue
        enabled, severity, opts = settings(rid, config_rules, scene_rules)
        if not enabled:
            continue
        try:
            for f in RULES[rid].fn(scene, opts) or []:
                f.rule, f.severity = rid, severity
                findings.append(f)
        except Exception as e:  # a broken rule must show, not pass silently
            crashed.append({"rule": rid, "error": f"{type(e).__name__}: {e}"})
    findings.sort(key=lambda f: (SEVERITY_ORDER[f.severity], f.rule, f.box[1] if f.box else 0))
    return findings, crashed


def run_motion_rules(recording, checks: dict[str, dict], config_rules: dict | None = None) -> tuple[list[Finding], list[dict]]:
    """The motion rules a motion lists (`checks`: rule id → its options there) on one recording."""
    findings, crashed = [], []
    for rid, opts_here in checks.items():
        if rid not in RULES or RULES[rid].kind != "motion":
            raise ConfigError(f"`{rid}` isn't a motion rule (lens rules lists them)")
        if "truth" in RULES[rid].needs and recording.truth is None:
            raise ConfigError(
                f"`{rid}` judges what the app drew where, so it needs the app's truth render, and "
                + (f"motion `{recording.spec.name}` has none" if not recording.spec.truth else "none was given"),
                hint=("the app must expose it: a launch argument that draws the moving thing in flat colours, one per "
                      "kind of pixel, from the same values its real drawing uses; then name it under the motion's "
                      "`truth:` (lens docs/motion.md, \"Truth renders\")") if not recording.spec.truth else
                     ("record with `lens run --motion` (it records the truth render too), pass `--truth <video>`, or "
                      "leave this check out with `--rule`"))
        enabled, severity, opts = settings(rid, config_rules or {}, {rid: opts_here})
        if not enabled:
            continue
        try:
            for f in RULES[rid].fn(recording, opts) or []:
                f.rule, f.severity = rid, severity
                findings.append(f)
        except ConfigError:
            raise
        except Exception as e:  # a broken rule must show, not pass silently
            crashed.append({"rule": rid, "error": f"{type(e).__name__}: {e}"})
    findings.sort(key=lambda f: (SEVERITY_ORDER[f.severity], f.rule, f.span[0] if f.span else 0))
    return findings, crashed
