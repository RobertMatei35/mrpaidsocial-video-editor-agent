#!/usr/bin/env python3
"""Build one podcast clip: 16:9 segment -> 9:16 reframe -> reel-recut (hook, captions, pacing).

usage: python build_clip.py <project-dir> <clipNN> [--reframe-only] [--force-reframe]

<project-dir>/source/<seg>      the downloaded 16:9 segment(s); size and frame rate are probed
<project-dir>/<clipNN>/         plan.json, words.json (whisper.cpp -ojf of audio16.wav), audio16.wav,
                                faces.json (track_faces.py)
<project-dir>/renders/          the finished clip, <slug>-<version>.mp4

clipNN/plan.json:
  hook    [h0, h1]          optional cold open: the spoken bold claim (3-5 s), played first
  range   [a, b]            body span in the downloaded segment; b = end of the last word
  cuts    [[a, b], ...]     removals inside the body (segment seconds)
  hold    1.2               silent beat after the last word; footage runs until `hold_until`
                            (next on-camera speech / camera cut), then the last frame holds
  shots   [{start, end, crop: [cx, top, h(, cx_end)], shade?} | {start, end, stack: [[...], [...]]}]
          fractions of the 16:9 source; crop is 9:16 (h 1.0 = full height, the default framing),
          each stack panel is 9:8. `shade` raises the bottom fade's start (px) for one shot.
  banner  ["LINE 1", "LINE 2"]   hook title, shown over the cold open
  emphasis ["word", ...]    words drawn bigger in the accent for the whole page
  min_pause 0.6             pauses longer than this are shortened to 0.3 s
  slug, version
  style   "podcast@1"       the look (styles/<name>/v<N>.json, see ../references/style-schema.md);
                            a plan without one gets podcast@1 and a warning. Plan values such as
                            banner_cy, safe_width, hold, min_pause override the style for one clip.
  caption_words "source/auto-words.json"   episode word list [{t, w}] (yt_words.py), project-relative
Caption text + timing come from the YouTube auto-caption words (accurate onsets), shifted
onto the segment by an offset fitted against the clip's whisper words.
Full plan reference: ../SKILL.md.
"""
import hashlib, json, math, re, subprocess, sys
from fractions import Fraction
from pathlib import Path
from statistics import median

import numpy as np

SKILL = Path(__file__).resolve().parent
sys.path.insert(0, str(SKILL))
import style as stylelib

REEL = SKILL.parents[1] / "reel-recut/scripts/build_reel.py"
FILLERS = {"um", "uh", "erm", "hmm", "u"}
# spoken numbers for the punch-in proposal ("one" is left out: "no one", "the one")
NUMBER_WORDS = {"two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve",
                "fifteen", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety",
                "hundred", "thousand", "million", "billion", "trillion", "percent", "half", "double",
                "twice", "triple", "doubled", "tripled", "zero"}
STOPWORDS = {"that", "this", "with", "have", "they", "them", "their", "there", "then", "than", "what",
             "when", "where", "which", "would", "could", "should", "about", "just", "like", "know", "think",
             "really", "going", "it's", "that's", "you're", "we're", "they're", "because", "being", "been",
             "were", "will", "your", "from", "some", "more", "into", "also", "very", "things", "thing"}
DEFAULT_STYLE = "podcast@1"
# Set per project by setup(): the project directory, the source segment's size and frame rate,
# the resolved style (ST) and the canvas it defines.
ROOT = None
SRC_W = SRC_H = FPS = None
ST = None
OUT_W = OUT_H = None


def probe_video(path):
    """(width, height, fps) of a video's first stream; fps is an int when it is whole (24),
    else a Fraction (24000/1001) that ffmpeg filters and -r accept as written."""
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                          "stream=width,height,r_frame_rate", "-of", "json", str(path)],
                         capture_output=True, text=True, check=True).stdout
    st = json.loads(out)["streams"][0]
    fps = Fraction(st["r_frame_rate"])
    return int(st["width"]), int(st["height"]), (int(fps) if fps.denominator == 1 else fps)


def setup(project, plan):
    """Point the module at a project, load the plan's style and probe its source segment.
    Call before anything else."""
    global ROOT, SRC_W, SRC_H, FPS, ST, OUT_W, OUT_H, STYLE_FILES
    ROOT = Path(project).resolve()
    seg = ROOT / "source" / plan["seg"]
    if not seg.exists():
        raise SystemExit(f"source segment not found: {seg}")
    SRC_W, SRC_H, FPS = probe_video(seg)
    ref = plan.get("style")
    if not ref:
        print(f"warning: plan.json names no style; using {DEFAULT_STYLE}")
        ref = DEFAULT_STYLE
    try:
        ST, warns, STYLE_FILES = stylelib.load(ref, ROOT)
    except stylelib.StyleError as e:
        raise SystemExit(f"style error: {e}")
    for w in warns:
        print(f"style warning: {w}")
    OUT_W, OUT_H = ST["canvas"]["w"], ST["canvas"]["h"]
    if plan.get("hook") and not ST["hook"]["enabled"]:
        print(f"style {ref}: hook disabled, plan.hook ignored")
        plan.pop("hook")
    return ROOT


STYLE_FILES = []


def col(v):
    """A style color (brand name or hex) as #RRGGBB / (r, g, b) / ffmpeg 0xRRGGBB."""
    return stylelib.color(ST, v)


def rgb(v):
    return stylelib.rgb(ST, v)


def ffc(v):
    return stylelib.ff(ST, v)


def bed_args():
    """The caption bed as grad_png arguments."""
    b = ST["captions"]["bed"]
    return (b["y0"], b["y1"], b["peak"], b["color"])


def load_clip(project, clip_name):
    """(clip dir, plan) for <project>/<clip_name>, with the module set up for that project."""
    clip = Path(project).resolve() / clip_name
    plan = json.loads((clip / "plan.json").read_text(encoding="utf-8"))
    setup(project, plan)
    return clip, plan


def norm(w):
    return re.sub(r"[^a-z0-9']", "", w.lower())


def fit_offset(clip, yt):
    """Episode time - segment time, from text-matched word pairs (mode, then median)."""
    wd = json.loads((clip / "words.json").read_text(encoding="utf-8"))
    ws = [(s["offsets"]["from"] / 1000, norm(s["text"])) for s in wd["transcription"] if norm(s["text"])]
    by = {}
    for w in yt:
        by.setdefault(norm(w["w"]), []).append(w["t"])
    diffs = [ty - tw for tw, k in ws if len(k) > 3 for ty in by.get(k, [])]
    bins = {}
    for d in diffs:
        bins[round(d, 1)] = bins.get(round(d, 1), 0) + 1
    mode = max(bins, key=bins.get)
    close = [d for d in diffs if abs(d - mode) < 0.4]
    return median(close), len(close)


def local_offsets(clip, yt, off):
    """YouTube caption timing drifts per caption event; whisper's error is random per word.
    Matched pairs (yt_time, yt - whisper) near the global offset give a local median offset."""
    wd = json.loads((clip / "words.json").read_text(encoding="utf-8"))
    ws = [(s["offsets"]["from"] / 1000, norm(s["text"])) for s in wd["transcription"] if norm(s["text"])]
    by = {}
    for w in yt:
        by.setdefault(norm(w["w"]), []).append(w["t"])
    pairs = sorted((ty, ty - tw) for tw, k in ws if len(k) > 2 for ty in by.get(k, [])
                   if abs(ty - tw - off) < 0.6)
    def at(t):
        near = [d for ty, d in pairs if abs(ty - t) <= 4.0]
        return median(near) if len(near) >= 5 else off
    return at


def box(spec, aspect, dur=None, path=None):
    """[cx, top, h] or [cx, top, h, cx_end]: the 4th value slides the window across the shot
    with an ease-in-out curve (a speaker who leans across the frame within one shot).
    `path` [(t, cx), ...] (from camera_path) overrides cx with a piecewise-linear follow."""
    cx, top, h = spec[:3]
    hp = int(round(h * SRC_H / 2) * 2)
    wp = int(round(hp * aspect / 2) * 2)
    def xpos(c): return min(max(0, int(c * SRC_W - wp / 2)), SRC_W - wp)
    y0 = min(max(0, int(top * SRC_H)), SRC_H - hp)
    x = str(xpos(cx))
    if path:
        if len(path) == 1:
            return f"crop={wp}:{hp}:{xpos(path[0][1])}:{y0}"
        expr = str(xpos(path[-1][1]))
        for (ta, ca), (tb, cb) in reversed(list(zip(path, path[1:]))):
            xa, xb = xpos(ca), xpos(cb)
            expr = f"if(lt(t,{tb:.3f}),{xa}+({xb - xa})*(t-{ta:.3f})/{max(tb - ta, 1e-3):.3f},{expr})"
        return f"crop={wp}:{hp}:'{expr}':{y0}"
    if len(spec) > 3 and dur:
        x0, x1 = xpos(cx), xpos(spec[3])
        u = f"min(t/{dur:.4f},1)"
        x = f"'{x0}+({x1 - x0})*(3*pow({u},2)-2*pow({u},3))'"
    return f"crop={wp}:{hp}:{x}:{y0}"


def _rdp(pts, eps):
    if len(pts) < 3: return pts
    (x0, y0), (x1, y1) = pts[0], pts[-1]
    def d(p): return abs(p[1] - (y0 + (y1 - y0) * (p[0] - x0) / ((x1 - x0) or 1e-9)))
    k = max(range(1, len(pts) - 1), key=lambda i: d(pts[i]))
    if d(pts[k]) <= eps: return [pts[0], pts[-1]]
    return _rdp(pts[:k + 1], eps)[:-1] + _rdp(pts[k:], eps)


def camera_path(faces, s0, s1, fallback, width, follow=False):
    """A 'lazy' camera for one shot (segment seconds s0..s1). Holds still while the face stays in
    a centre dead-zone; moves only when it would leave it, smoothed so every move is gentle.
    Returns [(t_rel, cx), ...] — one point means a fixed crop."""
    xs = [(f["t"], f["x"], f["w"]) for f in faces if f.get("n") and s0 <= f["t"] <= s1]
    if len(xs) < 4:
        return [(0.0, fallback)]
    ts = np.array([t for t, _, _ in xs]); x = np.array([v for _, v, _ in xs])
    x = np.array([np.median(x[max(0, i - 4):i + 5]) for i in range(len(x))])  # 1 s median: drop blips
    half = width / 2
    if follow:  # the source camera is moving: keep the face centred (light smoothing only)
        sm = np.clip(np.convolve(np.pad(x, 1, mode="edge"), np.ones(3) / 3, mode="valid"), half, 1 - half)
        pts = [(0.0, float(sm[0]))] + [(float(t - s0), float(c)) for t, c in zip(ts, sm)] + [(s1 - s0, float(sm[-1]))]
        return _rdp(pts, 0.004)
    margin = min(0.5 * float(np.percentile([w for _, _, w in xs], 90)) + 0.03, half - 0.03)
    dz = half - margin
    lo_c, hi_c = half, 1 - half
    if x.max() - x.min() <= 2 * dz:  # one framing holds the whole shot
        return [(0.0, float(np.clip((x.max() + x.min()) / 2, lo_c, hi_c)))]
    cam, out = float(np.median(x[:8])), []
    for v in x:  # push the frame only as far as needed to keep the face inside the dead-zone
        if v - cam > dz: cam = v - dz
        elif cam - v > dz: cam = v + dz
        out.append(cam)
    k = 10  # ~1.25 s centred moving average (forward-backward, no lag)
    sm = np.convolve(np.pad(out, k, mode="edge"), np.ones(2 * k + 1) / (2 * k + 1), mode="valid")
    sm = np.clip(sm, lo_c, hi_c)
    pts = [(float(t - s0), float(c)) for t, c in zip(ts, sm)]
    pts = [(0.0, pts[0][1])] + pts + [(s1 - s0, pts[-1][1])]
    return _rdp(pts, 0.004)


def grade_filter():
    """The style's grade as an ffmpeg filter, applied to the picture only (never to the brand-dark
    pads, bars or dips), or "" when off. `exposure` = stops at mid-grey: a gamma curve that keeps black
    and white where they are (it cannot clip a face), mid-grey (0.46 encoded) moving by 2^(stops/2.2).
    `contrast` / `saturation`: ffmpeg eq multipliers (contrast pivots on mid-grey)."""
    g = ST["grade"]
    if not g["enabled"]:
        return ""
    mid = 0.46
    gamma = math.log(mid) / math.log(min(0.99, mid * 2 ** (g["exposure"] / 2.2)))
    # lutyuv over the format's own legal range (minval..maxval): limited-range black and white stay put
    # at any bit depth (eq's gamma works on 0..255 and lifts black 16 to ~28)
    out = [f"lutyuv=y='minval+(maxval-minval)*pow(clip((val-minval)/(maxval-minval),0,1),{1 / gamma:.5f})'"]
    if g["contrast"] != 1 or g["saturation"] != 1:
        out.append(f"eq=contrast={g['contrast']:.4f}:saturation={g['saturation']:.4f}:eval=init")
    return ",".join(out)


def graded(chain):
    """chain + the grade (if any)."""
    gf = grade_filter()
    return f"{chain},{gf}" if gf else chain


def grad_png(y0, y1, peak, color="dark"):
    """Full-frame gradient in a style color: transparent above y0, `peak` opacity from y1 down
    (smoothstep). The caption bed (style captions.bed: the picture stays visible) and, at peak 1,
    the solid shade that hides a burned-in source graphic or blends a fit shot into its dark band."""
    hexc = col(color).lstrip("#").upper()
    p = ROOT / "_work" / f"grad-{y0}-{y1}-{int(round(peak * 100))}-{hexc}.png"
    if not p.exists():
        from PIL import Image
        p.parent.mkdir(exist_ok=True)
        alpha = Image.new("L", (1, OUT_H))
        for y in range(OUT_H):
            u = min(max((y - y0) / (y1 - y0), 0.0), 1.0)
            alpha.putpixel((0, y), int(round(255 * peak * u * u * (3 - 2 * u))))
        img = Image.new("RGBA", (OUT_W, OUT_H), rgb(color) + (255,))
        img.putalpha(alpha.resize((OUT_W, OUT_H)))
        img.save(p)
    return p


def shade_png(y0, y1, color="dark"):
    return grad_png(y0, y1, 1.0, color)


def _ease(u):
    u = min(max(u, 0.0), 1.0)
    return 4 * u ** 3 if u < 0.5 else 1 - (-2 * u + 2) ** 3 / 2


