"""`lens discover`: finds how an app can be opened at each of its screens, to draft lens.yml's scenes.

From source (Swift): the launch arguments the app reads (`UserDefaults…bool/string/integer(forKey: "x")`, which
`-x value` on the command line sets, and `ProcessInfo…arguments.contains("-x")`), the doc comment above each, and,
when a value is turned into an enum (`.flatMap(DetailRoute.init)`, `DetailRoute(rawValue:)`), that enum's cases as
the values it takes. Also every accessibility identifier, and the URL schemes for deep links.

From a built app only: the Info.plist's URL schemes and the binary's strings. Swift keeps strings of 15 bytes or less
inside the instructions, so short keys (`openTab`) don't show up there; add those by hand.

`--probe` launches each drafted scene and reads its element tree: the identifier only that scene shows becomes its
`ready`, and a draft that opens nothing new is reported, not kept.
"""
from __future__ import annotations

import plistlib
import re
import subprocess
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

KEY = re.compile(r'\b(bool|string|integer|double|float|object|array|url|stringArray)\(forKey:\s*"([A-Za-z_][A-Za-z0-9_.]*)"\)')
ARG = re.compile(r'arguments\.(?:contains|firstIndex\(of:)\(?\s*"(-{1,2}[A-Za-z0-9_-]+)"')
TO_ENUM = re.compile(r'(?:flatMap|map)\s*\(\s*([A-Z][A-Za-z0-9_]*)(?:\.init|\(rawValue:)|([A-Z][A-Za-z0-9_]*)\(rawValue:')
ENUM = re.compile(r'\benum\s+([A-Z][A-Za-z0-9_]*)\s*:\s*String\b[^{]*\{', re.S)
CASE = re.compile(r'^\s*case\s+([^\n{(]+)$', re.M)
# a key that isn't a literal: forKey: Keys.openTab / LaunchKey.openTab.rawValue / openTabKey
KEY_REF = re.compile(r'\b(bool|string|integer|double|float|object|array|url|stringArray)\(forKey:\s*([A-Za-z_][\w.]*)\)')
CONST = re.compile(r'\b(?:static\s+)?let\s+([A-Za-z_]\w*)\s*(?::\s*String\s*)?=\s*"([A-Za-z_][\w.-]*)"')
APPSTORAGE = re.compile(r'@AppStorage\(\s*"([A-Za-z_][\w.]*)"[^)]*\)\s*(?:private\s+|public\s+|fileprivate\s+)?var\s+\w+\s*(?::\s*([\w.?]+))?\s*(?:=\s*([^\n]+))?')
ENV = re.compile(r'environment\[\s*"([A-Za-z_][\w]*)"\s*\]|getenv\(\s*"([A-Za-z_]\w*)"')
OBJC = re.compile(r'\b(bool|string|integer|double|float|object|array)ForKey:\s*@"([A-Za-z_][\w.]*)"')
ASSIGN = re.compile(r'\b(?:let|var)\s+([a-z_]\w*)\s*(?::[^=]+)?=\s*[^\n]*forKey:\s*"([A-Za-z_][\w.]*)"')
# examples in tests, scripts and docs: ["-openDetail", "workout"] or `-openDetail workout`
PAIR_ARRAY = re.compile(r'"-([A-Za-z_]\w*)"\s*,\s*"([^"\s]{1,40})"')
PAIR_TEXT = re.compile(r'(?<![\w-])-([a-z][A-Za-z0-9_]{2,})\s+(YES|NO|[A-Za-z0-9_.:-]{1,30})\b')
LAUNCH_ARRAY = re.compile(r'launchArguments\s*(?:\+?=|\.append\(contentsOf:)\s*\[([^\]]+)\]')
IDENT = re.compile(r'accessibilityIdentifier\(\s*"([^"\\]+)"\s*\)')
OPENERS = re.compile(r'^(open|show|goto|go|route|tab|screen|detail|start|launch|present)', re.I)
FAKES = re.compile(r'^(fake|mock|stub|demo|reset|seed|ui[Tt]est|skip)', re.I)


