#!/usr/bin/env python3
"""Render one graphic card with HyperFrames as a transparent ProRes 4444 clip, in a style's brand.

usage: python render_graphic.py <template> <input.json> <style> --project DIR [--out PATH] [--fps N]

<template>    number_card | quote_card | headline_card (must be in the style's graphics.kinds)
<input.json>  the card's content: number_card {value, decimals?, prefix?, suffix?, label, count_s?},
              quote_card {text (2-20 words: a whole sentence that stands on its own), highlight?,
              attribution?}, headline_card {image
              (project-relative still), crop? [x0, y0, x1, y1] fractions, source}; all take
              duration (s, <= graphics.max_on_screen_s) and cy? (card centre y); id? names the output
<style>       a style ref ("podcast@2") or a .json path; graphics.enabled must be true

Writes <project>/graphics/<id>.mov (1080x1920 canvas, alpha outside the card, no audio) and
<id>.mov.json (what it was made from + render time). Place it on the clip with plan.overlays
({"media": "graphics/<id>.mov", "word": ..., "fade": 0}). Layout "takeover": the card brings its own
brand-dark background, fading in from and out to the picture (alpha), opaque while it holds; the
captions stay on top of it and the speaker's audio continues.
HyperFrames runs from the pack's tools/hyperframes (bash scripts/setup.sh --lane hyperframes) or
$HYPERFRAMES_BIN, with telemetry off. Templates come from the style's graphics.templates folder,
else this skill's assets/graphics/.
"""
import argparse, json, os, re, shutil, subprocess, sys, time
from pathlib import Path

SKILL = Path(__file__).resolve().parent
sys.path.insert(0, str(SKILL))
import style as stylelib

DEFAULT_DURATION = {"number_card": 3.0, "quote_card": 3.0, "headline_card": 3.5}
GSAP = "tools/hyperframes/node_modules/hyperframes/dist/vendor/npm/gsap@3.15.0/dist/gsap.min.js"


def hyperframes_bin():
    exe = os.environ.get("HYPERFRAMES_BIN")
    for c in ([exe] if exe else []) + [str(stylelib.PACK / "tools/hyperframes/node_modules/.bin/hyperframes")]:
        found = shutil.which(c)
        if found:
            return found
    found = shutil.which("hyperframes")
    if not found:
        raise SystemExit("HyperFrames CLI not found: run bash scripts/setup.sh --lane hyperframes")
    return found


def gsap_file():
    p = stylelib.PACK / GSAP
    if p.exists():
        return p
    hits = sorted((stylelib.PACK / "tools/hyperframes/node_modules").glob("**/gsap.min.js"))
    if not hits:
        raise SystemExit("gsap.min.js not found under tools/hyperframes (install the hyperframes lane)")
    return hits[-1]


def template_dir(st, kind, project):
    t = st["graphics"]["templates"]
    if t:
        for base in (project, stylelib.PACK):
            d = Path(base) / t / kind
            if (d / "index.html").exists():
                return d
        raise SystemExit(f"template {kind} not found in graphics.templates = {t!r}")
    return SKILL.parent / "assets" / "graphics" / kind


def probe(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                          "stream=codec_type,codec_name,pix_fmt,width,height,nb_frames:format=duration",
                          "-of", "json", str(path)], capture_output=True, text=True, check=True).stdout
    return json.loads(out)


