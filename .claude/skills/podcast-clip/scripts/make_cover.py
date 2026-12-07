#!/usr/bin/env python3
"""Cover image: a frame of the final render inside the cold open (hook title visible) with the
karaoke caption strip replaced from the pre-caption vertical at the same moment.
usage: python make_cover.py <project-dir> <clipNN> t_final out.jpg [strip_y0 strip_y1]"""
import json, subprocess, sys, io
from pathlib import Path
from PIL import Image, ImageFilter
root, clip = Path(sys.argv[1]).resolve(), Path(sys.argv[1]).resolve() / sys.argv[2]
t, out = float(sys.argv[3]), sys.argv[4]
plan = json.loads((clip / "plan.json").read_text(encoding="utf-8"))
m = json.loads((clip / "spec.qa-manifest.json").read_text(encoding="utf-8"))
cuts = sorted((e["src"]["start"], e["src"]["end"]) for e in m["events"] if e["kind"] == "cut")
tv = t
for a, b in cuts:  # final time -> vertical (pre-cut) time
    if tv >= a: tv += b - a
final = root / "renders" / f"{plan['slug']}-{plan.get('version', 'v1')}.mp4"
vert = clip / f"vertical-{plan.get('version', 'v1')}.mp4"
def grab(src, at):
    png = subprocess.run(["ffmpeg", "-v", "error", "-i", str(src), "-ss", f"{at:.4f}", "-frames:v", "1",
                          "-f", "image2pipe", "-c:v", "png", "-"], capture_output=True, check=True).stdout
    return Image.open(io.BytesIO(png)).convert("RGB")
a, b = grab(final, t), grab(vert, tv)
custom = len(sys.argv) > 6
# the caption strip (default: captions centred at y 1450; a split hook puts them at the seam)
y0, y1 = (int(sys.argv[5]), int(sys.argv[6])) if custom else (1340, 1580)
mask = Image.new("L", a.size, 0); mask.paste(255, (0, y0, a.width, y1))
mask = mask.filter(ImageFilter.GaussianBlur(5 if custom else 12))
Image.composite(b, a, mask).save(out, quality=94)
print(out, f"final {t}s = vertical {tv:.3f}s")