def render_wide(seg, shot, fs, s0, s1, p1, from_cx, to_cx, clip, bed=None):
    """A source graphic (tweet, chart, fact box) too wide for a 9:16 crop: show the source window
    `wide` = [x0, x1, top] (x fractions, top = canvas px) at full height, scaled to the canvas
    width, on the brand dark; captions and the title sit in the dark under it. The camera eases
    out of the neighbouring 9:16 crop (from_cx) over `ease_in` s and back into the next one (to_cx)
    over `ease_out` s, so the layout change is one continuous zoom, not a jump. Rendered from the
    4K source in YUV (no RGB round trip: colours match the crop chain exactly at the seam).
    `bed` = the neighbours' caption bed (grad_png args): faded out over the ease-in and back in over
    the ease-out, so it never pops on or off in one frame where the crop shot hands over.
    Frames: the piece's own footage input (-ss fs, as the crop chain opens it) trimmed to [s0, s1) of
    the piece, so this shot holds exactly the frames a crop shot over the same span would. Seeking
    to fs + s0 by itself landed on a grid up to a frame apart: the shot repeated its neighbour's last
    frame and the picture ran one frame late against the audio from there to the end."""
    import cv2, hashlib
    panels = shot.get("panels")  # instead of one wide window: several source windows placed on the dark
    # [{"src": [x0, y0, x1, y1] fractions, "dst": [x, y, w(, h)] canvas px}] — e.g. a chart in the safe
    # zone with the speaker under it (no zoom: the source itself cuts into its split layout).
    # A panel may show OTHER footage: "from": {"seg": file, "t": s, "rate": r} plays that file from
    # t + (time - shot start) * r — a listening shot of the person who is not talking, for a 50/50
    # split when the source only ever shows the speaker. The live audio is untouched.
    x0f, x1f, top = shot.get("wide", [0.0, 1.0, 0])
    ease = ST["reframe"]["wide_ease_s"]
    ein, eout = float(shot.get("ease_in", ease)), float(shot.get("ease_out", ease))
    t0, t1 = fs + s0, fs + s1
    key = hashlib.md5(json.dumps(["piece-grid", str(seg), shot, round(fs, 4), round(s0, 4), round(s1, 4), round(p1, 4), from_cx, to_cx, bed,
                                  col("dark"), OUT_W, OUT_H, ease] + ([grade_filter()] if grade_filter() else [])).encode()).hexdigest()[:10]
    out = clip / "_wide" / f"wide-{key}.mp4"
    if out.exists():
        return out
    out.parent.mkdir(exist_ok=True)
    hp = SRC_H; wp = int(round(hp * 9 / 16 / 2) * 2)
    def tall(cx):  # the 9:16 crop box() would cut at cx, as scale / source anchor / canvas anchor
        x = min(max(0, int(cx * SRC_W - wp / 2)), SRC_W - wp)
        return OUT_H / SRC_H, (x + wp / 2, SRC_H / 2), (OUT_W / 2, OUT_H / 2)
    sw = OUT_W / ((x1f - x0f) * SRC_W)
    wide = (sw, ((x0f + x1f) / 2 * SRC_W, SRC_H / 2), (OUT_W / 2, top + SRC_H / 2 * sw))
    def lerp(a, b, u): return a + (b - a) * u
    def mix(A, B, u):
        return (float(np.exp(lerp(np.log(A[0]), np.log(B[0]), u))),
                (lerp(A[1][0], B[1][0], u), lerp(A[1][1], B[1][1], u)),
                (lerp(A[2][0], B[2][0], u), lerp(A[2][1], B[2][1], u)))
    n = int(np.ceil((t1 - t0) * FPS)) + 2  # an upper bound: the trim decides how many frames there are
    vf = f"trim=start={s0:.4f}:end={s1:.4f},setpts=PTS-STARTPTS" + (f",{grade_filter()}" if grade_filter() else "")
    dec = subprocess.Popen(["ffmpeg", "-nostdin", "-v", "error", "-ss", f"{fs:.4f}", "-t", f"{p1 - fs + 0.5:.4f}",
                            "-i", str(seg), "-an", "-vf", vf, "-fps_mode", "passthrough",
                            "-f", "rawvideo", "-pix_fmt", "yuv444p", "-"],
                           stdout=subprocess.PIPE)
    enc = subprocess.Popen(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "yuv444p",
                            "-s", f"{OUT_W}x{OUT_H}", "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-crf", "10",
                            "-preset", "medium", "-pix_fmt", "yuv420p", "-color_range", "tv", "-colorspace", "bt709",
                            "-color_trc", "bt709", "-color_primaries", "bt709", str(out)], stdin=subprocess.PIPE)
    dark = np.array(stylelib.yuv_limited(ST, "dark"), np.uint8)  # limited-range YUV, as pad= writes it
    fsz = SRC_W * SRC_H * 3
    side = {}
    for k, pn in enumerate(panels or []):
        fr = pn.get("from")
        if fr:
            r = float(fr.get("rate", 1.0))
            ts = fr["t"] + (t0 - shot["start"]) * r
            # -v fatal: it decodes a frame or two past the shot and is closed early (a broken pipe, not an error)
            side[k] = subprocess.Popen(["ffmpeg", "-nostdin", "-v", "fatal", "-ss", f"{ts:.4f}", "-i",
                                        str(ROOT / "source" / fr["seg"]), "-vf", graded(f"setpts=(PTS-STARTPTS)/{r},fps={FPS}"),
                                        "-frames:v", str(n), "-f", "rawvideo", "-pix_fmt", "yuv444p", "-"],
                                       stdout=subprocess.PIPE)
    last_side = {}
    bed_a = None
    if bed:  # the same per-row alpha grad_png writes (8-bit), blended toward its color like overlay=
        y0b, y1b, peak, bcol = bed
        bed_c = np.array(stylelib.yuv_limited(ST, bcol), np.uint8)
        u = np.clip((np.arange(OUT_H) - y0b) / (y1b - y0b), 0, 1)
        bed_a = (np.round(255 * peak * u * u * (3 - 2 * u)) / 255.0)[:, None, None]
    for i in range(n):
        buf = dec.stdout.read(fsz)
        if len(buf) < fsz: break
        img = np.frombuffer(buf, np.uint8).reshape(3, SRC_H, SRC_W).transpose(1, 2, 0)
        t = t0 + i / FPS
        if panels:
            can = np.empty((OUT_H, OUT_W, 3), np.uint8); can[:] = dark
            for k, pn in enumerate(panels):
                (a0, b0, a1, b1), (dx, dy, dw) = pn["src"], pn["dst"][:3]
                X0, Y0, X1, Y1 = round(a0 * SRC_W), round(b0 * SRC_H), round(a1 * SRC_W), round(b1 * SRC_H)
                dh = pn["dst"][3] if len(pn["dst"]) > 3 else round(dw * (Y1 - Y0) / (X1 - X0))
                src = img
                if k in side:  # borrowed footage; hold its last frame if it runs out
                    sb = side[k].stdout.read(fsz)
                    if len(sb) == fsz:
                        last_side[k] = np.frombuffer(sb, np.uint8).reshape(3, SRC_H, SRC_W).transpose(1, 2, 0)
                    src = last_side[k]
                tile = cv2.resize(src[Y0:Y1, X0:X1], (dw, dh), interpolation=cv2.INTER_AREA)
                hh = min(dh, OUT_H - dy); can[dy:dy + hh, dx:dx + dw] = tile[:hh]
            enc.stdin.write(np.ascontiguousarray(can.transpose(2, 0, 1)).tobytes())
            continue
        st, bk = wide, 0.0  # bk = how much of the neighbours' caption bed is still (or already) up
        if ein > 0 and from_cx is not None and t < shot["start"] + ein:
            u = _ease((t - shot["start"]) / ein); st, bk = mix(tall(from_cx), wide, u), 1 - u
        elif eout > 0 and to_cx is not None and t > shot["end"] - eout:
            u = _ease((t - (shot["end"] - eout)) / eout); st, bk = mix(wide, tall(to_cx), u), u
        s, (cx, cy), (Cx, Cy) = st
        rw, rh = max(1, round(SRC_W * s)), max(1, round(SRC_H * s))
        small = cv2.resize(img, (rw, rh), interpolation=cv2.INTER_AREA)
        ox, oy = round(Cx - cx * rw / SRC_W), round(Cy - cy * rh / SRC_H)
        can = np.empty((OUT_H, OUT_W, 3), np.uint8); can[:] = dark
        ax0, ay0, ax1, ay1 = max(0, ox), max(0, oy), min(OUT_W, ox + rw), min(OUT_H, oy + rh)
        can[ay0:ay1, ax0:ax1] = small[ay0 - oy:ay1 - oy, ax0 - ox:ax1 - ox]
        if bed_a is not None and bk > 0.002:
            a = bed_a * bk
            can = np.round(can * (1 - a) + bed_c * a).astype(np.uint8)
        enc.stdin.write(np.ascontiguousarray(can.transpose(2, 0, 1)).tobytes())
    dec.stdout.close(); dec.wait(); enc.stdin.close(); enc.wait()
    for sp in side.values(): sp.stdout.close(); sp.wait()
    if enc.returncode: raise RuntimeError(f"wide render failed: {out}")
    return out


def pieces_of(plan):
    """Source spans in output order: the cold-open hook (optional), then the body with its end
    hold. Durations are whole frames so the pieces concatenate without A/V drift."""
    out = []
    a, b = plan["range"]
    TAIL, LEAD = ST["hook"]["join_tail_s"], ST["hook"]["join_lead_s"]
    if plan.get("hook"):
        h0, h1 = plan["hook"]
        hs = plan.get("hook_shots", plan["shots"])
        nxt = min([s["start"] for s in hs if s["start"] > h1] + [h1 + TAIL])  # don't run into another camera
        n = int(round((h1 - h0 + TAIL) * FPS))  # the tail is silent and dips into the dark
        out.append({"kind": "hook", "p0": h0, "a": h0, "foot_start": h0, "speech_end": h1,
                    "foot_end": min(h1 + TAIL, nxt - 0.05), "frames": n, "cuts": plan.get("hook_cuts", [])})
        lead = LEAD
    else:
        lead = 0.0
    p0 = a - lead  # silent lead-in rising out of the dark; frozen first frame if the camera cut is closer
    sa = max([s["start"] for s in plan["shots"] if s["start"] <= a] + [p0 - 1])
    hold = plan.get("hold", ST["ending"]["hold_s"])
    foot_end = min(b + hold, plan.get("hold_until", b + hold))
    n = int(round((b + hold - p0) * FPS))
    pre = int(np.ceil(max(0.0, sa + 0.05 - p0) * FPS)) / FPS if lead else 0.0  # whole frames
    out.append({"kind": "body", "p0": p0, "a": a, "foot_start": p0 + pre,
                "speech_end": b, "foot_end": foot_end, "frames": n, "cuts": plan.get("cuts", [])})
    t = 0.0
    for p in out:
        p["offset"] = t; t += p["frames"] / FPS
    return out, t


def fit_of(shot):
    """A close-up shot's window aspect when it is drawn wider over a dark band: its own number, the
    style's close_up_fit for "fit": true. None for any other shot, and for every shot when the style
    frames close-ups full height (reframe.close_ups "full"); "fit" still marks it a close-up."""
    f = shot.get("fit")
    if not f or ST["reframe"]["close_ups"] == "full":
        return None
    if f is True:
        return ST["reframe"]["close_up_fit"]
    return f or None


def spoken(plan, words):
    """[(segment s, text)] of the words said in the clip (hook + body), outside the cuts, with the
    plan's corrections applied. The word list punches and plan overlays are placed against."""
    fixes = {norm(k): v for k, v in plan.get("corrections", {}).items()}
    spans = [plan["range"]] + ([plan["hook"]] if plan.get("hook") else [])
    cuts = plan.get("cuts", []) + plan.get("hook_cuts", [])
    out = set()
    for w in words:
        t = w["start"]
        if not any(a - 0.2 <= t <= b for a, b in spans) or any(c0 <= t < c1 for c0, c1 in cuts):
            continue
        txt = fixes.get(norm(w["text"]), w["text"])
        if norm(txt) and norm(txt) not in FILLERS:
            out.add((round(t, 3), txt))
    return sorted(out)


def find_word(said, ref, what="word"):
    """Segment seconds of a plan reference: {"t": s} or {"word": "one or more words", "n": k (k-th
    time, default 1) | "near": s (closest to)}."""
    if ref.get("t") is not None:
        return float(ref["t"])
    toks = [norm(x) for x in str(ref["word"]).split()]
    keys = [norm(x) for _, x in said]
    hits = [said[i][0] for i in range(len(said)) if keys[i:i + len(toks)] == toks]
    if not hits:
        raise SystemExit(f"{what} '{ref['word']}' is not said in the clip")
    if ref.get("near") is not None:
        return min(hits, key=lambda t: abs(t - float(ref["near"])))
    n = int(ref.get("n", 1))
    if n > len(hits):
        raise SystemExit(f"{what} '{ref['word']}' is said {len(hits)} times, not {n}")
    return hits[n - 1]


def plain_crop(shot):
    """A shot a punch-in may zoom: a 9:16 crop, not a close-up ("fit", however the style frames it:
    a punch would tighten a camera that is already tight), stack, wide or panels layout."""
    return bool(shot) and "crop" in shot and not shot.get("fit") and not any(
        k in shot for k in ("stack", "wide", "panels"))


def shot_at(shots, t):
    return next((s for s in shots if s["start"] <= t < s["end"]), None)


def window_w(shot):
    """Source width (px) of a crop shot's 9:16 window — the most a punch can zoom without upscaling."""
    return int(round(int(round(shot["crop"][2] * SRC_H / 2) * 2) * 9 / 16 / 2) * 2)


def source_end(t, out_s, removed):
    """Segment second where out_s OUTPUT seconds that start at segment t end, given the spans pause
    removal and plan cuts take out ([(r0, r1)] segment seconds, sorted)."""
    x, left = t, out_s
    for r0, r1 in removed:
        if r1 <= x:
            continue
        if r0 > x:
            if r0 - x >= left:
                return x + left
            left -= r0 - x
        x = max(x, r1)
    return x + left


def media_seconds(o):
    """On-screen length of an overlay or insert without a `duration`: a video's own length, else None."""
    m = o.get("media")
    if not m or Path(m).suffix.lower() not in (".mov", ".mp4", ".webm", ".mkv"):
        return None
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                        str(ROOT / m)], capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except ValueError:
        return None


def busy_windows(plan, said, sil=None):
    """Segment-time spans covered by plan overlays and inserts: no punch-in under a graphic or B-roll.
    An insert's duration is SOURCE seconds (it is baked in before the cuts); an overlay's is OUTPUT
    seconds, so its source span is longer by what pause removal cuts. With
    the clip's silences (segment time) it is mapped exactly: every pause >= pacing.min_pause keeps
    pacing.edge at each side, plus the plan cuts; a 0.1 s margin stays. Without them, a 1.4x guess.
    Each span carries the piece it plays in (overlays and inserts default to the body): a hook word is
    also in the body's segment span, and a graphic on the body's copy must not block the hook's punch."""
    removed = None
    if sil is not None:
        pc = ST["pacing"]
        mp, edge = plan.get("min_pause", pc["min_pause"]), pc["edge"]
        removed = sorted([(s0 + edge, s1 - edge) for s0, s1 in sil if s1 - s0 >= mp]
                         + [tuple(c) for c in plan.get("cuts", []) + plan.get("hook_cuts", [])])
    out = []
    for o in plan.get("overlays", []) + plan.get("inserts", []):
        t = find_word(said, o, "overlay") - float(o.get("lead", 0))
        d = float(o["duration"]) if o.get("duration") is not None else media_seconds(o) or 3.0
        if o in plan.get("inserts", []):  # baked into the vertical before the cuts: plays at source speed
            end = t + d + 0.1
        else:
            end = source_end(t, d, removed) + 0.1 if removed is not None else t + 1.4 * d + 0.3
        out.append((t - 0.3, end, o.get("piece", "body")))
    return out


