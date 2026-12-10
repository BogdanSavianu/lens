"""Judging: rules over each captured scene, ignore lists applied, findings written beside the capture."""
from __future__ import annotations

import json
from pathlib import Path

from . import rules as R
from .config import Config, Scene
from .model.scene import SceneModel, contains, norm_text
from .report.annotate import annotate


def _ignored(f: R.Finding, scene: SceneModel, cfg_scene: Scene | None, ignores: list[dict]) -> str | None:
    """Why a finding is ignored, or None."""
    if cfg_scene and f.box:
        for r in cfg_scene.ignore:
            if r.contains(f.box):
                return f"region: {r.why or 'scene ignore'}"
    for ig in ignores:
        if ig.get("scene") and ig["scene"] != scene.scene:
            continue
        if ig.get("look") and ig["look"] != scene.look:
            continue
        if ig.get("rule") and ig["rule"] != f.rule:
            continue
        if ig.get("contains") and norm_text(ig["contains"]) not in norm_text(f.message + " ".join(f.elements)):
            continue
        if ig.get("inside"):
            holders = [e for e in scene.elements if e.identifier == ig["inside"]]
            if not f.box or not any(contains(h.frame, f.box, slack=2) for h in holders):
                continue
        return ig.get("why") or "lens.yml ignore"
    return None


def judge_folder(folder: Path, config: Config | None, only: set[str] | None = None, save: bool = True) -> dict:
    """Judges one capture folder and writes findings.json and annotated.png beside it (unless save is False: a
    judgement by some rules only must not replace the full one)."""
    scene = SceneModel.load(folder)
    cfg_scene = config.scenes.get(scene.scene) if config else None
    findings, crashed = R.run_rules(scene, config.rules if config else {}, cfg_scene.rules if cfg_scene else {}, only)
    kept, ignored = [], []
    for f in findings:
        why = _ignored(f, scene, cfg_scene, config.ignore if config else [])
        (ignored if why else kept).append((f, why))
    result = {"id": scene.id, "scene": scene.scene, "look": scene.look, "screen": scene.screen,
              "size_pt": [round(v, 1) for v in scene.size], "scale": round(scene.scale, 3),
              "counts": {s: sum(1 for f, _ in kept if f.severity == s) for s in ("error", "warn", "info")},
              "findings": [f.to_json() for f, _ in kept],
              "ignored": [{**f.to_json(), "why_ignored": w} for f, w in ignored],
              "crashed_rules": crashed,
              "measured": {"elements": len(scene.elements), "visible": len(scene.visible()), "ocr_texts": len(scene.texts)}}
    if not save:
        return result
    (folder / "findings.json").write_text(json.dumps(result, indent=1))
    annotate(folder / "shot.png", scene.scale, [f for f, _ in kept], folder / "annotated.png")
    return result
