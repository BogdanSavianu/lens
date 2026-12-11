"""The `lens` command line.

Contract (AGENTS.md): data goes to stdout, progress to stderr. Output is JSON when stdout isn't a terminal or with
--json, text otherwise. Exit codes: 0 pass, 1 findings, 2 couldn't judge, 3 config, 4 environment, 64 usage.
Nothing ever asks a question.
"""
from __future__ import annotations

import argparse
import copy
import json
import shutil
import subprocess
import sys
from pathlib import Path

from . import __version__
from . import config as C
from . import rules as R
from .errors import CONFIG, PASS, USAGE, ConfigError, LensError

BUILTIN_FIXTURES = Path(__file__).resolve().parents[2] / "fixtures"


class Out:
    def __init__(self, as_json: bool, quiet: bool):
        self.json = as_json
        self.quiet = quiet

    def log(self, msg: str) -> None:
        if not self.quiet:
            print(msg, file=sys.stderr, flush=True)

    def data(self, obj, text: str | list[str] | None = None) -> None:
        if self.json or text is None:
            print(json.dumps(obj, indent=1 if sys.stdout.isatty() else None))
        else:
            print(text if isinstance(text, str) else "\n".join(text))


def _fields(obj: dict, fields: str | None) -> dict:
    if not fields:
        return obj
    return {k: obj[k] for k in fields.split(",") if k in obj}


def _load(args) -> C.Config:
    cfg = C.load(Path(args.config) if args.config else None)
    R.load_builtins()
    R.load_project(cfg.rule_paths)
    return cfg


def _changed_files(root: Path, ref: str) -> list[str]:
    p = subprocess.run(["git", "diff", "--name-only", ref], cwd=root, capture_output=True, text=True)
    q = subprocess.run(["git", "ls-files", "--others", "--exclude-standard"], cwd=root, capture_output=True, text=True)
    if p.returncode != 0:
        raise ConfigError(f"git diff {ref} failed: {p.stderr.strip()}")
    return [l for l in (p.stdout + q.stdout).splitlines() if l]


# ---- commands ----
def cmd_init(args, out: Out) -> int:
    path = C.write_starter(Path.cwd())
    out.data({"written": str(path)}, f"wrote {path}; fill in app, device and scenes, then `lens doctor`")
    return PASS


def _project_config(args):
    try:
        return _load(args), None
    except LensError as e:
        return None, e


def cmd_doctor(args, out: Out) -> int:
    """Checks every requirement and the project. At a terminal, offers to install what's missing."""
    from . import setup as S
    cfg, cfg_error = _project_config(args)
    reqs = S.requirements(cfg)
    rows = S.check(reqs)
    missing = [r for r in rows if not r["ok"]]
    if missing and S.can_ask() and not args.json and not args.no_input:
        out.log(f"{len(missing)} thing(s) Lens needs are missing.")
        S.install(reqs, out.log, assume_yes=False, ask=True)
        rows = S.check(reqs)
    checks = list(rows)
    try:
        from .model import ocr
        ocr.binary()
        checks.append({"check": "OCR tool (Vision)", "ok": True, "detail": "compiled"})
    except LensError as e:
        checks.append({"check": "OCR tool (Vision)", "ok": False, "detail": e.message})
    if cfg_error:
        checks.append({"check": "lens.yml", "ok": False, "detail": cfg_error.message, "hint": cfg_error.hint})
    else:
        from .device.simulator import Simulator
        checks.append({"check": "lens.yml", "ok": True,
                       "detail": f"{cfg.root / C.FILENAME}: {len(cfg.scenes)} scenes, {len(cfg.looks)} looks"})
        try:
            sim = Simulator.find(cfg.device.simulator)
            checks.append({"check": "simulator", "ok": True, "detail": f"{sim.name} {sim.runtime} ({sim.state})"})
        except LensError as e:
            checks.append({"check": "simulator", "ok": False, "detail": e.message, "hint": e.hint})
        if cfg.app.path:
            p = cfg.root / cfg.app.path
            checks.append({"check": "app build", "ok": p.exists(), "detail": str(p),
                           **({} if p.exists() else {"hint": "`lens run --build`" if cfg.app.build else
                                                     "build the app, or set app.build in lens.yml"})})
    ok = all(c["ok"] or c.get("optional") for c in checks)
    lines = []
    for c in checks:
        lines.append(("✓ " if c["ok"] else "! " if c.get("optional") else "✗ ") + f"{c['check']}: {c['detail']}")
        if not c["ok"]:
            if c.get("why"):
                lines.append(f"    why: {c['why']}")
            if c.get("install"):
                lines.append(f"    install: {c['install']}" + (f"  ({c['install_note']})" if c.get("install_note") else ""))
            if c.get("manual"):
                lines.append(f"    {c['manual']}")
            if c.get("hint"):
                lines.append(f"    hint: {c['hint']}")
    if any(not c["ok"] and (c.get("install") or c.get("manual")) for c in checks):
        lines.append("`lens setup` installs what's missing (`lens setup --yes` without asking)")
    out.data({"ok": ok, "checks": checks}, lines)
    return PASS if ok else 4


