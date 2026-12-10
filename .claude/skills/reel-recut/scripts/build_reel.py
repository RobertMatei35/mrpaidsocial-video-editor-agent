#!/usr/bin/env python3
"""
build_reel.py - turn an "edit spec" (JSON) into a finished, styled short-form reel.

One deterministic pass:
  1. render full-frame transparent PNGs (title banner, karaoke captions, callouts)
  2. (optional) silence-cut the talking-head pauses for the tight "talking over
     myself" feel, then remap every caption/callout onto the shortened timeline
  3. composite all graphics into ONE transparent overlay video (qtrle/argb)
  4. frame/sample-grid cuts through lossless batches -> overlay graphics -> H.264

ALL visual styling (accent color, font, weights, sizes, positions) comes from the
spec's optional "style" block. The defaults below are ONE example brand's values
(purple #8030F8 boxes + Montserrat) so the script runs out of the box — replace
them with your own brand via "style" in the spec. See references/spec.md.

A spec with no banner/captions/callouts is a legal "raw cut" spec: the overlay
pass is skipped entirely and the render is just the cut. Set "fps": "source" to
keep the source frame rate (e.g. 60fps footage handed to a client's editor).

Why this shape: some ffmpeg builds (e.g. slim Homebrew builds) ship with NO
libass and NO libfreetype, so the `subtitles` and `drawtext` filters do not
exist there. All text therefore goes through PIL -> PNG -> overlay, which works
on ANY ffmpeg build. And feeding ~35 looped PNG inputs into one libx264 render
can OOM a 16 GB machine (one such render ran ~55 min before being killed), so
the graphics are pre-composed into a single transparent overlay video and the
final render is just 2 inputs.

If an agent sandbox kills ffmpeg (SIGURG / odd exit codes), re-run with the
sandbox disabled.

Binaries: ffmpeg/ffprobe are found on PATH; override with the FFMPEG / FFPROBE
environment variables.

Usage:  python3 build_reel.py spec.json [--qa-manifest-only]
See ../assets/spec.example.json for a complete example.
"""
import json, os, sys, subprocess, re, shutil, urllib.request, math
from pathlib import Path
from cut_timeline import plan as plan_grid, render_base, filter_file_args
try:
    from PIL import Image, ImageDraw, ImageFont, ImageFilter
except ImportError:
    Image = ImageDraw = ImageFont = ImageFilter = None

def _bin(env, name):
    """env var, else PATH, else the Homebrew location (non-login shells often lack it), else the bare name."""
    return (os.environ.get(env) or shutil.which(name)
            or (f"/opt/homebrew/bin/{name}" if os.path.exists(f"/opt/homebrew/bin/{name}") else name))
FFMPEG = _bin("FFMPEG", "ffmpeg")
FFPROBE = _bin("FFPROBE", "ffprobe")
W, H, FPS = 1080, 1920, 30

# ---------------------------------------------------------------------------
# Style. These defaults are an EXAMPLE brand (purple boxes, Montserrat, thick
# black caption stroke). Every key can be overridden per-spec via "style": {}.
# font_url must point at a TTF; a Google Fonts *variable* TTF lets the named
# weights (Black / ExtraBold / ...) work — on a static font the weight request
# silently no-ops and you get whatever weight the file is.
# ---------------------------------------------------------------------------
DEFAULT_STYLE = {
    "accent_color":   "#8030F8",   # banner + callout box fill
    "text_color":     "#FFFFFF",   # all text
    "stroke_color":   "#000000",   # caption outline color
    "font_url": "https://github.com/google/fonts/raw/main/ofl/montserrat/Montserrat%5Bwght%5D.ttf",
    "banner_weight":  "Black",     # variable-font named instance for the banner
    "caption_weight": "ExtraBold", # ... for captions and callout text
    "banner_size":    76,          # base px; auto-shrinks until lines fit
    "caption_size":   64,
    "callout_size":   66,          # a callout's own "size" field overrides this
    "caption_stroke": 11,          # caption outline width, px
    "caption_cy":     1560,        # caption block vertical center (bottom third)
    # Optional word-level karaoke (used only by captions that carry "active"/"emphasis"):
    "highlight_color": None,       # active word fill; None = accent_color
    "emphasis_color":  None,       # emphasis word fill; None = accent_color
    "active_scale":    1.08,       # active word size vs the caption ("small pop")
    "emphasis_scale":  1.15,
    "caption_uppercase": False,
    "banner_text_color": None,     # None = text_color (dark text on a light accent box)
    "safe_width": None,            # px, centered: widest any caption line / banner or callout box may run
                                   # (keeps text off a platform's right-hand button column); None = margins only
}

