"""How each rule does against a person's labels: the run's screenshots judged again by the current rules, each task
compared with what the person called it (real, fine = not a flaw, unsure).

    labels: {"<task id>": {"v": "real" | "fine" | "unsure", "note": "..."}}   (the review page's "Copy answers")

A rule that flags what the person called fine is wrong there; one that stops flagging what they called real has
lost a catch. Tasks flagged now that nobody labelled need a label before the score means anything.
"""
from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

from . import rules as R
from .judge import judge_folder
from .tasks import build_tasks, task_id


def score(run: Path, labels: dict, config) -> dict:
    results = [judge_folder(d, config, save=False) for d in sorted(run.iterdir())
               if d.is_dir() and (d / "shot.png").exists()]
    findings = [{"scene": r["id"], **f} for r in results for f in r["findings"]]
    now = {t.id: t for t in build_tasks({"findings": findings})}
    rules = defaultdict(lambda: {"caught": [], "missed": [], "wrong": [], "cleared": [], "unsure": [], "unlabelled": []})
    old = json.loads((run / "run.json").read_text()) if (run / "run.json").exists() else {"findings": []}
    before = {t.id: t for t in build_tasks(old)}
    for tid, lab in labels.items():
        t = now.get(tid) or before.get(tid)
        if t is None:
            continue
        v = lab.get("v")
        flagged = tid in now
        key = {("real", True): "caught", ("real", False): "missed", ("fine", True): "wrong",
               ("fine", False): "cleared", ("unsure", True): "unsure", ("unsure", False): "unsure"}.get((v, flagged))
        if key:
            rules[t.rule][key].append({"id": tid, "subject": t.subject, "flagged": flagged, "note": lab.get("note", "")})
    for tid, t in now.items():
        if tid not in labels:
            rules[t.rule]["unlabelled"].append({"id": tid, "subject": t.subject})
    out = {}
    for rid, d in sorted(rules.items()):
        c, m, w = len(d["caught"]), len(d["missed"]), len(d["wrong"])
        out[rid] = {**{k: v for k, v in d.items()}, "precision": round(c / (c + w), 2) if c + w else None,
                    "recall": round(c / (c + m), 2) if c + m else None}
    return {"run": run.name, "labelled": len(labels), "rules": out}


def lines(d: dict) -> list[str]:
    out = [f"run {d['run']}, {d['labelled']} labelled tasks", ""]
    for rid, r in d["rules"].items():
        p = "–" if r["precision"] is None else f"{r['precision']:.0%}"
        rc = "–" if r["recall"] is None else f"{r['recall']:.0%}"
        out.append(f"{rid:24s} right when it flags {p:>4s} · catches {rc:>4s} of the real ones | caught {len(r['caught'])}, "
                   f"missed {len(r['missed'])}, wrong {len(r['wrong'])}, cleared {len(r['cleared'])}"
                   + (f", unlabelled {len(r['unlabelled'])}" if r["unlabelled"] else ""))
        for k in ("missed", "wrong", "unlabelled"):
            for x in r[k][:8]:
                out.append(f"    {k:10s} {x['subject'][:60]}" + (f"  ({x['note'][:60]})" if x.get("note") else ""))
    return out
