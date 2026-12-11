"""`lens tasks`: a run's findings as a fix list an agent can pick up and implement.

Each task is one problem (the same text failing in light and dark is one task), with everything needed to act on it
without the screenshot in front of you: the screen and its look, where on the screen (area, element, container, the
nearest text), what's wrong with the numbers, what counts as fixed, where it probably lives in the source, how to
open the screen, the command that checks it again, and a cropped picture of the spot.

Picking: the app writes the person's choice to <run>/selection.json; `--selected` uses it. `--pick` takes task ids
(T1a2b3c, stable across runs) or findings as capture#n (as annotated.png numbers them).
"""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image, ImageDraw

from .config import Config
from .errors import ConfigError
from .model.scene import SceneModel

SOURCE_GLOBS = ["*.swift", "*.m", "*.mm", "*.h", "*.xcstrings", "*.strings", "*.kt", "*.tsx", "*.ts", "*.js"]
COLOURS = {"error": (220, 38, 38), "warn": (217, 119, 6), "info": (37, 99, 235)}
SEVERITY_WORDS = {"error": "must fix", "warn": "should check", "info": "note"}
TITLES = {
    "text.contrast": "Hard to read", "text.null": "Shows null or nan", "text.label-not-drawn": "A label that isn't drawn", "text.placeholder-dash": "A dash instead of a value",
    "text.unexposed": "Text VoiceOver can't reach", "text.truncated": "Text cut short",
    "text.repeated-number": "The same number twice", "layout.overlap": "Overlapping",
    "layout.clipped": "Off the edge of the screen", "layout.near-miss": "Nearly lined up",
    "touch.target": "Too small to tap",
}


def fixed_when(rule: str, measured: dict) -> str:
    """What a passing check looks like, in words an agent can verify."""
    return {
        "text.contrast": f"the text's contrast against what's behind it is at least {measured.get('needs', 2.3)}:1 "
                         "in every look listed (Lens measures the drawn glyphs against the pixels around them, so a "
                         "darker or lighter text colour, a halo, shadow or backing all count)",
        "text.null": "no element's label or value shows nil, null, nan, undefined or Optional(…)",
        "text.placeholder-dash": "a real value is shown, or words that say there's none ('no drinks yet'), never a dash",
        "text.unexposed": "the drawn text is part of an element's accessibility label (VoiceOver reads it), or the "
                          "drawing is marked decorative on purpose",
        "text.truncated": "the full text fits (no … at the end), at the sizes listed",
        "text.label-not-drawn": "the label is drawn on the control and OCR reads it (and text.contrast passes it)",
        "touch.target": "the control's hit area is at least 24 × 24 pt, or no other target comes within 12 pt of its "
                        "centre (padding and contentShape count; the drawing can stay small)",
        "layout.overlap": "the two elements no longer overlap",
        "layout.clipped": "the element sits fully inside the screen's width",
    }.get(rule, "the rule no longer reports it")


# ---- naming and grouping (the app's Presenting.subject does the same) ----
def subject(f: dict) -> str:
    m = f.get("measured") or {}
    if f["rule"] == "text.placeholder-dash" and m.get("context"):
        return f"“{m.get('text')}” beside “{m['context']}”"
    el = (f.get("elements") or [""])[0]
    if len(el) > 1 and el.startswith('"') and el.endswith('"'):
        return f"“{el[1:-1]}”"
    quoted = re.search(r'"([^"]+)"', f["message"])
    if f["rule"].startswith("text.") and quoted:
        return f"“{quoted.group(1)}”"
    if el:
        return el
    return f"“{quoted.group(1)}”" if quoted else f["message"]


def group_key(f: dict) -> str:
    return f["rule"] + "|" + re.sub(r"[^0-9a-z]+", "", subject(f).lower())


def task_id(key: str) -> str:
    return "T" + hashlib.sha1(key.encode()).hexdigest()[:6]


@dataclass
class Task:
    id: str
    rule: str
    severity: str
    subject: str
    findings: list[dict] = field(default_factory=list)   # each with capture and n