def hex_rgba(h, a=255):
    h = h.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), a)

STYLE = dict(DEFAULT_STYLE)

def text_w(default, box_pad=0):
    """Widest a text line may run: the layout's own margin, narrowed to `safe_width` (minus
    the padding of the box it sits in) when the style sets one."""
    sw = STYLE.get("safe_width")
    return min(default, sw - 2 * box_pad) if sw else default
ACCENT = hex_rgba(STYLE["accent_color"])
TEXT   = hex_rgba(STYLE["text_color"])
STROKE = hex_rgba(STYLE["stroke_color"])


def ensure_font(path):
    if os.path.exists(path):
        return path
    print(f"fetching font -> {path}")
    urllib.request.urlretrieve(STYLE["font_url"], path)
    return path

def font(path, size, weight):
    f = ImageFont.truetype(path, size)
    try: f.set_variation_by_name(weight)
    except Exception: pass
    return f


def line_w(d, t, f):
    b = d.textbbox((0, 0), t, font=f); return b[2] - b[0]

def wrap(d, text, f, maxw):
    out, cur = [], ""
    for w in text.split():
        t = (cur + " " + w).strip()
        if line_w(d, t, f) <= maxw or not cur: cur = t
        else: out.append(cur); cur = w
    if cur: out.append(cur)
    return out

def fit_wrap(d, fp, text, base, minsz, maxw, max_lines, weight):
    """Largest font (<=base) that wraps text into <= max_lines within maxw."""
    sz = base
    while sz >= minsz:
        f = font(fp, sz, weight)
        ls = wrap(d, text, f, maxw)
        if len(ls) <= max_lines: return f, ls
        sz -= 2
    f = font(fp, minsz, weight); return f, wrap(d, text, f, maxw)

def fit_fixed(d, fp, lines, base, minsz, maxw, weight):
    """Largest font so each pre-broken line fits maxw."""
    sz = base
    while sz > minsz:
        f = font(fp, sz, weight)
        if max(line_w(d, l, f) for l in lines) <= maxw: return f
        sz -= 2
    return font(fp, minsz, weight)

def block_metrics(d, lines, f, lsp):
    asc, desc = f.getmetrics(); lh = asc + desc
    return max(line_w(d, l, f) for l in lines), lh * len(lines) + lsp * (len(lines) - 1), lh

def draw_block(d, lines, f, cx, top, lsp, fill, stroke=0):
    asc, desc = f.getmetrics(); lh = asc + desc; y = top
    for l in lines:
        d.text((cx - line_w(d, l, f) / 2, y), l, font=f, fill=fill,
                stroke_width=stroke, stroke_fill=STROKE)
        y += lh + lsp

def rounded_box(lines, f, cy, padx=34, pady=24, radius=22, lsp=6, shadow=True, text_fill=None):
    """Full-frame transparent layer: accent rounded box hugging centered text."""
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(img)
    wmax, htot, lh = block_metrics(d, lines, f, lsp)
    bw, bh = wmax + 2 * padx, htot + 2 * pady
    bx0, by0, bx1, by1 = W / 2 - bw / 2, cy - bh / 2, W / 2 + bw / 2, cy + bh / 2
    if shadow:
        sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ImageDraw.Draw(sh).rounded_rectangle([bx0, by0 + 10, bx1, by1 + 10], radius=radius, fill=(0, 0, 0, 120))
        img = Image.alpha_composite(img, sh.filter(ImageFilter.GaussianBlur(12))); d = ImageDraw.Draw(img)
    d.rounded_rectangle([bx0, by0, bx1, by1], radius=radius, fill=ACCENT)
    draw_block(d, lines, f, W / 2, by0 + pady, lsp, text_fill or TEXT)
    return img

