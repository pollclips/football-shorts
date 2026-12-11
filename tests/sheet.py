"""Contactblad van een gemaakte story (out/story.json): beelden aan het einde van elk shot + een paar vroege."""
import json
import sys
from pathlib import Path

from PIL import Image

from shorts import broadcast

ROOT = Path(__file__).resolve().parent.parent
d = json.loads((ROOT / "out" / "story.json").read_text())
story, th = d["story"], d["theme"]
_, shots, total, _, _ = broadcast.plan(story, th)
times = [0.05, 1.0, 2.2] + [max(s.t0 + 0.3, s.t1 - 0.25) for s in shots]
paths = broadcast.render(story, str(ROOT / "out" / "sheet"), None, th, frames_at=times)
ims = [Image.open(p).resize((270, 480)) for p in paths]
cols = 5
rows = (len(ims) + cols - 1) // cols
out = Image.new("RGB", (270 * cols, 480 * rows))
for i, im in enumerate(ims):
    out.paste(im, ((i % cols) * 270, (i // cols) * 480))
dst = sys.argv[1] if len(sys.argv) > 1 else "/tmp/sheet.png"
out.save(dst)
print(dst, f"{total:.1f}s", [round(t, 1) for t in times])