def word_loudness(clip, said):
    """{t: dB} — RMS of the clip audio (audio16.wav, segment time) over the 0.3 s after each onset."""
    import wave
    with wave.open(str(clip / "audio16.wav")) as wf:
        sr, n, ch = wf.getframerate(), wf.getnframes(), wf.getnchannels()
        a = np.frombuffer(wf.readframes(n), np.int16).astype(np.float32).reshape(-1, ch).mean(axis=1)
    out = {}
    for t, _ in said:
        seg = a[int(t * sr):int((t + 0.3) * sr)]
        out[t] = 20 * np.log10(np.sqrt(np.mean(seg ** 2)) + 1e-6) if len(seg) else -120.0
    return out


def punch_plan(clip, plan, words, propose=False):
    """The clip's punch-ins: [{"t": segment s, "word", "scale", "why", "piece": None|"hook"|"body"}].
    plan["punch"] = [{word|t, n?, near?, scale?, piece?, until?}] places them by hand; without it (and with
    punch_in.auto) the proposal picks words by punch_in.candidates. Both obey the style's density
    rules, the shot rules (plain crop shots only), and stay clear of plan overlays/inserts.
    propose=True returns the proposal even when the plan has a list (for --propose-punches)."""
    pi = ST["punch_in"]
    if not pi["enabled"]:
        if plan.get("punch"):
            print(f"warning: plan.punch ignored: style {ST['name']}@{ST['version']} has punch_in disabled")
        return []
    said = spoken(plan, words)
    wav = clip / "audio16.wav"
    busy = busy_windows(plan, said, silences(wav) if wav.exists() else None)
    hook = plan.get("hook")
    a, b = plan["range"]
    cuts = plan.get("cuts", []) + plan.get("hook_cuts", [])
    gap = pi["min_gap_s"]
    gaps_ = silences(wav, d=0.08) if wav.exists() else []  # every audible break, even a short one
    sent_next = [t2 for (_, w1), (t2, _) in zip(said, said[1:]) if re.search(r"[.?!]$", w1)]

    def hold_for(t):
        """Seconds a punch at t holds: hold_s, or (hold_until "pause") until the speaker's next break
        after hold_s, cutting back in the middle of it so the cut lands between words. The first
        pause >= pause_s; else the break before the next sentence (sentence ends are often short
        breaths); else any break; else max_hold_s (a camera cut or the piece's end may come first)."""
        if pi["hold_until"] != "pause":
            return pi["hold_s"]
        lo, hi = t + pi["hold_s"], t + pi["max_hold_s"]
        # a break still going when hold_s is up counts too; the cut stays inside it
        mid = [(min(max((s0 + s1) / 2, lo), s1 - 0.02), s1 - s0) for s0, s1 in gaps_ if s1 - 0.02 > lo and s0 <= hi]
        long_ = [m for m, d in mid if d >= pi["pause_s"]]
        ends = [x for x in sent_next if lo <= x <= hi + 0.3]
        if long_:
            cut = long_[0]
        elif ends:
            before = [(s0 + s1) / 2 for s0, s1 in gaps_ if ends[0] - 0.6 <= s0 < ends[0]]
            cut = before[-1] if before else ends[0] - 0.05
        else:
            cut = mid[0][0] if mid else hi
        return round(min(cut, hi) - t, 3)

    def shot_end(t, piece=None):
        """End (segment s) of the camera shot a punch at t sits in, for its piece."""
        if piece == "hook" or (piece is None and not (a - 0.2 <= t <= b)):
            return shot_at(plan.get("hook_shots", plan["shots"]), t)["end"]
        return shot_at(plan["shots"], t)["end"]

    def snapped(t, piece, hold):
        """A cut back just before a camera cut would flash one or two frames of the wider framing:
        hold to the camera cut instead, which then does the cutting."""
        if pi["out_s"] == 0:
            end = shot_end(t, piece)
            if t + hold < end < t + hold + 0.6:
                return round(end - t + 0.02, 3)
        return hold

    def why_not(t, piece=None, hold=None):
        span = pi["in_s"] + (pi["hold_s"] if hold is None else hold) + pi["out_s"]
        """Why a punch at segment time t cannot go there (None = it can)."""
        start = t - pi["in_s"]
        groups = []
        if piece in (None, "body") and a - 0.2 <= t <= b: groups.append(plan["shots"])
        if piece in (None, "hook") and hook and hook[0] - 0.2 <= t <= hook[1]:
            groups.append(plan.get("hook_shots", plan["shots"]))
        if not groups: return "outside the clip"
        for shots in groups:
            sh = shot_at(shots, t)
            if not plain_crop(sh): return "not a plain crop shot (stack / wide / panels / fit)"
            near = 0.6 if pi["in_s"] == 0 else 0.05  # a hard cut in right after a camera cut reads as a glitch
            if start < sh["start"] + near or t > sh["end"] - 0.3: return "too close to a camera cut"
        if any(c0 < t and start < c1 for c0, c1 in cuts): return "its ramp crosses a plan cut"
        if any(w0 < t + span and start < w1 and (piece is None or piece == wp) for w0, w1, wp in busy):
            return "under a plan overlay / insert"
        return None

    def fits(chosen, t, hold):
        items = sorted([(c["t"], c["hold"]) for c in chosen] + [(t, hold)])
        if any(t2 - t1 < pi["in_s"] + h1 + pi["out_s"] + gap for (t1, h1), (t2, _) in zip(items, items[1:])):
            return False
        ts = [u for u, _ in items]
        return all(sum(1 for u in ts if s <= u < s + 10) <= pi["max_per_10s"] for s in ts)

    if "punch" in plan and not propose:
        out = []
        for p in plan["punch"]:
            t = find_word(said, p, "punch")
            if "until" in p:  # ends exactly there: on an insert's first frame or a plan cut
                hold = round(float(p["until"]) - t, 3)
                if hold < 0.3:
                    raise SystemExit(f"punch at {p.get('word', t)}: until {p['until']} leaves {hold:.2f} s (at least 0.3)")
                why = why_not(t, p.get("piece"), hold - 0.31)  # busy_windows keeps 0.3 s clear before an insert
            else:
                hold = snapped(t, p.get("piece"), hold_for(t))
                why = why_not(t, p.get("piece"), hold)
            if why:
                print(f"warning: punch at {p.get('word', t)} ({t:.2f}s) dropped: {why}"); continue
            out.append({"t": t, "word": p.get("word", ""), "scale": p.get("scale", pi["scale"]),
                        "why": "plan", "piece": p.get("piece"), "hold": hold})
        kept = []  # two punches on screen at once would add up (1.12 + 1.12 = 1.24, a cropped head)
        for c in sorted(out, key=lambda c: c["t"]):
            on = next((k for k in kept if c["t"] < k["t"] + pi["in_s"] + k["hold"] + pi["out_s"]
                       and (None in (k["piece"], c["piece"]) or k["piece"] == c["piece"])), None)
            if on:
                print(f"warning: punch at {c['word'] or c['t']} ({c['t']:.2f}s) dropped: the punch at "
                      f"{on['word'] or on['t']} holds until {on['t'] + on['hold']:.2f}s; their zooms would add up"); continue
            kept.append(c)
        return kept
    if not pi["auto"] and not propose:
        return []
    loud = word_loudness(clip, said)
    ref_db = float(np.median(list(loud.values()))) if loud else 0.0
    emph = emphasis_words(plan)
    cands = []
    for i, (t, txt) in enumerate(said):
        k, nxt = norm(txt), (said[i + 1][0] if i + 1 < len(said) else b + 1)
        kinds = {"emphasis": k in emph,
                 "numbers": bool(re.search(r"\d", k)) or k in NUMBER_WORDS,
                 "stressed": (len(k) >= 4 and k not in STOPWORDS and nxt - t >= 0.7
                              and loud.get(t, -120) >= ref_db + 2.0)}
        for rank, kind in enumerate(pi["candidates"]):
            if kind not in kinds:
                raise SystemExit(f"style punch_in.candidates: unknown kind '{kind}' (use {sorted(kinds)})")
            if kinds[kind]:
                cands.append((rank, -loud.get(t, -120), t, txt, kind)); break
    chosen = []
    for rank, nl, t, txt, kind in sorted(cands):
        hold = snapped(t, None, hold_for(t))
        if why_not(t, None, hold) is None and fits(chosen, t, hold):
            chosen.append({"t": t, "word": txt, "scale": pi["scale"], "why": f"{kind}, {-nl - ref_db:+.1f} dB",
                           "piece": None, "hold": hold})
    return sorted(chosen, key=lambda c: c["t"])


def window_at(spec, aspect, dur, path, trel):
    """(x, y, w, h) of a crop shot's source window at shot time trel — box() as numbers."""
    cx, top, h = spec[:3]
    hp = int(round(h * SRC_H / 2) * 2)
    wp = int(round(hp * aspect / 2) * 2)
    def xpos(c): return min(max(0, int(c * SRC_W - wp / 2)), SRC_W - wp)
    y0 = min(max(0, int(top * SRC_H)), SRC_H - hp)
    if path:
        ts, cs = [p[0] for p in path], [p[1] for p in path]
        return xpos(float(np.interp(trel, ts, cs))), y0, wp, hp
    if len(spec) > 3 and dur:
        u = min(max(trel / dur, 0.0), 1.0)
        return xpos(cx) + (xpos(spec[3]) - xpos(cx)) * (3 * u * u - 2 * u ** 3), y0, wp, hp
    return xpos(cx), y0, wp, hp


def title_face_check(clip, plan, pieces):
    """Warn when the hook title would sit on the speaker's face: the face track (source fractions,
    box top + width) mapped onto the canvas for the plain 9:16 crops under the title, against the
    title band (cy +- its height at max_lines). A full-height crop keeps source rows, so canvas
    y = source y * OUT_H. Fix it per clip with plan.banner_cy (or a crop that drops the face)."""
    fj = clip / "faces.json"
    hook = next((p for p in pieces if p["kind"] == "hook"), None)
    if not fj.exists() or hook is None:
        return
    ti = ST["hook"]["title"]
    cy = plan.get("banner_cy", ti["cy"])
    half = 0.75 * ti["size"] * ti["max_lines"] + 30
    shots = [s for s in plan.get("hook_shots", plan["shots"])
             if "crop" in s and not any(k in s for k in ("stack", "wide", "panels")) and not fit_of(s)]
    hits = total = 0
    for f in json.loads(fj.read_text(encoding="utf-8")):
        if not f.get("n") or not hook["foot_start"] <= f["t"] < hook["foot_end"]:
            continue
        if not any(s["start"] <= f["t"] < s["end"] for s in shots):
            continue
        top = f["y"] * OUT_H
        bot = (f["y"] * SRC_H + 1.2 * f["w"] * SRC_W) * OUT_H / SRC_H
        total += 1
        if min(bot, cy + half) - max(top, cy - half) > 0.3 * (bot - top):
            hits += 1
    if total and hits / total > 0.2:
        print(f"WARNING: the hook title (cy {cy}) sits on the speaker's face in {hits}/{total} tracked "
              f"frames of the hook; set plan.banner_cy below the face (the chest, above the captions)")


def emphasis_words(plan):
    """Normalised words of plan.emphasis (each a word, or {"word"})."""
    return {norm(str(e["word"] if isinstance(e, dict) else e).split()[0]) for e in plan.get("emphasis", [])}


def punch_anchor(faces, t, win):
    """Canvas point the punch zooms about: the face centre over the punch (anchor "face"), so the
    face stays where it is on screen; the frame centre without a face track or for anchor "center"."""
    pi = ST["punch_in"]
    if pi["anchor"] == "face":
        near = [f for f in faces if f.get("n") and t - 0.1 <= f["t"] <= t + pi["hold_s"]]
        if near:
            x0, y0, wp, hp = win
            fx = float(np.median([f["x"] for f in near])) * SRC_W
            fw = float(np.median([f["w"] for f in near])) * SRC_W
            fy = float(np.median([f["y"] for f in near])) * SRC_H + 0.6 * fw  # box top + ~half its height
            return (min(max((fx - x0) * OUT_W / wp, 0), OUT_W), min(max((fy - y0) * OUT_H / hp, 0), OUT_H))
    return OUT_W / 2, OUT_H / 2


def punch_filter(ps, wp, hp):
    """The zoom for a shot with punch-ins, on its wp x hp source window before the downscale (so a
    punch keeps the 4K detail): ps = [(onset, scale, ax, ay)] in shot seconds / canvas px. A
    `perspective` with per-frame corners picks the sub-window 1/z the size, placed so the anchor
    keeps its position, then the usual scale to the canvas. z reaches `scale` exactly on the onset
    frame. Not scale(eval=frame)+crop: crop keeps the size it was configured with, so its x/y clamp
    to the un-zoomed frame and the zoom pivots on the top-left corner. perspective has no `t`, only
    `in` = 1-based frame count of the shot. ps entries are (onset, scale, ax, ay, hold s); in_s and
    out_s 0 make it a hard cut in on the word and a hard cut back after the hold."""
    pi = ST["punch_in"]
    tin, tout = pi["in_s"], pi["out_s"]
    t = f"((in-1)/({FPS}))"  # brackets: FPS is a fraction (24000/1001), and a/b/c divides twice
    def e(u): return f"(({u})*({u})*(3-2*({u})))" if pi["ease"] == "smooth" else f"({u})"
    zs, xs, ys = [], [], []
    for T, S, ax, ay, hold in ps:
        a, h, o = T - tin, T + hold, T + hold + tout
        w = [f"gte({t},{T:.4f})*lt({t},{h:.4f})"]
        if tin > 0: w.append(f"gte({t},{a:.4f})*lt({t},{T:.4f})*{e(f'({t}-{a:.4f})/{tin}')}")
        if tout > 0: w.append(f"gte({t},{h:.4f})*lt({t},{o:.4f})*(1-{e(f'({t}-{h:.4f})/{tout}')})")
        zs.append(f"{S - 1:.5f}*({'+'.join(w)})")
        on = f"gte({t},{a:.4f})*lt({t},{o:.4f})"
        xs.append(f"{ax * wp / OUT_W:.2f}*{on}"); ys.append(f"{ay * hp / OUT_H:.2f}*{on}")
    z = "(1+" + "+".join(zs) + ")"
    left = f"clip(({'+'.join(xs)})*(1-1/{z}),0,W-W/{z})"   # window edge so the anchor stays put
    top = f"clip(({'+'.join(ys)})*(1-1/{z}),0,H-H/{z})"
    right, bottom = f"{left}+W/{z}", f"{top}+H/{z}"
    return (f"perspective=x0='{left}':y0='{top}':x1='{right}':y1='{top}':x2='{left}':y2='{bottom}'"
            f":x3='{right}':y3='{bottom}':interpolation=cubic:eval=frame,"
            f"scale={OUT_W}:{OUT_H}:flags=lanczos")


