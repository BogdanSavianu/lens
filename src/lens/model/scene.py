"""The scene model: everything the rules look at for one captured screen.

Built from a capture folder (shot.png, tree.json, meta.json, and ocr.json once read). Following UIS-Hunter's "atomic
UI information" (research §4): the elements (type, label, identifier, frame, hierarchy), the text as drawn (OCR), and
the pixels for colour. Coordinates are points, top-left origin, the screen's own size; `scale` turns them to pixels.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from PIL import Image

from . import ocr as ocr_mod
from .ocr import TextBox

Box = tuple[float, float, float, float]

# AX element types that a person reads or touches (containers and the app itself are left out)
TEXT_TYPES = {"StaticText", "Heading", "Button", "Link", "TextField", "SecureTextField", "SearchField", "Cell",
              "MenuItem", "Tab", "RadioButton", "CheckBox", "PopUpButton", "ComboBox", "Switch", "Toggle"}
CONTROL_TYPES = {"Button", "Link", "TextField", "SecureTextField", "SearchField", "Switch", "Toggle", "Slider",
                 "Stepper", "RadioButton", "CheckBox", "PopUpButton", "ComboBox", "MenuItem", "Tab", "Cell",
                 "SegmentedControl", "Picker", "DisclosureTriangle", "Incrementor"}


@dataclass
class Element:
    index: int
    type: str
    label: str
    identifier: str
    value: str
    frame: Box
    enabled: bool
    depth: int
    parent: int | None
    traits: list[str] = field(default_factory=list)

    @property
    def text(self) -> str:
        return " ".join(t for t in (self.label, self.value) if t).strip()

    @property
    def is_control(self) -> bool:
        return self.type in CONTROL_TYPES

    @property
    def reads(self) -> bool:
        return self.type in TEXT_TYPES and bool(self.text)

    def name(self) -> str:
        return self.identifier or (f'"{self.label[:40]}"' if self.label else f"{self.type}#{self.index}")

    def to_json(self) -> dict:
        return {"index": self.index, "type": self.type, "label": self.label, "identifier": self.identifier,
                "value": self.value, "frame": [round(v, 1) for v in self.frame], "enabled": self.enabled,
                "depth": self.depth, "parent": self.parent}


def _numeric(v) -> bool:
    if isinstance(v, (int, float)):
        return True
    try:
        float(str(v))                  # "0.5", "nan", "inf"
        return True
    except (TypeError, ValueError):
        return False


def flatten(nodes: list[dict]) -> list[Element]:
    out: list[Element] = []

    def walk(n: dict, depth: int, parent: int | None) -> None:
        f = n.get("frame") or {}
        kind = str(n.get("type") or n.get("role") or "")
        value = n.get("AXValue")
        # a slider's AXValue is its position as a number (0.5), not what VoiceOver says ("50%"); an adjustable view
        # whose value is text has no position, and the simulator's bridge reports NaN: the route chart read
        # "Pace along the run nan" while VoiceOver says "at 0.0 km" (fitness-app, 2026-12-11)
        if kind == "Slider" and _numeric(value):
            value = None
        e = Element(index=len(out), type=kind,
                    label=str(n.get("AXLabel") or "").strip(), identifier=str(n.get("AXUniqueId") or ""),
                    value=str(value or "").strip() if not isinstance(value, (int, float)) else str(value),
                    frame=(float(f.get("x", 0)), float(f.get("y", 0)), float(f.get("width", 0)),
                           float(f.get("height", 0))),
                    enabled=bool(n.get("enabled", True)), depth=depth, parent=parent,
                    traits=list(n.get("traits") or []) if isinstance(n.get("traits"), list) else [])
        out.append(e)
        for c in n.get("children") or []:
            walk(c, depth + 1, e.index)

    for root in nodes:
        walk(root, 0, None)
    return out


# ---- geometry ----
def area(b: Box) -> float:
    return max(0.0, b[2]) * max(0.0, b[3])


def intersect(a: Box, b: Box) -> Box:
    x0, y0 = max(a[0], b[0]), max(a[1], b[1])
    x1, y1 = min(a[0] + a[2], b[0] + b[2]), min(a[1] + a[3], b[1] + b[3])
    return (x0, y0, max(0.0, x1 - x0), max(0.0, y1 - y0))


def contains(outer: Box, inner: Box, slack: float = 1.0) -> bool:
    return (inner[0] >= outer[0] - slack and inner[1] >= outer[1] - slack
            and inner[0] + inner[2] <= outer[0] + outer[2] + slack
            and inner[1] + inner[3] <= outer[1] + outer[3] + slack)


def norm_text(s: str) -> str:
    return re.sub(r"[^0-9a-z]+", "", s.lower().replace("’", "'"))


@dataclass
class SceneModel:
    id: str
    scene: str
    look: str
    screen: str
    folder: Path
    elements: list[Element]
    size: tuple[float, float]      # the screen in points
    scale: float                   # pixels per point
    pixels: np.ndarray             # H × W × 3, uint8
    texts: list[TextBox]
    meta: dict

    @classmethod
    def load(cls, folder: Path, with_ocr: bool = True) -> "SceneModel":
        meta = json.loads((folder / "meta.json").read_text()) if (folder / "meta.json").exists() else {}
        tree = json.loads((folder / "tree.json").read_text())
        img = Image.open(folder / "shot.png").convert("RGB")
        elements = flatten(tree)
        app = next((e for e in elements if e.type == "Application"), None)
        w_pt = app.frame[2] if app and app.frame[2] > 0 else meta.get("width_pt") or img.width / 3
        scale = img.width / w_pt
        size = (img.width / scale, img.height / scale)
        texts: list[TextBox] = []
        cache = folder / "ocr.json"
        if with_ocr:
            if cache.exists():
                texts = [TextBox(t["text"], t["confidence"], tuple(t["box"])) for t in json.loads(cache.read_text())]
            else:
                texts = ocr_mod.read(folder / "shot.png", scale)
                cache.write_text(json.dumps([t.to_json() for t in texts]))
        return cls(id=meta.get("id", folder.name), scene=meta.get("scene", folder.name), look=meta.get("look", ""),
                   screen=meta.get("screen", ""), folder=folder, elements=elements, size=size, scale=scale,
                   pixels=np.asarray(img), texts=texts, meta=meta)

    # ---- what the rules ask ----
    @property
    def screen_box(self) -> Box:
        return (0.0, 0.0, self.size[0], self.size[1])

    def on_screen(self, b: Box, share: float = 0.5) -> bool:
        """At least `share` of the box is on the screen (scroll content past the edge doesn't count)."""
        return area(b) > 0 and area(intersect(b, self.screen_box)) >= share * area(b)

    def visible(self) -> list[Element]:
        return [e for e in self.elements if e.type not in ("Application", "Window") and e.frame[2] > 0.5
                and e.frame[3] > 0.5 and self.on_screen(e.frame)]

    def crop(self, b: Box, pad: float = 0.0) -> np.ndarray:
        x, y, w, h = b
        s = self.scale
        x0, y0 = max(0, int((x - pad) * s)), max(0, int((y - pad) * s))
        x1 = min(self.pixels.shape[1], int(round((x + w + pad) * s)))
        y1 = min(self.pixels.shape[0], int(round((y + h + pad) * s)))
        return self.pixels[y0:y1, x0:x1]

    def texts_in(self, b: Box, share: float = 0.6) -> list[TextBox]:
        return [t for t in self.texts if area(t.box) > 0 and area(intersect(t.box, b)) >= share * area(t.box)]

    def elements_at(self, b: Box) -> list[Element]:
        cx, cy = b[0] + b[2] / 2, b[1] + b[3] / 2
        return [e for e in self.elements if e.frame[0] <= cx <= e.frame[0] + e.frame[2]
                and e.frame[1] <= cy <= e.frame[1] + e.frame[3]]

    def ancestors(self, e: Element) -> list[Element]:
        out, p = [], e.parent
        while p is not None:
            out.append(self.elements[p])
            p = self.elements[p].parent
        return out