def source_fps(project):
    for p in sorted((Path(project) / "source").glob("*")):
        if p.suffix.lower() in (".mkv", ".mp4", ".mov", ".webm"):
            r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                                "stream=r_frame_rate", "-of", "csv=p=0", str(p)], capture_output=True, text=True)
            if r.returncode == 0 and r.stdout.strip():
                return r.stdout.strip()
    return "30"


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("template"); ap.add_argument("input"); ap.add_argument("style")
    ap.add_argument("--project", required=True)
    ap.add_argument("--out")
    ap.add_argument("--fps")
    a = ap.parse_args()
    project = Path(a.project).resolve()
    try:
        st, warns, files = stylelib.load(a.style, project)
    except stylelib.StyleError as e:
        raise SystemExit(f"style error: {e}")
    for w in warns:
        print(f"style warning: {w}")
    g, br, sz = st["graphics"], st["brand"], st["safe_zone"]
    kind = a.template
    if not g["enabled"]:
        raise SystemExit(f"style {st['name']}@{st['version']} has graphics disabled")
    if kind not in g["kinds"]:
        raise SystemExit(f"template {kind!r} not in the style's graphics.kinds {g['kinds']}")
    inp = json.loads(Path(a.input).read_text(encoding="utf-8"))
    gid = inp.get("id") or Path(a.input).stem
    dur = float(inp.get("duration", DEFAULT_DURATION[kind]))
    if dur > g["max_on_screen_s"] + 1e-6:
        raise SystemExit(f"duration {dur} s is longer than graphics.max_on_screen_s = {g['max_on_screen_s']}")
    W, H = st["canvas"]["w"], st["canvas"]["h"]
    # the card stays inside the platform-safe width and left of the right-hand button column
    card_w = min(sz["safe_width"], 2 * (sz["button_column_x"] - W // 2))
    cy = int(inp.get("cy", g["cy"]))
    var = {"duration": dur, "fade_s": g["fade_s"], "accent": stylelib.color(st, "accent"),
           "text": stylelib.color(st, "text"), "text_color": stylelib.color(st, "text"),
           "muted": stylelib.color(st, "muted"), "dark": stylelib.color(st, "dark"), "card_w": card_w, "cy": cy,
           "radius": g["radius"], "uppercase": st["captions"]["uppercase"]}
    wt = br["weights"]
    work = project / "_work" / "graphics" / gid
    if work.exists():
        shutil.rmtree(work)
    shutil.copytree(template_dir(st, kind, project), work)
    if kind == "number_card":
        if not isinstance(inp.get("value"), (int, float)):
            raise SystemExit("number_card needs a numeric value")
        var.update(value=inp["value"], decimals=int(inp.get("decimals", 0)), prefix=inp.get("prefix", ""),
                   suffix=inp.get("suffix", ""), label=inp.get("label", ""), count_s=float(inp.get("count_s", 1.0)),
                   w_title=stylelib.weight_num(wt["title"]), w_label=stylelib.weight_num(wt["tag_role"]))
    elif kind == "quote_card":
        n = len(str(inp.get("text", "")).split())
        if not 2 <= n <= 20:
            raise SystemExit(f"quote_card text must be 2-20 words, got {n}")
        var.update(text=inp["text"], highlight=",".join(inp.get("highlight", [])) if isinstance(inp.get("highlight"), list)
                   else inp.get("highlight", ""), attribution=inp.get("attribution", ""),
                   word_s=float(inp.get("word_s", 0.11)),
                   w_quote=stylelib.weight_num(wt["caption"]), w_attr=stylelib.weight_num(wt["tag_role"]))
    elif kind == "headline_card":
        from PIL import Image
        src = project / inp["image"]
        if not src.exists():
            raise SystemExit(f"headline image not found: {src}")
        im = Image.open(src).convert("RGB")
        if inp.get("crop"):
            x0, y0, x1, y1 = inp["crop"]
            im = im.crop((round(x0 * im.width), round(y0 * im.height), round(x1 * im.width), round(y1 * im.height)))
        # the image + source line stay between the top UI zone and the captions
        img_h = min(round(card_w * im.height / im.width), 2 * (cy - sz["top"]) - 140)
        im.save(work / "headline.png")
        if not inp.get("source"):
            raise SystemExit("headline_card needs a source line (publisher, date)")
        var.update(source=inp["source"], img_h=img_h, w_source=stylelib.weight_num(wt["tag_role"]))
    # every data-duration in the template is the card's whole duration
    html = (work / "index.html").read_text(encoding="utf-8")
    html = re.sub(r'data-duration="[^"]*"', f'data-duration="{dur:g}"', html)
    (work / "index.html").write_text(html, encoding="utf-8")
    shutil.copy(gsap_file(), work / "gsap.min.js")
    shutil.copy(stylelib.font_path(st, project), work / "font.ttf")
    (work / "variables.json").write_text(json.dumps(var, indent=1), encoding="utf-8")
    out = Path(a.out).resolve() if a.out else project / "graphics" / f"{gid}.mov"
    out.parent.mkdir(parents=True, exist_ok=True)
    fps = a.fps or source_fps(project)
    env = dict(os.environ, HYPERFRAMES_NO_TELEMETRY="1", DO_NOT_TRACK="1", HYPERFRAMES_SKIP_SKILLS="1")
    cmd = [hyperframes_bin(), "render", str(work), "--format", "mov", "--fps", str(fps), "--sdr",
           "--variables", str(work / "variables.json"), "-o", str(out)]
    print("render:", " ".join(cmd))
    t0 = time.time()
    subprocess.run(cmd, check=True, cwd=str(work), env=env)  # cwd: keep the CLI away from any .env
    secs = time.time() - t0
    info = probe(out)
    v = next(s for s in info["streams"] if s["codec_type"] == "video")
    if any(s["codec_type"] == "audio" for s in info["streams"]):  # graphics carry no audio
        tmp = out.with_suffix(".noaudio.mov")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(out), "-map", "0:v", "-c", "copy", str(tmp)], check=True)
        tmp.replace(out)
    got = float(info["format"]["duration"])
    if (v["width"], v["height"]) != (W, H) or abs(got - dur) > 1.5 / float(eval(str(fps))):
        print(f"WARNING: rendered {v['width']}x{v['height']} {got:.3f} s, expected {W}x{H} {dur:.3f} s")
    receipt = {"template": kind, "input": inp, "style": f"{st['name']}@{st['version']}", "duration": dur,
               "fps": fps, "size": [v["width"], v["height"]], "codec": v["codec_name"], "pix_fmt": v.get("pix_fmt"),
               "render_s": round(secs, 1)}
    Path(str(out) + ".json").write_text(json.dumps(receipt, indent=1), encoding="utf-8")
    print(f"OK: {out} ({v['codec_name']} {v.get('pix_fmt')}, {v['width']}x{v['height']}, {got:.3f} s; "
          f"rendered in {secs:.1f} s)")


if __name__ == "__main__":
    main()