def build_tasks(report: dict) -> list[Task]:
    counters: dict[str, int] = {}
    tasks: dict[str, Task] = {}
    for f in report["findings"]:
        cap = f["scene"]
        counters[cap] = counters.get(cap, 0) + 1
        f = {**f, "capture": cap, "n": counters[cap], "ref": f"{cap}#{counters[cap]}"}
        k = group_key(f)
        t = tasks.setdefault(k, Task(task_id(k), f["rule"], f["severity"], subject(f)))
        t.findings.append(f)
    order = {"error": 0, "warn": 1, "info": 2}
    for t in tasks.values():
        t.findings.sort(key=lambda x: (order[x["severity"]], (x.get("measured") or {}).get("ratio", 99)))
        t.severity = t.findings[0]["severity"]
    return sorted(tasks.values(), key=lambda t: (order[t.severity], t.rule, t.subject))


def pick(tasks: list[Task], wanted: list[str]) -> list[Task]:
    """Task ids, or capture#n refs (a task is picked if any of its findings is)."""
    want = set(wanted)
    return [t for t in tasks if t.id in want or any(f["ref"] in want for f in t.findings)]


def read_selection(run: Path) -> list[str]:
    p = run / "selection.json"
    if not p.exists():
        raise ConfigError("nothing has been picked for this run",
                          hint="pick issues in the Lens app (`lens app`), or pass --pick T1a2b3c …")
    return json.loads(p.read_text()).get("picked", [])


def write_selection(run: Path, refs: list[str]) -> None:
    (run / "selection.json").write_text(json.dumps({"picked": refs}, indent=1))


# ---- where on the screen ----
def _area(box, size) -> str:
    cx, cy = (box[0] + box[2] / 2) / size[0], (box[1] + box[3] / 2) / size[1]
    v = "top" if cy < 1 / 3 else "middle" if cy < 2 / 3 else "bottom"
    h = "left" if cx < 1 / 3 else "centre" if cx < 2 / 3 else "right"
    return f"{v} {h}" if (v, h) != ("middle", "centre") else "centre"


def locate(scene: SceneModel, f: dict) -> dict:
    box = f.get("box")
    if not box:
        return {}
    size = scene.size
    out = {"area": _area(box, size),
           "box_pt": [round(v, 1) for v in box],
           "percent": {"x": f"{box[0] / size[0]:.0%}–{(box[0] + box[2]) / size[0]:.0%}",
                       "y": f"{box[1] / size[1]:.0%}–{(box[1] + box[3]) / size[1]:.0%}"}}
    here = scene.elements_at(tuple(box))
    inner = min((e for e in here if e.type not in ("Application", "Window")), key=lambda e: e.frame[2] * e.frame[3],
                default=None)
    if inner is not None:
        out["element"] = inner.name()
        out["containers"] = [a.identifier for a in scene.ancestors(inner) if a.identifier][:3]
    # the nearest other text a person would use to find the spot
    cx, cy = box[0] + box[2] / 2, box[1] + box[3] / 2
    subj = subject(f).strip("“”").lower()
    near = [(abs(e.frame[0] + e.frame[2] / 2 - cx) + abs(e.frame[1] + e.frame[3] / 2 - cy), e.text)
            for e in scene.visible() if e.reads and e.text and e.text.lower() != subj and len(e.text) < 80
            and not e.text.lower() in subj]
    if near:
        d, text = min(near)
        if d < 160:
            out["near"] = text
    return out


def picture(scene: SceneModel, f: dict, out: Path) -> Path | None:
    """A crop around the spot with the box drawn, for an agent that can look at images."""
    box = f.get("box")
    if not box:
        return None
    s = scene.scale
    pad = 50
    x0, y0 = max(0, (box[0] - pad) * s), max(0, (box[1] - pad) * s)
    x1 = min(scene.pixels.shape[1], (box[0] + box[2] + pad) * s)
    y1 = min(scene.pixels.shape[0], (box[1] + box[3] + pad) * s)
    img = Image.fromarray(scene.pixels).crop((int(x0), int(y0), int(x1), int(y1)))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((box[0] * s - x0 - 6, box[1] * s - y0 - 6, (box[0] + box[2]) * s - x0 + 6,
                         (box[1] + box[3]) * s - y0 + 6), radius=10, outline=COLOURS[f["severity"]], width=6)
    if img.width > 1200:
        img = img.resize((1200, round(img.height * 1200 / img.width)))
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out)
    return out