def cmd_setup(args, out: Out) -> int:
    """Installs what Lens needs: asks at a terminal, installs everything with --yes, else lists the commands."""
    from . import setup as S
    cfg, _ = _project_config(args)
    reqs = S.requirements(cfg)
    ask = S.can_ask() and not args.no_input
    if not args.yes and not ask:
        rows = [r for r in S.check(reqs) if not r["ok"]]
        out.data({"missing": rows, "hint": "run `lens setup --yes` to install them"},
                 [f"✗ {r['check']}: {r['install'] or r['manual']}" for r in rows]
                 + (["run `lens setup --yes` to install them"] if rows else ["everything Lens needs is installed"]))
        return PASS if not rows else 4
    results = S.install(reqs, out.log, assume_yes=args.yes, ask=ask)
    left = [r for r in S.check(reqs) if not r["ok"]]
    out.data({"results": results, "missing": left},
             [f"{r['result']}: {r['check']} — {r['detail']}" for r in results]
             + (["everything Lens needs is installed"] if not left else
                [f"still missing: {', '.join(r['check'] for r in left)}"]))
    return PASS if not left else 4


def cmd_scenes(args, out: Out) -> int:
    cfg = _load(args)
    rows = [{"name": s.name, "args": s.args, "ready": s.ready, "screens": s.screens or cfg.device.screens,
             "looks": s.looks or list(cfg.looks), "files": s.files, "note": s.note} for s in cfg.scenes.values()]
    out.data(rows, [f"{r['name']:<22} {' '.join(r['args'])[:70]}" + (f"  — {r['note']}" if r["note"] else "")
                    for r in rows])
    return PASS


def cmd_rules(args, out: Out) -> int:
    cfg = None
    try:
        cfg = _load(args)
    except ConfigError:
        R.load_builtins()
    rows = []
    for rid, r in sorted(R.RULES.items()):
        enabled, sev, opts = R.settings(rid, cfg.rules if cfg else {})
        rows.append({**r.to_json(), "enabled": enabled, "effective_severity": sev, "effective_options": opts})
    if args.id:
        rows = [r for r in rows if r["id"] == args.id]
        if not rows:
            raise ConfigError(f"no rule `{args.id}`", hint="`lens rules` lists them")
        r = rows[0]
        out.data(r, [f"{r['id']}  ({r['effective_severity']}, {'on' if r['enabled'] else 'off'}, {r['source']})",
                     r["summary"], "", r["why"], "", "options: " + json.dumps(r["effective_options"])])
        return PASS
    out.data(rows, [f"{'·' if not r['enabled'] else ' '} {r['id']:<24} {r['effective_severity']:<5} {r['summary']}"
                    for r in rows])
    return PASS


def _run_motions(cfg: C.Config, args, out: Out) -> int:
    """Records each motion named with --motion (globs allowed) and judges it."""
    import fnmatch
    from .errors import CANNOT_JUDGE
    from .motion import record as M
    from .motion.judge import judge
    names = [n for n in cfg.motions if any(fnmatch.fnmatch(n, pat) for pat in args.motion)]
    if not names:
        raise ConfigError(f"no motion matches {', '.join(args.motion)}"
                          + (f" (known: {', '.join(cfg.motions)})" if cfg.motions else " (lens.yml has no motions:)"))
    build = cfg.app.motion_build or cfg.app.build
    if args.build:
        if not build:
            raise ConfigError("--build needs app.motion_build (or app.build) in lens.yml")
        from .device.simulator import run_hook
        out.log(f"building: {build}")
        run_hook(build, cfg.root, timeout=1800)
    results = []
    for i, name in enumerate(names):
        spec = cfg.motions[name]
        d = M.folder(cfg, name)
        video = M.record(cfg, spec, d, out.log, install=(args.install or args.build) and i == 0)
        if (d / "marks.json").exists():
            from .motion.spec import with_phases
            spec = with_phases(spec, json.loads((d / "marks.json").read_text()))
        out.log(f"judging {name}")
        truth = d / "truth.mp4" if (d / "truth.mp4").exists() else None
        tm = json.loads((d / "truth-marks.json").read_text()) if (d / "truth-marks.json").exists() else None
        r = judge(video, spec, cfg.rules, args.fail_on or cfg.fail_on, filmstrip=d / "filmstrip.png", truth=truth,
                  truth_marks=tm)
        (d / "result.json").write_text(json.dumps(r, indent=1, ensure_ascii=False))
        results.append({**r, "path": str(d)})
    verdicts = {r["verdict"] for r in results}
    verdict = "fail" if "fail" in verdicts else "cannot-judge" if "cannot-judge" in verdicts else "pass"
    code = {"pass": PASS, "fail": 1, "cannot-judge": CANNOT_JUDGE}[verdict]
    out.data({"verdict": verdict, "exit_code": code, "motions": results},
             [l for r in results for l in _motion_lines(r) + [f"  {r['path']}"]])
    return code


