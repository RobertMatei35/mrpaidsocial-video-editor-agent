#!/usr/bin/env python3
"""Labelled frame sheet from a rendered file.  usage: sheet.py video.mp4 out.png t1 t2 ... (seconds)"""
import subprocess, sys
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
vid, out, ts = sys.argv[1], Path(sys.argv[2]), [float(x) for x in sys.argv[3:]]
tiles = []
for i, t in enumerate(ts):
    p = out.with_name(f"_t{i}.png")
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-ss", f"{t:.3f}", "-i", vid, "-frames:v", "1",
                    "-vf", "scale=300:-2", str(p)], check=True)
    im = Image.open(p).convert("RGB"); p.unlink()
    d = ImageDraw.Draw(im); d.rectangle([0, 0, 64, 22], fill=(0, 0, 0)); d.text((4, 4), f"{t:.2f}s", fill=(255, 255, 0))
    tiles.append(im)
cols = min(len(tiles), 8); rows = (len(tiles) + cols - 1) // cols
w, h = tiles[0].size
sheet = Image.new("RGB", (cols * (w + 4), rows * (h + 4)), (40, 40, 40))
for i, im in enumerate(tiles): sheet.paste(im, ((i % cols) * (w + 4), (i // cols) * (h + 4)))
sheet.save(out); print(out)
