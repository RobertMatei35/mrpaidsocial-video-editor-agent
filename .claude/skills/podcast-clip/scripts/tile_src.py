#!/usr/bin/env python3
"""Contact sheet of the SOURCE across a clip's spans at 1 fps (find burned-in graphics).
usage: python tile_src.py <project-dir> <clipNN> out.png"""
import subprocess, sys
from pathlib import Path
from PIL import Image, ImageDraw
sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_clip as bc

clip, plan = bc.load_clip(sys.argv[1], sys.argv[2])
pieces, _ = bc.pieces_of(plan)
W, H, COLS = 320, 180, 8
tiles = []
for p in pieces:
    t0, t1 = p["p0"], p["foot_end"]
    raw = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-ss", f"{t0:.2f}", "-to", f"{t1:.2f}", "-i",
                          str(bc.ROOT / "source" / plan["seg"]), "-an", "-vf", f"fps=1,scale={W}:{H}",
                          "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
    for i in range(len(raw) // (W * H * 3)):
        im = Image.frombytes("RGB", (W, H), raw[i * W * H * 3:(i + 1) * W * H * 3])
        ImageDraw.Draw(im).text((4, 4), f"{p['kind'][0]} {t0 + i:.0f}", fill=(255, 255, 0))
        tiles.append(im)
rows = (len(tiles) + COLS - 1) // COLS
sheet = Image.new("RGB", (COLS * W, rows * H), (40, 40, 40))
for k, im in enumerate(tiles):
    sheet.paste(im, ((k % COLS) * W, (k // COLS) * H))
sheet.save(sys.argv[3]); print(sys.argv[3], len(tiles))
