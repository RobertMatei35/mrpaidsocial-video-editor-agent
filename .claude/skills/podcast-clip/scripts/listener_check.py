#!/usr/bin/env python3
"""Is the person in a borrowed listening shot silent? Measures how much their lips open and close.

  python listener_check.py <project> <seg> <t0> <t1> [--src x0 y0 x1 y1] [--max 11]
  python listener_check.py <project> <seg> <t0> <t1> --scan LEN [--src …]   rate every LEN-s window (finding a cutaway)

A cutaway of the listener (a plan insert `from: {seg, t}`, a shot's `panels[].from`) must show
someone listening, never talking: a mouth moving over the other person's voice reads as broken lip
sync. Frame-to-frame change is no measure (pursed lips, a nod or a head lifting from notes all
change the mouth area), so this measures the OPENING:

1. YuNet finds the largest face in each frame (25 fps) and its eyes, nose and mouth corners.
2. The window's median landmark shape is the person's own template; every frame is aligned to it,
   and a frame whose pose departs from it (looking down, turning away) is left out.
3. In the aligned face, a vertical profile through the middle of the mouth finds the dark valley
   between the lips. An open mouth shows the dark inside of the mouth; closed lips, even pressed
   or pursed, show only a seam. Opening = how much darker the valley is than the lips (percent).
4. score = p90 - p10 of the opening over the judged frames: how far the lips open and close.
   (The valley's width was tried first: pressed lips widen the seam and scored like talking.)

Measured on one episode (2026-12): four listening shots 4.3-7.2 (one with pursed, pressing lips),
the listener talking 15.5-22, the speaker talking 39.5. Two talking-listener samples only: retune
`listener_mouth_max` when a new case disagrees with the eye. A face under `min_face_px` wide in the source, or too few judged frames,
gives score None: that window is not cleared, look at its frames.
"""
import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

os.environ.setdefault("OPENCV_LOG_LEVEL", "ERROR")
import cv2  # noqa: E402
import numpy as np  # noqa: E402

FPS = 25
CANON = np.float32([[38, 40], [90, 40], [64, 66], [44, 92], [84, 92]])  # r eye, l eye, nose, r/l mouth in 128x128
UP = 2                 # measure at 256 px per face
POSE_TOL = 1.5         # template px: a frame whose landmarks miss the template by more is not judged
MIN_JUDGED = 0.6       # share of frames that must be judged
MAX_DEFAULT = 11.0     # between listening (<= 7.2) and the listener talking (>= 15.5)


def yunet_model():
    if os.environ.get("YUNET_MODEL"):
        return os.environ["YUNET_MODEL"]
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~/.cache")
    return os.path.join(base, "opencv-models", "face_detection_yunet_2023mar.onnx")


def source_size(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                          "stream=width,height", "-of", "csv=p=0", str(path)], capture_output=True, text=True).stdout
    w, h = out.strip().split(",")[:2]
    return int(w), int(h)


def frames(path, t0, t1, src, width=720):
    """BGR frames of [t0, t1) cropped to src (fractions of the source), and the crop's px scale."""
    sw, sh = source_size(path)
    x0, y0, x1, y1 = src
    cw, ch = int(round((x1 - x0) * sw)) // 2 * 2, int(round((y1 - y0) * sh)) // 2 * 2
    W = min(width, cw) // 2 * 2
    H = int(round(ch * W / cw)) // 2 * 2
    vf = f"crop={cw}:{ch}:{int(x0 * sw)}:{int(y0 * sh)},fps={FPS},scale={W}:{H}"
    p = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-ss", f"{t0:.3f}", "-to", f"{t1:.3f}", "-i", str(path),
                        "-an", "-vf", vf, "-f", "rawvideo", "-pix_fmt", "bgr24", "-"], capture_output=True)
    n = len(p.stdout) // (W * H * 3)
    return np.frombuffer(p.stdout[:n * W * H * 3], np.uint8).reshape(n, H, W, 3), cw / W


def _align(pts, dst):
    m, _ = cv2.estimateAffinePartial2D(pts, dst)
    if m is None:
        return None, np.inf
    q = pts @ m[:, :2].T + m[:, 2]
    return m, float(np.linalg.norm(q - dst, axis=1).mean())


def lip_opening(grey, tpl):
    """How much darker the valley between the lips is than the lips, in percent, or None."""
    (rx, ry), (lx, ly) = tpl[3] * UP, tpl[4] * UP
    cx, my, mw = (rx + lx) / 2, (ry + ly) / 2, abs(lx - rx)
    y0, x0, x1 = int(my - 24), int(cx - 0.25 * mw), int(cx + 0.25 * mw)
    if y0 < 0 or x0 < 0 or x1 > grey.shape[1] or my + 32 > grey.shape[0]:
        return None
    prof = grey[y0:int(my + 32), x0:x1].mean(axis=1)
    v = int(np.argmin(prof[12:48])) + 12
    ref = min(prof[max(0, v - 14):v].max(), prof[v + 1:v + 20].max())
    return 100.0 * float(ref - prof[v]) / max(float(ref), 1.0)


