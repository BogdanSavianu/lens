"""Synthetic capture folders for unit tests: a drawn screen, its element tree and the text 'read' off it, so each
rule can be tested on the exact flaw it exists for (and its absence) without a simulator or OCR."""
import json
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

SCALE = 3


def node(type, frame, label="", identifier="", children=(), value=None):
    x, y, w, h = frame
    n = {"type": type, "AXLabel": label, "AXUniqueId": identifier, "enabled": True,
         "frame": {"x": x, "y": y, "width": w, "height": h}, "children": list(children)}
    if value is not None:
        n["AXValue"] = value
    return n


@pytest.fixture
def capture(tmp_path):
    """capture(children, texts=[(text, box)], fills=[(box, rgb)], bg=rgb, size=(w, h)) -> folder"""
    def make(children, texts=(), fills=(), bg=(255, 255, 255), size=(400, 800), name="scene"):
        folder = tmp_path / name
        folder.mkdir()
        w, h = size
        img = Image.new("RGB", (w * SCALE, h * SCALE), bg)
        d = ImageDraw.Draw(img)
        for (x, y, bw, bh), rgb in fills:
            d.rectangle([x * SCALE, y * SCALE, (x + bw) * SCALE, (y + bh) * SCALE], fill=rgb)
        img.save(folder / "shot.png")
        tree = [node("Application", (0, 0, w, h), "App", children=children)]
        (folder / "tree.json").write_text(json.dumps(tree))
        (folder / "ocr.json").write_text(json.dumps([{"text": t, "confidence": 1.0, "box": list(b)} for t, b in texts]))
        (folder / "meta.json").write_text(json.dumps({"id": name, "scene": name, "look": "light", "screen": "main",
                                                      "status_bar_clean": True}))
        return folder
    return make
