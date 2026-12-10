"""`lens compare`: what changed between two runs, issue by issue: fixed, new, still there.

An issue is matched across runs by its screen (capture id) and its task key (rule + what it's about), the same key
`lens tasks` groups by. Only screens captured in both runs are compared: an issue whose screen the newer run didn't
capture is "not checked again", never "fixed". If the earlier run had issues picked in the app (selection.json), the
picked ones are reported on their own, so an agent can tell when its fix list is done.

Runs judged by different versions of a rule can name the same issue differently; `lens judge <old run>` first makes
them comparable.
"""
from __future__ import annotations

import json
from pathlib import Path

from . import tasks as T


def _captured(report: dict) -> set[str]:
    return {s["id"] for s in report["scenes"] if s.get("ok")}


def _keyed(report: dict) -> dict[tuple[str, str], dict]:
    out = {}
    for t in T.build_tasks(report):
        for f in t.findings:
            out.setdefault((f["capture"], t.id), {**f, "task": t.id, "subject": t.subject})
    return out


def previous(runs: Path, new: Path) -> Path | None:
    """The latest run before `new` that captured at least one of the same screens."""
    new_caps = _captured(json.loads((new / "run.json").read_text()))
    for d in sorted((p for p in runs.iterdir() if p.is_dir() and not p.is_symlink() and p.name < new.name),
                    reverse=True):
        try:
            if _captured(json.loads((d / "run.json").read_text())) & new_caps:
                return d
        except (OSError, ValueError, KeyError):
            continue
    return None


def _tasks(items: list[dict]) -> list[dict]:
    """Findings grouped back into tasks: id, title, subject, severity, where."""
    by: dict[str, dict] = {}
    for f in items:
        t = by.setdefault(f["task"], {"id": f["task"], "title": T.TITLES.get(f["rule"], f["rule"]), "rule": f["rule"],
                                      "subject": f["subject"], "severity": f["severity"], "where": []})
        t["where"].append(f["capture"])
        if f["severity"] == "error":
            t["severity"] = "error"
    order = {"error": 0, "warn": 1, "info": 2}
    return sorted(by.values(), key=lambda t: (order[t["severity"]], t["rule"], t["subject"]))


def _same_spot(f: dict, g: dict) -> bool:
    """One issue whose text changed (a date crossing midnight, a live number): same rule and screen, and the same
    element identifier or the same place (most of the smaller box inside the other)."""
    if f["rule"] != g["rule"] or f["capture"] != g["capture"]:
        return False
    ids = lambda x: {e for e in x.get("elements") or [] if e and not e.startswith('"')}
    if ids(f) & ids(g):
        return True
    a, b = f.get("box"), g.get("box")
    if not (a and b):
        return False
    w = min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0])
    h = min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1])
    smaller = min(a[2] * a[3], b[2] * b[3])
    return w > 0 and h > 0 and smaller > 0 and w * h / smaller >= 0.6


def compare(old_run: Path, new_run: Path) -> dict:
    old, new = (json.loads((p / "run.json").read_text()) for p in (old_run, new_run))
    both = _captured(old) & _captured(new)
    a, b = _keyed(old), _keyed(new)
    fixed = [f for k, f in a.items() if k[0] in both and k not in b]
    added = [f for k, f in b.items() if k[0] in both and k not in a]
    still = [f for k, f in b.items() if k in a]
    for g in list(added):                      # a changed text at the same spot is the same issue, still there
        f = next((f for f in fixed if _same_spot(f, g)), None)
        if f is not None:
            fixed.remove(f)
            added.remove(g)
            still.append({**g, "task": f["task"], "subject": g["subject"], "was": f["subject"]})
    unchecked = [f for k, f in a.items() if k[0] not in both]
    out = {"old": old_run.name, "new": new_run.name, "screens_compared": sorted(both),
           "fixed": _tasks(fixed), "new_issues": _tasks(added), "still": _tasks(still),
           "not_checked_again": _tasks(unchecked)}
    sel = old_run / "selection.json"
    if sel.exists():
        picked = {t.id for t in T.pick(T.build_tasks(old), json.loads(sel.read_text()).get("picked", []))}
        ids = {name: {t["id"] for t in out[name]} for name in ("still", "not_checked_again")}
        # a task fixed on one screen but still on another is still there; one never re-captured isn't known
        status = {i: "still" if i in ids["still"] else "not_checked_again" if i in ids["not_checked_again"]
                  else "fixed" for i in picked}
        out["picked"] = {"total": len(picked), **{n: sorted(i for i, s in status.items() if s == n)
                                                  for n in ("fixed", "still", "not_checked_again")}}
    return out


def lines(d: dict) -> list[str]:
    L = [f"{d['new']} against {d['old']} ({len(d['screens_compared'])} screen(s) in both): "
         f"{len(d['fixed'])} fixed, {len(d['new_issues'])} new, {len(d['still'])} still there"
         + (f", {len(d['not_checked_again'])} not checked again (their screens weren't captured)"
            if d["not_checked_again"] else "")]
    if "picked" in d:
        p = d["picked"]
        L.append(f"picked in the app: {len(p['fixed'])} of {p['total']} fixed"
                 + (f", still there: {', '.join(p['still'])}" if p["still"] else "")
                 + (f", not checked again: {', '.join(p['not_checked_again'])}" if p["not_checked_again"] else ""))
    for name, mark in (("fixed", "✓"), ("new_issues", "+")):
        for t in d[name]:
            L.append(f"  {mark} {t['title']}: {t['subject']}  ({t['id']}; {', '.join(t['where'])})")
    return L
