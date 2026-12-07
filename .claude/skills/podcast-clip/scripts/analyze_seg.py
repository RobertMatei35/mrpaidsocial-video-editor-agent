#!/usr/bin/env python3
"""Shot cuts + burned-in lower-third box intervals for a downloaded segment, plus a gridded
frame per shot for choosing crops.
usage: python analyze_seg.py <project-dir> <clipNN> <segNN.mkv> [t0 t1]
Writes <clip>/lowres.gray (cached) and <clip>/shots-grid.png; prints {"shots", "context_boxes"}.
The box detector looks for a bright flat panel in the lower right band (x 60-92 %, y 80-90 %),
where interview shows commonly burn in fact-check / context boxes. Move the patch if a show
puts its graphics elsewhere."""
import json, subprocess, sys
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_clip import probe_video

root = Path(sys.argv[1]).resolve()
clip, seg = root / sys.argv[2], root / "source" / sys.argv[3]
win = [float(x) for x in sys.argv[4:6]] if len(sys.argv) >= 6 else None
fps = float(probe_video(seg)[2])
gray = clip / "lowres.gray"
if not gray.exists():
    with open(gray, "wb") as f:
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", str(seg), "-an", "-vf",
                        f"fps={fps:g},scale=192:108,format=gray", "-f", "rawvideo", "-"], stdout=f, check=True)
a = np.fromfile(gray, np.uint8).reshape(-1, 108, 192).astype(np.float32)
n = len(a)
d = np.abs(np.diff(a, axis=0)).mean(axis=(1, 2))
cuts = [0.0] + [round((i + 1) / fps, 2) for i in np.where(d > 18)[0]] + [round(n / fps, 2)]
shots = [[s, e] for s, e in zip(cuts, cuts[1:]) if e - s > 0.2]
# context box: bright flat panel in the lower band; report with fade margins (threshold 125)
patch = a[:, int(.80 * 108):int(.90 * 108), int(.60 * 192):int(.92 * 192)].mean(axis=(1, 2))
on = patch > 125
boxes, start = [], None
for i, v in enumerate(on):
    if v and start is None: start = i
    if not v and start is not None:
        if i - start > 12: boxes.append([round(start / fps - 0.5, 2), round(i / fps + 0.5, 2)])
        start = None
if start is not None: boxes.append([round(start / fps - 0.5, 2), round(n / fps, 2)])
if win: shots = [s for s in shots if s[1] > win[0] and s[0] < win[1]]
print(json.dumps({"shots": shots, "context_boxes": boxes}))
tiles = []
for i, (s, e) in enumerate(shots):
    t = (max(s, win[0]) + min(e, win[1])) / 2 if win else (s + e) / 2
    p = clip / f"_shot{i:02d}.png"
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-ss", f"{t:.2f}", "-i", str(seg), "-frames:v", "1",
                    "-vf", "scale=480:-2,drawgrid=w=48:h=27:t=1:c=yellow@0.6", str(p)], check=True)
    tiles.append(p)
cols = 3
subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(clip / "_shot%02d.png"), "-vf",
                f"tile={cols}x{(len(tiles) + cols - 1) // cols}:padding=4", str(clip / "shots-grid.png")], check=True)
for p in tiles: p.unlink()
