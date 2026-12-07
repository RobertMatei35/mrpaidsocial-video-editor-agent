#!/usr/bin/env python3
"""Render one data chart (line or bar) in a style's brand as a transparent ProRes 4444 clip.

usage: python render_chart.py <chart.json> <style> --project DIR [--out PATH] [--fps N]

<chart.json>  {kind: "line"|"bar", title, x: [...], y: [...], source: {name, url, date}, ...}
              x: numbers, "YYYY-MM-DD" / "YYYY-MM" dates (a line), or labels (bars).
              Optional: subtitle, y_format ("{:.0f}%"), y_min / y_max, highlight (x value or label:
              drawn in the accent, and its value labelled), label_last (line: label the end point,
              default true), bands [{from, to, label?}] (shaded x spans, e.g. recessions),
              x_ticks [...] (line), duration (s, <= charts.max_on_screen_s), cy, id.
              source is REQUIRED: name (the on-screen line), url and date (when the data was read).
<style>       a style ref ("podcast@2") or a .json path; charts.enabled must be true

Writes <project>/charts/<id>.mov (1080x1920, alpha, no audio) and <id>.mov.json (the spec, the
source, render time). Place it like a graphic card: plan.overlays {"media": "charts/<id>.mov",
"word": ..., "fade": 0}. Layout "takeover": the brand dark fades in from the picture, the title
and axes appear, the data draws on over charts.draw_s, holds, and everything fades back out; the
captions stay on top of it. The source line is on screen for the whole hold.
"""
import argparse, datetime as dt, json, math, subprocess, sys, time
from pathlib import Path

import numpy as np

SKILL = Path(__file__).resolve().parent
sys.path.insert(0, str(SKILL))
import style as stylelib

DEFAULT_DURATION = 4.0


def source_fps(project):
    for p in sorted((Path(project) / "source").glob("*")):
        if p.suffix.lower() in (".mkv", ".mp4", ".mov", ".webm"):
            r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                                "stream=r_frame_rate", "-of", "csv=p=0", str(p)], capture_output=True, text=True)
            if r.returncode == 0 and r.stdout.strip():
                return r.stdout.strip()
    return "30"


def to_num(v):
    """A line chart's x: a number, or a date string -> decimal year."""
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v)
    for fmt in ("%Y-%m-%d", "%Y-%m", "%Y"):
        try:
            d = dt.datetime.strptime(s, fmt)
            y0 = dt.datetime(d.year, 1, 1)
            return d.year + (d - y0).days / (dt.datetime(d.year + 1, 1, 1) - y0).days
        except ValueError:
            pass
    raise SystemExit(f"line chart x value {v!r} is neither a number nor a YYYY-MM-DD / YYYY-MM / YYYY date")


def ease_out(u):
    u = min(max(u, 0.0), 1.0)
    return 1 - (1 - u) ** 3