@dataclass
class LaunchKey:
    name: str
    kind: str                  # bool, string, integer, … or "flag" for arguments.contains
    files: list[str] = field(default_factory=list)
    doc: str = ""
    enum: str | None = None
    values: list[str] = field(default_factory=list)
    examples: list[str] = field(default_factory=list)   # values seen in tests, scripts and docs
    traced: bool = False                                  # seen read at runtime by `--trace`

    @property
    def role(self) -> str:
        if OPENERS.match(self.name):
            return "opens"
        if FAKES.match(self.name):
            return "data"
        return "other"

    def to_json(self) -> dict:
        return {"name": self.name, "kind": self.kind, "role": self.role, "values": self.values, "enum": self.enum,
                "examples": self.examples, "traced": self.traced,
                "doc": self.doc, "files": self.files[:4]}


def _doc_above(lines: list[str], i: int) -> str:
    out = []
    j = i - 1
    while j >= 0 and lines[j].strip().startswith("///"):
        out.insert(0, lines[j].strip()[3:].strip())
        j -= 1
    m = re.search(r"//\s*(.+)$", lines[i])
    if not out and m and "forKey" not in m.group(1):
        out.append(m.group(1))
    return " ".join(out)[:240]


def _body(text: str, start: int) -> str:
    """The text from `start` (just after an opening brace) to its matching closing brace."""
    depth, k = 1, start
    while k < len(text) and depth:
        depth += {"{": 1, "}": -1}.get(text[k], 0)
        k += 1
    return text[start:k]


def _enum_cases(sources: dict[str, str]) -> dict[str, dict[str, list[str]]]:
    """Every String enum's cases, by name then by file (several files may declare an enum of the same name)."""
    enums: dict[str, dict[str, list[str]]] = defaultdict(dict)
    for path, text in sources.items():
        for m in ENUM.finditer(text):
            # the enum's own body: up to its matching brace
            body = _body(text, m.end())
            # only top-level cases (depth 0 inside the body)
            flat, d = [], 0
            for ch in body:
                d += {"{": 1, "}": -1}.get(ch, 0)
                flat.append(ch if d == 0 or ch in "{}" else " " if ch != "\n" else "\n")
            values = []
            for cm in CASE.finditer("".join(flat)):
                for part in cm.group(1).split(","):
                    part = part.split("//")[0].strip()
                    if not part:
                        continue
                    nm = re.match(r'`?([A-Za-z_][A-Za-z0-9_]*)`?\s*(?:=\s*"([^"]*)")?', part)
                    if nm:
                        values.append(nm.group(2) or nm.group(1))
            if values:
                enums[m.group(1)][path] = values
    return enums


def _resolve(enums: dict, name: str | None, path: str) -> list[str] | None:
    """An enum's cases: the one in the same file, else the only one of that name, else unknown (ambiguous)."""
    if not name or name not in enums:
        return None
    by_file = enums[name]
    if path in by_file:
        return by_file[path]
    if len(by_file) == 1:
        return next(iter(by_file.values()))
    same_dir = [v for f, v in by_file.items() if Path(f).parent == Path(path).parent]
    return same_dir[0] if len(same_dir) == 1 else None


