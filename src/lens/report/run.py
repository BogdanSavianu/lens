"""A run's folder and its report.

    .lens/runs/<stamp>/
      run.json              the whole report (schema: `lens schema report`)
      <scene>--<look>/      one capture: shot.png, tree.json, meta.json, ocr.json, findings.json, annotated.png
    .lens/runs/latest       a symlink to the newest run
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

from ..errors import CANNOT_JUDGE, FINDINGS, PASS
from ..rules import SEVERITY_ORDER

SCHEMA_VERSION = 1


def new_run_dir(runs: Path) -> Path:
    runs.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    d = runs / stamp
    n = 1
    while d.exists():
        n += 1
        d = runs / f"{stamp}-{n}"
    d.mkdir()
    return d


def link_latest(run: Path) -> None:
    latest = run.parent / "latest"
    if latest.is_symlink() or latest.exists():
        latest.unlink()
    os.symlink(run.name, latest)


def resolve(runs: Path, which: str | None) -> Path:
    """A run folder from 'latest', a stamp, or a path."""
    if which and Path(which).is_dir():
        return Path(which).resolve()
    d = runs / (which or "latest")
    if not d.exists():
        from ..errors import ConfigError
        raise ConfigError(f"no run `{which or 'latest'}` in {runs}", hint="`lens runs` lists them")
    return d.resolve()


def build(run: Path, project: str, results: list[dict], captures: list[dict], fail_on: str, args: dict,
          save: bool = True) -> dict:
    by_id = {r["id"]: r for r in results}
    scenes = []
    for c in captures:
        r = by_id.get(c["id"])
        scenes.append({"id": c["id"], "ok": c["ok"], **({"error": c["error"]} if not c["ok"] else {}),
                       **({k: r[k] for k in ("scene", "look", "screen", "size_pt", "counts", "crashed_rules")} if r else {})})
    findings = [{"scene": r["id"], **f} for r in results for f in r["findings"]]
    counts = {s: sum(1 for f in findings if f["severity"] == s) for s in ("error", "warn", "info")}
    failing = [f for f in findings if SEVERITY_ORDER[f["severity"]] <= SEVERITY_ORDER[fail_on]]
    unjudged = [s for s in scenes if not s["ok"]]
    crashed = [{"scene": r["id"], **c} for r in results for c in r["crashed_rules"]]
    if unjudged or crashed:
        verdict, code = "cannot-judge", CANNOT_JUDGE
    elif failing:
        verdict, code = "fail", FINDINGS
    else:
        verdict, code = "pass", PASS
    report = {"schema": SCHEMA_VERSION, "project": project, "run": run.name, "path": str(run),
              "finished_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "verdict": verdict, "exit_code": code,
              "fail_on": fail_on, "counts": counts, "scenes": scenes, "findings": findings,
              "ignored": sum(len(r["ignored"]) for r in results), "crashed_rules": crashed, "args": args}
    if save:
        (run / "run.json").write_text(json.dumps(report, indent=1))
    return report


def summary_lines(report: dict, limit: int = 20) -> list[str]:
    c = report["counts"]
    lines = [f"{report['verdict'].upper()}  {len(report['scenes'])} scene(s), "
             f"{c['error']} error(s), {c['warn']} warning(s), {c['info']} note(s)"
             + (f", {report['ignored']} ignored" if report.get("ignored") else "")]
    for s in report["scenes"]:
        if not s["ok"]:
            lines.append(f"  ✗ {s['id']}: couldn't judge: {s['error']['message']}")
    for cr in report.get("crashed_rules", []):
        lines.append(f"  ✗ rule {cr['rule']} crashed on {cr['scene']}: {cr['error']}")
    shown = [f for f in report["findings"] if f["severity"] != "info"][:limit]
    for f in shown:
        mark = {"error": "E", "warn": "W", "info": "i"}[f["severity"]]
        lines.append(f"  {mark} {f['scene']}  {f['rule']}  {f['message']}")
    rest = len([f for f in report["findings"] if f["severity"] != "info"]) - len(shown)
    if rest > 0:
        lines.append(f"  … {rest} more (lens report --json, or lens ui)")
    lines.append(f"report: {report['path']}/run.json")
    return lines