def cmd_run(args, out: Out) -> int:
    from .capture import capture, plan
    from .judge import judge_folder
    from .report import run as RR
    cfg = _load(args)
    if args.motion:
        return _run_motions(cfg, args, out)
    scenes = args.scene
    if args.changed is not None:
        files = _changed_files(cfg.root, args.changed or "HEAD")
        scenes = [s.name for s in cfg.scenes.values() if s.touched_by(files)]
        out.log(f"{len(files)} changed file(s) → {len(scenes)} scene(s): {', '.join(scenes) or 'none'}")
        if not scenes:
            out.data({"verdict": "pass", "exit_code": 0, "scenes": [], "note": "no scene's files changed"},
                     "PASS  no scene's files changed")
            return PASS
    for s in scenes or []:
        if s not in cfg.scenes:
            raise ConfigError(f"no scene `{s}`", hint="`lens scenes` lists them")
    jobs = plan(cfg, scenes, args.look, args.screen)
    if not jobs:
        raise ConfigError("nothing to run: no scene matches those filters")
    if args.build:
        if not cfg.app.build:
            raise ConfigError("--build needs app.build in lens.yml")
        from .device.simulator import run_hook
        out.log(f"building: {cfg.app.build}")
        run_hook(cfg.app.build, cfg.root, timeout=1800)
    run = RR.new_run_dir(cfg.runs_dir)
    out.log(f"run {run.name}: {len(jobs)} capture(s)")
    caps = capture(cfg, jobs, run, out.log, install=args.install or args.build)
    results = []
    only = set(args.rule) if args.rule else None
    for c in caps:
        if c["ok"]:
            out.log(f"judging {c['id']}")
            results.append(judge_folder(run / c["id"], cfg, only))
    report = RR.build(run, cfg.name, results, caps, args.fail_on or cfg.fail_on,
                      {"scenes": scenes, "looks": args.look, "screens": args.screen, "rules": args.rule})
    RR.link_latest(run)
    out.data(_report_view(report, args), RR.summary_lines(report, args.limit or 20))
    return report["exit_code"]


def _report_view(report: dict, args) -> dict:
    r = dict(report)
    if getattr(args, "summary", False):
        r = {k: r[k] for k in ("verdict", "exit_code", "counts", "path")}
    if getattr(args, "severity", None):
        keep = R.SEVERITY_ORDER[args.severity]
        r["findings"] = [f for f in r.get("findings", []) if R.SEVERITY_ORDER[f["severity"]] <= keep]
    if getattr(args, "limit", None) and "findings" in r:
        r["findings"] = r["findings"][: args.limit]
    return _fields(r, getattr(args, "fields", None))


def cmd_judge(args, out: Out) -> int:
    """Re-judge an earlier run's captures (no simulator), e.g. after changing a rule."""
    from .judge import judge_folder
    from .report import run as RR
    cfg = _load(args)
    run = RR.resolve(cfg.runs_dir, args.run)
    old = json.loads((run / "run.json").read_text()) if (run / "run.json").exists() else {}
    caps = old.get("scenes") or [{"id": d.name, "ok": True} for d in sorted(run.iterdir())
                                 if (d / "shot.png").exists()]
    caps = [{"id": c["id"], "ok": c["ok"], **({"error": c["error"]} if not c["ok"] else {})} for c in caps]
    only = set(args.rule) if args.rule else None
    # with --rule, the judgement is shown but not saved: the run keeps its full report
    results = [judge_folder(run / c["id"], cfg, only, save=not only) for c in caps if c["ok"]]
    report = RR.build(run, cfg.name, results, caps, args.fail_on or cfg.fail_on, {"rejudged": True, "rules": args.rule},
                      save=not only)
    if only:
        out.log("judged with some rules only: shown, not saved (the run keeps its full report)")
    out.data(_report_view(report, args), RR.summary_lines(report, args.limit or 20))
    return report["exit_code"]


def cmd_report(args, out: Out) -> int:
    from .report import run as RR
    cfg = C.load(Path(args.config) if args.config else None)
    run = RR.resolve(cfg.runs_dir, args.run)
    report = json.loads((run / "run.json").read_text())
    out.data(_report_view(report, args), RR.summary_lines(report, args.limit or 20))
    return report["exit_code"]


