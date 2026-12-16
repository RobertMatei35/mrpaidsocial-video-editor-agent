#!/usr/bin/env python3
"""Render one graphic card with HyperFrames as a transparent ProRes 4444 clip, in a style's brand.

usage: python render_graphic.py <template> <input.json> <style> --project DIR [--out PATH] [--fps N]

<template>    number_card | quote_card | headline_card | compare_card | timeline_card | steps_card |
              flow_card (must be in the style's graphics.kinds)
<input.json>  the card's content: number_card {value, decimals?, prefix?, suffix?, label, count_s?},
              quote_card {text (2-20 words: a whole sentence that stands on its own), highlight?,
              attribution?}, headline_card {image
              (project-relative still), crop? [x0, y0, x1, y1] fractions, source};
              the diagrams (see diagram_data): compare_card {items: 2-3 x {label, value?, note?},
              prefix?, suffix?, decimals?, highlight?}, timeline_card {events: 2-5 x {when, label}},
              steps_card {steps: 2-5 lines}, flow_card {nodes: 2-4 boxes, links?, loop?}; each
              diagram takes title? (key words may be marked *like this*), at? (seconds into the
              card each item appears, to land on the
              word that says it), highlight?, source? and source_url?;
              all take duration (s, <= graphics.max_on_screen_s) and cy? (card centre y); id? names the output
<style>       a style ref ("podcast@2") or a .json path; graphics.enabled must be true

Writes <project>/graphics/<id>.mov (1080x1920 canvas, alpha outside the card, no audio) and
<id>.mov.json (what it was made from + render time). Place it on the clip with plan.overlays
({"media": "graphics/<id>.mov", "word": ..., "fade": 0}). Layout "takeover": the card brings its own
brand-dark background, fading in from and out to the picture (alpha), opaque while it holds; the
captions stay on top of it and the speaker's audio continues.
HyperFrames runs from the pack's tools/hyperframes (bash scripts/setup.sh --lane hyperframes) or
$HYPERFRAMES_BIN, with telemetry off. Templates come from the style's graphics.templates folder
(a kind missing there comes from this skill's assets/graphics/), else this skill's assets/graphics/.
"""
import argparse, json, os, re, shutil, subprocess, sys, time
from pathlib import Path

SKILL = Path(__file__).resolve().parent
sys.path.insert(0, str(SKILL))
import style as stylelib

DEFAULT_DURATION = {"number_card": 3.0, "quote_card": 3.0, "headline_card": 3.5,
                    "compare_card": 4.0, "timeline_card": 5.0, "steps_card": 4.5, "flow_card": 4.5}
DIAGRAMS = ("compare_card", "timeline_card", "steps_card", "flow_card")
# what a diagram may hold: (items key, fewest, most, longest text of one item in characters)
DIAGRAM_ITEMS = {"compare_card": ("items", 2, 3, 40), "timeline_card": ("events", 2, 5, 48),
                 "steps_card": ("steps", 2, 5, 48), "flow_card": ("nodes", 2, 4, 36)}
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
    neutral = SKILL.parent / "assets" / "graphics" / kind
    if t:
        for base in (project, stylelib.PACK):
            d = Path(base) / t / kind
            if (d / "index.html").exists():
                return d
        if (neutral / "index.html").exists():  # a style's own folder may carry only the kinds it re-tuned
            print(f"note: {kind} is not in graphics.templates = {t!r}; using the skill's neutral template "
                  "(brand colors and font still come from the style)")
            return neutral
        raise SystemExit(f"template {kind} not found in graphics.templates = {t!r}")
    return neutral


def _text(v, what, longest):
    s = str(v if v is not None else "").strip()
    if not s:
        raise SystemExit(f"{what} is empty")
    if len(s) > longest:
        raise SystemExit(f"{what} is {len(s)} characters (at most {longest}: a card is read in a glance; "
                         f"shorten it): {s!r}")
    if "—" in s:
        raise SystemExit(f"{what} has an em dash (on-screen copy rule): {s!r}")
    return s


def _title(v):
    """A diagram's title. Key words may be marked *like this*: the plain title goes on the card and
    title_key lists the marked words (0-based, split on spaces), for a template that sets them apart
    (a two-tone headline); a template that does not simply shows the plain title."""
    raw = str(v if v is not None else "")
    if raw.count("*") % 2:
        raise SystemExit(f"title has an unmatched * (mark key words as *word*): {raw!r}")
    plain, inside, on = [], [], False
    for ch in raw:
        if ch == "*":
            on = not on
            continue
        plain.append(ch)
        inside.append(on)
    joined = "".join(plain)
    keys = [i for i, m in enumerate(re.finditer(r"\S+", joined)) if any(inside[m.start():m.end()])]
    return _text(joined, "title", 48), keys