def _harder_keys(sources: dict[str, str], enums: dict, keys: dict[str, LaunchKey]) -> None:
    """Keys hidden behind constants, property wrappers, the environment, Objective-C, or a variable read later."""
    consts: dict[str, set[str]] = defaultdict(set)
    for text in sources.values():
        for m in CONST.finditer(text):
            consts[m.group(1)].add(m.group(2))
    raw_cases = {(enum, v) for enum, by_file in enums.items() for vals in by_file.values() for v in vals}

    def add(name, kind, path, i, lines, how):
        k = keys.setdefault(name, LaunchKey(name, kind))
        k.files.append(f"{path}:{i + 1}")
        k.doc = k.doc or _doc_above(lines, i)
        if how and how not in k.doc:
            k.doc = (k.doc + f" ({how})").strip()
        return k

    for path, text in sources.items():
        lines = text.splitlines()
        for i, line in enumerate(lines):
            for m in KEY_REF.finditer(line):
                ref = m.group(2)
                parts = ref.replace(".rawValue", "").split(".")
                names = consts.get(parts[-1], set())
                if not names and len(parts) >= 2 and (parts[-2], parts[-1]) in raw_cases:
                    names = {parts[-1]}           # LaunchKey.openTab.rawValue with `case openTab`
                if len(names) == 1:
                    add(next(iter(names)), m.group(1), path, i, lines, f"key held in `{ref}`")
            for m in APPSTORAGE.finditer(line):
                typ = (m.group(2) or "").rstrip("?")
                kind = {"Bool": "bool", "Int": "integer", "Double": "double", "String": "string"}.get(typ, "string")
                k = add(m.group(1), kind, path, i, lines, "@AppStorage: a launch argument sets it too")
                vals = _resolve(enums, typ.split(".")[-1], path) if typ else None
                if vals and not k.values:
                    k.enum, k.values = typ, vals
            for m in ENV.finditer(line):
                add(m.group(1) or m.group(2), "env", path, i, lines, "environment variable: scene `env:`")
            for m in OBJC.finditer(line):
                add(m.group(2), m.group(1), path, i, lines, "Objective-C")
            # a value kept in a variable and used further down: switch v { case "a" }, Enum(rawValue: v), v == "a"
            for m in ASSIGN.finditer(line):
                var, name = m.group(1), m.group(2)
                k = keys.get(name)
                if not k or k.values:
                    continue
                window = "\n".join(lines[i + 1:i + 40])
                sw = re.search(r'switch\s+' + var + r'\b[^{]*\{', window)
                lits = re.findall(r'case\s+"([\w.-]+)"', _body(window, sw.end())) if sw else []
                lits += re.findall(r'\b' + var + r'\s*==\s*"([\w.-]+)"', window)
                e = re.search(r'([A-Z]\w*)\(rawValue:\s*' + var + r'\b', window)
                vals = _resolve(enums, e.group(1), path) if e else None
                if vals:
                    k.enum, k.values = e.group(1), vals
                elif lits:
                    k.values = sorted(set(lits))


def mine_examples(root: Path, keys: dict[str, LaunchKey]) -> list[dict]:
    """Values and working combinations from where people already launch the app: UI tests' launchArguments, doc
    comments, scripts and docs. Returns the UI tests' argument lists (each one is a combination known to work)."""
    combos = []
    files = [f for pat in ("**/*.swift", "**/*.sh", "**/*.md", "**/*.yml", "**/*.py") for f in root.rglob(pat)
             if not any(p in ("build", ".build", "node_modules", ".lens") for p in f.parts)]
    for f in files[:4000]:
        try:
            text = f.read_text(errors="ignore")
        except OSError:
            continue
        rel = str(f.relative_to(root))
        for m in PAIR_ARRAY.finditer(text):
            _example(keys, m.group(1), m.group(2), rel)
        for m in PAIR_TEXT.finditer(text):
            _example(keys, m.group(1), m.group(2), rel)
        if f.suffix == ".swift":
            for m in LAUNCH_ARRAY.finditer(text):
                args = re.findall(r'"([^"]+)"', m.group(1))
                if args and any(a.startswith("-") for a in args):
                    test = re.findall(r'func\s+(test\w*)', text[:m.start()])
                    combos.append({"args": args, "from": f"{rel}" + (f" {test[-1]}" if test else "")})
    seen, unique = set(), []
    for c in combos:
        t = tuple(c["args"])
        if t not in seen:
            seen.add(t)
            unique.append(c)
    return unique


def _example(keys: dict[str, LaunchKey], name: str, value: str, where: str) -> None:
    k = keys.get(name)
    if not k or value.startswith("-"):
        return
    k.examples = getattr(k, "examples", [])
    if value not in k.examples and len(k.examples) < 8:
        k.examples.append(value)
    if k.kind in ("string", "unknown") and not k.enum and value not in k.values and not re.fullmatch(r"[\d.]+", value):
        k.values.append(value)