def cmd_runs(args, out: Out) -> int:
    cfg = C.load(Path(args.config) if args.config else None)
    rows = []
    for d in sorted(cfg.runs_dir.glob("*"), reverse=True):
        if d.is_symlink() or not (d / "run.json").exists():
            continue
        r = json.loads((d / "run.json").read_text())
        rows.append({"run": d.name, "verdict": r["verdict"], "counts": r["counts"], "scenes": len(r["scenes"]),
                     "path": str(d.resolve()), "finished_at": r.get("finished_at")})
    rows = rows[: args.limit or 20]
    out.data(rows, [f"{r['run']}  {r['verdict']:<12} {r['scenes']:>3} scenes  "
                    f"{r['counts']['error']}E {r['counts']['warn']}W {r['counts']['info']}i" for r in rows])
    return PASS


def cmd_prove(args, out: Out) -> int:
    from .prove import fixture_folders, prove
    paths = [Path(p) for p in args.paths] or [BUILTIN_FIXTURES]
    try:
        cfg = _load(args)
        if not args.paths and (cfg.root / "lens" / "fixtures").is_dir():
            paths.append(cfg.root / "lens" / "fixtures")
    except ConfigError:
        R.load_builtins()
    folders = fixture_folders(paths)
    if not folders:
        raise ConfigError("no fixtures found (folders with expect.json)")
    res = prove(folders)
    lines = []
    for f in res["fixtures"]:
        lines.append(("✓ " if f["ok"] else "✗ ") + f["fixture"] + (f"  — {f['why']}" if f["why"] else ""))
        for c in f["checks"]:
            if not c["ok"] or args.verbose:
                lines.append(f"    {'ok ' if c['ok'] else 'BAD'} {c['rule']} should {c['expect']}: found {c.get('found', 0)}"
                             + (f", missing {c['missing']}" if c.get("missing") else "")
                             + "".join(f"\n        · {m}" for m in c["messages"]))
    lines.append(f"proven to catch a flaw: {', '.join(res['rules']['proven_to_catch']) or 'none'}")
    if res["rules"]["without_a_bad_fixture"]:
        lines.append(f"no bad fixture yet: {', '.join(res['rules']['without_a_bad_fixture'])}")
    out.data(res, lines)
    return PASS if res["ok"] else 1


def cmd_fixture(args, out: Out) -> int:
    """Copies a capture into a fixtures folder, to become a proof once expect.json is written."""
    from .report import run as RR
    cfg = C.load(Path(args.config) if args.config else None)
    run = RR.resolve(cfg.runs_dir, args.run)
    src = run / args.capture
    if not (src / "shot.png").exists():
        raise ConfigError(f"no capture {args.capture} in {run.name}")
    dest = Path(args.dest) if args.dest else cfg.root / "lens" / "fixtures" / args.name
    dest.mkdir(parents=True, exist_ok=True)
    for f in ("shot.png", "tree.json", "meta.json", "ocr.json"):
        if (src / f).exists():
            shutil.copy2(src / f, dest / f)
    if not (dest / "expect.json").exists():
        (dest / "expect.json").write_text(json.dumps({"why": "", "flags": {}, "quiet": []}, indent=1))
    out.data({"written": str(dest)}, f"copied to {dest}; write what it must flag in expect.json")
    return PASS


def _motion(cfg: C.Config, name: str, marks: str | None):
    """A motion from lens.yml, its phases replaced by a marks file ({phase: seconds}) when one is given."""
    if name not in cfg.motions:
        raise ConfigError(f"no motion `{name}` in lens.yml" + (f" (known: {', '.join(cfg.motions)})" if cfg.motions else ""),
                          hint="add it under motions: (docs/motion.md)")
    spec = cfg.motions[name]
    if marks:
        m = json.loads(Path(marks).read_text())
        m = m.get("bare", m) if isinstance(m, dict) else m      # fitness-app's cup-review keeps {"bare": {...}}
        missing = [p for o in spec.checks.values() for p in o.get("phases", []) if p not in m]
        if missing:
            raise ConfigError(f"{marks} has no phase {', '.join(sorted(set(missing)))}")
        from .motion.spec import with_phases
        spec = with_phases(spec, m)
    return spec