# ---- where in the source ----
TEST_PATH = re.compile(r"(^|/)[^/]*Tests?(/|$)|(^|/)tests?/")


def _grep(root: Path, needle: str, ignore_case: bool) -> list[str]:
    cmd = ["git", "-C", str(root), "grep", "-n", "-F", "--no-color", *(["-i"] if ignore_case else []),
           "-e", needle, "--", *SOURCE_GLOBS]
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    out = []
    for l in p.stdout.splitlines():
        path, _, rest = l.partition(":")
        code = rest.partition(":")[2].lstrip()
        if not TEST_PATH.search(path) and not code.startswith(("//", "#", "*", "/*")):   # tests and comments
            out.append(l)
    return out


def find_in_source(root: Path, needles: list[tuple[str, bool]], limit: int = 3) -> list[dict]:
    """Where a finding probably lives: git grep in source files (tests left out) for each identifier as a string
    literal, and for each text as a string literal (ignoring case: poster type is often capitalised by a style). Text
    built with interpolation won't match whole, so a long text falls back to its longest literal run."""
    hits, seen = [], set()
    for needle, is_text in needles:
        if len(needle) < 3 or needle.replace(",", "").replace(".", "").isdigit():
            continue
        lines = _grep(root, f'"{needle}"', is_text)
        if not lines and is_text:
            run = max(re.split(r"\d[\d,.:]*", needle), key=len).strip()   # the words between numbers
            if len(run) >= 10:
                lines = _grep(root, run, True)
        for line in lines[:limit]:
            path, _, rest = line.partition(":")
            num, _, code = rest.partition(":")
            if (path, num) not in seen:
                seen.add((path, num))
                hits.append({"file": path, "line": int(num) if num.isdigit() else num, "match": needle,
                             "code": code.strip()[:140]})
    return hits


def _needles(t: Task) -> list[tuple[str, bool]]:
    out = []
    for f in t.findings:
        for e in f.get("elements") or []:
            if e and not e.startswith('"'):
                out.append((e, False))             # an accessibility identifier
            elif len(e) > 2:
                out.append((e.strip('"'), True))   # a label
    s = t.subject.strip("“”")
    if t.rule.startswith("text.") and " beside " not in s:
        out.append((s, True))
    return list(dict.fromkeys(out))


# ---- the screen and how to open it ----
def describe_capture(cfg: Config, capture: str, size) -> dict:
    scene, look, *screen = capture.split("--")
    screen = screen[0] if screen else "main"
    sc, lk = cfg.scenes.get(scene), cfg.looks.get(look)
    state = cfg.device.states.get(screen) or {}
    look_words = [w for w in [lk and lk.appearance and f"{lk.appearance} mode", lk and lk.contrast and "Increase Contrast",
                              lk and lk.content_size and f"text size {lk.content_size}"] if w] if lk else []
    screen_words = [f"display {cfg.device.displays.get(screen, '1')}"]
    if state.get("fold"):
        screen_words.append(f"{state['fold']}")
    if state.get("rotate"):
        screen_words.append(f"rotated {state['rotate']}")
    args = [*cfg.app.base_args, *(sc.args if sc else []), *(lk.args if lk else [])]
    return {
        "capture": capture, "page": scene, "look": look, "look_is": ", ".join(look_words) or look,
        "screen": screen, "screen_is": ", ".join(screen_words), "size_pt": [round(v) for v in size],
        "note": sc.note if sc and sc.note else None,
        "launch_args": args, "url": sc.url if sc else None, "steps": sc.steps if sc else None,
        "check": f"lens run --scene {scene} --look {look} --screen {screen}",
        "files": sc.files if sc else [],
    }