def word_caption_layer(fp, text, cy, active, emphasis):
    """Caption page with per-word color/size: the spoken word (`active`) and any
    `emphasis` word indices are drawn in the highlight color and scaled up, all
    words sharing one baseline per line."""
    words = text.split()
    if STYLE.get("caption_uppercase"): words = [w.upper() for w in words]
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(img)
    base, _ = fit_wrap(d, fp, " ".join(words), STYLE["caption_size"], 50, text_w(W - 100), 2,
                       STYLE["caption_weight"])
    hi = hex_rgba(STYLE.get("highlight_color") or STYLE["accent_color"])
    em = hex_rgba(STYLE.get("emphasis_color") or STYLE["accent_color"])
    styled = []
    for i, w in enumerate(words):
        scale, fill = 1.0, TEXT
        if i in emphasis: scale, fill = STYLE["emphasis_scale"], em
        if i == active: scale, fill = max(scale, STYLE["active_scale"]), hi
        styled.append((w, font(fp, round(base.size * scale), STYLE["caption_weight"]), fill))
    space = line_w(d, " ", base) + 4
    lines, cur, cur_w = [], [], 0
    for item in styled:
        ww = line_w(d, item[0], item[1])
        if cur and cur_w + space + ww > text_w(W - 100):
            lines.append(cur); cur, cur_w = [], 0
        cur_w += (space if cur else 0) + ww; cur.append(item)
    if cur: lines.append(cur)
    metrics = [(max(f.getmetrics()[0] for _, f, _ in ln), max(f.getmetrics()[1] for _, f, _ in ln))
               for ln in lines]
    lsp = 8; top = cy - (sum(a + b for a, b in metrics) + lsp * (len(lines) - 1)) / 2
    def paint(dd, shadow):
        y = top
        for ln, (asc, desc) in zip(lines, metrics):
            widths = [line_w(dd, w, f) for w, f, _ in ln]
            x = W / 2 - (sum(widths) + space * (len(ln) - 1)) / 2
            for (w, f, fill), ww in zip(ln, widths):
                if shadow: dd.text((x, y + asc), w, font=f, fill=(0, 0, 0, 200), anchor="ls")
                else: dd.text((x, y + asc), w, font=f, fill=fill, anchor="ls",
                              stroke_width=STYLE["caption_stroke"], stroke_fill=STROKE)
                x += ww + space
            y += asc + desc + lsp
    sh = Image.new("RGBA", (W, H), (0, 0, 0, 0)); paint(ImageDraw.Draw(sh), True)
    img = Image.alpha_composite(img, sh.filter(ImageFilter.GaussianBlur(8)))
    paint(ImageDraw.Draw(img), False)
    return img

def caption_layer(fp, text, cy=None, active=None, emphasis=()):
    """Karaoke caption: bold text with thick stroke + soft shadow, bottom third."""
    cy = cy if cy is not None else STYLE["caption_cy"]
    if active is not None or emphasis or STYLE.get("caption_uppercase"):
        return word_caption_layer(fp, text, cy, active, set(emphasis))
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(img)
    f, lines = fit_wrap(d, fp, text, STYLE["caption_size"], 50, text_w(W - 100), 2, STYLE["caption_weight"])
    _, htot, _ = block_metrics(d, lines, f, 8); top = cy - htot / 2
    sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw_block(ImageDraw.Draw(sh), lines, f, W / 2, top, 8, (0, 0, 0, 200))
    img = Image.alpha_composite(img, sh.filter(ImageFilter.GaussianBlur(8))); d = ImageDraw.Draw(img)
    draw_block(d, lines, f, W / 2, top, 8, TEXT, stroke=STYLE["caption_stroke"])
    return img


def probe_duration(path):
    out = subprocess.check_output([FFPROBE, "-v", "error", "-show_entries",
        "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", path]).decode()
    return float(out.strip())

def probe_fps(path):
    out = subprocess.check_output([FFPROBE, "-v", "error", "-select_streams", "v:0",
        "-show_entries", "stream=r_frame_rate", "-of",
        "default=noprint_wrappers=1:nokey=1", path]).decode().strip()
    num, _, den = out.partition("/")
    return float(num) / float(den or 1)


def detect_pauses(path, noise_db, min_pause):
    p = subprocess.run([FFMPEG, "-nostdin", "-hide_banner", "-i", path,
        "-af", f"silencedetect=noise={noise_db}dB:d={min_pause}", "-f", "null", "-"],
        stderr=subprocess.PIPE).stderr.decode()
    starts = [float(x) for x in re.findall(r"silence_start: ([0-9.]+)", p)]
    ends   = [float(x) for x in re.findall(r"silence_end: ([0-9.]+)", p)]
    return list(zip(starts, ends))