def scan_source(root: Path, exclude: tuple[str, ...] = ("Tests", "UITests", ".build", "build", "Pods")) -> dict:
    sources = {}
    for f in root.rglob("*.swift"):
        if any(part in exclude or part.endswith("Tests") for part in f.relative_to(root).parts):
            continue
        try:
            sources[str(f.relative_to(root))] = f.read_text(errors="ignore")
        except OSError:
            continue
    enums = _enum_cases(sources)
    keys: dict[str, LaunchKey] = {}
    idents: dict[str, list[str]] = defaultdict(list)
    for path, text in sources.items():
        lines = text.splitlines()
        for i, line in enumerate(lines):
            for m in KEY.finditer(line):
                if "UserDefaults" not in line and "defaults" not in line.lower():
                    continue   # forKey on something else (a cache, a dictionary)
                k = keys.setdefault(m.group(2), LaunchKey(m.group(2), m.group(1)))
                k.files.append(f"{path}:{i + 1}")
                k.doc = k.doc or _doc_above(lines, i)
                e = TO_ENUM.search(line[m.end():])
                if e:
                    name = e.group(1) or e.group(2)
                    vals = _resolve(enums, name, path)
                    if vals:
                        k.enum, k.values = name, vals
            for m in ARG.finditer(line):
                name = m.group(1).lstrip("-")
                k = keys.setdefault(name, LaunchKey(name, "flag"))
                k.files.append(f"{path}:{i + 1}")
                k.doc = k.doc or _doc_above(lines, i)
            for m in IDENT.finditer(line):
                if "\\(" not in m.group(1):
                    idents[m.group(1)].append(f"{path}:{i + 1}")
    _harder_keys(sources, enums, keys)
    # a key passed through a helper (`scenario(defaults.string(forKey: "fakeHealth"))`): follow it to the helper
    for k in keys.values():
        if k.values or k.kind != "string":
            continue
        for loc in k.files[:2]:
            path, ln = loc.rsplit(":", 1)
            line = sources[path].splitlines()[int(ln) - 1]
            call = re.search(r'([a-z][A-Za-z0-9_]*)\(\s*\w*\.?\w*\.?string\(forKey:\s*"' + re.escape(k.name), line)
            if not call:
                continue
            fn = re.search(r'func\s+' + call.group(1) + r'\s*\([^)]*\)[^{]*\{', sources[path])
            if not fn:
                continue
            body = _body(sources[path], fn.end())
            e = TO_ENUM.search(body) or re.search(r'([A-Z][A-Za-z0-9_]*(?:\.[A-Z][A-Za-z0-9_]*)*)\(rawValue:', body)
            name = e and (e.group(1) or (e.group(2) if e.lastindex and e.lastindex > 1 else None))
            name = name and name.split(".")[-1]
            lits = re.findall(r'==\s*"([A-Za-z0-9_-]+)"', body)
            vals = _resolve(enums, name, path)
            if vals:
                k.enum, k.values = name, vals + [v for v in lits if v not in vals]
            elif lits:
                k.values = lits
            if k.values:
                break
    # a key read in one place and used in a `switch` over string literals: take those literals as its values
    for k in keys.values():
        if k.kind == "string" and not k.values:
            for loc in k.files[:2]:
                path, ln = loc.rsplit(":", 1)
                window = "\n".join(sources[path].splitlines()[int(ln) - 1:int(ln) + 12])
                lits = re.findall(r'case\s+"([A-Za-z0-9_-]+)"', window)
                if lits:
                    k.values = sorted(set(lits))
    top = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=root, capture_output=True, text=True)
    project = Path(top.stdout.strip()) if top.returncode == 0 else root
    combos = mine_examples(project, keys)
    return {"combos": combos, "keys": sorted(keys.values(), key=lambda k: (k.role != "opens", k.name)),
            "identifiers": dict(sorted(idents.items())), "url_schemes": _schemes_from_plists(root)}


def _schemes_from_plists(root: Path) -> list[str]:
    out = set()
    for p in list(root.rglob("Info.plist"))[:50]:
        if "build" in p.parts or ".app" in str(p):
            continue
        try:
            d = plistlib.loads(p.read_bytes())
        except Exception:
            continue
        for t in d.get("CFBundleURLTypes", []) or []:
            out.update(t.get("CFBundleURLSchemes", []) or [])
    for p in list(root.rglob("project.yml"))[:3]:   # XcodeGen
        out.update(re.findall(r"CFBundleURLSchemes:\s*\[([^\]]+)\]", p.read_text(errors="ignore")))
    return sorted(s.strip().strip("'\"") for s in out if s.strip())