def _motion_lines(r: dict) -> list[str]:
    head = {"pass": "✓", "fail": "✗", "cannot-judge": "?"}[r["verdict"]]
    lines = [f"{head} {r['motion']}: {r['verdict']} ({Path(r['video']).name}, {r['duration']} s)"]
    if r["verdict"] == "cannot-judge":
        return lines + [f"  {r['reason']}", f"  {r['hint']}" if r.get("hint") else ""] \
            + ([f"  filmstrip: {r['filmstrip']}"] if r.get("filmstrip") else [])
    lines += [f"  pacing: " + ", ".join((f"{n} {v['new_frames_per_s']:.0f} new frames a second over {v['fast_s']} s of fast motion"
                                          if v["new_frames_per_s"] is not None else f"{n} not judged ({v['fast_s']} s of fast motion)")
                                         for n, v in r["pacing"].items())]
    for m in r["measured"]:
        rest = {k: v for k, v in m.items() if k not in ("rule", "phase", "judged")}
        lines.append(f"  {m['rule']} · {m.get('phase', '')}: " + ("" if m["judged"] else "not judged, ")
                     + ", ".join(f"{k} {v}" for k, v in rest.items()))
    for f in r["findings"]:
        lines.append(f"  [{f['severity']}] {f['rule']}: {f['message']}")
    for c in r.get("crashed", []):
        lines.append(f"  [crash] {c['rule']}: {c['error']}")
    if r.get("filmstrip"):
        lines.append(f"  filmstrip: {r['filmstrip']}")
    return lines


def cmd_judge_video(args, out: Out) -> int:
    """Judges a recording that's already made against one of lens.yml's motions."""
    from .errors import CANNOT_JUDGE
    from .motion.judge import judge
    cfg = _load(args)
    spec = _motion(cfg, args.motion, args.marks)
    if args.rule:
        unknown = [r for r in args.rule if r not in spec.checks]
        if unknown:
            raise ConfigError(f"{args.motion} doesn't list {', '.join(unknown)} (its checks: {', '.join(spec.checks)})")
        spec = copy.copy(spec)
        spec.checks = {rid: o for rid, o in spec.checks.items() if rid in args.rule}
    tm = json.loads(Path(args.truth_marks).read_text()) if args.truth_marks else None
    r = judge(Path(args.video), spec, cfg.rules, cfg.fail_on, filmstrip=Path(args.filmstrip) if args.filmstrip else None,
              truth=Path(args.truth) if args.truth else None, truth_marks=tm.get("bare", tm) if tm else None)
    out.data(r, _motion_lines(r))
    return {"pass": PASS, "fail": 1, "cannot-judge": CANNOT_JUDGE}[r["verdict"]]


def cmd_clip(args, out: Out) -> int:
    """Cuts part of a recording into a motion fixture."""
    from .motion.clip import make
    cfg = _load(args)
    spec = _motion(cfg, args.motion, args.marks)
    region = args.region or next(iter(spec.regions))
    dest = Path(args.dest) if args.dest else cfg.root / "lens" / "fixtures" / args.name
    tm = json.loads(Path(args.truth_marks).read_text()) if args.truth_marks else None
    make(Path(args.video), spec, region, args.start, args.end, dest, truth=Path(args.truth) if args.truth else None,
         truth_marks=tm.get("bare", tm) if tm else None)
    out.data({"written": str(dest)}, f"cut to {dest}; say in expect.json what it must flag, pass or refuse")
    return PASS


def cmd_discover(args, out: Out) -> int:
    """Finds the app's launch keys, identifiers and URL schemes and drafts scenes (optionally checked on the sim)."""
    from . import discover as D
    if args.app:
        found = D.scan_binary(Path(args.app))
    else:
        found = D.scan_source(Path(args.source).resolve())
    out.log(f"{len(found['keys'])} launch keys, {len(found['identifiers'])} identifiers, "
            f"{len(found['url_schemes'])} URL schemes")
    if args.trace:
        from .device.simulator import Simulator
        cfg = C.load(Path(args.config) if args.config else None)
        sim = Simulator.find(cfg.device.simulator)
        sim.boot()
        base = [*cfg.app.base_args, *(args.base_arg or [])]
        drafts, _ = D.draft_scenes(found)
        launches = [base] + [[*base, *sc["args"]] for sc in list(drafts.values())[: args.trace_limit]]
        read = D.trace(sim, cfg.app.bundle, launches, args.settle, out.log)
        missed = D.merge_trace(found, read)
        unread = [k.name for k in found["keys"] if not k.traced and k.kind != "env"]
        out.log(f"trace: {len(read)} keys read at runtime; {len(missed)} the source scan missed"
                + (f" ({', '.join(missed[:12])})" if missed else "")
                + f"; {len(unread)} found in source weren't read on the screens visited")
    scenes, data_args = D.draft_scenes(found)
    if args.probe:
        import time
        from .device.simulator import Simulator, _has_id  # noqa: F401
        from .model.scene import flatten
        cfg = C.load(Path(args.config) if args.config else None)
        sim = Simulator.find(cfg.device.simulator)
        sim.boot()
        base = [*cfg.app.base_args, *(args.base_arg or [])]
        trees: dict[str, set[str]] = {}
        for name, sc in scenes.items():
            out.log(f"probing {name}: {' '.join(sc['args'])}")
            try:
                sim.launch(cfg.app.bundle, [*base, *sc["args"]])
                time.sleep(args.settle)
                trees[name] = {e.identifier for e in flatten(sim.tree()) if e.identifier}
            except LensError as e:
                sc["probe"] = f"probe failed: {e.message}"
        sim.terminate(cfg.app.bundle)
        ready = D.pick_ready(trees, set(found["identifiers"]))
        seen: dict[frozenset, str] = {}
        for name, ids in trees.items():
            key = frozenset(ids)
            if key in seen:
                scenes[name]["probe"] = f"looks the same as {seen[key]} (the key may need another scene's args)"
            seen.setdefault(key, name)
            scenes[name]["ready"] = ready.get(name)
            if not ready.get(name):
                scenes[name]["probe"] = scenes[name].get("probe") or "no identifier sets it apart"
    text = D.to_yaml(scenes, data_args, found)
    if args.out:
        Path(args.out).write_text(text)
        out.log(f"wrote {args.out}")
    out.data({"keys": [k.to_json() for k in found["keys"]], "identifiers": found["identifiers"],
              "url_schemes": found["url_schemes"], "scenes": scenes, "base_args_candidates": data_args,
              **({"note": found["note"]} if found.get("note") else {})}, text)
    return PASS