STILL_EXT = {".png", ".jpg", ".jpeg", ".webp"}


RECEIPT_FILL = {"source_url": "source_url", "credit": "credit", "license": "license", "why": "why",
                "captured": "retrieved", "brief": "brief"}


def fill_from_receipt(o, media, src):
    """An insert entry with what its fetch / render receipt (<media>.json, written by fetch_broll.py or
    render_scene.py) knows filled in: source_url, credit, license, why, captured, brief. A plan value wins.
    A receipt that says the media came from another source than the plan claims is refused."""
    r = receipt(media)
    if not r:
        return o
    said = r.get("source") if isinstance(r.get("source"), str) else ("scene" if "scene" in r else None)
    if said and said != src:
        raise SystemExit(f"insert {o.get('word', o.get('t'))}: the plan calls {media.name} {src!r} but its receipt "
                         f"says {said!r}: label borrowed footage for what it is")
    return dict({k: r[rk] for k, rk in RECEIPT_FILL.items() if r.get(rk)}, **o)


def plan_inserts(clip, plan, said, pieces):
    """plan["inserts"] -> B-roll inserts placed on the vertical timeline. Each entry:
    {word|t, n?, near?, lead?, piece?, duration (s, <= broll.max_len_s), source, layout: full,
     fit?: cover|contain, src?: [x0, y0, x1, y1] crop of the media (fractions)}, by source:
     episode: from {seg, t, rate?};
     capture: media (project-relative), media_t?, source_url, credit?, captured?;
     stock: media from fetch_broll.py stock (its receipt gives source_url, credit, license);
     web: media from fetch_broll.py web, plus why (the event / product the speaker names that it shows);
          at most broll.web_max_len_s long, at most broll.web_max_per_clip per clip;
     scene: media from render_scene.py (its receipt is required: an animation made for this clip);
     generated: media, source_url, approved_quote (the cost the user approved), generator?, prompt?.
    Returns [{..., "vt0", "frames", "box": (x, y, w, h), "kind": episode|still|video, "path"}]."""
    br, ins = ST["broll"], plan.get("inserts", [])
    if not ins:
        return []
    if not br["enabled"]:
        print(f"warning: plan.inserts ignored: style {ST['name']}@{ST['version']} has broll disabled")
        return []
    out = []
    for i, o in enumerate(ins):
        name = f"insert {i + 1} ({o.get('word', o.get('t'))})"
        def bad(msg): raise SystemExit(f"{name}: {msg}")
        src = o.get("source")
        if src not in br["sources"]: bad(f"source {src!r} not allowed (style broll.sources = {br['sources']})")
        if src != "episode" and o.get("media"):
            o = fill_from_receipt(o, ROOT / o["media"], src)
        if src == "generated":
            if not br["generated"]: bad("generated media needs style broll.generated = true")
            if not o.get("approved_quote"): bad("generated media needs approved_quote: the cost the user approved")
        if src in ("capture", "generated", "stock", "web") and not o.get("source_url"): bad("needs source_url (for posting.md)")
        if src == "stock" and not (o.get("credit") and o.get("license")):
            bad("a stock insert needs credit and license: fetch it with fetch_broll.py stock (its receipt has both)")
        if src == "web":
            if not str(o.get("why", "")).strip():
                bad("a web insert needs why: the event, product or place the speaker names that this footage shows "
                    "(stock or a scene first; web only by exception)")
            if not o.get("credit"): bad("a web insert needs credit (who made the footage)")
        if src == "scene":
            r = receipt(ROOT / o["media"]) if o.get("media") else None
            if not r or "scene" not in r:
                bad("a scene insert must be a render_scene.py render (its receipt <media>.json is missing)")
        layout, fit = o.get("layout", "full"), o.get("fit", br["fit"])
        if layout not in br["layouts"]: bad(f"layout {layout!r} not allowed (style broll.layouts = {br['layouts']})")
        if fit not in ("cover", "contain"): bad(f"fit must be cover or contain, got {fit!r}")
        d = float(o["duration"])
        if d > br["max_len_s"] + 1e-6: bad(f"{d} s is longer than broll.max_len_s = {br['max_len_s']}")
        if src == "web" and d > br["web_max_len_s"] + 1e-6:
            bad(f"{d} s of borrowed web footage; the style allows broll.web_max_len_s = {br['web_max_len_s']}")
        t = find_word(said, o, "insert") - float(o.get("lead", 0))
        kind_p = o.get("piece", "body")
        piece = next(p for p in pieces if p["kind"] == kind_p)
        if src == "episode":
            fr = o.get("from") or bad("an episode insert needs from: {seg, t, rate?}")
            path, kind = ROOT / "source" / fr["seg"], "episode"
        else:
            path = ROOT / o["media"]
            kind = "still" if path.suffix.lower() in STILL_EXT else "video"
        if not path.exists(): bad(f"media not found: {path}")
        if fit == "contain":
            check_contain(name, o, path)
        frames = int(round(d * FPS))
        box = (0, 0, OUT_W, OUT_H)
        out.append(dict(o, seg_t=t, vt0=piece["offset"] + t - piece["p0"], frames=frames, box=box, kind=kind,
                        path=path, layout=layout, fit=fit))
    out.sort(key=lambda x: x["vt0"])
    n_web = sum(x["source"] == "web" for x in out)
    if n_web > br["web_max_per_clip"]:
        raise SystemExit(f"{n_web} web inserts; the style allows broll.web_max_per_clip = {br['web_max_per_clip']} "
                         "(borrowed footage is the exception: use stock or a scene for the rest)")
    for a_, b_ in zip(out, out[1:]):
        gap = b_["vt0"] - (a_["vt0"] + a_["frames"] / FPS)
        if gap < br["min_gap_s"] - 1e-6:
            raise SystemExit(f"inserts at {a_['seg_t']:.2f}s and {b_['seg_t']:.2f}s are {gap:.2f} s apart "
                             f"(< broll.min_gap_s = {br['min_gap_s']})")
    return out


def contain_area():
    """The box a contained insert fits into: (max width, max height, centre y), canvas px. It sits above
    the captions and below the top safe zone, centred at broll.contain_cy."""
    br = ST["broll"]; cy = br["contain_cy"]
    return br["contain_w"], 2 * min(cy - ST["safe_zone"]["top"], ST["captions"]["cy"] - cy - 120), cy


def contain_size(o, path):
    """(width, height) on the canvas of a contained insert: its media, cropped by src, fitted into
    contain_area() without distortion (what ffmpeg's force_original_aspect_ratio=decrease draws)."""
    w, h = probe_video(path)[:2]
    x0, y0, x1, y1 = o.get("src") or [0, 0, 1, 1]
    a = (w * (x1 - x0)) / (h * (y1 - y0))
    bw, bh, _ = contain_area()
    return (bw, int(bw / a)) if bw / a <= bh else (int(bh * a), bh)


def check_contain(name, o, path):
    """A contained insert fills the canvas width and enough of its height (reviewer rule 2026-12-09:
    a whole 16:9 wide shot in a box read as small, with dark all around it)."""
    br = ST["broll"]; bw, bh, _ = contain_area()
    w, h = contain_size(o, path)
    if w < OUT_W:
        raise SystemExit(f"{name}: a contained insert must fill the width ({OUT_W} px): it is {w}x{h} "
                         f"(broll.contain_w = {br['contain_w']}; the media, cropped by src, is too tall for the "
                         f"{bw}x{bh} box). Crop it wider, or use cover")
    if h < br["contain_min_h"]:
        raise SystemExit(f"{name}: a contained insert must be at least broll.contain_min_h = {br['contain_min_h']} px "
                         f"tall: it is {w}x{h}. Crop src narrower (at most {OUT_W / br['contain_min_h']:.2f}:1). "
                         "Two people in a wide shot: use a split screen instead (a panels shot: the speaker live, "
                         "the listener borrowed with from)")


def listener_windows(plan):
    """Every borrowed listening shot of the plan: [(label, seg, t0, t1, src, entry)] in that file's seconds."""
    out = []
    for i, o in enumerate(plan.get("inserts", [])):
        if o.get("source") == "episode" and o.get("from"):
            fr = o["from"]; r = float(fr.get("rate", 1.0))
            out.append((f"insert {i + 1} ({o.get('word', o.get('t'))})", fr["seg"], float(fr["t"]),
                        float(fr["t"]) + float(o["duration"]) * r, o.get("src") or [0, 0, 1, 1], o))
    for s in plan.get("shots", []) + plan.get("hook_shots", []):
        for k, pn in enumerate(s.get("panels") or []):
            fr = pn.get("from")
            if fr:
                r = float(fr.get("rate", 1.0))
                out.append((f"shot {s['start']}s panel {k + 1}", fr["seg"], float(fr["t"]),
                            float(fr["t"]) + (float(s["end"]) - float(s["start"])) * r, pn.get("src") or [0, 0, 1, 1], pn))
    return out


def check_listeners(clip, plan):
    """Refuse a borrowed listening shot whose listener is talking (style broll.listener_check). Each window is
    measured once by listener_check.py (lips opening and closing) and cached in <clip>/listeners.json. An
    unjudgeable window (face too small, turned away) is refused too, unless its plan entry carries
    `listener_checked`: what you looked at to clear it by eye."""
    br = ST["broll"]
    wins = listener_windows(plan)
    if not br["listener_check"] or not wins:
        return
    import listener_check as lc
    lim = float(br["listener_mouth_max"])
    cache_p = clip / "listeners.json"
    cache = json.loads(cache_p.read_text(encoding="utf-8")) if cache_p.exists() else {}
    errors = []
    for label, seg, t0, t1, src, entry in wins:
        key = f"{seg}|{t0:.3f}|{t1:.3f}|{','.join(f'{v:.4f}' for v in src)}|v2"
        if key not in cache:
            cache[key] = lc.measure(ROOT / "source" / seg, t0, t1, tuple(src))
        r = cache[key]
        v = lc.verdict(r, lim)
        where = f"{label}: {seg} {t0:.2f}-{t1:.2f}s"
        if v == "talking":
            errors.append(f"{where}: the listener is talking (mouth score {r['score']} > {lim}). Find a silent "
                          f"window: listener_check.py <project> <seg> <shot start> <shot end> --scan {t1 - t0:.2f} --src <crop>")
        elif v == "unclear" and not entry.get("listener_checked"):
            errors.append(f"{where}: cannot judge the mouth ({r.get('why')}). Look at the frames and the words; if "
                          f"the listener is silent, add \"listener_checked\": \"<what you checked>\" to the entry")
        elif v == "unclear":
            print(f"listener check: {where}: not measurable ({r.get('why')}); cleared by eye: {entry['listener_checked']}")
        else:
            near = "  (near the limit: look at the frames)" if r["score"] > 0.8 * lim else ""
            print(f"listener check: {where}: silent (mouth score {r['score']}){near}")
    cache_p.write_text(json.dumps(cache, indent=1), encoding="utf-8")
    if errors:
        raise SystemExit("listening shots refused (style broll.listener_check):\n  " + "\n  ".join(errors))


def insert_graph(ins, idx, last, j):
    """Filter lines laying insert j (input idx) over [last] on its window; returns (lines, new label)."""
    br = ST["broll"]
    x, y, w, h = ins["box"]
    n, T0 = ins["frames"], ins["vt0"]
    ch = [f"[{idx}:v]setpts=(PTS-STARTPTS)/{float(ins.get('from', {}).get('rate', 1.0))}" if ins["kind"] == "episode"
          else f"[{idx}:v]setpts=PTS-STARTPTS", f"fps={FPS}"]
    if ins.get("src"):
        x0, y0, x1, y1 = ins["src"]
        ch.append(f"crop=trunc(iw*{x1 - x0:.5f}/2)*2:trunc(ih*{y1 - y0:.5f}/2)*2:iw*{x0:.5f}:ih*{y0:.5f}")
    if ins["fit"] == "cover":
        ch += [f"scale={w}:{h}:force_original_aspect_ratio=increase:flags=lanczos", f"crop={w}:{h}"]
    else:
        bw, bh, cy = contain_area()  # a box above the captions, centred at contain_cy, on the dark
        ch += [f"scale={bw}:{bh}:force_original_aspect_ratio=decrease:flags=lanczos",
               f"pad={w}:{h}:(ow-iw)/2:{cy}-ih/2:color={ffc('dark')}"]
    if ins["kind"] == "still" and br["still_push"] > 0:  # slow push so a still never sits frozen
        z = f"(1+{br['still_push']}*(in-1)/{max(n - 1, 1)})"
        l, tp = f"(W-W/{z})/2", f"(H-H/{z})/2"
        ch.append(f"perspective=x0='{l}':y0='{tp}':x1='{l}+W/{z}':y1='{tp}':x2='{l}':y2='{tp}+H/{z}'"
                  f":x3='{l}+W/{z}':y3='{tp}+H/{z}':interpolation=cubic:eval=frame")
    ch += [f"tpad=stop_mode=clone:stop={n}", f"trim=end_frame={n}", "setsar=1", f"setpts=PTS-STARTPTS+{T0:.6f}/TB"]
    T1 = T0 + n / FPS
    return ([",".join(ch) + f"[in{j}]",
             f"[{last}][in{j}]overlay={x}:{y}:eof_action=pass:enable='between(t,{T0:.4f},{T1 - 0.001:.4f})'[io{j}]"],
            f"io{j}")


def gain_filter(plan, start):
    """plan["gain"] = [{from, to, db}] (segment seconds) -> volume filters for an audio stream whose zero is
    segment time `start`. For a voice off the microphone (an interviewer behind the camera): 40 ms ramps, so put
    the edges in silence."""
    out = ""
    for g in plan.get("gain", []):
        a, b, db = float(g["from"]), float(g["to"]), float(g["db"])
        if b - a < 0.1 or not -20 <= db <= 20:
            raise SystemExit(f"gain {g}: needs to - from >= 0.1 s and db within -20..20")
        a, b = a - start, b - start
        out += f",volume=volume='pow(10,{db / 20:.5f}*clip(min(t-({a:.4f}),{b:.4f}-t)/0.04,0,1))':eval=frame"
    return out


