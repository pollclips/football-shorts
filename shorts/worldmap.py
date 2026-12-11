"""Wereldkaart tekenen (Mercator) met zoom naar een plaats — voor het thema 'In this town'.

Kaartdata: Natural Earth (publiek domein, naturalearthdata.com), land 1:110m en 1:50m + landsgrenzen,
afgerond op 0,01° en samengeperst in assets/world.json.gz. Geen kaarttegels van derden: geen auteursrecht-
of licentieproblemen.
"""
import gzip
import json
import math
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "assets" / "world.json.gz"
SS = 2            # supersampling voor zachte kustlijnen


def merc(lon, lat):
    lat = np.clip(lat, -84.0, 84.0)
    x = lon / 360.0 + 0.5
    y = 0.5 - np.log(np.tan(np.pi / 4 + np.radians(lat) / 2)) / (2 * np.pi)
    return x, y


class _Layer:
    def __init__(self, rings):
        self.xy, self.box = [], []
        for r in rings:
            a = np.asarray(r, dtype=np.float64).reshape(-1, 2) / 100.0
            x, y = merc(a[:, 0], a[:, 1])
            xy = np.stack([x, y], 1)
            self.xy.append(xy)
            self.box.append((x.min(), y.min(), x.max(), y.max()))
        self.box = np.asarray(self.box) if self.box else np.zeros((0, 4))


@lru_cache(maxsize=1)
def layers():
    raw = json.loads(gzip.open(DATA).read())
    return {k: _Layer(v) for k, v in raw.items()}


def render(lon, lat, span_deg, size, ocean, land, line=(255, 255, 255, 90), center=None):
    """Kaart als RGBA-beeld. span_deg = hoeveel lengtegraden de volle breedte toont.
    center = pixelpositie waar (lon, lat) moet komen (standaard het midden)."""
    w, h = size
    cx, cy = center or (w / 2, h / 2)
    k = w / (span_deg / 360.0)                      # pixels per Mercator-eenheid
    mx, my = merc(np.array([lon]), np.array([lat]))
    mx, my = float(mx[0]), float(my[0])
    x0, x1 = mx - cx / k, mx + (w - cx) / k
    y0, y1 = my - cy / k, my + (h - cy) / k
    L = layers()
    lay = L["land110"] if span_deg > 70 else L["land50"]
    W2, H2 = w * SS, h * SS
    mask = Image.new("L", (W2, H2), 0)
    d = ImageDraw.Draw(mask)
    lines = Image.new("L", (W2, H2), 0) if span_deg < 120 else None
    dl = ImageDraw.Draw(lines) if lines is not None else None

    def visible(box, off):
        return (box[:, 2] + off >= x0) & (box[:, 0] + off <= x1) & (box[:, 3] >= y0) & (box[:, 1] <= y1)

    offs = [o for o in (-1.0, 0.0, 1.0) if (x0 < o + 1.0 and x1 > o)]
    for off in offs:
        for i in np.nonzero(visible(lay.box, off))[0]:
            xy = lay.xy[i]
            px = ((xy[:, 0] + off - x0) * k * SS)
            py = ((xy[:, 1] - y0) * k * SS)
            pts = np.stack([px, py], 1).ravel().tolist()
            if len(pts) >= 6:
                d.polygon(pts, fill=255)
                if dl is not None:
                    dl.line(pts + pts[:2], fill=255, width=max(2, SS * 2))
        if dl is not None:
            b = L["borders50"]
            for i in np.nonzero(visible(b.box, off))[0]:
                xy = b.xy[i]
                pts = np.stack([(xy[:, 0] + off - x0) * k * SS, (xy[:, 1] - y0) * k * SS], 1).ravel().tolist()
                if len(pts) >= 4:
                    dl.line(pts, fill=128, width=max(2, SS * 2))
    mask = mask.resize((w, h), Image.BOX)
    img = Image.new("RGBA", (w, h), tuple(ocean) + (255,))
    img.paste(Image.new("RGBA", (w, h), tuple(land) + (255,)), (0, 0), mask)
    # lichte graadlijnen op de oceaan (enkel ver uitgezoomd): geeft 'wereldbol'-gevoel
    if span_deg > 60:
        grid = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        g = ImageDraw.Draw(grid)
        for lo in range(-180, 181, 30):
            for off in offs:
                X = (lo / 360 + 0.5 + off - x0) * k
                if -2 <= X <= w + 2:
                    g.line([(X, 0), (X, h)], fill=(255, 255, 255, 14), width=2)
        for la in range(-60, 61, 30):
            _, Y = merc(np.array([0.0]), np.array([float(la)]))
            Y = (float(Y[0]) - y0) * k
            if 0 <= Y <= h:
                g.line([(0, Y), (w, Y)], fill=(255, 255, 255, 14), width=2)
        img.alpha_composite(grid)
    if lines is not None:
        larr = np.asarray(lines.resize((w, h), Image.BOX), dtype=np.float32)
        col = Image.new("RGBA", (w, h), tuple(line[:3]) + (0,))
        col.putalpha(Image.fromarray((larr * (line[3] / 255.0)).clip(0, 255).astype(np.uint8)))
        img.alpha_composite(col)
    return img


def to_px(lon, lat, view_lon, view_lat, span_deg, size, center=None):
    w, h = size
    cx, cy = center or (w / 2, h / 2)
    k = w / (span_deg / 360.0)
    mx, my = merc(np.array([lon, view_lon]), np.array([lat, view_lat]))
    return cx + (mx[0] - mx[1]) * k, cy + (my[0] - my[1]) * k