def cmd_device(args, out: Out) -> int:
    """Device Hub by hand: its state and buttons, or press one."""
    from .device import devicehub as DH
    if args.action in ("press", "select") and not args.button:
        raise ConfigError(f"lens device {args.action} needs a {'button' if args.action == 'press' else 'device'} name")
    res = DH.status() if args.action == "status" else DH.grant() if args.action == "grant" \
        else DH.press(args.button) if args.action == "press" else DH.run("select", args.button)
    if args.action == "grant":
        out.data(res, ["already allowed" if res.get("trusted") else "opened Accessibility in System Settings",
                       "  " + res["hint"]])
        return PASS
    lines = [f"trusted: {res.get('trusted')}  locked: {res.get('locked')}  Device Hub pid: {res.get('pid') or 'not running'}"]
    if res.get("buttons"):
        lines.append("buttons: " + ", ".join(res["buttons"]))
    if res.get("error"):
        lines.append(f"error: {res['error']}")
        if "trusted" in res["error"]:
            DH.ask_for_access()
            lines.append("  " + DH._grant_hint())
    if res.get("pressed"):
        lines.append(f"pressed {res['pressed']}")
    out.data(res, lines)
    return PASS if not res.get("error") else 4


def cmd_ui(args, out: Out) -> int:
    from .ui.server import serve
    cfg = C.load(Path(args.config) if args.config else None)
    serve(cfg, args.port, out.log, open_browser=not args.no_open)
    return PASS


def cmd_tasks(args, out: Out) -> int:
    """A run's findings as a fix list for an agent: everything needed to find, fix and check each one."""
    from . import tasks as T
    from .report import run as RR
    cfg = _load(args)
    run = RR.resolve(cfg.runs_dir, args.run)
    report = json.loads((run / "run.json").read_text())
    every = T.build_tasks(report)
    chosen = every
    if args.selected:
        chosen = T.pick(chosen, T.read_selection(run))
    if args.pick:
        chosen = T.pick(chosen, [p for x in args.pick for p in x.split(",")])
    if args.severity:
        chosen = [t for t in chosen if t.severity in args.severity]
    if args.rule:
        chosen = [t for t in chosen if t.rule in args.rule]
    out.log(f"{len(chosen)} of {len(every)} task(s); finding where each lives…")
    data = T.export(cfg, run, report, chosen, len(every))
    md = T.markdown(data)
    if args.out:
        Path(args.out).write_text(md)
        out.log(f"wrote {args.out}")
    out.data(data, md)
    return PASS


def cmd_compare(args, out: Out) -> int:
    """What changed since an earlier run: fixed, new, still there."""
    from . import compare as C
    from .report import run as RR
    cfg = _load(args)
    new = RR.resolve(cfg.runs_dir, args.run)
    old = RR.resolve(cfg.runs_dir, args.since) if args.since else C.previous(cfg.runs_dir, new)
    if old is None:
        raise ConfigError(f"no earlier run captured any of the screens in {new.name}",
                          hint="pass --since <run> (`lens runs` lists them)")
    d = C.compare(old, new)
    out.data(d, C.lines(d))
    return PASS


def cmd_app(args, out: Out) -> int:
    """Opens the Mac app on this project (building it the first time)."""
    from .appbundle import open_app
    cfg = C.load(Path(args.config) if args.config else None)
    app = open_app(cfg.root / C.FILENAME, out.log)
    out.data({"app": str(app), "project": str(cfg.root)}, f"opened Lens on {cfg.name}")
    return PASS