def reframe(clip, plan, out, punches=(), inserts=()):
    pieces, total = pieces_of(plan)
    seg = str(ROOT / "source" / plan["seg"])
    graph, inputs, cat, shade_on = [], [], [], {}
    def add_input(*args):  # input index of the file being added (pieces, wide renders, shades)
        idx = inputs.count("-i"); inputs.extend(args); return idx
    fj = clip / "faces.json"
    faces = json.loads(fj.read_text(encoding="utf-8")) if fj.exists() else []
    moves, punch_log = [], []
    for k, p in enumerate(pieces):
        p0, fs, p1 = p["p0"], p["foot_start"], p["foot_end"]
        pre = fs - p0  # seconds of frozen first frame before the footage starts
        ki = add_input("-ss", f"{fs:.4f}", "-t", f"{p1 - fs + 0.5:.4f}", "-i", seg)
        src_shots = plan.get("hook_shots", plan["shots"]) if p["kind"] == "hook" else plan["shots"]
        shots = [s for s in src_shots if s["end"] > fs and s["start"] < p1]
        graph.append(f"[{ki}:v]split={len(shots)}" + "".join(f"[s{k}_{i}]" for i in range(len(shots))))
        spans = [(max(s["start"], fs) - fs, min(s["end"], p1) - fs) for s in shots]
        paths = []  # the lazy camera per cropped shot; a wide shot eases out of / into its neighbours' crops
        for s, (s0, s1) in zip(shots, spans):
            path = None
            if faces and "crop" in s and not s.get("lock") and ST["reframe"]["camera"] == "lazy":
                width = (fit_of(s) or 9 / 16) * SRC_H / SRC_W
                path = camera_path(faces, fs + s0, fs + s1, s["crop"][0], width, s.get("follow", False))
                moves.append((p["kind"], round(fs + s0, 2), [(round(t, 2), round(c, 3)) for t, c in path]))
            paths.append(path)
        def edge_cx(j, end):
            if j < 0 or j >= len(shots) or "crop" not in shots[j] or fit_of(shots[j]): return None
            if paths[j]: return paths[j][-1][1] if end else paths[j][0][1]
            c = shots[j]["crop"]; return c[3] if end and len(c) > 3 else c[0]
        labels = []
        for i, s in enumerate(shots):
            s0, s1 = spans[i]
            trim = f"[s{k}_{i}]trim=start={s0:.4f}:end={s1:.4f},setpts=PTS-STARTPTS"
            tag = f"{k}_{i}"
            if "stack" in s:
                top, bot = s["stack"]
                graph.append(f"{trim},split=2[t{tag}][u{tag}]")
                graph.append(f"[t{tag}]{graded(box(top, 9/8) + f",scale={OUT_W}:{OUT_H//2}:flags=lanczos")}[ta{tag}]")
                graph.append(f"[u{tag}]{graded(box(bot, 9/8) + f",scale={OUT_W}:{OUT_H//2}:flags=lanczos")}[ub{tag}]")
                graph.append(f"[ta{tag}][ub{tag}]vstack=2,setsar=1[v{tag}]")
            elif "wide" in s or "panels" in s:
                prev = edge_cx(i - 1, True) if i > 0 and shots[i - 1]["end"] >= s["start"] - 0.01 else None
                nxt = edge_cx(i + 1, False) if i + 1 < len(shots) and shots[i + 1]["start"] <= s["end"] + 0.01 else None
                mp4 = render_wide(seg, s, fs, s0, s1, p1, prev, nxt, clip, bed_args())
                wi = add_input("-i", str(mp4))
                graph.append(f"[s{k}_{i}]nullsink")
                graph.append(f"[{wi}:v]setpts=PTS-STARTPTS,trim=end={s1 - s0:.4f},setsar=1[v{tag}]")
            else:
                fit = fit_of(s)  # a wider window for a close-up camera: smaller face, picture on top,
                if fit:          # a short fade covers the seam into the dark band under it
                    ph = int(round(OUT_W / fit / 2) * 2)
                    scale = graded(f"scale={OUT_W}:{ph}:flags=lanczos") + f",pad={OUT_W}:{OUT_H}:0:0:color={ffc('dark')}"
                    bed = shade_png(ph - ST["reframe"]["close_up_seam_px"], ph)
                else:
                    scale = graded(f"scale={OUT_W}:{OUT_H}:flags=lanczos")
                    bed = grad_png(*bed_args())
                path = paths[i]
                # punch-ins whose onset falls in this shot (shot seconds); a camera cut ends one early
                mine = [pu for pu in punches if fs + s0 <= pu["t"] < fs + s1 and pu.get("piece") in (None, p["kind"])]
                if mine and not fit:
                    ps = []
                    for pu in mine:
                        T = pu["t"] - (fs + s0)
                        win = window_at(s["crop"], 9 / 16, s1 - s0, path, T)
                        S = min(pu["scale"], ST["reframe"]["max_punch"], win[2] / OUT_W)
                        ax, ay = punch_anchor(faces, pu["t"], win)
                        ps.append((T, S, ax, ay, pu.get("hold", ST["punch_in"]["hold_s"])))
                        punch_log.append({"word": pu["word"], "why": pu["why"], "piece": p["kind"],
                                          "segment_t": round(pu["t"], 3), "scale": round(S, 4),
                                          "hold": pu.get("hold", ST["punch_in"]["hold_s"]),
                                          "vertical_t": round(p["offset"] + pu["t"] - p["p0"], 3),
                                          "anchor": [round(ax), round(ay)]})
                    scale = graded(punch_filter(ps, win[2], win[3]))
                graph.append(f"{trim},{box(s['crop'], fit or 9/16, s1 - s0, path)},{scale},setsar=1[v{tag}]")
                start = p["offset"] + (0.0 if i == 0 else pre + s0)
                end = p["offset"] + (p["frames"] / FPS if i == len(shots) - 1 else pre + s1)
                shade_on.setdefault(str(bed), []).append((start, end))
            labels.append(f"[v{tag}]")
        n, dur = p["frames"], p["frames"] / FPS
        # whole-frame piece; the body's last frame is held (clone) when the hold outlasts usable footage
        lead = p["a"] - p0
        vf = f"fps={FPS},"  # tpad needs a known frame rate after concat, or its start frames collapse
        if pre > 0.001:  # tpad's start frames don't shift the later timestamps: re-stamp in order
            vf += f"tpad=start_mode=clone:start={int(round(pre * FPS))},setpts=N/({FPS}*TB),"
        vf += f"tpad=stop_mode=clone:stop_duration={dur + 1:.3f},trim=end_frame={n}"
        tail = ST["hook"]["join_tail_s"]
        dip = ST["hook"]["join"] == "dip"  # "cut": a hard cut, no fades
        if p["kind"] == "hook" and dip:  # the cold open dips into the brand dark over its silent tail
            vf += f",fade=t=out:st={dur - tail:.4f}:d={tail}:color={ffc('dark')}"
        elif lead > 0 and dip:           # ...and the clip proper rises out of it
            vf += f",fade=t=in:st=0:d={lead:.4f}:color={ffc('dark')}"
        graph.append("".join(labels) + f"concat=n={len(shots)}:v=1:a=0,{vf}[pv{k}]")
        af = f"[{ki}:a:0]aresample=48000,atrim=end={dur - pre:.6f}" + gain_filter(plan, fs)
        if dip:  # silent before the first word
            af += f",afade=t=in:st={p['a'] - fs:.4f}:d={0.08 if lead > 0 else 0.012}"
        else:    # hard cut: only a de-click at the piece's first sample (the lead is a few frames of room tone)
            af += ",afade=t=in:st=0:d=0.012"
        if p["kind"] == "body":  # silence after the last word: the end hold
            af += f",afade=t=out:st={p['speech_end'] - fs - 0.02:.4f}:d=0.15"
        else:                    # silence after the hook's last word: its tail (short on a hard cut)
            af += f",afade=t=out:st={p['speech_end'] - fs - 0.02:.4f}:d={min(0.12, tail + 0.01):.3f}"
        if pre > 0.001:
            af += f",adelay=delays={int(round(pre * 1000))}:all=1"
        graph.append(af + f",apad=whole_dur={dur:.6f},atrim=end={dur:.6f}[pa{k}]")
        cat.append(f"[pv{k}][pa{k}]")
    graph.append("".join(cat) + f"concat=n={len(pieces)}:v=1:a=1[cv][ca]")
    # pad past the end: the duration cap below then cuts audio and video at the same instant
    graph.append(f"[ca]apad=whole_dur={total + 1:.6f}[aout]")
    last = "cv"
    for j, (png, spans) in enumerate(sorted(shade_on.items())):
        si = add_input("-loop", "1", "-i", str(png))
        en = "+".join(f"between(t,{a0:.4f},{a1 - 0.001:.4f})" for a0, a1 in spans)
        graph.append(f"[{last}][{si}:v]overlay=0:0:shortest=1:enable='{en}'[sh{j}]")
        last = f"sh{j}"
    # extra shade over a burned-in graphic that sits higher (e.g. a tweet card): eased in and out
    for sd in plan.get("shades", []):
        for p in pieces:
            f0, f1 = max(sd["from"], p["p0"]), min(sd["to"], p["p0"] + p["frames"] / FPS)  # incl. the frozen hold
            if f1 <= f0: continue
            o0, o1 = p["offset"] + f0 - p["p0"], p["offset"] + f1 - p["p0"]
            png = shade_png(sd["y0"], sd["y0"] + ST["shade"]["fade_px"], ST["shade"]["color"])
            k = add_input("-loop", "1", "-r", str(FPS), "-i", str(png))
            fin = "" if f0 > sd["from"] else f",fade=t=in:st={max(o0 - 0.3, 0):.3f}:d=0.4:alpha=1"
            fout = "" if f1 < sd["to"] else f",fade=t=out:st={o1 - 0.1:.3f}:d=0.4:alpha=1"
            if not fin: fin = f",fade=t=in:st={o0:.3f}:d=0.01:alpha=1"
            if not fout: fout = f",fade=t=out:st={o1:.3f}:d=0.01:alpha=1"
            graph.append(f"[{k}:v]format=rgba{fin}{fout}[xs{k}]")
            graph.append(f"[{last}][xs{k}]overlay=0:0:shortest=1[xo{k}]")
            last = f"xo{k}"
    # B-roll inserts over the finished picture (its own audio unused); a full insert gets the caption bed back
    for j, ins in enumerate(inserts):
        n = ins["frames"]
        if ins["kind"] == "episode":
            fr = ins["from"]; r = float(fr.get("rate", 1.0))
            idx = add_input("-ss", f"{fr['t']:.4f}", "-t", f"{n / FPS * r + 0.5:.4f}", "-i", str(ins["path"]))
        elif ins["kind"] == "still":
            idx = add_input("-loop", "1", "-framerate", str(FPS), "-t", f"{n / FPS + 0.5:.4f}", "-i", str(ins["path"]))
        else:
            idx = add_input("-ss", f"{float(ins.get('media_t', 0)):.4f}", "-t", f"{n / FPS + 0.5:.4f}", "-i", str(ins["path"]))
        lines, last = insert_graph(ins, idx, last, j)
        graph += lines
        bi = add_input("-loop", "1", "-i", str(grad_png(*bed_args())))  # the caption bed over the insert
        T0 = ins["vt0"]; T1 = T0 + n / FPS
        graph.append(f"[{last}][{bi}:v]overlay=0:0:shortest=1:enable='between(t,{T0:.4f},{T1 - 0.001:.4f})'[ib{j}]")
        last = f"ib{j}"
    fade = plan.get("end_fade", ST["ending"]["fade_s"])
    efade = f"fade=t=out:st={total - fade:.4f}:d={fade}:color={ffc(ST['ending']['fade_color'])}," if fade > 0 else ""
    graph.append(f"[{last}]{efade}format=yuv420p[vout]")
    (clip / "reframe-filter.txt").write_text(";\n".join(graph), encoding="utf-8")
    (clip / "camera-moves.json").write_text(json.dumps(moves, indent=0), encoding="utf-8")
    if punches or (clip / "punches.json").exists():
        (clip / "punches.json").write_text(json.dumps(punch_log, indent=1), encoding="utf-8")
    frames = int(round(total * FPS))
    cmd = ["ffmpeg", "-nostdin", "-v", "error", "-y", *inputs, "-/filter_complex", str(clip / "reframe-filter.txt"),
           "-map", "[vout]", "-map", "[aout]", "-c:v", "libx264", "-crf", "15", "-preset", "medium",
           "-r", str(FPS), "-t", f"{frames / FPS:.6f}", "-c:a", "aac", "-b:a", "256k", "-ar", "48000", str(out)]
    subprocess.run(cmd, check=True)
    return pieces, total


def silences(wav, noise=None, d=0.1):
    noise = noise or f"{ST['pacing']['noise_db']}dB"
    err = subprocess.run(["ffmpeg", "-nostdin", "-v", "info", "-i", str(wav), "-af",
                          f"silencedetect=noise={noise}:d={d}", "-f", "null", "-"],
                         capture_output=True, text=True).stderr
    out, s0 = [], None
    for line in err.splitlines():
        if "silence_start:" in line: s0 = float(line.split("silence_start:")[1])
        if "silence_end:" in line and s0 is not None:
            out.append((s0, float(line.split("silence_end:")[1].split()[0]))); s0 = None
    return out


SENTENCE_END = re.compile(r"[.?!][\"'”’]?$")


def edge_words_dropped(ws, a, b, within=0.05):
    """Words [{text, start}] a piece from a to b keeps, minus what is said just outside it. The edge
    tolerances (a - 0.2, b + 0.15) are there for a FIRST word stamped early and a LAST word stamped
    late; but an edge placed in the dip between two sentences also catches the neighbour sentence's
    word when it runs straight on: at the end, the next sentence's first word ("zone. No", "forward.
    And I", "two. Yeah"), stamped within `within` s of the edge after a sentence end; at the start,
    the previous sentence's last word ("it's true. | And I hope"), stamped before the edge and ending
    a sentence. Neither is heard, and its caption shows a word nobody says (under the flash, a ghost).
    An early first word or a late last word belongs to the piece's own sentence, so it stays."""
    while len(ws) > 1 and ws[0]["start"] < a and SENTENCE_END.search(ws[0]["text"]):
        print(f"captions: left off {ws[0]['text']!r} at the piece's start ({a:.2f}): the previous sentence's "
              f"last word, stamped before the edge, is not heard")
        ws = ws[1:]
    for i, w in enumerate(ws):
        if i and w["start"] >= b - within and SENTENCE_END.search(ws[i - 1]["text"]):
            print(f"captions: left off {' '.join(x['text'] for x in ws[i:])!r} at the piece's end ({b:.2f}): "
                  f"the next sentence, stamped at the edge, is not heard")
            return ws[:i]
    return ws


def captions(plan, words, layout_at, sil=(), shift=0.0):
    """Pages of up to captions.max_words words (<= max_chars) with one entry per spoken word (karaoke).
    Times come out relative to plan["range"][0], plus `shift` (the piece's output offset)."""
    a, b = plan["range"]
    fixes = {norm(k): v for k, v in plan.get("corrections", {}).items()}
    for w in words:
        if norm(w["text"]) in fixes:
            w["text"] = re.sub(r"[\w'-]+", fixes[norm(w["text"])], w["text"], count=1)
        for s0, s1 in sil:  # an onset placed inside measured silence moves to where speech resumes
            if s0 <= w["start"] < s1 and s1 - w["start"] < 0.5:
                w["start"] = s1
                break
    cuts = plan.get("cuts", [])
    emph = emphasis_words(plan)
    def in_cut(t): return any(c0 <= t < c1 for c0, c1 in cuts)
    for w in words:  # timestamp jitter: a word stamped just inside a cut's end is spoken after it
        for c0, c1 in cuts:
            if c1 - 0.2 <= w["start"] < c1: w["start"] = c1
    for d in plan.get("drop", []):  # misheard words: [{"text": "is", "near": 28.9}]
        cand = [w for w in words if norm(w["text"]) == norm(d["text"]) and abs(w["start"] - d["near"]) < 1.0]
        if cand: words.remove(min(cand, key=lambda w: abs(w["start"] - d["near"])))
    # a caption page never spans a plan cut or a join between two moments of the episode
    breaks = sorted([c0 for c0, _ in cuts] + seg_joins(plan))
    def seg_id(t): return sum(1 for c in breaks if t >= c)
    ws = edge_words_dropped([dict(w) for w in words
                             if a - 0.2 <= w["start"] < b + 0.15 and not in_cut(w["start"])  # caption-onset jitter
                             and norm(w["text"]) not in FILLERS and w["text"] != ">>"], a, b)
    ws = [dict(w, start=max(w["start"], a)) for w in ws]
    limit = b - 0.3  # the clip's last words stay readable even when their timestamp runs late
    for w in reversed(ws):
        if w["start"] <= limit: break
        w["start"] = limit; limit -= 0.12
    # stutters: a word said twice in a row shows once (the second, fluent take)
    ws = [w for i, w in enumerate(ws)
          if not (i + 1 < len(ws) and norm(w["text"]) == norm(ws[i + 1]["text"]) and norm(w["text"]))]
    joins = {tuple(norm(x) for x in j.split()) for j in plan.get("keep_together", [])}
    cs = ST["captions"]
    def glued(prev, cur):  # True when prev+cur are the head of a keep_together phrase
        return any(j[:2] == (norm(prev), norm(cur)) for j in joins if len(j) >= 2)
    for i, w in enumerate(ws):
        nxt = ws[i + 1]["start"] if i + 1 < len(ws) else b
        stop = min([c for c in breaks if c > w["start"]] + [b, nxt, w["start"] + 0.7])
        w["end"] = stop
    pages, cur = [], []
    for i, w in enumerate(ws):
        text = re.sub(r"[^\w'%$* -]", "", w["text"]).strip()  # a correction may be two words, or mask a swear ("f*ck")
        if not text:
            continue
        if cur:
            prev = cur[-1]
            joined = len(" ".join(x["t"] for x in cur) + " " + text)
            if glued(prev["t"], text) and seg_id(w["start"]) == seg_id(prev["start"]):
                if joined > cs["keep_together_max_chars"] and len(cur) > 1:  # move the head word over so the phrase stays whole
                    pages.append(cur[:-1]); cur = cur[-1:]
            elif (len(cur) >= cs["max_words"] or joined > cs["max_chars"] or re.search(r"[.,?!;:]$", prev["raw"])
                    or w["start"] - prev["end"] > cs["page_break_pause_s"] or seg_id(w["start"]) != seg_id(prev["start"])):
                pages.append(cur); cur = []
        cur.append({"t": text, "raw": w["text"], "start": w["start"], "end": w["end"]})
    if cur:
        pages.append(cur)
    out = []
    for pi, pg in enumerate(pages):
        text = " ".join(x["t"] for x in pg)
        em = [k for k, x in enumerate(pg) if norm(x["t"]) in emph]
        nxt = pages[pi + 1][0]["start"] if pi + 1 < len(pages) else None
        for k, x in enumerate(pg):
            s = x["start"]
            e = pg[k + 1]["start"] if k + 1 < len(pg) else x["end"]
            if k + 1 == len(pg) and nxt is not None and 0 < nxt - e < 0.3 and seg_id(nxt) == seg_id(s):
                e = nxt  # hold through a short breath instead of flickering
            c = {"start": round(s - a + shift, 3), "end": round(e - a + shift, 3), "text": text, "active": k}
            if em: c["emphasis"] = em
            cy = layout_at(s)
            if cy: c["cy"] = cy
            out.append(c)
    return out, ws


def style_font():
    """The style's font file, cached per URL in <project>/_work/fonts/. Used for the name tags and
    handed to reel-recut."""
    return stylelib.font_path(ST, ROOT)


def tag_png(path, who, cy, safe):
    """Speaker name tag on a rounded plate: name, role lines, organisation lines, in the style's
    name_tags colors and sizes. Lines shrink (to name_tags.min_size) to stay inside the safe width."""
    from PIL import Image, ImageDraw, ImageFont
    nt, wt = ST["name_tags"], ST["brand"]["weights"]
    font = style_font()
    def f(size, weight):
        ft = ImageFont.truetype(str(font), size); ft.set_variation_by_name(weight); return ft
    d = ImageDraw.Draw(Image.new("RGBA", (OUT_W, OUT_H)))
    maxw = safe - 2 * 34  # plate inside the platform-safe width, then its padding
    def line(t, size, weight, color):
        for sz in range(size, nt["min_size"] - 1, -1):
            ft = f(sz, weight); bb = d.textbbox((0, 0), t.upper(), font=ft)
            if bb[2] - bb[0] <= maxw: return (t.upper(), ft, rgb(color) + (255,), bb)
        raise ValueError(f"name-tag line too long: {t}")
    rows = [line(who["name"], nt["name_size"], wt["tag_name"], nt["name_color"])]
    rows += [line(t, nt["role_size"], wt["tag_role"], nt["role_color"]) for t in who.get("role", [])]
    rows += [line(t, nt["org_size"], wt["tag_org"], nt["org_color"]) for t in who.get("org", [])]
    gap = [0, 16] + [10] * (len(rows) - 2)
    w = max(r[3][2] - r[3][0] for r in rows); h = sum(r[3][3] - r[3][1] for r in rows) + sum(gap)
    padx, pady = 34, 26
    img = Image.new("RGBA", (OUT_W, OUT_H), (0, 0, 0, 0)); dr = ImageDraw.Draw(img)
    x0, y0 = (OUT_W - w) // 2 - padx, cy - h // 2 - pady
    dr.rounded_rectangle([x0, y0, OUT_W - x0, y0 + h + 2 * pady], radius=22,
                         fill=rgb(nt["plate_color"]) + (nt["plate_alpha"],))
    y = y0 + pady
    for (t, ft, c, bb), g in zip(rows, gap):
        y += g
        dr.text(((OUT_W - (bb[2] - bb[0])) // 2 - bb[0], y - bb[1]), t, font=ft, fill=c)
        y += bb[3] - bb[1]
    img.save(path)


def name_tags(clip, plan, pieces, vt):
    """Who is speaking: plan["tags"] = [{"who": key, "at": segment seconds, "dur": s}] with
    plan["people"][key] = {"name", "role": [...], "org": [...]}. Default: the guest, as the clip proper starts."""
    nt = ST["name_tags"]
    if not nt["enabled"]:
        return []
    people = plan.get("people", {})
    tags = plan.get("tags", [{"who": "guest", "at": pieces[-1]["a"] + 0.05}] if "guest" in people else [])
    out = []
    for i, t in enumerate(tags):
        who = people[t["who"]]
        png = clip / "_reel_work" / f"tag-{t['who']}.png"
        png.parent.mkdir(exist_ok=True)
        tag_png(png, who, t.get("cy", nt["cy"]), safe_width(plan))
        piece = next(p for p in pieces if p["kind"] == t.get("piece", "body"))
        s = vt(piece, t["at"])
        out.append({"image": str(png), "start": round(s, 3), "duration": t.get("dur", nt["duration_s"]),
                    "fade": nt["fade_s"]})
    return out


def safe_width(plan):
    return plan.get("safe_width") or ST["safe_zone"]["safe_width"]


def check_shot_cover(plan):
    """Refuse a shot list that does not cover the footage it frames. The vertical holds the whole range,
    cut material included, so a shot left out (easy to do inside a long plan cut) makes the picture
    shorter than the audio: everything after it shifts and the last frame freezes to the end."""
    spans = [("range", *plan["range"], plan["shots"])]
    if plan.get("hook"):
        spans.append(("hook", *plan["hook"], plan.get("hook_shots", plan["shots"])))
    for name, a, b, shots in spans:
        t = a
        for s in sorted(shots, key=lambda s: s["start"]):
            if s["end"] <= t: continue
            if s["start"] > t + 1 / FPS: break
            t = s["end"]
        if t < b - 1 / FPS:
            raise SystemExit(f"plan.shots leaves {t:.2f}s uncovered inside the {name} ({a:.2f}-{b:.2f}): list every "
                             "camera shot, also those inside a plan cut, or the picture freezes after it")


def check_plan(plan):
    """Warnings where a plan leaves what its style expects; refuses a shot list with a hole in it."""
    check_shot_cover(plan)
    hk = ST["hook"]
    if plan.get("hook"):
        n = plan["hook"][1] - plan["hook"][0]
        lo, hi = hk["length_s"]
        if not lo <= n <= hi:
            print(f"warning: hook is {n:.2f} s; the style expects {lo}-{hi} s (longer only when the idea needs "
                  f"the extra words to finish)")
        if hk["join"] == "flash":  # the whoosh rises before the white, which starts before the cut
            import flash as flashlib
            rise = flashlib.LEAD_S + float(flashlib.cut_index(ST, FPS) / FPS)
            air = hk["join_tail_s"] - rise  # silence between the hook's last word and the whoosh
            if air < 0.1:
                print(f"WARNING: the flash's sound starts {rise:.2f} s before the cut but the hook's tail is "
                      f"{hk['join_tail_s']:.2f} s: it plays over the end of the hook's last word and the "
                      f"cold open sounds cut off. Use a style whose hook.join_tail_s is at least {max(0.5, rise + 0.1):.2f}")
    if len(plan.get("banner", [])) > hk["title"]["max_lines"]:
        print(f"warning: title has {len(plan['banner'])} lines; the style allows {hk['title']['max_lines']}")


def seg_joins(plan):
    """Join times of a segment made by join_segs.py (segment seconds); [] for a plain segment."""
    side = ROOT / "source" / (plan["seg"] + ".join.json")
    return json.loads(side.read_text(encoding="utf-8"))["joins"] if side.exists() else []


def check_slivers(plan, min_s=0.25):
    """A plan cut (or the range / hook edge) a few frames from a camera cut leaves a flash of the
    other camera: warn when a shot shows for less than min_s between such edges."""
    runs = []
    if plan.get("hook"):
        runs.append(tuple(plan["hook"]))
    a, b = plan["range"]
    for c0, c1 in sorted(plan.get("cuts", [])):
        if c0 > a: runs.append((a, c0))
        a = max(a, c1)
    runs.append((a, b))
    shots = plan.get("hook_shots", []) + plan["shots"]
    for r0, r1 in runs:
        for sh in shots:
            v0, v1 = max(r0, sh["start"]), min(r1, sh["end"])
            if 0 < v1 - v0 < min_s and not (sh["start"] <= r0 and sh["end"] >= r1):
                print(f"WARNING: only {v1 - v0:.2f} s of the shot {sh['start']}-{sh['end']} shows between "
                      f"{r0:.2f} and {r1:.2f}: a flash of another camera; move the cut edge onto the camera cut")


def check_joins(plan, inserts):
    """A segment made by join_segs.py carries its joins (<seg>.join.json). Every join inside the body
    must sit under an insert (a cutaway or B-roll): the speaker visibly jumps between two moments of the
    episode there. A join inside a plan cut moves the seam to that cut, so the insert covers the cut. The
    cold open must come from one section. Plain segments have no sidecar and skip this."""
    joins = seg_joins(plan)
    if not joins:
        return
    a, b = plan["range"]
    if plan.get("hook") and any(plan["hook"][0] < j < plan["hook"][1] for j in joins):
        raise SystemExit(f"the hook {plan['hook']} crosses a join of {plan['seg']}: take the cold open from one section")
    covers = [(i["seg_t"], i["seg_t"] + i["frames"] / FPS) for i in inserts if i.get("piece", "body") == "body"]
    for j in joins:
        if not a < j < b:
            continue
        w0, w1 = next(((c0, c1) for c0, c1 in plan.get("cuts", []) if c0 <= j <= c1), (j, j))
        if not any(s <= w0 - 0.1 and e >= w1 + 0.1 for s, e in covers):
            raise SystemExit(f"join at {j:.2f}s of {plan['seg']} is not covered: put an insert (a listening "
                             f"cutaway or B-roll) over {w0 - 0.1:.2f}-{w1 + 0.1:.2f}s")
        print(f"join at {j:.2f}s: covered by an insert")


def load_words(plan):
    """The episode's platform auto-caption words [{t, w}] (episode seconds)."""
    p = ROOT / plan.get("caption_words", "source/auto-words.json")
    if not p.exists():
        raise SystemExit(f"caption words not found: {p} (make it with yt_words.py from the "
                         f"episode's .json3 subtitles, or set plan.caption_words)")
    return json.loads(p.read_text(encoding="utf-8"))


def plan_overlays(plan, said, pieces, vt):
    """plan["overlays"] = [{media (project-relative), word|t, n?, near?, lead?, piece?, duration, fade,
    x, y, scale}] -> reel-recut overlays (vertical seconds). A video with alpha (ProRes 4444 .mov,
    VP9 .webm) or a PNG; x/y = top-left canvas px (default centred), duration = OUTPUT seconds."""
    out = []
    for o in plan.get("overlays", []):
        t = find_word(said, o, "overlay") - float(o.get("lead", 0))
        piece = next(p for p in pieces if p["kind"] == o.get("piece", "body"))
        media = ROOT / o["media"]
        if not media.exists():
            raise SystemExit(f"overlay media not found: {media}")
        ov = {"media": str(media.resolve()), "start": round(vt(piece, t), 3)}
        ov.update({k: o[k] for k in ("duration", "fade", "x", "y", "scale") if k in o})
        out.append(ov)
    takeovers = [o for o in out if takeover_kind(o["media"])]
    for o in takeovers:  # the takeover fills the frame with the brand dark: a deliberate dark stretch for QA
        o["dark_background"] = True
    for o in takeovers:
        k = takeover_kind(o["media"])
        if k == "card" and not ST["graphics"]["enabled"]:
            raise SystemExit(f"overlay {Path(o['media']).name} is a graphic card but the style has graphics off")
        if k == "chart" and not ST["charts"]["enabled"]:
            raise SystemExit(f"overlay {Path(o['media']).name} is a chart but the style has charts off")
    if len(takeovers) > ST["graphics"]["max_takeovers"]:
        raise SystemExit(f"{len(takeovers)} takeover graphics (cards + charts) in the plan; the style allows "
                         f"graphics.max_takeovers = {ST['graphics']['max_takeovers']}")
    return out


def receipt(media):
    """The render receipt render_graphic.py / render_chart.py wrote next to a media file, or None."""
    r = Path(str(media) + ".json")
    return json.loads(r.read_text(encoding="utf-8")) if r.exists() else None


def takeover_kind(media):
    """"card" (render_graphic.py), "chart" (render_chart.py) or None for any other overlay."""
    r = receipt(media)
    if not r:
        return None
    return "card" if "template" in r else "chart" if r.get("kind") in ("line", "bar") else None


def clip_words(clip, plan):
    """The episode's caption words on the segment timeline ([{text, start}], segment seconds), with the
    fitted episode -> segment offset (or plan.offset). Everything is placed against these."""
    a, b = plan["range"]
    yt = load_words(plan)
    off, n = fit_offset(clip, yt)
    print(f"offset {off:.3f}s from {n} matched words")
    if "offset" in plan:
        print(f"using measured offset {plan['offset']:.3f}s (fit differs by {off - plan['offset']:+.3f}s)")
        off = plan["offset"]
    # Local (per-event) correction measured WORSE than the global offset against hand-measured
    # onsets (whisper's per-word noise dominates), so it is opt-in only.
    at = local_offsets(clip, yt, off) if plan.get("local_timing", False) else (lambda t: off)
    lo = min([a] + plan.get("hook", [a])); hi = max([b] + plan.get("hook", [b]))
    words = [{"text": w["w"], "start": w["t"] - at(w["t"])} for w in yt if lo - 2 < w["t"] - off < hi + 2]
    drift = [at(w["t"]) - off for w in yt if a < w["t"] - off < b]
    print(f"local timing correction: {min(drift):+.2f}..{max(drift):+.2f}s around the global offset")
    return words


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if len(args) != 2:
        raise SystemExit("usage: python build_clip.py <project-dir> <clipNN> "
                         "[--reframe-only] [--force-reframe] [--propose-punches]")
    clip, plan = load_clip(*args)
    print(f"source {plan['seg']}: {SRC_W}x{SRC_H} @ {FPS} fps; style {ST['name']}@{ST['version']} "
          f"({', '.join(str(f) for f in STYLE_FILES)})")
    check_plan(plan)
    (clip / "style.resolved.json").write_text(json.dumps(ST, indent=1), encoding="utf-8")
    a, b = plan["range"]
    words = clip_words(clip, plan)
    vertical = clip / f"vertical-{plan.get('version', 'v1')}.mp4"
    pieces, total = pieces_of(plan)
    title_face_check(clip, plan, pieces)
    if "--propose-punches" in sys.argv:  # print the automatic proposal, build nothing
        if not ST["punch_in"]["enabled"]:
            raise SystemExit(f"style {ST['name']}@{ST['version']} has punch_in disabled")
        for pu in punch_plan(clip, plan, words, propose=True):
            print(f"  {pu['t']:8.2f}s  {pu['word']:<16} {pu['why']}")
        return
    said = spoken(plan, words)
    inserts = plan_inserts(clip, plan, said, pieces)
    check_slivers(plan)
    check_joins(plan, inserts)
    check_listeners(clip, plan)
    punches = punch_plan(clip, plan, words)
    if punches:
        print("punch-ins: " + ", ".join(f"{p['word']} @{p['t']:.2f}s" for p in punches))
    # The vertical is a cache: rebuild it when anything it is made from changed (a new punch, insert,
    # shot or style value), not only when it is missing. Keys read only by the finish stage are left out.
    finish_only = {"overlays", "posting", "emphasis", "corrections", "banner", "banner_end", "tags",
                   "caption_words", "people", "banner_cy", "audio"}
    reframe_style = {k: v for k, v in ST.items() if k != "planner"}  # the planner only proposes; it draws nothing
    key = hashlib.sha256(json.dumps([{k: v for k, v in plan.items() if k not in finish_only}, reframe_style, punches,
                                     inserts], sort_keys=True, default=str).encode()).hexdigest()
    key_file = vertical.with_suffix(".key")
    stale = not key_file.exists() or key_file.read_text().strip() != key
    if not vertical.exists() or stale or "--force-reframe" in sys.argv:
        if vertical.exists() and stale:
            print(f"reframe inputs changed since {vertical.name} was made: rebuilding it")
        reframe(clip, plan, vertical, punches, inserts)
        key_file.write_text(key + "\n")
    if "--reframe-only" in sys.argv:
        return
    def layout_for(shots):
        def layout_at(t):
            for s in shots:
                if s["start"] <= t < s["end"]:
                    return OUT_H // 2 if "stack" in s else s.get("caption_cy")
            return None
        return layout_at
    sil = silences(clip / "audio16.wav")
    caps, flat, manual = [], [], []
    for p in pieces:
        sub = dict(plan, range=[p["a"], p["speech_end"]], cuts=p["cuts"],  # a drop may name its piece
                   drop=[d for d in plan.get("drop", []) if d.get("piece", p["kind"]) == p["kind"]])
        shots = plan.get("hook_shots", plan["shots"]) if p["kind"] == "hook" else plan["shots"]
        pc, used = captions(sub, [dict(w) for w in words], layout_for(shots), sil,
                            shift=p["offset"] + p["a"] - p["p0"])
        if p["kind"] == "hook" and pc:  # nothing is said after the hook's last word: the dip starts there
            hook_last = pc[-1]["start"]
        if p["kind"] == "body" and pc:  # the last line stays up into the held beat
            last_end = pc[-1]["end"]
            for c in pc:
                if c["end"] == last_end: c["end"] = round(last_end + plan.get("last_caption_hold", ST["ending"]["last_caption_hold_s"]), 3)
        caps += pc
        flat += [{"text": w["text"], "start": round(w["start"] - p["p0"] + p["offset"], 3),
                  "end": round(w["end"] - p["p0"] + p["offset"], 3)} for w in used]
        manual += [[round(c0 - p["p0"] + p["offset"], 3), round(c1 - p["p0"] + p["offset"], 3)] for c0, c1 in p["cuts"]]
    (clip / "words-vertical.json").write_text(json.dumps(flat, indent=1), encoding="utf-8")
    body = pieces[-1]
    def vt(piece, t): return piece["offset"] + t - piece["p0"]  # segment seconds -> vertical seconds
    speech_end = vt(body, body["speech_end"])
    protect = [[round(speech_end - 0.05, 3), round(total, 3)]]
    if pieces[0]["kind"] == "hook":  # the dip between hook and clip is a deliberate pause
        protect.append([round(hook_last, 3), round(vt(body, body["a"]) + 0.05, 3)])
    tags = name_tags(clip, plan, pieces, vt)
    for tg in tags:
        for ins in inserts:
            if tg["start"] < ins["vt0"] + ins["frames"] / FPS and ins["vt0"] < tg["start"] + tg["duration"]:
                print(f"warning: insert at {ins['seg_t']:.2f}s runs under a name tag; move one of them")
    povs = plan_overlays(plan, said, pieces, vt)
    # plan overlays draw over the title and the name tags (reel-recut order: banner, tags, plan
    # overlays, captions): a full-frame graphic there hides them, so say so
    title_end = pieces[0]["frames"] / FPS if pieces[0]["kind"] == "hook" else ST["hook"]["title"]["no_hook_end_s"]
    for ov in povs:
        d = ov.get("duration")
        if d is None:  # a video overlay defaults to its own length
            d = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                                      ov["media"]], capture_output=True, text=True, check=True).stdout)
        s, e = ov["start"], ov["start"] + d
        name = Path(ov["media"]).name
        if plan.get("banner") and title_end is not None and s < title_end:
            print(f"warning: overlay {name} at {s:.2f}s starts while the title is up (until {title_end:.2f}s)")
        for tg in tags:
            if tg["start"] < e and s < tg["start"] + tg["duration"]:
                print(f"warning: overlay {name} at {s:.2f}s runs over a name tag; move one of them")
    overlays = tags + povs
    flash = None
    if ST["hook"]["join"] == "flash" and pieces[0]["kind"] == "hook":
        # a hard cut under a white flash: the overlay sits above the captions (layer top) and is
        # declared to QA as a deliberate flash; the sound is mixed in after the finish
        import flash as flashlib
        mov, nfr, ci = flashlib.render(ST, OUT_W, OUT_H, FPS, clip)
        cut = pieces[0]["frames"] / FPS  # the body's first frame, vertical seconds
        # float(): at a fractional rate (24000/1001) FPS is a Fraction, and the spec is JSON
        flash = {"media": str(mov.resolve()), "start": round(float(cut - ci / FPS), 4),
                 "duration": round(float(nfr / FPS), 4),
                 "fade": 0, "x": 0, "y": 0, "layer": "top", "flash": True}
        overlays.append(flash)
    renders = ROOT / "renders"; renders.mkdir(exist_ok=True)
    cs, ti, wt, pc = ST["captions"], ST["hook"]["title"], ST["brand"]["weights"], ST["pacing"]
    spec = {
        "source": vertical.name,
        "output": str(renders / f"{plan['slug']}-{plan.get('version', 'v1')}.mp4"),
        "work_dir": "_reel_work",
        "font": str(style_font()),
        "width": OUT_W, "height": OUT_H,
        "fps": ST["canvas"]["fps"],
        "style": {"accent_color": col(ti["box_color"]), "text_color": col(cs["text_color"]),
                  "stroke_color": col(cs["stroke_color"]), "banner_text_color": col(ti["text_color"]),
                  "highlight_color": col(cs["active_color"]), "emphasis_color": col(cs["emphasis_color"]),
                  "font_url": ST["brand"]["font_url"],
                  "banner_weight": wt["title"], "banner_size": ti["size"],
                  "caption_weight": wt["caption"], "caption_size": cs["size"], "caption_stroke": cs["stroke"],
                  "caption_cy": cs["cy"], "caption_uppercase": cs["uppercase"],
                  "active_scale": cs["active_scale"], "emphasis_scale": cs["emphasis_scale"],
                  "safe_width": safe_width(plan)},
        "banner": plan["banner"], "banner_cy": plan.get("banner_cy", ti["cy"]),
        "silence_cut": {"enabled": True, "noise_db": pc["noise_db"],
                        "min_pause": plan.get("min_pause", pc["min_pause"]),
                        "edge": pc["edge"], "protect": protect},
        "manual_cuts": manual,
        "words": "words-vertical.json",
        "captions": caps,
        "overlays": overlays,
    }
    if pieces[0]["kind"] == "hook":  # the hook title stays up for the cold open, fading with its dip
        spec["banner_until"] = round(pieces[0]["frames"] / FPS - 0.01, 3)
        spec["banner_fade"] = ST["hook"]["join_tail_s"] if ST["hook"]["join"] == "dip" else 0
    else:
        spec["banner_end"] = plan.get("banner_end", ti["no_hook_end_s"])
    (clip / "spec.json").write_text(json.dumps(spec, indent=1), encoding="utf-8")
    subprocess.run([sys.executable, str(REEL), str(clip / "spec.json")], check=True, cwd=str(REEL.parent))
    mix = flash_track(clip, Path(spec["output"]), flash) if flash and ST["hook"]["flash"]["sfx"] else None
    mix = sound_layer(clip, plan, Path(spec["output"]), inserts, said, pieces, punches, mix)
    loudness_pass(Path(spec["output"]), mix)
    if pieces[0]["kind"] == "hook":
        cut = float(pieces[0]["frames"] / FPS)
        line = None  # the picked moment's hook line (clip-selection), when the plan names its candidate
        cands = ROOT / "candidates.json"
        if plan.get("candidate") and cands.exists():
            line = next((c.get("hook_line") for c in json.loads(cands.read_text(encoding="utf-8")).get("candidates", [])
                         if c.get("id") == plan["candidate"]), None)
        check_hook_heard(clip, Path(spec["output"]), [w["text"] for w in flat if w["start"] < cut], cut, line)
    graphics = [o for o in povs if takeover_kind(o["media"])]
    if inserts or graphics:
        record_sources(clip, plan, inserts, graphics)
    if inserts:
        check_inserts(clip, inserts)
    if tags:
        check_tag_shots(clip, plan, pieces, tags, vt)


def out_time(cuts):
    """Vertical seconds -> output seconds through the finish's cut list (plan cuts and pause removal)."""
    cuts = sorted(cuts)
    return lambda v: v - sum(max(0.0, min(v, b) - a) for a, b in cuts)


def camera_changes(plan, pieces, vt):
    """Vertical seconds where the picture changes camera: every shot start inside a piece's footage."""
    out = []
    for p in pieces:
        shots = plan.get("hook_shots", plan["shots"]) if p["kind"] == "hook" else plan["shots"]
        lo, hi = p["p0"], p["p0"] + p["frames"] / FPS
        out += [vt(p, s["start"]) for s in shots if lo < s["start"] < hi]
    return sorted(out)


def tag_overruns(tags, changes, tol=None):
    """[(tag, change)] for each name tag still up after a camera change (output seconds). The tag then
    labels whoever the next shot shows: a host tag over the guest's face."""
    tol = 1 / FPS if tol is None else tol
    bad = []
    for tg in tags:
        s, e = tg["start"], tg["start"] + tg["duration"]
        c = next((c for c in changes if s + tol < c < e - tol), None)
        if c is not None:
            bad.append((tg, c))
    return bad


def check_tag_shots(clip, plan, pieces, tags, vt):
    """Warn when a name tag outlasts its shot. A plan cut or pause removal inside the shot shortens it in
    the output, so the check runs on output time, from the finish's QA manifest."""
    m = json.loads((clip / "spec.qa-manifest.json").read_text(encoding="utf-8"))
    o = out_time([(e["src"]["start"], e["src"]["end"]) for e in m["events"] if e["kind"] == "cut"])
    changes = [o(c) for c in camera_changes(plan, pieces, vt)]
    whos = [t["who"] for t in plan.get("tags", [{"who": "guest"}])]
    out = [dict(t, start=o(t["start"]), who=whos[i] if i < len(whos) else "?") for i, t in enumerate(tags)]
    for tg, c in tag_overruns(out, changes):
        s, who = tg["start"], tg["who"]
        print(f"WARNING: the {who} name tag ({s:.2f}-{s + tg['duration']:.2f}s) is still up after the camera "
              f"change at {c:.2f}s: if the next shot shows someone else, the tag names the wrong face. Set its "
              f"dur to {max(0.0, c - s - 0.05):.2f} or move it to a longer shot of that person")


def check_hook_heard(clip, render, cap_words, dur, hook_line=None):
    """The cold open as HEARD: whisper on the render's first seconds must start with the hook
    captions' first words. The captions and post_kit's transcript come from the platform's word
    times; a hook edge placed in the wrong pause passes both and still drops spoken words. Needs
    WHISPER_CLI and WHISPER_MODEL; skipped (with a note) without them."""
    import os
    cli, model = os.environ.get("WHISPER_CLI"), os.environ.get("WHISPER_MODEL")
    want = [norm(w) for w in cap_words if norm(w)][:2]
    if not (cli and model and Path(cli).exists() and Path(model).exists()):
        print("note: WHISPER_CLI / WHISPER_MODEL not set: listen to the cold open's first words yourself")
        return
    wav = clip / "_hook-heard.wav"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-t", f"{dur + 0.5:.3f}", "-i", str(render), "-ac", "1",
                    "-ar", "16000", str(wav)], check=True)
    out = subprocess.run([cli, "-m", model, "-f", str(wav), "-nt", "-np"], capture_output=True, text=True).stdout
    heard = [norm(w) for w in out.split() if norm(w)]
    print(f"cold open heard: {' '.join(out.split())[:160]}")
    if want and heard[:len(want)] != want:
        print(f"WARNING: the cold open is heard starting \"{' '.join(heard[:4])}\" but its captions start "
              f"\"{' '.join(want)}\": a hook edge sits in the wrong pause (words cut or extra words). "
              f"Move plan.hook[0] onto the silence before the first word and rebuild")
    line = [norm(w) for w in (hook_line or "").split() if norm(w)][:2]
    if line and heard[:len(line)] != line:
        print(f"WARNING: the cold open is heard starting \"{' '.join(heard[:4])}\" but the picked hook line starts "
              f"\"{' '.join(line)}\": check plan.hook against the moment's hook_line")


def flash_track(clip, render, flash):
    """The flash join's sound as a track the length of the render: silence, then flashlib.sfx() starting
    LEAD_S before the flash's first solid frame, its peak hook.flash.sfx_gain_db from the speech's peak.
    The flash's output time comes from the finish's QA manifest (the overlay event)."""
    import flash as flashlib
    m = json.loads((clip / "spec.qa-manifest.json").read_text(encoding="utf-8"))
    ev = next(e for e in m["events"] if e["kind"] == "graphic" and e.get("meta", {}).get("media") == flash["media"])
    white0 = ev["out"]["start"] + 1 / FPS
    pcm = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", str(render), "-map", "0:a", "-ac", "2", "-ar",
                          str(flashlib.SR), "-f", "f32le", "-"], capture_output=True, check=True).stdout
    speech = np.frombuffer(pcm, np.float32).reshape(-1, 2)
    gain = float(np.abs(speech).max()) * 10 ** (ST["hook"]["flash"]["sfx_gain_db"] / 20)
    s = flashlib.sfx(ST, FPS) * gain
    track = np.zeros_like(speech)
    i0 = int(round((white0 - flashlib.LEAD_S) * flashlib.SR))
    j0, j1 = max(0, i0), min(len(track), i0 + len(s))
    track[j0:j1] = s[j0 - i0:j1 - i0]
    out = clip / "_flash" / "flash-track.wav"
    flashlib.write_wav(out, track)
    print(f"flash: white {white0:.3f}-{white0 + flashlib.white_frames(ST, FPS) / FPS:.3f}s, sound from "
          f"{white0 - flashlib.LEAD_S:.3f}s at {20 * np.log10(gain):.1f} dBFS peak")
    return out


