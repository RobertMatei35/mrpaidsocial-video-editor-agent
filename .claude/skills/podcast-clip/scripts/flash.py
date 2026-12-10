#!/usr/bin/env python3
"""The flash join (style hook.join = "flash"): a hard cut from the cold-open hook into the clip under
a white flash with a light leak, and a whoosh into a sub boom under it. Both are made here, locally:
no footage, no API, the same output for the same style.

The picture is an overlay drawn ABOVE the captions (reel-recut overlay layer "top"), frame by frame
(index 0 = the overlay's first frame, nW = round(white_s * fps)):

  0            the hook's last frame, the light leak (glow colour) rising from the bottom
  1 .. nW      solid flash colour; the cut to the body falls in the middle of it
  nW + 1       the flash burning out: flash colour above, a band of light leak at the bottom
  nW + 2       the body, a faint light leak fading at the top edge

The sound starts LEAD_S before the flash (air and a low swell rising), hits on the flash's first
frame (a sub boom whose pitch drops, a thump, a click), washes through the flash and stops just
after it.

  flash.py preview <style ref> <out dir> [--project DIR]   frames sheet + sfx wav, to judge it alone
"""
import hashlib
import json
from pathlib import Path
import subprocess
import sys

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import style as stylelib  # noqa: E402

LEAD_S = 0.22  # the sound rises this long before the flash's first frame
TAIL_S = 0.12  # ... and stops this long after its last solid frame
SR = 48000


def white_frames(st, fps):
    return max(2, int(round(st["hook"]["flash"]["white_s"] * fps)))


def cut_index(st, fps):
    """Overlay frame index of the body's first frame: the middle of the solid flash."""
    return 1 + white_frames(st, fps) // 2


def _field(w, h, seed, cells=(6, 3)):
    """A smooth random field in 0..1, (h, w): the light leak's uneven edge."""
    import cv2
    rng = np.random.default_rng(seed)
    small = rng.random((cells[1], cells[0])).astype(np.float32)
    return cv2.resize(small, (w, h), interpolation=cv2.INTER_CUBIC).clip(0, 1)


def _layer(rgb, a):
    """(h, w) alpha + an RGB colour -> float RGBA layer."""
    out = np.zeros(a.shape + (4,), np.float32)
    out[..., :3] = np.array(rgb, np.float32) / 255
    out[..., 3] = a.clip(0, 1)
    return out


def _over(top, bottom):
    """Porter-Duff 'over' of two float RGBA layers (straight alpha)."""
    at, ab = top[..., 3:], bottom[..., 3:]
    a = at + ab * (1 - at)
    c = (top[..., :3] * at + bottom[..., :3] * ab * (1 - at)) / np.maximum(a, 1e-6)
    return np.concatenate([c, a], -1)


def _leak(st, w, h, y_from, reach, peak, seed, up=True):
    """The light leak as an RGBA layer: strongest at row y_from, fading over `reach` px (upwards when
    up), its edge uneven; with hook.flash.edge, a fringe of that colour at its leading edge."""
    fl = st["hook"]["flash"]
    y = np.arange(h, dtype=np.float32)[:, None]
    d = (y_from - y) if up else (y - y_from)
    wob = _field(w, h, seed)
    u = np.clip(d / (reach * (0.75 + 0.5 * wob)), 0, None)
    a = peak * np.clip(1 - u, 0, 1) ** 1.6
    a = np.where(d < 0, peak, a) if up else np.where(d < 0, 0, a)
    lay = _layer(stylelib.rgb(st, fl["glow"]), a)
    if fl["edge"]:
        ring = 0.85 * np.exp(-((u - 0.82) / 0.07) ** 2) * (u < 1.2)
        lay = _over(_layer(stylelib.rgb(st, fl["edge"]), ring), lay)
    return lay


def frames(st, w, h, fps):
    """The overlay's frames as uint8 RGBA arrays (h, w, 4)."""
    fl = st["hook"]["flash"]
    nw = white_frames(st, fps)
    white = _layer(stylelib.rgb(st, fl["color"]), np.ones((h, w), np.float32))
    out = [_leak(st, w, h, h, 0.42 * h, 0.9, seed=1)]                           # rising over the hook
    out += [white] * nw                                                          # the flash; the cut inside it
    band_top = 0.78 * h
    y = np.arange(h, dtype=np.float32)[:, None] * np.ones((1, w), np.float32)
    soft = 60.0
    keep = np.clip((band_top + soft / 2 - y) / soft, 0, 1)                       # 1 above the band, 0 inside
    burn = _leak(st, w, h, h, (h - band_top) * 2.6, 0.85, seed=2)
    wl = white.copy(); wl[..., 3] = keep
    out.append(_over(wl, burn))                                                  # the flash burning out
    out.append(_leak(st, w, h, 0, 0.07 * h, 0.35, seed=3, up=False))             # a last tint at the top
    return [np.round(f * 255).astype(np.uint8) for f in out]


