"""JSON schemas for what Lens prints, so agents can parse it without guessing (`lens schema <name>`)."""

FINDING = {
    "type": "object",
    "required": ["rule", "severity", "message"],
    "properties": {
        "scene": {"type": "string", "description": "the capture's id, <scene>--<look>[--<screen>]"},
        "rule": {"type": "string"},
        "severity": {"enum": ["error", "warn", "info"]},
        "message": {"type": "string"},
        "box": {"type": ["array", "null"], "items": {"type": "number"}, "description": "[x, y, w, h] in points"},
        "elements": {"type": "array", "items": {"type": "string"}},
        "measured": {"type": "object", "description": "the numbers behind the verdict"},
        "hint": {"type": ["string", "null"]},
        "span": {"type": "array", "items": {"type": "number"}, "description": "motion findings: [from, to] in seconds into the recording"},
    },
}

REPORT = {
    "type": "object",
    "required": ["schema", "verdict", "exit_code", "counts", "scenes", "findings", "path"],
    "properties": {
        "schema": {"const": 1},
        "project": {"type": "string"},
        "run": {"type": "string"},
        "path": {"type": "string", "description": "the run folder; each capture is a subfolder"},
        "verdict": {"enum": ["pass", "fail", "cannot-judge"]},
        "exit_code": {"enum": [0, 1, 2]},
        "fail_on": {"enum": ["error", "warn", "info"]},
        "counts": {"type": "object", "properties": {k: {"type": "integer"} for k in ("error", "warn", "info")}},
        "scenes": {"type": "array", "items": {"type": "object", "properties": {
            "id": {"type": "string"}, "ok": {"type": "boolean"}, "error": {"type": "object"},
            "scene": {"type": "string"}, "look": {"type": "string"}, "screen": {"type": "string"},
            "size_pt": {"type": "array"}, "counts": {"type": "object"}, "crashed_rules": {"type": "array"}}}},
        "findings": {"type": "array", "items": FINDING},
        "ignored": {"type": "integer"},
        "crashed_rules": {"type": "array"},
    },
}

CONFIG = {
    "type": "object",
    "required": ["app", "device", "scenes"],
    "properties": {
        "name": {"type": "string"},
        "app": {"type": "object", "required": ["bundle"], "properties": {
            "bundle": {"type": "string"}, "path": {"type": "string"}, "build": {"type": "string"},
            "base_args": {"type": "array", "items": {"type": "string"}},
            "motion_path": {"type": "string"}, "motion_build": {"type": "string"}}},
        "device": {"type": "object", "required": ["simulator"], "properties": {
            "simulator": {"type": "string"},
            "runtime": {"type": "string"},
            "screens": {"oneOf": [{"type": "array", "items": {"type": "string"}},
                                  {"type": "object", "additionalProperties": {"type": "object", "properties": {
                                      "display": {"type": "string"},
                                      "fold": {"enum": ["open", "closed", "partial", "partially-open"]},
                                      "rotate": {"enum": ["none", "portrait", "right", "left", "upside-down"]}}}}]},
            "displays": {"type": "object", "additionalProperties": {"type": "string"}},
            "enter": {"type": "object", "additionalProperties": {"type": "string"}},
            "leave": {"type": "object", "additionalProperties": {"type": "string"}},
            "default_screens": {"type": "array", "items": {"type": "string"}}}},
        "looks": {"type": "object", "additionalProperties": {"type": "object", "properties": {
            "appearance": {"enum": ["light", "dark"]}, "contrast": {"type": "boolean"},
            "content_size": {"type": "string"}, "args": {"type": "array"}}}},
        "scenes": {"type": "object", "additionalProperties": {"type": "object", "properties": {
            "args": {"type": "array"}, "ready": {"type": "string"}, "wait": {"type": "number"}, "still": {"type": "number"},
            "screens": {"type": "array"}, "looks": {"type": "array"}, "files": {"type": "array"},
            "ignore": {"type": "array"}, "rules": {"type": "object"}, "note": {"type": "string"},
            "url": {"type": "string"}, "env": {"type": "object"}, "steps": {"type": "array", "items": {"type": "object"}}}}},
        "rules": {"type": "object"},
        "rule_paths": {"type": "array", "items": {"type": "string"}},
        "ignore": {"type": "array", "items": {"type": "object", "properties": {
            "scene": {"type": "string"}, "look": {"type": "string"}, "rule": {"type": "string"},
            "contains": {"type": "string"}, "inside": {"type": "string", "description": "an identifier whose frame holds the finding"},
            "why": {"type": "string"}}}},
        "fail_on": {"enum": ["error", "warn", "info"]},
        "out": {"type": "string"},
        "motions": {"type": "object", "additionalProperties": {"type": "object", "required": ["regions", "checks"], "properties": {
            "scene": {"type": "string"}, "args": {"type": "array", "items": {"type": "string"}},
            "seconds": {"type": "number"}, "look": {"type": "string"}, "screen": {"type": "string"},
            "phases": {"type": "object", "additionalProperties": {"type": "number"}},
            "scale": {"type": "number"}, "min_frame_rate": {"type": "number"}, "note": {"type": "string"},
            "expect_movement": {"type": "boolean"},
            "phase_log": {"type": "object", "required": ["file", "pattern"], "properties": {
                "file": {"type": "string"}, "pattern": {"type": "string", "description": "a regex with (?P<phase>…)"}}},
            "regions": {"type": "object", "additionalProperties": {"type": "object", "required": ["box"], "properties": {
                "box": {"type": "array", "items": {"type": "number"}, "minItems": 4, "maxItems": 4},
                "colours": {"type": "array", "items": {"type": "string"}}, "within": {"type": "number"}}}},
            "checks": {"type": "object", "additionalProperties": {"type": "object"}},
            "truth": {"type": "object", "required": ["classes"], "properties": {
                "args": {"type": "array", "items": {"type": "string"}},
                "classes": {"type": "object", "additionalProperties": {"type": "string"}},
                "within": {"type": "number"}}}}}},
    },
}

SCHEMAS = {"report": REPORT, "finding": FINDING, "config": CONFIG}