def cmd_schema(args, out: Out) -> int:
    from .schema import SCHEMAS
    if args.name not in SCHEMAS:
        raise ConfigError(f"no schema `{args.name}`; one of {', '.join(SCHEMAS)}")
    print(json.dumps(SCHEMAS[args.name], indent=1))
    return PASS


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="lens", description="Lens judges an app's screens on the simulator: layout, "
                                "text, contrast and touch rules over the element tree and the pixels.",
                                epilog="Exit codes: 0 pass, 1 findings, 2 couldn't judge, 3 config, 4 environment. "
                                "Docs: docs/README.md; agents: AGENTS.md.")
    p.add_argument("--version", action="version", version=f"lens {__version__}")
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--config", help="path to lens.yml (default: the nearest one upwards)")
    common.add_argument("--json", action="store_true", help="JSON on stdout (the default when piped)")
    common.add_argument("--text", action="store_true", help="text on stdout even when piped")
    common.add_argument("--quiet", "-q", action="store_true", help="no progress on stderr")
    view = argparse.ArgumentParser(add_help=False)
    view.add_argument("--summary", action="store_true", help="only verdict, counts and path")
    view.add_argument("--fields", help="comma-separated top-level fields to keep (JSON)")
    view.add_argument("--limit", type=int, help="at most this many findings")
    view.add_argument("--severity", choices=list(R.SEVERITY_ORDER), help="only findings at or above this")
    view.add_argument("--fail-on", choices=list(R.SEVERITY_ORDER), help="override lens.yml's fail_on")
    sub = p.add_subparsers(dest="cmd", required=True, metavar="command")

    sub.add_parser("init", parents=[common], help="write a starter lens.yml here")
    r = sub.add_parser("doctor", parents=[common], help="check what Lens needs; at a terminal, offer to install it")
    r.add_argument("--no-input", action="store_true", help="never ask, only report")
    r = sub.add_parser("setup", parents=[common], help="install what Lens needs (Xcode pieces, AXe, Device Hub access)")
    r.add_argument("--yes", "-y", action="store_true", help="install everything missing without asking")
    r.add_argument("--no-input", action="store_true", help="never ask, only list the commands")
    sub.add_parser("scenes", parents=[common], help="list the scenes in lens.yml")
    r = sub.add_parser("rules", parents=[common], help="list the rules, or explain one")
    r.add_argument("id", nargs="?")
    r = sub.add_parser("run", parents=[common, view], help="capture scenes on the simulator and judge them")
    r.add_argument("--scene", "-s", action="append", help="only this scene (repeatable)")
    r.add_argument("--look", "-l", action="append", help="only this look (repeatable)")
    r.add_argument("--screen", action="append", help="only this screen (repeatable)")
    r.add_argument("--rule", "-r", action="append", help="only this rule (repeatable)")
    r.add_argument("--changed", nargs="?", const="HEAD", metavar="REF",
                   help="only scenes whose files changed against REF (default HEAD, uncommitted work included)")
    r.add_argument("--install", action="store_true", help="install app.path before capturing")
    r.add_argument("--build", action="store_true", help="run app.build, then install")
    r.add_argument("--motion", "-m", action="append",
                   help="record and judge this motion instead of capturing scenes (repeatable; globs: 'cup-*')")
    r = sub.add_parser("judge", parents=[common, view], help="re-judge a run's captures without the simulator")
    r.add_argument("run", nargs="?", help="a run's stamp or folder (default latest)")
    r.add_argument("--rule", "-r", action="append")
    r = sub.add_parser("report", parents=[common, view], help="print a run's report")
    r.add_argument("run", nargs="?")
    r = sub.add_parser("runs", parents=[common], help="list recent runs")
    r.add_argument("--limit", type=int)
    r = sub.add_parser("prove", parents=[common], help="check every rule against its fixtures")
    r.add_argument("paths", nargs="*", help="fixture folders (default: built-in and the project's lens/fixtures)")
    r.add_argument("--verbose", "-v", action="store_true")
    r = sub.add_parser("fixture", parents=[common], help="turn a capture into a fixture")
    r.add_argument("capture", help="the capture's id, e.g. workout--light")
    r.add_argument("name", help="the fixture's name")
    r.add_argument("--run", help="the run (default latest)")
    r.add_argument("--dest", help="where to put it (default lens/fixtures/<name>)")
    r = sub.add_parser("discover", parents=[common], help="find launch keys and identifiers; draft scenes")
    r.add_argument("source", nargs="?", default=".", help="the app's source folder (default .)")
    r.add_argument("--app", help="a built .app instead of source (fewer findings)")
    r.add_argument("--probe", action="store_true", help="launch each drafted scene on the simulator to pick `ready`")
    r.add_argument("--base-arg", action="append", help="an extra launch argument for every probe (repeatable)")
    r.add_argument("--trace", action="store_true",
                   help="run the app with a tracer that logs every settings key it reads (works without source)")
    r.add_argument("--trace-limit", type=int, default=40, help="at most this many drafted scenes to trace through")
    r.add_argument("--settle", type=float, default=4.0, help="seconds to wait after each probe or trace launch")
    r.add_argument("--out", "-o", help="write the drafted YAML here (never lens.yml itself)")
    r = sub.add_parser("device", parents=[common], help="Device Hub: status, grant access, press a button, select a device")
    r.add_argument("action", choices=["status", "grant", "press", "select"])
    r.add_argument("button", nargs="?", help='a button ("Rotate Right", "Open", "Closed") or a device name')
    r = sub.add_parser("tasks", parents=[common], help="the run's findings as a fix list for an agent (markdown or JSON)")
    r.add_argument("run", nargs="?", help="a run (default: the latest)")
    r.add_argument("--selected", action="store_true", help="only what was picked in the Lens app")
    r.add_argument("--pick", action="append", help="task ids (T1a2b3c) or findings (capture#n), comma-separated")
    r.add_argument("--severity", action="append", choices=["error", "warn", "info"])
    r.add_argument("--rule", "-r", action="append")
    r.add_argument("--out", "-o", help="also write the markdown here")
    r = sub.add_parser("compare", parents=[common], help="what changed since an earlier run: fixed, new, still there")
    r.add_argument("run", nargs="?", help="the newer run (default: the latest)")
    r.add_argument("--since", help="the earlier run (default: the last one that captured any of the same screens)")
    r = sub.add_parser("judge-video", parents=[common], help="judge a recording against one of lens.yml's motions")
    r.add_argument("video", help="the recording (simctl io recordVideo, .mp4 or .mov)")
    r.add_argument("--motion", "-m", required=True, help="the motion in lens.yml whose regions and checks to use")
    r.add_argument("--marks", help="a JSON file of phase → seconds into the recording, instead of the motion's phases")
    r.add_argument("--filmstrip", help="also write the filmstrip here (a .png)")
    r.add_argument("--truth", help="the app's truth render of the same motion (checks that need it)")
    r.add_argument("--rule", "-r", action="append", help="only this check of the motion's (repeatable)")
    r.add_argument("--truth-marks", help="the truth render's phase marks, as --marks")
    r = sub.add_parser("clip", parents=[common], help="cut part of a recording into a motion fixture")
    r.add_argument("video")
    r.add_argument("name", help="the fixture's name")
    r.add_argument("--motion", "-m", required=True)
    r.add_argument("--region", help="the region to keep (default: the motion's first)")
    r.add_argument("--from", dest="start", type=float, required=True, help="seconds into the recording")
    r.add_argument("--to", dest="end", type=float, required=True)
    r.add_argument("--marks", help="phase → seconds, as for judge-video")
    r.add_argument("--dest", help="where to put it (default lens/fixtures/<name>)")
    r.add_argument("--truth", help="also cut the app's truth render of the same motion")
    r.add_argument("--truth-marks", help="the truth render's phase marks")
    sub.add_parser("app", parents=[common], help="open the Lens Mac app on this project")
    r = sub.add_parser("ui", parents=[common], help="open the results in a browser instead")
    r.add_argument("--port", type=int, default=7357)
    r.add_argument("--no-open", action="store_true")
    r = sub.add_parser("schema", parents=[common], help="print a JSON schema: report, config, finding")
    r.add_argument("name")
    return p


COMMANDS = {"init": cmd_init, "doctor": cmd_doctor, "setup": cmd_setup, "scenes": cmd_scenes, "rules": cmd_rules, "run": cmd_run,
            "judge": cmd_judge, "report": cmd_report, "runs": cmd_runs, "prove": cmd_prove, "fixture": cmd_fixture,
            "ui": cmd_ui, "app": cmd_app, "tasks": cmd_tasks, "compare": cmd_compare, "schema": cmd_schema,
            "judge-video": cmd_judge_video, "clip": cmd_clip, "discover": cmd_discover, "device": cmd_device}


def main(argv: list[str] | None = None) -> int:
    try:
        args = parser().parse_args(argv)
    except SystemExit as e:
        return USAGE if e.code not in (0, None) else 0
    out = Out(as_json=args.json or (not sys.stdout.isatty() and not args.text), quiet=args.quiet)
    try:
        return COMMANDS[args.cmd](args, out)
    except LensError as e:
        if out.json:
            print(json.dumps({"error": e.to_json()}))
        print(f"lens: {e.message}" + (f"\n  hint: {e.hint}" if e.hint else ""), file=sys.stderr)
        return e.code
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