def load_words(path):
    """Load word timings from whisper.cpp / OpenAI verbose / flat-array JSON."""
    data = json.load(open(path))
    words = []
    if isinstance(data, list):                      # flat [{text|word,start,end}]
        for w in data:
            t = w.get("text") or w.get("word")
            if t is not None and "start" in w and "end" in w:
                words.append({"text": t.strip(), "start": float(w["start"]), "end": float(w["end"])})
    elif isinstance(data, dict):
        if isinstance(data.get("words"), list):     # OpenAI verbose_json word granularity
            for w in data["words"]:
                words.append({"text": (w.get("word") or "").strip(),
                              "start": float(w["start"]), "end": float(w["end"])})
        elif isinstance(data.get("transcription"), list):   # whisper.cpp full output (-ojf)
            for seg in data["transcription"]:
                for tok in seg.get("tokens", []):
                    t = (tok.get("text") or "").strip()
                    off = tok.get("offsets") or {}
                    if t and not t.startswith("[_") and "from" in off:
                        words.append({"text": t, "start": off["from"] / 1000.0,
                                      "end": off["to"] / 1000.0})
    return words


VIDEO_EXT = {".mov", ".webm", ".mp4", ".mkv", ".m4v"}


def is_video(path):
    return os.path.splitext(path)[1].lower() in VIDEO_EXT


def probe_media(path):
    """(width, height, codec, duration or None) of a media file's first video stream."""
    o = json.loads(subprocess.check_output([FFPROBE, "-v", "error", "-select_streams", "v:0",
        "-show_entries", "stream=width,height,codec_name:format=duration", "-of", "json", path]).decode())
    st = o["streams"][0]
    d = o.get("format", {}).get("duration")
    return int(st["width"]), int(st["height"]), st.get("codec_name", ""), (float(d) if d else None)


def word_time(words, ref):
    """ORIGINAL seconds of a spoken word: ref = "word" (first time it is said), or
    {"text": "two words", "n": 2 (n-th time), "near": seconds (closest to)}."""
    if isinstance(ref, str): ref = {"text": ref}
    key = lambda x: re.sub(r"[^a-z0-9']", "", x.lower())
    toks = [key(x) for x in ref["text"].split()]
    ws = [w for w in words if key(w["text"])]
    hits = [ws[i]["start"] for i in range(len(ws))
            if [key(w["text"]) for w in ws[i:i + len(toks)]] == toks]
    if not hits:
        raise ValueError(f"at_word '{ref['text']}' is not in the words file")
    if "near" in ref: return min(hits, key=lambda t: abs(t - float(ref["near"])))
    n = int(ref.get("n", 1))
    if n > len(hits):
        raise ValueError(f"at_word '{ref['text']}' is said {len(hits)} times, not {n}")
    return hits[n - 1]


class VideoLayer:
    """An overlay video decoded to straight-alpha RGBA frames at the output frame rate, read in
    order (opened on first use). VP9/VP8 need libvpx's decoder: ffmpeg's native one drops the alpha.
    Past its last frame the last frame holds."""
    def __init__(self, path, scale=1.0):
        w, h, codec, self.duration = probe_media(path)
        self.w, self.h = max(2, int(round(w * scale / 2)) * 2), max(2, int(round(h * scale / 2)) * 2)
        self.path, self.codec, self.proc, self.k, self.img = path, codec, None, -1, None
    def frame(self, k):
        if self.proc is None:
            dec = {"vp9": ["-c:v", "libvpx-vp9"], "vp8": ["-c:v", "libvpx"]}.get(self.codec, [])
            self.proc = subprocess.Popen([FFMPEG, "-nostdin", "-v", "error", *dec, "-i", self.path, "-an",
                "-vf", f"fps={FPS},scale={self.w}:{self.h}:flags=lanczos,format=rgba",
                "-f", "rawvideo", "-pix_fmt", "rgba", "-"], stdout=subprocess.PIPE)
        n = self.w * self.h * 4
        while self.k < k:
            buf = self.proc.stdout.read(n)
            if len(buf) < n: break
            self.img = Image.frombytes("RGBA", (self.w, self.h), buf); self.k += 1
        return self.img
    def close(self):
        if self.proc: self.proc.stdout.close(); self.proc.kill(); self.proc.wait()


def place(fr, img, x, y):
    """Alpha-composite img onto the canvas fr (in place) with its top-left at (x, y), clipped."""
    x0, y0, x1, y1 = max(0, x), max(0, y), min(fr.width, x + img.width), min(fr.height, y + img.height)
    if x1 > x0 and y1 > y0:
        fr.alpha_composite(img.crop((x0 - x, y0 - y, x1 - x, y1 - y)), (x0, y0))
    return fr