def export(cfg: Config, run: Path, report: dict, tasks: list[Task], all_count: int) -> dict:
    models: dict[str, SceneModel] = {}
    out_tasks = []
    for t in tasks:
        places = []
        for i, f in enumerate(t.findings, 1):
            cap = f["capture"]
            if cap not in models:
                models[cap] = SceneModel.load(run / cap)
            m = models[cap]
            pic = picture(m, f, run / "tasks" / f"{t.id}-{i}.png")
            places.append({**describe_capture(cfg, cap, m.size), "ref": f["ref"], "where": locate(m, f),
                           "message": f["message"], "measured": f.get("measured") or {},
                           "picture": str(pic) if pic else None,
                           "screenshot": str(run / cap / "annotated.png")})
        lead = t.findings[0]
        out_tasks.append({
            "id": t.id, "title": TITLES.get(t.rule, t.rule), "rule": t.rule, "severity": t.severity,
            "subject": t.subject, "what": lead["message"], "fixed_when": fixed_when(t.rule, lead.get("measured") or {}),
            "suggestion": lead.get("hint"), "appears_on": places,
            "in_source": find_in_source(cfg.root, _needles(t)),
        })
    checks = sorted({p["check"] for t in out_tasks for p in t["appears_on"]})
    scenes = sorted({p["page"] for t in out_tasks for p in t["appears_on"]})
    return {"project": cfg.name, "root": str(cfg.root), "run": run.name, "run_path": str(run),
            "simulator": cfg.device.simulator, "bundle": cfg.app.bundle,
            "picked": len(out_tasks), "of": all_count, "tasks": out_tasks,
            "check_all": "lens run " + " ".join(f"--scene {s}" for s in scenes) if scenes else None,
            "checks": checks}


def markdown(d: dict) -> str:
    L = [f"# Fix list: {d['project']}, run {d['run']}", "",
         f"{d['picked']} task(s) picked out of {d['of']}. Each says which screen, where on it, what's wrong, what counts "
         "as fixed, where it probably lives in the code, and how to check it. Pictures show the spot boxed.", ""]
    if d["check_all"]:
        L += ["After fixing, check every picked screen:", "", f"    {d['check_all']}", "",
              "Then `lens compare` says which picked tasks are fixed, which are still there, and anything new the "
              "fixes broke. A task is done when it's listed as fixed.", ""]
    for i, t in enumerate(d["tasks"], 1):
        L += [f"## {i}. {t['title']}: {t['subject']}  ({SEVERITY_WORDS[t['severity']]}, `{t['rule']}`, id {t['id']})", "",
              f"- [ ] **What's wrong:** {t['what']}",
              f"- **Fixed when:** {t['fixed_when']}"]
        if t["suggestion"]:
            L.append(f"- **Suggestion:** {t['suggestion']}")
        L.append("- **Where it appears:**")
        for p in t["appears_on"]:
            w = p["where"]
            spot = ", ".join(x for x in [
                w.get("area") and f"{w['area']} of the screen",
                w.get("percent") and f"x {w['percent']['x']}, y {w['percent']['y']}",
                w.get("box_pt") and f"box {w['box_pt']} pt",
                w.get("element") and f"element `{w['element']}`",
                w.get("containers") and "inside " + " › ".join(f"`{c}`" for c in w["containers"]),
                w.get("near") and f"near “{w['near']}”"] if x)
            L.append(f"  - **{p['page']}**, {p['look_is']}, {p['screen']} screen ({p['screen_is']}, "
                     f"{p['size_pt'][0]} × {p['size_pt'][1]} pt): {spot}.")
            m = p["measured"]
            if "ratio" in m and "text" in m:
                L.append(f"    Measured {m['ratio']}:1 — text rgb{tuple(round(v) for v in m['text'])} on "
                         f"rgb{tuple(round(v) for v in m['background'])}"
                         + (f", text about {round(m['font_pt'])} pt" if m.get("font_pt") else "") + ".")
            if p["picture"]:
                L.append(f"    Picture: `{p['picture']}`")
            L.append(f"    Open it: launch arguments `{' '.join(p['launch_args'])}`"
                     + (f", then open `{p['url']}`" if p.get("url") else "")
                     + (f", then steps {json.dumps(p['steps'])}" if p.get("steps") else "")
                     + f"; check: `{p['check']}`")
        if t["in_source"]:
            L.append("- **In the code** (search hits for its identifier and text):")
            for h in t["in_source"]:
                L.append(f"  - `{h['file']}:{h['line']}` — `{h['code']}`")
        else:
            files = sorted({f for p in t["appears_on"] for f in p.get("files") or []})
            L.append("- **In the code:** no direct hit for its identifier or text"
                     + (f"; the screen's files in lens.yml: {', '.join(f'`{f}`' for f in files)}" if files else ""))
        L.append("")
    return "\n".join(L)
