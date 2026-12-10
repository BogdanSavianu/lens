"""Draws numbered boxes on a screenshot: one per finding, coloured by severity (the Set-of-Mark style the AI review
will reuse, research §7)."""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

COLOURS = {"error": (230, 40, 70), "warn": (245, 160, 20), "info": (60, 130, 245)}


def _font(px: int):
    for p in ("/System/Library/Fonts/SFNSRounded.ttf", "/System/Library/Fonts/SFNS.ttf",
              "/System/Library/Fonts/Helvetica.ttc"):
        try:
            return ImageFont.truetype(p, px)
        except OSError:
            continue
    return ImageFont.load_default()


def annotate(shot: Path, scale: float, findings: list, out: Path) -> None:
    img = Image.open(shot).convert("RGB")
    if not findings:
        img.save(out)
        return
    d = ImageDraw.Draw(img, "RGBA")
    w = max(2, round(scale))
    font = _font(max(12, round(11 * scale)))
    for n, f in enumerate(findings, 1):
        if not f.box:
            continue
        x, y, bw, bh = (v * scale for v in f.box)
        c = COLOURS.get(f.severity, (200, 0, 200))
        d.rectangle([x - w, y - w, x + bw + w, y + bh + w], outline=c + (255,), width=w)
        label = str(n)
        tb = d.textbbox((0, 0), label, font=font)
        lw, lh = tb[2] - tb[0] + 2 * w * 2, tb[3] - tb[1] + 2 * w * 2
        lx, ly = x - w, y - w - lh if y - w - lh > 0 else y + bh + w
        d.rectangle([lx, ly, lx + lw, ly + lh], fill=c + (235,))
        d.text((lx + 2 * w - tb[0], ly + 2 * w - tb[1]), label, fill=(255, 255, 255), font=font)
    img.save(out)