def with_alpha(img, a):
    if a >= 0.999: return img
    im = img.copy(); im.putalpha(img.getchannel("A").point(lambda v: int(v * a))); return im


def dump_qa_manifest(spec_path, spec, src, out, dur, new_dur, keep, new_t, captions, callouts, overlays=()):
    """Write a normalized edit manifest next to the spec.

    Emitted from edit INTENT (this build's own computed timeline), which is the
    provenance any QA pass needs: every cut with source + output times and its
    origin, every caption/callout with remapped windows, and (if the spec names
    a "words" file) the source word timings mapped onto the output timeline.
    Feed it to whatever seam-verification tooling you have, or drive manual
    checks from it (see references/workflow.md step 5b).
    Event ids are stable: cuts keyed by removed source-time (survives
    re-renders), captions/callouts by spec index.
    """
    events = []
    manual = [tuple(m) for m in spec.get("manual_cuts", [])]
    def origin_of(rs, re_):
        # A silence-derived cut removes MEASURED silence — it cannot clip audible
        # speech, so word-overlap flags there are usually transcript-timing overshoot.
        for ms, me in manual:
            if abs(ms - rs) < 0.15 or abs(me - re_) < 0.15 or (rs >= ms - 0.05 and re_ <= me + 0.05):
                return "manual"
        return "silence"
    def cut_event(out_t, rs, re_):
        events.append({
            "id": f"cut:src{rs:.1f}", "kind": "cut", "dialogueCut": True,
            "out": {"start": round(out_t, 3)},
            "src": {"start": round(rs, 3), "end": round(re_, 3)},
            "meta": {"origin": origin_of(rs, re_)},
        })
    if keep and keep[0][0] > 0.02:                  # head trim
        cut_event(0.0, 0.0, keep[0][0])
    acc = 0.0
    for i, (s, e) in enumerate(keep):
        acc += e - s
        nxt = keep[i + 1][0] if i + 1 < len(keep) else None
        if nxt is not None:
            cut_event(acc, e, nxt)
    if keep and dur - keep[-1][1] > 0.02:           # tail trim
        cut_event(new_dur, keep[-1][1], dur)
    for i, c in enumerate(captions):
        s, e = new_t(c["start"]), new_t(c["end"])
        if e - s > 0.05:
            events.append({"id": f"caption:{i}", "kind": "caption", "text": c["text"],
                           "out": {"start": round(s, 3), "end": round(e, 3)},
                           "src": {"start": c["start"], "end": c["end"]}})
    for i, c in enumerate(callouts):
        s, e = new_t(c["start"]), new_t(c["end"])
        events.append({"id": f"callout:{i}", "kind": "callout", "text": c["text"],
                       "out": {"start": round(s, 3), "end": round(e, 3)},
                       "src": {"start": c["start"], "end": c["end"]}})
    for i, (s, e, o) in enumerate(overlays):  # graphics/name tags: an on-screen change for QA
        media = o.get("media") or o.get("image")
        events.append({"id": f"overlay:{i}", "kind": "graphic", "label": os.path.basename(str(media)),
                       "meta": {"media": media}, "out": {"start": round(s, 3), "end": round(e, 3)}})

    # an overlay marked dark_background (a full-frame takeover card on the brand dark) is a
    # deliberate dark stretch: declare its output window so a black-frame check does not flag it
    intent = dict(spec.get("qa_intentional", {}))
    dark = [{"start": round(s, 3), "end": round(e, 3)} for s, e, o in overlays if o.get("dark_background")]
    if dark:
        intent["blackRegions"] = list(intent.get("blackRegions", [])) + dark
    # an overlay marked flash (a deliberate white flash over a cut) is two scene spikes a few frames
    # apart by design: declare its window so the flash-frame check does not flag it
    flash = [{"start": round(s, 3), "end": round(e, 3)} for s, e, o in overlays if o.get("flash")]
    if flash:
        intent["flashRegions"] = list(intent.get("flashRegions", [])) + flash
    manifest = {
        "version": 1, "lane": "reel-recut",
        "video": os.path.relpath(out, os.path.dirname(os.path.abspath(spec_path))),
        "source": os.path.relpath(src, os.path.dirname(os.path.abspath(spec_path))),
        "expectedDuration": round(new_dur, 3),
        "expected": {"width": W, "height": H, "fps": FPS},
        "events": events,
        "intentional": intent,
    }

    words_file = spec.get("words")
    if words_file:
        wf = words_file if os.path.isabs(words_file) else os.path.join(
            os.path.dirname(os.path.abspath(spec_path)), words_file)
        if os.path.exists(wf):
            src_words = load_words(wf)
            mapped = []
            for w in src_words:
                inside = any(w["start"] >= s - 1e-3 and w["end"] <= e + 1e-3 for s, e in keep)
                if inside:
                    mapped.append({"text": w["text"],
                                   "start": round(new_t(w["start"]), 3),
                                   "end": round(new_t(w["end"]), 3)})
            manifest["words"] = mapped
            manifest["sourceWords"] = src_words

    stem = os.path.splitext(os.path.basename(spec_path))[0]
    mpath = os.path.join(os.path.dirname(os.path.abspath(spec_path)), f"{stem}.qa-manifest.json")
    json.dump(manifest, open(mpath, "w"), indent=1)
    print("qa-manifest:", mpath)