def ramp(t, t0, d):
    return 1.0 if d <= 0 else min(max((t - t0) / d, 0.0), 1.0)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("spec"); ap.add_argument("style")
    ap.add_argument("--project", required=True)
    ap.add_argument("--out")
    ap.add_argument("--fps")
    a = ap.parse_args()
    project = Path(a.project).resolve()
    try:
        st, warns, _ = stylelib.load(a.style, project)
    except stylelib.StyleError as e:
        raise SystemExit(f"style error: {e}")
    for w in warns:
        print(f"style warning: {w}")
    ch, sz, br = st["charts"], st["safe_zone"], st["brand"]
    if not ch["enabled"]:
        raise SystemExit(f"style {st['name']}@{st['version']} has charts disabled")
    spec = json.loads(Path(a.spec).read_text(encoding="utf-8"))
    kind = spec.get("kind")
    if kind not in ch["kinds"]:
        raise SystemExit(f"chart kind {kind!r} not in the style's charts.kinds {ch['kinds']}")
    src = spec.get("source") or {}
    missing = [k for k in ("name", "url", "date") if not str(src.get(k, "")).strip()]
    if missing:
        raise SystemExit(f"refusing to render a chart without its source: source.{', source.'.join(missing)} missing "
                         "(name = the on-screen line, url = where the data is, date = when it was read)")
    xs, ys = spec.get("x") or [], spec.get("y") or []
    if len(xs) != len(ys) or len(xs) < 2:
        raise SystemExit("x and y must be lists of the same length (at least 2 points)")
    ys = [float(v) for v in ys]
    gid = spec.get("id") or Path(a.spec).stem
    dur = float(spec.get("duration", min(DEFAULT_DURATION, ch["max_on_screen_s"])))
    if dur > ch["max_on_screen_s"] + 1e-6:
        raise SystemExit(f"duration {dur} s is longer than charts.max_on_screen_s = {ch['max_on_screen_s']}")
    fps_s = a.fps or source_fps(project)
    fps = float(eval(str(fps_s)))
    n_frames = int(round(dur * fps))

    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.font_manager import FontProperties
    from matplotlib.ticker import MaxNLocator

    W, H = st["canvas"]["w"], st["canvas"]["h"]
    wt = br["weights"]
    f_title = FontProperties(fname=str(stylelib.font_static(st, project, wt["title"])))
    f_label = FontProperties(fname=str(stylelib.font_static(st, project, wt["tag_role"])))
    f_tick = FontProperties(fname=str(stylelib.font_static(st, project, wt["tag_role"])), size=24)
    C = lambda k: stylelib.color(st, k)
    up = (lambda s: str(s).upper()) if st["captions"]["uppercase"] else str
    fmt = spec.get("y_format", "{:g}")
    card_w = min(sz["safe_width"], 2 * (sz["button_column_x"] - W // 2))
    x0px = (W - card_w) / 2
    cy = int(spec.get("cy", ch["cy"]))
    # block: title (<= 2 lines), subtitle, plot, source line; centred on cy
    title_lines = len(str(spec.get("title", "")).split("\n")) if spec.get("title") else 0
    title_h = 70 * title_lines
    sub_h = 50 if spec.get("subtitle") else 0
    plot_h = 600
    src_h = 44
    block = title_h + sub_h + 40 + plot_h + 70 + src_h
    top = cy - block / 2
    if top < sz["top"]:
        print(f"WARNING: the chart block starts at y {top:.0f}, inside the top UI zone ({sz['top']} px)")

    fig = plt.figure(figsize=(W / 100, H / 100), dpi=100)
    fig.patch.set_alpha(0)
    def fy(y): return 1 - y / H  # canvas px -> figure fraction
    texts = []
    y = top
    if title_lines:
        t = fig.text(0.5, fy(y), up(spec["title"]), ha="center", va="top", fontproperties=f_title, fontsize=46,
                     color=C("text"), linespacing=1.15)
        texts.append(t); y += title_h
    if sub_h:
        t = fig.text(0.5, fy(y + 4), up(spec["subtitle"]), ha="center", va="top", fontproperties=f_label,
                     fontsize=24, color=C("muted"))
        texts.append(t); y += sub_h
    y += 40
    pad_l = 110  # room for the y tick labels inside the content width
    ax = fig.add_axes([(x0px + pad_l) / W, fy(y + plot_h), (card_w - pad_l) / W, plot_h / H])
    ax.patch.set_alpha(0)
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color(C("muted")); ax.spines["bottom"].set_linewidth(2)
    ax.tick_params(colors=C("muted"), labelsize=24, length=0, pad=12)
    ax.yaxis.set_major_locator(MaxNLocator(4))
    ax.grid(axis="y", color=C("muted"), alpha=0.25, lw=1.5)
    ax.set_axisbelow(True)
    lo = float(spec.get("y_min", min(0.0, min(ys))))
    hi = float(spec.get("y_max", max(ys) * 1.15))
    ax.set_ylim(lo, hi)
    ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: fmt.format(v)))
    hl = spec.get("highlight")
    dyn = []  # (artist, kind) updated per frame
    labels = []  # (text artist, appear time)
    draw_t0 = ch["fade_s"] + 0.25
    draw_s = ch["draw_s"]
    if kind == "line":
        xn = [to_num(v) for v in xs]
        ax.set_xlim(xn[0], xn[-1])
        if spec.get("x_ticks"):
            tk = [to_num(v) for v in spec["x_ticks"]]
            ax.set_xticks(tk); ax.set_xticklabels([str(v)[:4] for v in spec["x_ticks"]])
        else:
            ax.xaxis.set_major_locator(MaxNLocator(4, integer=True))
            ax.xaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:.0f}"))
        for b in spec.get("bands", []):
            ax.axvspan(to_num(b["from"]), to_num(b["to"]), color=C("muted"), alpha=0.18, lw=0, zorder=0)
            if b.get("label"):
                ax.text((to_num(b["from"]) + to_num(b["to"])) / 2, lo + (hi - lo) * 0.03, up(b["label"]),
                        ha="center", va="bottom", fontproperties=f_label, fontsize=20, color=C("muted"))
        line, = ax.plot([], [], color=C("accent"), lw=7, solid_capstyle="round", solid_joinstyle="round", zorder=3)
        head, = ax.plot([], [], "o", color=C("accent"), ms=16, zorder=4)
        xa, ya = np.array(xn), np.array(ys)
        def set_progress(u):
            xe = xa[0] + (xa[-1] - xa[0]) * u
            k = int(np.searchsorted(xa, xe, side="right"))
            px, py = list(xa[:k]), list(ya[:k])
            if k < len(xa) and k > 0:
                f = (xe - xa[k - 1]) / (xa[k] - xa[k - 1])
                px.append(xe); py.append(ya[k - 1] + f * (ya[k] - ya[k - 1]))
            line.set_data(px, py)
            head.set_data(px[-1:], py[-1:])
        dyn.append(set_progress)
        marks = []
        if hl is not None:
            hx = to_num(hl); k = int(np.argmin(np.abs(xa - hx))); marks.append(k)
        if spec.get("label_last", True):
            marks.append(len(xa) - 1)
        for k in dict.fromkeys(marks):
            u_at = (xa[k] - xa[0]) / (xa[-1] - xa[0])
            t = ax.annotate(fmt.format(ya[k]), (xa[k], ya[k]), xytext=(0, 26), textcoords="offset points",
                            ha="center" if 0.08 < u_at < 0.92 else ("left" if u_at <= 0.08 else "right"),
                            va="bottom", fontproperties=f_title, fontsize=40, color=C("text"), zorder=5)
            labels.append((t, draw_t0 + draw_s * u_at))
    else:  # bar
        n = len(xs)
        pos = np.arange(n)
        is_hl = [hl is not None and str(x) == str(hl) for x in xs]
        bars = ax.bar(pos, [0] * n, width=0.62, color=[C("accent") if h else C("text") for h in is_hl],
                      zorder=3)
        ax.set_xticks(pos); ax.set_xticklabels([up(x) for x in xs])
        ax.set_xlim(-0.6, n - 0.4)
        stagger = 0.12
        grow = max(0.3, draw_s - stagger * (n - 1))
        def set_bars(t):
            for i, b in enumerate(bars):
                b.set_height(ys[i] * ease_out(ramp(t, draw_t0 + i * stagger, grow)))
        dyn.append(("t", set_bars))
        for i in range(n):
            tl = ax.text(pos[i], ys[i], fmt.format(ys[i]), ha="center", va="bottom", fontproperties=f_title,
                         fontsize=36 if n <= 4 else 28, color=C("accent") if is_hl[i] else C("text"), zorder=5)
            tl.set_position((pos[i], ys[i] + (hi - lo) * 0.015))
            labels.append((tl, draw_t0 + i * stagger + grow))
    y += plot_h + 70
    srcline = fig.text(x0px / W, fy(y), "SOURCE", ha="left", va="top", fontproperties=f_title, fontsize=22,
                       color=C("accent"))
    fig.canvas.draw()
    rend = fig.canvas.get_renderer()
    sx = srcline.get_window_extent(rend).x1 + 14  # the name starts after "SOURCE"
    srcname = fig.text(sx / W, fy(y), up(src["name"]), ha="left", va="top", fontproperties=f_label,
                       fontsize=22, color=C("muted"))
    # shrink the source line to the content width rather than letting it run off
    for fs in range(22, 13, -1):
        srcname.set_fontsize(fs)
        if srcname.get_window_extent(rend).x1 <= x0px + card_w:
            break
    # tick labels in the style font at a readable size (set after the locators made them)
    fig.canvas.draw()
    for lab in ax.get_xticklabels() + ax.get_yticklabels():
        lab.set_fontproperties(f_tick)
    dark = np.array(stylelib.rgb(st, "dark"), np.float32) / 255

    out = Path(a.out).resolve() if a.out else project / "charts" / f"{gid}.mov"
    out.parent.mkdir(parents=True, exist_ok=True)
    enc = subprocess.Popen(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgba",
                            "-s", f"{W}x{H}", "-r", str(fps_s), "-i", "-", "-c:v", "prores_ks", "-profile:v", "4",
                            "-pix_fmt", "yuva444p10le", "-alpha_bits", "16", "-vendor", "apl0", str(out)],
                           stdin=subprocess.PIPE)
    F = ch["fade_s"]
    t0 = time.time()
    for i in range(n_frames):
        t = i / fps
        bg_a = min(ramp(t, 0, F), 1 - ramp(t, dur - F, F))
        c_a = min(ramp(t, F * 0.5, 0.2), 1 - ramp(t, dur - F - 0.1, 0.2))
        for g in dyn:
            if isinstance(g, tuple):
                g[1](t)
            else:
                g(ease_out(ramp(t, draw_t0, draw_s)))
        for tl, at in labels:
            tl.set_alpha(ramp(t, at, 0.2))
        fig.canvas.draw()
        # the content layer (straight alpha) at c_a over the dark background at bg_a
        c = np.asarray(fig.canvas.buffer_rgba()).astype(np.float32) / 255
        ca = c[..., 3:] * c_a
        oa = ca + bg_a * (1 - ca)
        rgb = (c[..., :3] * ca + dark * bg_a * (1 - ca)) / np.maximum(oa, 1e-6)
        frame = np.concatenate([rgb, oa], axis=2)
        enc.stdin.write(np.round(frame * 255).astype(np.uint8).tobytes())
    enc.stdin.close()
    if enc.wait() != 0:
        raise SystemExit("ffmpeg failed encoding the chart")
    secs = time.time() - t0
    receipt = {"kind": kind, "spec": spec, "source": src, "style": f"{st['name']}@{st['version']}",
               "duration": dur, "fps": fps_s, "frames": n_frames, "render_s": round(secs, 1)}
    Path(str(out) + ".json").write_text(json.dumps(receipt, indent=1), encoding="utf-8")
    print(f"OK: {out} ({kind}, {W}x{H}, {n_frames} frames = {dur:.3f} s; rendered in {secs:.1f} s)")


if __name__ == "__main__":
    main()