def sound_clock(clip, said, pieces, inserts):
    """audio_layer.Clock for a finished clip: a scene's second or a plan word -> output second, through the
    cuts in the finish's QA manifest."""
    import audio_layer
    m = json.loads((clip / "spec.qa-manifest.json").read_text(encoding="utf-8"))
    o = out_time([(e["src"]["start"], e["src"]["end"]) for e in m["events"] if e["kind"] == "cut"])
    def word(ref):
        t = find_word(said, ref, "audio cue")
        p = next((p for p in pieces if p["kind"] == ref.get("piece", "body")), pieces[-1])
        return o(p["offset"] + t - p["p0"])
    scenes = {Path(i["path"]).stem: (float(i["vt0"]), float(i["frames"] / FPS)) for i in inserts if i["source"] == "scene"}
    return audio_layer.Clock(ROOT, scenes, o, word)


def sound_layer(clip, plan, render, inserts, said, pieces, punches=(), mix=None):
    """plan.audio (audio_layer.py: a quiet bed, effects on visible events) as one WAV the length of the render,
    summed with `mix` (the flash's sound) when there is one. Returns `mix` unchanged when the style has
    audio.music and audio.sfx off."""
    music, sfx = ST["audio"]["music"]["enabled"], ST["audio"]["sfx"]["enabled"]
    if not (music or sfx):
        if plan.get("audio"):
            print(f"note: plan.audio ignored: {ST['name']}@{ST['version']} has audio.music and audio.sfx off")
        return mix
    import audio_layer
    clock = sound_clock(clip, said, pieces, inserts)
    voice = audio_layer.decode(render)
    track, lines, cues = audio_layer.layer(voice, plan.get("audio") or {}, clock,
                                           ST["audio"]["music"]["bed_db_under_voice"], music, sfx)
    out = clip / "_audio" / "layer.wav"
    out.parent.mkdir(exist_ok=True)
    audio_layer.write_wav(clip / "_audio" / "voice.wav", voice)  # alone, for the verify skill: a bed hides silences
    audio_layer.write_wav(out, track)
    if mix:
        out = clip / "_audio" / "layer-and-join.wav"
        audio_layer.write_wav(out, track + audio_layer.decode(mix))
    print("sound layer:\n  " + ("\n  ".join(lines) or "nothing asked for"))
    seen = [float(clock.out(x)) for i in inserts for x in (i["vt0"], i["vt0"] + i["frames"] / FPS)]
    seen += [clock.word({"t": p["t"]}) for p in punches]
    for c in cues:
        if c["scene"] is None and min((abs(c["at"] - x) for x in seen), default=9) > 0.15:
            print(f"WARNING: {c['kind']} on {c['name']} at {c['at']:.2f} s: no punch-in or B-roll cut there; an effect "
                  f"needs something visible (a label counts: look at the frame)")
    if cues:
        audio_layer.cue_sheet(render, cues, FPS, clip / "_audio" / "cues.jpg")
    return out