def _times(at, n, dur, fade):
    """When each of a diagram's n items appears, seconds into the card. Given: checked (rising, each
    leaving 0.8 s to read before the card goes). Missing: spread over the first ~55 % of the card."""
    if at is None:
        t0, t1 = fade + 0.25, max(fade + 0.25, 0.55 * dur)
        return [round(t0 + (t1 - t0) * i / max(n - 1, 1), 3) for i in range(n)]
    if not isinstance(at, list) or len(at) != n or not all(isinstance(x, (int, float)) for x in at):
        raise SystemExit(f"at must be a list of {n} numbers (seconds into the card), one per item")
    if any(b < a for a, b in zip(at, at[1:])):
        raise SystemExit(f"at must rise: {at}")
    if at[0] < 0 or at[-1] > dur - 0.8:
        raise SystemExit(f"at {at}: every item must appear between 0 and {dur - 0.8:.2f} s "
                         "(the last one needs 0.8 s on screen before the card goes)")
    return [round(float(x), 3) for x in at]


def diagram_data(kind, inp, dur, fade):
    """Check a diagram card's input and return the `data` the template draws from (JSON-able).
    Raises SystemExit with the reason a card would not read."""
    key, lo, hi, longest = DIAGRAM_ITEMS[kind]
    items = inp.get(key)
    if not isinstance(items, list) or not lo <= len(items) <= hi:
        raise SystemExit(f"{kind} needs {key}: a list of {lo}-{hi}, got {items!r}")
    out = {"title": "", "title_key": []}
    if inp.get("title"):
        out["title"], out["title_key"] = _title(inp["title"])
    hl = inp.get("highlight")
    if kind == "compare_card":
        rows = []
        for i, it in enumerate(items):
            it = it if isinstance(it, dict) else {"label": it}
            row = {"label": _text(it.get("label"), f"items[{i}].label", longest)}
            if it.get("note"):
                row["note"] = _text(it["note"], f"items[{i}].note", 40)
            if "value" in it:
                if not isinstance(it["value"], (int, float)) or isinstance(it["value"], bool) or it["value"] < 0:
                    raise SystemExit(f"items[{i}].value must be a number >= 0 (bars grow from zero), got {it['value']!r}")
                row["value"] = it["value"]
            rows.append(row)
        valued = sum("value" in r for r in rows)
        if valued not in (0, len(rows)):
            raise SystemExit("compare_card: give every item a value (bars) or none (a VS comparison)")
        out.update(mode="bars" if valued else "versus", items=rows, prefix=str(inp.get("prefix", "")),
                   suffix=str(inp.get("suffix", "")), decimals=int(inp.get("decimals", 0)))
        if valued and not max(r["value"] for r in rows) > 0:
            raise SystemExit("compare_card: at least one value must be above zero")
        labels = [r["label"].lower() for r in rows]
        if isinstance(hl, str):
            if hl.lower() not in labels:
                raise SystemExit(f"highlight {hl!r} is not one of the labels {labels}")
            hl = labels.index(hl.lower())
        if hl is None and valued:
            hl = max(range(len(rows)), key=lambda i: rows[i]["value"])  # the biggest one lights up
    elif kind == "timeline_card":
        ev = []
        for i, it in enumerate(items):
            if not isinstance(it, dict):
                raise SystemExit(f"events[{i}] must be {{when, label}}")
            ev.append({"when": _text(it.get("when"), f"events[{i}].when", 14),
                       "label": _text(it.get("label"), f"events[{i}].label", longest)})
        out["events"] = ev
    elif kind == "steps_card":
        out["steps"] = [_text(s, f"steps[{i}]", longest) for i, s in enumerate(items)]
        out["numbered"] = bool(inp.get("numbered", True))
    elif kind == "flow_card":
        out["nodes"] = [_text(s, f"nodes[{i}]", longest) for i, s in enumerate(items)]
        links = inp.get("links") or [""] * (len(items) - 1)
        if not isinstance(links, list) or len(links) != len(items) - 1:
            raise SystemExit(f"links must be a list of {len(items) - 1} (one per arrow, \"\" for none)")
        out["links"] = [_text(s, f"links[{i}]", 18) if str(s).strip() else "" for i, s in enumerate(links)]
        out["loop"] = bool(inp.get("loop", False))
        if out["loop"] and len(items) < 3:
            raise SystemExit("a loop needs at least 3 nodes (with 2 it reads as a back-and-forth arrow)")
    if hl is not None and not (isinstance(hl, int) and 0 <= hl < len(items)):
        raise SystemExit(f"highlight must be an item index 0-{len(items) - 1} (or a compare label), got {hl!r}")
    out["highlight"] = -1 if hl is None else hl
    out["at"] = _times(inp.get("at"), len(items), dur, fade)
    return out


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
    dur = float(inp.get("duration", min(DEFAULT_DURATION[kind], g["max_on_screen_s"])))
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
    data = diagram_data(kind, inp, dur, g["fade_s"]) if kind in DIAGRAMS else None  # refuse before copying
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
    elif kind in DIAGRAMS:
        # content height that keeps clear of the top UI zone and of the captions drawn over the card
        max_h = 2 * min(cy - sz["top"], st["captions"]["cy"] - 110 - cy) - 40
        if max_h < 400:
            raise SystemExit(f"cy {cy} leaves only {max_h} px between the top safe zone and the captions")
        var.update(data=json.dumps(data), title=data["title"], source=str(inp.get("source", "")), max_h=max_h,
                   w_title=stylelib.weight_num(wt["title"]), w_label=stylelib.weight_num(wt["tag_role"]),
                   w_body=stylelib.weight_num(wt["caption"]))
        inp = dict(inp, at=data["at"])  # the receipt records when each item actually appears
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
