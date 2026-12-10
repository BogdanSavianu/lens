"""Proving the rules: each fixture is a capture folder with expect.json saying which rules must flag it and which
must stay quiet. A rule that misses its bad fixture, or flags its good one, is broken (research §11: a check is
trusted only once it has caught the flaw it exists for and passed the frame it must pass).

    fixtures/<name>/shot.png, tree.json, (ocr.json), expect.json
    expect.json: {"why": "...", "flags": {"text.contrast": ["Heart", "Route"]}, "quiet": ["layout.overlap"],
                  "not_flags": {"text.contrast": ["Heart", "Route"]}}

`flags` maps a rule to strings that must each appear in one of its findings (message or elements); an empty list
means "at least one finding". `quiet` lists rules that must find nothing. `not_flags` maps a rule to strings none of
its findings may mention (the rule may find other things: a good fixture for one flaw on a busy screen).
"""
from __future__ import annotations

import json
from pathlib import Path

from . import rules as R
from .model.scene import SceneModel, norm_text


def prove(folders: list[Path]) -> dict:
    results = []
    for folder in folders:
        expect = json.loads((folder / "expect.json").read_text())
        scene = SceneModel.load(folder)
        wanted = set(expect.get("flags", {})) | set(expect.get("quiet", [])) | set(expect.get("not_flags", {}))
        on = {rid: {"enabled": True} for rid in wanted}   # proofs run the rule even if it's off by default
        findings, crashed = R.run_rules(scene, on, {}, only=wanted)
        checks = []
        for rid, needles in expect.get("flags", {}).items():
            mine = [f for f in findings if f.rule == rid]
            text = [norm_text(f.message + " " + " ".join(f.elements)) for f in mine]
            missing = [n for n in needles if not any(norm_text(n) in t for t in text)]
            ok = bool(mine) and not missing
            checks.append({"rule": rid, "expect": "flag", "ok": ok, "found": len(mine),
                           "missing": missing, "messages": [f.message for f in mine][:6]})
        for rid in expect.get("quiet", []):
            mine = [f for f in findings if f.rule == rid]
            checks.append({"rule": rid, "expect": "quiet", "ok": not mine, "found": len(mine),
                           "messages": [f.message for f in mine][:6]})
        for rid, needles in expect.get("not_flags", {}).items():
            mine = [f for f in findings if f.rule == rid]
            text = [norm_text(f.message + " " + " ".join(f.elements)) for f in mine]
            hit = [n for n in needles if any(norm_text(n) in t for t in text)]
            checks.append({"rule": rid, "expect": f"not flag {', '.join(needles)}", "ok": not hit, "found": len(hit),
                           "messages": [f.message for f, t in zip(mine, text) if any(norm_text(n) in t for n in hit)][:6]})
        for c in crashed:
            checks.append({"rule": c["rule"], "expect": "no crash", "ok": False, "messages": [c["error"]]})
        results.append({"fixture": folder.name, "why": expect.get("why", ""), "ok": all(c["ok"] for c in checks),
                        "checks": checks})
    rules_tested = {c["rule"] for r in results for c in r["checks"]}
    caught = {c["rule"] for r in results for c in r["checks"] if c["expect"] == "flag" and c["ok"]}
    untested = sorted(set(R.RULES) - rules_tested)
    return {"ok": all(r["ok"] for r in results), "fixtures": results,
            "rules": {"tested": sorted(rules_tested), "proven_to_catch": sorted(caught),
                      "without_a_bad_fixture": sorted(set(R.RULES) - caught), "untested": untested}}


def fixture_folders(paths: list[Path]) -> list[Path]:
    out = []
    for p in paths:
        if (p / "expect.json").exists():
            out.append(p)
        elif p.is_dir():
            out += sorted(d for d in p.iterdir() if (d / "expect.json").exists())
    return out