def loudness_pass(path, mix=None):
    """The style's loudness target on the finished render: two-pass loudnorm on the audio, the video
    stream copied. Off when audio.loudness_lufs is null (podcast@1). `mix` = a WAV (as long as the
    render) summed into the audio first, in the same encode (the flash join's sound)."""
    au = ST["audio"]
    ins = ["-i", str(path)] + (["-i", str(mix)] if mix else [])
    head = "[0:a][1:a]amix=inputs=2:normalize=0:duration=first," if mix else "[0:a]"
    tmp = path.with_name(path.stem + ".loudness-tmp.mp4")
    if au["loudness_lufs"] is None:
        if mix:
            subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", *ins, "-filter_complex", head + "anull[a]",
                            "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-b:a", "256k", "-ar", "48000",
                            "-movflags", "+faststart", str(tmp)], check=True)
            tmp.replace(path)
        return
    I, TP = au["loudness_lufs"], -1.0 if au["true_peak_db"] is None else au["true_peak_db"]
    def measure(inputs, chain):
        err = subprocess.run(["ffmpeg", "-nostdin", "-hide_banner", *inputs, "-filter_complex",
                              f"{chain}loudnorm=I={I}:TP={TP}:LRA=11:print_format=json[a]", "-map", "[a]",
                              "-f", "null", "-"], capture_output=True, text=True).stderr
        return json.loads(err[err.rindex("{"):err.rindex("}") + 1])
    m = measure(ins, head)
    # The AAC re-encode overshoots the true peak loudnorm aimed at by a few tenths of a dB, so aim
    # below the ceiling and re-run from the untouched file with more margin until the result holds.
    for margin in (0.5, 1.0, 1.5):
        af = (f"loudnorm=I={I}:TP={TP - margin}:LRA=11:measured_I={m['input_i']}:measured_TP={m['input_tp']}:"
              f"measured_LRA={m['input_lra']}:measured_thresh={m['input_thresh']}:offset={m['target_offset']}:"
              f"linear=true,aresample=48000")
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", *ins, "-filter_complex", f"{head}{af}[a]",
                        "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-b:a", "256k", "-ar", "48000",
                        "-movflags", "+faststart", str(tmp)], check=True)
        after = measure(["-i", str(tmp)], "[0:a]")
        if float(after["input_tp"]) <= TP:
            break
    tmp.replace(path)
    print(f"loudness: {float(m['input_i']):.1f} LUFS / TP {float(m['input_tp']):.1f} -> "
          f"{float(after['input_i']):.1f} LUFS / TP {float(after['input_tp']):.1f} dBTP (target {I} / {TP}, "
          f"aimed {TP - margin})")
    if float(after["input_tp"]) > TP:
        print(f"WARNING: true peak {after['input_tp']} dBTP is still above {TP}")