def scan_binary(app: Path) -> dict:
    """What a built .app gives away without its source."""
    info = plistlib.loads((app / "Info.plist").read_bytes())
    schemes = sorted({s for t in info.get("CFBundleURLTypes", []) or [] for s in t.get("CFBundleURLSchemes", [])})
    exe = app / info.get("CFBundleExecutable", app.stem)
    strings = subprocess.run(["strings", "-n", "6", str(exe)], capture_output=True, text=True).stdout.splitlines()
    idents = sorted({s for s in strings if re.fullmatch(r"[a-z][a-zA-Z0-9]*(\.[a-zA-Z0-9]+)+", s) and len(s) < 60})
    candidates = sorted({s for s in strings if re.fullmatch(r"(open|show|fake|mock|reset)[A-Z][A-Za-z]+", s)})
    keys = [LaunchKey(s, "unknown", doc="found in the binary's strings; kind and values unknown") for s in candidates]
    return {"keys": keys, "identifiers": {i: [] for i in idents}, "url_schemes": schemes,
            "bundle": info.get("CFBundleIdentifier"),
            "note": "Swift keeps strings of 15 bytes or less inside its code: short launch keys are missing here."}


APPLE_KEYS = re.compile(r'^(NS|Apple|AK|UI|_UI|com\.apple|WebKit|MSV|CA|AV|PK|kCF|SB|MP|BK|TI|SiriTTS|INNext|'
                        r'IN|HK|GEO|MK|CL|WK|SwiftUI|AppleLanguages|AppleLocale|PreferredLanguages|'
                        r'DYLD_|CFFIXED|OS_|LIBDISPATCH|MallocNanoZone|SIMULATOR_|CFLOG|XPC_|__|TMPDIR|HOME|'
                        r'IPHONE_|DYMTL|MTL_|METAL_|OBJC_|SQLITE|RB|CG|CI|CK|BS|FBS|NW|GC|AX|Accessibility)')


def trace(sim, bundle: str, launches: list[list[str]], settle: float, log) -> dict[str, dict]:
    """Runs the app with lens-trace.dylib once per argument list and returns what it read:
    {key: {"kinds": {...}, "own": bool, "callers": [...]}}. Keys Apple's frameworks read are left out."""
    import time
    from .device.simulator import trace_dylib
    lib = trace_dylib()
    try:
        out = sim.container(bundle) / "tmp" / "lens-trace.tsv"
    except Exception:
        out = None
    if out and out.exists():
        out.unlink()
    for args in launches:
        log(f"tracing {' '.join(args) or '(no arguments)'}")
        sim.launch(bundle, args, env={"DYLD_INSERT_LIBRARIES": str(lib)})
        time.sleep(settle)
    sim.terminate(bundle)
    out = sim.container(bundle) / "tmp" / "lens-trace.tsv"
    if not out.exists():
        raise RuntimeError("the tracer wrote nothing: the app may block DYLD_INSERT_LIBRARIES (hardened runtime)")
    read: dict[str, dict] = {}
    for line in out.read_text(errors="ignore").splitlines():
        parts = line.split("\t")
        if len(parts) != 4:
            continue
        kind, key, where, caller = parts
        if kind == "arguments":
            key = "(reads the argument list)"
        elif where != "own" and (kind == "env" or APPLE_KEYS.match(key) or not re.fullmatch(r"[a-z][\w.]*", key)):
            continue   # Apple's frameworks reading their own switches; an app key is camelCase or dotted
        r = read.setdefault(key, {"kinds": set(), "own": False, "callers": []})
        r["kinds"].add(kind)
        r["own"] = r["own"] or where == "own"
        if where == "own" and caller not in r["callers"] and len(r["callers"]) < 4:
            r["callers"].append(_demangle(caller))
    return read


def _demangle(sym: str) -> str:
    if not sym.startswith(("$s", "_$s")):
        return sym
    p = subprocess.run(["xcrun", "swift-demangle", "--simplified", "--compact", sym], capture_output=True, text=True)
    return (p.stdout.strip() or sym)[:140]


def merge_trace(found: dict, read: dict[str, dict]) -> list[str]:
    """Adds keys only the trace saw; marks those both saw. Returns the names the source scan missed."""
    by_name = {k.name: k for k in found["keys"]}
    missed = []
    for key, r in read.items():
        if key.startswith("("):
            continue
        kind = next(iter(sorted(r["kinds"] - {"object"})), "object")
        if key in by_name:
            by_name[key].traced = True
            continue
        if not r["own"]:
            # read by a framework on the app's behalf: @AppStorage, SceneStorage, a package; worth listing
            how = "read by a framework for the app (@AppStorage or a package?)"
        else:
            how = "read by " + (r["callers"][0] if r["callers"] else "the app")
        k = LaunchKey(key, kind if kind != "env" else "env", doc=f"found by the trace: {how}")
        k.traced = True
        found["keys"].append(k)
        missed.append(key)
    return missed


