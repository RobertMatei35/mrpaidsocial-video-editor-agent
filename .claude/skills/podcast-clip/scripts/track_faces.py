#!/usr/bin/env python3
"""Face positions through a clip's source span (YuNet, 8 samples/s) -> <clip>/faces.json.
usage: python track_faces.py <project-dir> <clipNN>
Each sample: t (segment seconds), x (face centre, fraction of width), w (face width fraction),
y (face top, fraction of height), h (face height fraction), n (faces found). The largest confident face wins — in a
single-speaker shot that is the person on camera.
Model: YUNET_MODEL, else face_detection_yunet_2023mar.onnx in %LOCALAPPDATA%/opencv-models
(Windows) or ~/.cache/opencv-models (elsewhere). See SETUP in ../SKILL.md."""
import json, os, subprocess, sys
from pathlib import Path
import numpy as np
import cv2

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_clip as bc


def yunet_model():
    if os.environ.get("YUNET_MODEL"):
        return os.environ["YUNET_MODEL"]
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~/.cache")
    return os.path.join(base, "opencv-models", "face_detection_yunet_2023mar.onnx")


clip, plan = bc.load_clip(sys.argv[1], sys.argv[2])
pieces, _ = bc.pieces_of(plan)
t0 = max(0.0, min(p["p0"] for p in pieces) - 0.5)
t1 = max(p["foot_end"] for p in pieces) + 0.5
W, H, RATE = 960, 540, 8
model = yunet_model()
if not os.path.exists(model):
    raise SystemExit(f"YuNet model not found: {model} (set YUNET_MODEL)")
det = cv2.FaceDetectorYN.create(model, "", (W, H), 0.6, 0.3, 5000)
proc = subprocess.Popen(["ffmpeg", "-nostdin", "-v", "error", "-ss", f"{t0:.3f}", "-to", f"{t1:.3f}",
                         "-i", str(bc.ROOT / "source" / plan["seg"]), "-an", "-vf", f"fps={RATE},scale={W}:{H}",
                         "-f", "rawvideo", "-pix_fmt", "bgr24", "-"], stdout=subprocess.PIPE)
out, i = [], 0
while True:
    buf = proc.stdout.read(W * H * 3)
    if len(buf) < W * H * 3:
        break
    frame = np.frombuffer(buf, np.uint8).reshape(H, W, 3)
    _, faces = det.detect(frame)
    t = round(t0 + i / RATE, 3); i += 1
    if faces is None or len(faces) == 0:
        out.append({"t": t, "n": 0}); continue
    f = max(faces, key=lambda r: r[2] * r[3])
    out.append({"t": t, "n": int(len(faces)), "x": round(float(f[0] + f[2] / 2) / W, 4),
                "w": round(float(f[2]) / W, 4), "y": round(float(f[1]) / H, 4),
                "h": round(float(f[3]) / H, 4)})
proc.wait()
(clip / "faces.json").write_text(json.dumps(out), encoding="utf-8")
found = sum(1 for s in out if s["n"])
print(f"{clip.name}: {len(out)} samples {t0:.1f}-{t1:.1f}s, face found in {found} ({100 * found / max(1, len(out)):.0f}%)")