def per_frame(path, t0, t1, src=(0, 0, 1, 1), min_face_px=180):
    """(info, [(t, opening or None)]): info has frames, face_px and, when nothing is judgeable, why."""
    model = yunet_model()
    if not os.path.exists(model):
        raise SystemExit(f"YuNet model not found: {model} (set YUNET_MODEL)")
    imgs, k = frames(path, t0, t1, src)
    info = {"frames": len(imgs), "face_px": 0}
    if not len(imgs):
        return {**info, "why": "no frames decoded"}, []
    H, W = imgs.shape[1:3]
    det = cv2.FaceDetectorYN.create(model, "", (W, H), 0.6, 0.3, 5000)
    found = []
    for i, img in enumerate(imgs):
        _, faces = det.detect(img)
        if faces is not None and len(faces):
            f = max(faces, key=lambda r: r[2] * r[3])
            found.append((i, img, np.float32(f[4:14]).reshape(5, 2), f[2] * k))
    info["face_px"] = round(float(np.median([w for *_, w in found]))) if found else 0
    if len(found) < MIN_JUDGED * len(imgs):
        return {**info, "why": f"a face in only {len(found)}/{len(imgs)} frames"}, []
    if info["face_px"] < min_face_px:
        return {**info, "why": f"face {info['face_px']} px wide in the source, under {min_face_px}: too small to judge"}, []
    shapes = []
    for _, _, pts, _ in found:
        m, _ = _align(pts, CANON)
        if m is not None:
            shapes.append(pts @ m[:, :2].T + m[:, 2])
    tpl = np.median(np.stack(shapes), axis=0).astype(np.float32)
    out = {i: None for i in range(len(imgs))}
    for i, img, pts, _ in found:
        m, err = _align(pts, tpl * UP)
        if m is None or err / UP > POSE_TOL:
            continue
        grey = cv2.cvtColor(cv2.warpAffine(img, m, (128 * UP, 128 * UP), flags=cv2.INTER_CUBIC), cv2.COLOR_BGR2GRAY)
        out[i] = lip_opening(grey.astype(np.float32), tpl)
    return info, [(round(t0 + i / FPS, 3), v) for i, v in sorted(out.items())]


def summarize(info, rows):
    """measure()'s result for a list of per-frame rows."""
    vals = [v for _, v in rows if v is not None]
    res = {"frames": len(rows) or info["frames"], "judged": len(vals), "face_px": info["face_px"], "score": None}
    if info.get("why"):
        return {**res, "why": info["why"]}
    if len(vals) < max(10, MIN_JUDGED * len(rows)):
        return {**res, "why": f"only {len(vals)}/{len(rows)} frames face the camera steadily enough to judge"}
    p10, p90 = np.percentile(vals, 10), np.percentile(vals, 90)
    return {**res, "open_p10": round(float(p10), 1), "open_p90": round(float(p90), 1), "score": round(float(p90 - p10), 1)}


def measure(path, t0, t1, src=(0, 0, 1, 1), min_face_px=180):
    """{score, frames, judged, face_px, open_p10, open_p90[, why]}; score None = not judgeable."""
    return summarize(*per_frame(path, t0, t1, src, min_face_px))


def scan(path, t0, t1, length, src=(0, 0, 1, 1), step=0.25, limit=MAX_DEFAULT):
    """Every window of `length` source seconds inside [t0, t1], step apart: [(start, result)]."""
    info, rows = per_frame(path, t0, t1, src)
    out, s = [], t0
    while s + length <= t1 + 1e-6:
        r = summarize(info, [(t, v) for t, v in rows if s <= t < s + length])
        r["verdict"] = verdict(r, limit)
        out.append((round(s, 2), r))
        s += step
    return out


def verdict(r, limit):
    """'silent' | 'talking' | 'unclear' for a measure() result."""
    if r["score"] is None:
        return "unclear"
    return "talking" if r["score"] > limit else "silent"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("project"); ap.add_argument("seg"); ap.add_argument("t0", type=float); ap.add_argument("t1", type=float)
    ap.add_argument("--src", type=float, nargs=4, default=(0, 0, 1, 1), help="crop of the source, fractions")
    ap.add_argument("--max", type=float, default=MAX_DEFAULT, help="talking above this score (the style's broll.listener_mouth_max)")
    ap.add_argument("--scan", type=float, metavar="LEN", help="rate every LEN-second window inside t0-t1 instead")
    a = ap.parse_args()
    if a.scan:
        for s, r in scan(Path(a.project) / "source" / a.seg, a.t0, a.t1, a.scan, a.src, limit=a.max):
            print(f"{s:8.2f}-{s + a.scan:.2f}  {r['verdict']:8s} score {r['score']}  {r.get('why', '')}")
        return
    r = measure(Path(a.project) / "source" / a.seg, a.t0, a.t1, a.src)
    r["verdict"] = verdict(r, a.max)
    print(json.dumps(r))
    sys.exit(0 if r["verdict"] == "silent" else 1)


if __name__ == "__main__":
    main()