def record_sources(clip, plan, inserts, graphics=()):
    """Write the clip's source lines into the posting kit (plan.posting, default posting.md) as a marked
    block the build owns: every inserted media file and every card or chart gets a line."""
    import datetime
    p = ROOT / plan.get("posting", "posting.md")
    tag = f"broll-sources:{clip.name}"
    rows = [f"<!-- {tag} (written by build_clip.py from plan.inserts; edit the plan, not this block) -->",
            f"**{clip.name} sources (B-roll, cards, charts)**", ""]
    for ins in inserts:
        if ins["kind"] == "episode":
            rows.append(f"- `source/{ins['from']['seg']}` @ {ins['from']['t']}s: footage from this episode")
            continue
        rel = ins["path"].relative_to(ROOT).as_posix()
        when = ins.get("captured") or datetime.date.today().isoformat()
        if ins["source"] == "stock":
            rows.append(f"- `{rel}` (stock): {ins['credit']}, {ins['license']} {ins['source_url']} (retrieved {when})")
        elif ins["source"] == "web":
            rows.append(f"- `{rel}` (web clip): {ins['credit']} {ins['source_url']} (shows {ins['why']}; retrieved {when})")
        elif ins["source"] == "scene":
            rows.append(f"- `{rel}` (original animation, made for this clip): {ins.get('brief', '')}".rstrip(": "))
        else:
            extra = ""
            if ins["source"] == "generated":
                by = f" with {ins['generator']}" if ins.get("generator") else ""
                extra = f", generated{by} (approved: {ins['approved_quote']})"
            rows.append(f"- `{rel}`: {ins.get('credit', '')} {ins['source_url']} (captured {when}{extra})".replace(":  ", ": "))
    for o in graphics:
        r = receipt(o["media"]); rel = Path(o["media"]).resolve().relative_to(ROOT).as_posix()
        if "template" in r:  # a card
            inp = r["input"]
            if r["template"] == "headline_card":
                rows.append(f"- `{rel}` (headline card): {inp['source']} {inp.get('source_url', '')}".rstrip())
            elif inp.get("source"):
                rows.append(f"- `{rel}` ({r['template'].replace('_', ' ')}): {inp['source']} {inp.get('source_url', '')}".rstrip())
            elif r["template"] in ("compare_card", "timeline_card", "steps_card", "flow_card"):
                rows.append(f"- `{rel}` ({r['template'].replace('_', ' ')}): original diagram drawn for this clip "
                            "from what the speaker says")
            else:
                rows.append(f"- `{rel}` ({r['template'].replace('_', ' ')}): the speaker's own words in this episode")
        else:  # a chart
            sr = r["source"]
            rows.append(f"- `{rel}` (chart): {sr['name']} {sr['url']} (data read {sr['date']})")
    rows.append(f"<!-- /{tag} -->")
    block = "\n".join(rows)
    text = p.read_text(encoding="utf-8") if p.exists() else ""
    m = re.search(rf"<!-- {re.escape(tag)} .*?<!-- /{re.escape(tag)} -->", text, re.S)
    text = text[:m.start()] + block + text[m.end():] if m else text.rstrip("\n") + ("\n\n" if text else "") + block + "\n"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    print(f"sources -> {p}")


def check_inserts(clip, inserts):
    """Map each insert through the finish's pause removal (its QA manifest) and check the style's rules
    on the OUTPUT timeline; writes <clip>/inserts.json."""
    br = ST["broll"]
    man = json.loads((clip / "spec.qa-manifest.json").read_text(encoding="utf-8"))
    cuts = [(e["src"]["start"], e["src"]["end"]) for e in man["events"] if e["kind"] == "cut"]
    def out_t(x): return x - sum(min(e, x) - s for s, e in cuts if s < x)
    rows = []
    for ins in inserts:
        v0, v1 = ins["vt0"], ins["vt0"] + ins["frames"] / FPS
        rows.append({"media": str(ins["path"].relative_to(ROOT).as_posix()), "source": ins["source"],
                     "layout": ins["layout"], "word": ins.get("word"), "vertical": [round(v0, 3), round(v1, 3)],
                     "out": [round(out_t(v0), 3), round(out_t(v1), 3)], "box": list(ins["box"])})
    for r in rows:
        if r["out"][1] - r["out"][0] > br["max_len_s"] + 1e-3: print(f"warning: insert {r['media']} runs longer than max_len_s")
    for a_, b_ in zip(rows, rows[1:]):
        if b_["out"][0] - a_["out"][1] < br["min_gap_s"] - 1e-3:
            print(f"warning: after pause removal, inserts at {a_['out'][0]:.2f}s and {b_['out'][0]:.2f}s are "
                  f"{b_['out'][0] - a_['out'][1]:.2f} s apart (< broll.min_gap_s)")
    end = man.get("expectedDuration")
    if rows and end and 1.5 / FPS < end - rows[-1]["out"][1] < 0.5:  # the speaker for a few frames, then black
        print(f"warning: the last insert ends {end - rows[-1]['out'][1]:.2f} s before the clip does: a flash of "
              f"the speaker. End it earlier (about a second of the speaker to close) or on the last frame")
    (clip / "inserts.json").write_text(json.dumps(rows, indent=1), encoding="utf-8")
    # a scene is painted on the brand dark by contract, and its first second can be a few strokes on
    # it: declare its output window as a deliberate dark stretch, as the finish does for takeover
    # cards, so QA's black-frame check does not flag the animation (a path scene read as CRITICAL)
    dark = [{"start": r["out"][0], "end": r["out"][1]} for r in rows if r["source"] == "scene"]
    if dark:
        intent = man.setdefault("intentional", {})
        have = {(d["start"], d["end"]) for d in intent.get("blackRegions", [])}
        intent["blackRegions"] = intent.get("blackRegions", []) + [d for d in dark if (d["start"], d["end"]) not in have]
        (clip / "spec.qa-manifest.json").write_text(json.dumps(man, indent=2), encoding="utf-8")
    for r in rows:
        print(f"insert {r['out'][0]:6.2f}-{r['out'][1]:6.2f}s  {r['layout']:5} {r['source']:8} {r['media']}")


if __name__ == "__main__":
    main()