def render(st, w, h, fps, workdir):
    """The overlay as a qtrle .mov with alpha in workdir/_flash/ (cached on everything it is made
    from). Returns (path, frame count, cut index)."""
    fl = st["hook"]["flash"]
    key = hashlib.md5(json.dumps([fl, stylelib.color(st, fl["glow"]), stylelib.color(st, fl["color"]),
                                  fl["edge"] and stylelib.color(st, fl["edge"]), w, h, str(fps), "v1"]).encode()).hexdigest()[:10]
    out = Path(workdir) / "_flash" / f"flash-{key}.mov"
    fr = frames(st, w, h, fps)
    if not out.exists():
        out.parent.mkdir(parents=True, exist_ok=True)
        enc = subprocess.Popen(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgba",
                                "-s", f"{w}x{h}", "-r", str(fps), "-i", "-", "-c:v", "qtrle", "-pix_fmt", "argb",
                                str(out)], stdin=subprocess.PIPE)
        for f in fr:
            enc.stdin.write(f.tobytes())
        enc.stdin.close()
        if enc.wait():
            raise RuntimeError(f"flash render failed: {out}")
    return out, len(fr), cut_index(st, fps)


def _filt(x, lo=None, hi=None):
    """Brick-wall band filter in the frequency domain (fine for noise sources)."""
    f = np.fft.rfftfreq(len(x), 1 / SR)
    X = np.fft.rfft(x)
    if lo: X[f < lo] = 0
    if hi: X[f > hi] = 0
    return np.fft.irfft(X, len(x))


def sfx(st, fps):
    """The sound, stereo float32 (n, 2) at 48 kHz, peak 1.0. Sample 0 is LEAD_S before the flash's
    first frame."""
    rng = np.random.default_rng(7)
    white_s = white_frames(st, fps) / fps
    n = int(round((LEAD_S + white_s + TAIL_S) * SR))
    t = np.arange(n) / SR - LEAD_S                       # 0 = the flash's first frame
    out = np.zeros((n, 2))
    pre = t < 0
    rise = np.where(pre, np.exp(6 * t / LEAD_S), 1.0)    # ~-50 dB -> 0 dB over the lead
    for ch in range(2):
        noise = rng.standard_normal(n)
        air = _filt(noise, lo=6000) * np.where(pre, rise, np.exp(-np.clip(t, 0, None) / 0.12)) * 0.35
        wash = _filt(rng.standard_normal(n), lo=1500, hi=12000) * np.exp(-np.clip(t, 0, None) / 0.16) * (t >= 0) * 0.3
        thump = _filt(rng.standard_normal(n), hi=380) * np.exp(-np.clip(t, 0, None) / 0.05) * (t >= 0) * 1.6
        click = _filt(rng.standard_normal(n), lo=1200, hi=7000) * np.exp(-np.clip(t, 0, None) / 0.008) * (t >= 0) * 0.9
        out[:, ch] = air + wash + thump + click
    tp = np.clip(t, 0, None)
    f = 36 + 44 * np.exp(-tp / 0.07)                      # pitch drop 80 -> 36 Hz
    phase = 2 * np.pi * np.cumsum(f) / SR
    boom = np.sin(phase) * np.exp(-tp / 0.3) * np.clip(tp / 0.004, 0, 1) * (t >= 0)
    swell = np.sin(2 * np.pi * 42 * t) * np.where(pre, rise, 0) * 0.35
    out += (1.4 * boom + swell)[:, None]
    end = white_s + TAIL_S
    out *= np.clip((end - 0.005 - t) / 0.03, 0, 1)[:, None]  # a 30 ms fade, silent for the last 5 ms: no click
    out[:int(0.004 * SR)] *= np.linspace(0, 1, int(0.004 * SR))[:, None]
    return (out / np.abs(out).max()).astype(np.float32)


def write_wav(path, x):
    """float (n, 2) -> 32-bit float WAV via ffmpeg (no extra dependency)."""
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "f32le", "-ar", str(SR), "-ac", "2", "-i", "-",
                    "-c:a", "pcm_f32le", str(path)], input=np.ascontiguousarray(x, np.float32).tobytes(), check=True)


def main():
    a = sys.argv[1:]
    proj = None
    if "--project" in a:
        i = a.index("--project"); proj = a[i + 1]; del a[i:i + 2]
    if len(a) != 3 or a[0] != "preview":
        raise SystemExit(__doc__)
    st = stylelib.load(a[1], proj)
    st = st[0] if isinstance(st, tuple) else st
    out = Path(a[2]); out.mkdir(parents=True, exist_ok=True)
    w, h = st["canvas"]["w"], st["canvas"]["h"]
    fps = 24 if st["canvas"]["fps"] == "source" else st["canvas"]["fps"]  # the preview's stand-in rate
    fr = frames(st, w, h, fps)
    from PIL import Image
    grey = np.full((h, w, 3), 70, np.uint8)               # a mid-grey stand-in for the picture
    tiles = []
    for f in fr:
        al = f[..., 3:4] / 255.0
        tiles.append(Image.fromarray((f[..., :3] * al + grey * (1 - al)).astype(np.uint8)).resize((w // 5, h // 5)))
    sheet = Image.new("RGB", (len(tiles) * (w // 5), h // 5))
    for i, im in enumerate(tiles):
        sheet.paste(im, (i * (w // 5), 0))
    sheet.save(out / "flash-frames.png")
    write_wav(out / "flash-sfx.wav", sfx(st, fps))
    print(f"{len(fr)} frames (cut at index {cut_index(st, fps)}); sound {LEAD_S:.2f} s lead -> {out}")


if __name__ == "__main__":
    main()