def build(spec_path, manifest_only=False):
    spec = json.load(open(spec_path))
    base = os.path.dirname(os.path.abspath(spec_path))
    def rel(p): return p if os.path.isabs(p) else os.path.join(base, p)

    global STYLE, ACCENT, TEXT, STROKE, W, H, FPS
    STYLE = {**DEFAULT_STYLE, **spec.get("style", {})}
    ACCENT = hex_rgba(STYLE["accent_color"])
    TEXT   = hex_rgba(STYLE["text_color"])
    STROKE = hex_rgba(STYLE["stroke_color"])
    W = int(spec.get("width", 1080)); H = int(spec.get("height", 1920))

    src = rel(spec["source"]); out = rel(spec["output"])
    if not manifest_only and os.path.exists(out):
        raise ValueError("Output already exists; choose a new version and file: " + out)
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    work = rel(spec.get("work_dir", "_reel_work")); os.makedirs(work, exist_ok=True)
    dur = spec.get("duration") or probe_duration(src)

    fps_spec = spec.get("fps", 30)
    FPS = probe_fps(src) if fps_spec == "source" else float(fps_spec)

    captions = spec.get("captions", [])
    callouts = spec.get("callouts", [])
    banner_lines = spec.get("banner") or []
    # A spec with no graphics at all is a plain cut: skip the whole overlay pass.
    overlays = spec.get("overlays", [])  # pre-rendered RGBA images (a name tag, a logo) on a timed window
    has_gfx = bool(banner_lines or captions or callouts or overlays)
    if has_gfx and not manifest_only and Image is None:
        raise ValueError("Graphics require Pillow; install pillow, or use a raw-cut spec")
    fp = None if (manifest_only or not has_gfx) else ensure_font(
        rel(spec.get("font", os.path.join(work, "font.ttf"))))
    banner = None
    if not manifest_only and has_gfx:
        d0 = ImageDraw.Draw(Image.new("RGBA", (W, H)))
        if banner_lines:
            banner_f = fit_fixed(d0, fp, banner_lines, STYLE["banner_size"], 50,
                                 text_w(W - 220, 34), STYLE["banner_weight"])
            if STYLE.get("safe_width") and max(line_w(d0, l.upper(), banner_f) for l in banner_lines) > text_w(W - 220, 34):
                print("WARNING: banner lines exceed style.safe_width even at the minimum size; "
                      "break the title into more, shorter lines")
            btext = STYLE.get("banner_text_color")
            banner = rounded_box([l.upper() for l in banner_lines], banner_f,
                                 cy=spec.get("banner_cy", 320),
                                 text_fill=hex_rgba(btext) if btext else None)
        cap_layers = {i: caption_layer(fp, c["text"], c.get("cy"), c.get("active"),
                                       c.get("emphasis", []))
                      for i, c in enumerate(captions)}
        callout_layers = []
        for c in callouts:
            f2, lines = fit_wrap(d0, fp, c["text"], c.get("size", STYLE["callout_size"]),
                                 46, text_w(W - 200, 34), 3, STYLE["caption_weight"])
            callout_layers.append(rounded_box(lines, f2, cy=c.get("cy", 620)))

    sc = spec.get("silence_cut", {})
    cuts = [tuple(m) for m in spec.get("manual_cuts", [])]
    if sc.get("enabled"):
        edge = sc.get("edge", 0.035); minp = sc.get("min_pause", 0.13)
        protect = sorted(tuple(p) for p in sc.get("protect", []))  # deliberate pauses (an end hold)
        for a, b in detect_pauses(src, sc.get("noise_db", -30), minp):
            if b - a >= minp:
                ca, cb = a + edge, b - edge
                for pa, pb in protect:  # trim the cut back so it never enters a protected span
                    if ca < pb and cb > pa:
                        if ca < pa: cb = min(cb, pa)
                        else: ca = max(ca, pb)
                if cb - ca > 0.04: cuts.append((ca, cb))
    cuts.sort()
    keep, t = [], 0.0
    for ca, cb in cuts:
        if not all(math.isfinite(v) for v in (ca, cb)) or ca < 0 or cb <= ca or cb > dur:
            raise ValueError("Cut ranges must be finite, ordered and within the source duration")
        if ca > t: keep.append((t, ca))
        t = max(t, cb)
    if t < dur: keep.append((t, dur))
    timeline = plan_grid(keep, FPS, int(spec.get("sample_rate", 48000)))
    keep = timeline["keeps"]
    new_dur = sum(e - s for s, e in keep)

    def new_t(x):
        acc = 0.0
        for s, e in keep:
            if x >= e: acc += e - s
            elif x > s: acc += x - s; break
            else: break
        return acc

    ov_wins = []  # (OUTPUT start, OUTPUT end, overlay) — start from `start` or `at_word` (ORIGINAL s)
    words_cache = []
    for o in overlays:
        media = rel(o.get("media") or o["image"])
        if o.get("at_word") is not None:
            if not words_cache:
                if not spec.get("words"):
                    raise ValueError("overlay at_word needs the spec's `words` file")
                words_cache = load_words(rel(spec["words"]))
            t0 = word_time(words_cache, o["at_word"]) - float(o.get("lead", 0))
        else:
            t0 = float(o["start"])
        s0 = new_t(t0)  # `duration` = OUTPUT seconds on screen, whatever the cuts take out
        if o.get("duration") is not None: e0 = s0 + float(o["duration"])
        elif o.get("end") is not None: e0 = new_t(o["end"])
        elif is_video(media): e0 = s0 + (probe_media(media)[3] or 0)
        else: raise ValueError(f"overlay {media}: give `end` or `duration`")
        ov_wins.append((s0, min(e0, new_dur), dict(o, media=media)))
    dump_qa_manifest(spec_path, spec, src, out, dur, new_dur, keep, new_t, captions, callouts, ov_wins)
    if manifest_only:
        print(f"orig {dur:.2f}s -> new {new_dur:.2f}s | cuts={len(cuts)} keep={len(keep)} (manifest only)")
        return

    suppress = set(); cwins = []; cap_win = []
    if not has_gfx:
        cap_layers = {}; callout_layers = []
    for c, layer in zip(callouts, callout_layers):
        cwins.append((new_t(c["start"]), new_t(c["end"]), layer))
        suppress |= set(c.get("suppress_captions", []))
    cap_win = [(new_t(c["start"]), new_t(c["end"]), i)
               for i, c in enumerate(captions)
               if i not in suppress and new_t(c["end"]) - new_t(c["start"]) > 0.05]

    if has_gfx:
        overlay = os.path.join(work, "overlay.mov")
        empty = Image.new("RGBA", (W, H), (0, 0, 0, 0)); N = int(new_dur * FPS) + 2
        proc = subprocess.Popen([FFMPEG, "-nostdin", "-y", "-f", "rawvideo", "-pix_fmt", "rgba",
            "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-c:v", "qtrle", "-pix_fmt", "argb", overlay],
            stdin=subprocess.PIPE)
        def cap_at(tn):
            for s, e, i in cap_win:
                if s <= tn < e: return i
            return None
        banner_end = spec.get("banner_end")  # OUTPUT seconds; omitted = whole video
        if spec.get("banner_until") is not None:  # ORIGINAL seconds (e.g. the end of a cold-open hook)
            banner_end = new_t(spec["banner_until"])
        def faded(layer, a):  # the layer at alpha a (0..1), cached per frame value
            if a >= 0.999: return layer
            key = (id(layer), round(a, 2))
            if key not in fade_cache:
                im = layer.copy(); im.putalpha(layer.getchannel("A").point(lambda v: int(v * a)))
                fade_cache[key] = im
            return fade_cache[key]
        fade_cache = {}
        bfade = float(spec.get("banner_fade", 0))  # seconds the banner takes to fade out before banner_end
        owins = []  # (start, end, fade, first frame, layer, x, y, top); layer = a still Image or a VideoLayer
        for s0, e0, o in ov_wins:
            sc, media = float(o.get("scale", 1.0)), o["media"]
            if is_video(media):
                layer = VideoLayer(media, sc); lw, lh = layer.w, layer.h
            else:
                layer = Image.open(media).convert("RGBA")
                if sc != 1.0:
                    layer = layer.resize((round(layer.width * sc), round(layer.height * sc)), Image.LANCZOS)
                lw, lh = layer.size
            x = int(o["x"]) if o.get("x") is not None else (W - lw) // 2  # default: centred on the canvas
            y = int(o["y"]) if o.get("y") is not None else (H - lh) // 2
            owins.append((s0, e0, float(o.get("fade", 0.3)), int(round(s0 * FPS)), layer, x, y,
                          o.get("layer", "under_captions") == "top"))
        for fr_i in range(N):
            tn = fr_i / FPS
            show_banner = banner is not None and (banner_end is None or tn < banner_end)
            fr = empty.copy()
            if show_banner:
                a = 1.0 if banner_end is None or bfade <= 0 else min(1.0, (banner_end - tn) / bfade)
                fr = Image.alpha_composite(fr, faded(banner, a))
            def draw_overlays(fr, top):
                for s, e, fd, f0, layer, x, y, on_top in owins:
                    if on_top != top or not s <= tn < e:
                        continue
                    a = max(0.0, 1.0 if fd <= 0 else min(1.0, (tn - s) / fd, (e - tn) / fd))
                    if isinstance(layer, VideoLayer):  # plays in OUTPUT time from its first frame
                        img = layer.frame(fr_i - f0)
                        if img is not None: place(fr, with_alpha(img, a), x, y)
                    elif layer.size == (W, H) and x == 0 and y == 0:
                        fr = Image.alpha_composite(fr, faded(layer, a))
                    else:
                        place(fr, faded(layer, a), x, y)
                return fr
            fr = draw_overlays(fr, False)
            ci = cap_at(tn)
            if ci is not None: fr = Image.alpha_composite(fr, cap_layers[ci])
            for s, e, layer in cwins:
                if s <= tn < e: fr = Image.alpha_composite(fr, layer)
            fr = draw_overlays(fr, True)  # layer "top": above the captions and callouts (a flash transition)
            proc.stdin.write(fr.tobytes())
        proc.stdin.close()
        for o in owins:
            if isinstance(o[4], VideoLayer): o[4].close()
        if proc.wait() != 0:
            raise ValueError("Overlay encoder failed; no final render was produced")

    cutting = bool(cuts) or abs(new_dur - dur) > 1e-6
    gfx_in = "[1:v]overlay=0:0:shortest=1" if has_gfx else "null"
    if cutting:
        cut_work = os.path.join(work, "cuts-" + Path(out).stem)
        cut_output = os.path.join(cut_work, "base.mp4") if has_gfx else out
        receipt = render_base(src, cut_output, cut_work, keep, FPS,
                              int(spec.get("sample_rate", 48000)), spec.get("crf", 18),
                              spec.get("preset", "veryfast"), FFMPEG, FFPROBE)
        if not has_gfx:
            print("OK:", out, json.dumps(receipt))
            return
        src = cut_output
    filt = f"[0:v]{gfx_in}[vout]" if has_gfx else "[0:v]null[vout]"
    amap, acodec = "0:a", ["-c:a", "copy"]
    filt_path = os.path.join(work, "filt.txt"); open(filt_path, "w").write(filt)
    inputs = ["-i", src] + (["-i", overlay] if has_gfx else [])
    cmd = [FFMPEG, "-nostdin", "-n", *inputs,
           *filter_file_args(FFMPEG, filt_path), "-map", "[vout]", "-map", amap,
           "-c:v", "libx264", "-crf", str(spec.get("crf", 18)), "-preset", spec.get("preset", "veryfast"),
           "-pix_fmt", "yuv420p", "-r", str(FPS), "-frames:v", str(timeline["totalFrames"]), *acodec, "-movflags", "+faststart", out]
    print(f"orig {dur:.2f}s -> new {new_dur:.2f}s | cuts={len(cuts)} keep={len(keep)} "
          f"fps={FPS:g} captions={len(cap_win)} callouts={len(cwins)}")
    rc = subprocess.call(cmd)
    if rc == 0: print("OK:", out)
    sys.exit(rc)


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    flags = set(a for a in sys.argv[1:] if a.startswith("--"))
    if len(args) != 1:
        print("usage: python3 build_reel.py spec.json [--qa-manifest-only]"); sys.exit(2)
    build(args[0], manifest_only="--qa-manifest-only" in flags)