def draft_scenes(found: dict) -> tuple[dict, list[str]]:
    """Scenes from the opener keys: one per value of an enum-valued opener, one per bool opener."""
    scenes, data_args = {}, []
    for k in found["keys"]:
        if k.role == "data" and (k.values or k.kind == "bool"):
            data_args.append(f"-{k.name} {k.values[0] if k.values else 'YES'}"
                             + (f"  (also: {', '.join(k.values[1:])})" if len(k.values) > 1 else ""))
        if k.role != "opens":
            continue
        if k.values:
            for v in k.values:
                scenes[f"{_short(k.name)}-{v}"] = {"args": [f"-{k.name}", v], "from": k.name}
        elif k.kind in ("bool", "flag"):
            own = [f"-{k.name}", "YES"] if k.kind == "bool" else [f"-{k.name}"]
            # a UI test that uses this key shows what it needs with it (-openWorkoutMap YES with -openDetail workout)
            combo = next((c for c in found.get("combos", []) if f"-{k.name}" in c["args"]), None)
            if combo:
                scenes[_short(k.name)] = {"args": _openers_only(combo["args"], found), "from": f"{k.name}, as in {combo['from']}"}
            else:
                scenes[_short(k.name)] = {"args": own, "from": k.name,
                                          "needs": "may need another scene's args to reach its parent"}
    return scenes, data_args


def _openers_only(args: list[str], found: dict) -> list[str]:
    """A combination's arguments without the data ones (those belong in app.base_args)."""
    roles = {k.name: k.role for k in found["keys"]}
    out, i = [], 0
    while i < len(args):
        a = args[i]
        takes_value = i + 1 < len(args) and not args[i + 1].startswith("-")
        if a.startswith("-") and roles.get(a[1:]) == "data":
            i += 2 if takes_value else 1
            continue
        out.append(a)
        if takes_value:
            out.append(args[i + 1])
            i += 1
        i += 1
    return out


def _short(name: str) -> str:
    s = OPENERS.sub("", name) or name
    return re.sub(r"(?<!^)([A-Z])", r"-\1", s).lower().strip("-")


def pick_ready(trees: dict[str, set[str]], idents_known: set[str]) -> dict[str, str | None]:
    """For each scene, the identifier that appears in it and in the fewest other scenes (screen/detail names first)."""
    count = defaultdict(int)
    for ids in trees.values():
        for i in ids:
            count[i] += 1
    out = {}
    for scene, ids in trees.items():
        cands = sorted(ids, key=lambda i: (count[i], not re.search(r"\.(screen|detail|view|page)$", i),
                                           i not in idents_known, len(i)))
        out[scene] = cands[0] if cands and count[cands[0]] < len(trees) else None
    return out


def to_yaml(scenes: dict, data_args: list[str], found: dict) -> str:
    import yaml
    out = {"scenes": {}}
    for name, s in scenes.items():
        entry = {"args": s["args"]}
        if s.get("ready"):
            entry["ready"] = s["ready"]
        note = []
        if s.get("needs"):
            note.append(s["needs"])
        if s.get("probe"):
            note.append(s["probe"])
        if note:
            entry["note"] = "; ".join(note)
        out["scenes"][name] = entry
    head = ["# Drafted by `lens discover`: review before copying into lens.yml.",
            "# Launch keys found (role: opens = goes to a screen, data = fakes or resets data):"]
    for k in found["keys"]:
        vals = f" = {'|'.join(k.values)}" if k.values else ""
        ex = f" e.g. {', '.join(k.examples[:3])}" if k.examples and not k.values else ""
        head.append(f"#   -{k.name} ({k.kind}, {k.role}){vals}{ex}" + (f"  — {k.doc[:90]}" if k.doc else ""))
    if found.get("combos"):
        head.append(f"# {len(found['combos'])} working combinations found in UI tests (`lens discover --json` lists them)")
    if data_args:
        head.append(f"# Candidates for app.base_args: {', '.join(data_args)}")
    if found.get("url_schemes"):
        head.append(f"# URL schemes (scenes can use `url: <scheme>://…`): {', '.join(found['url_schemes'])}")
    return "\n".join(head) + "\n" + yaml.safe_dump(out, sort_keys=False, allow_unicode=True, width=120)
