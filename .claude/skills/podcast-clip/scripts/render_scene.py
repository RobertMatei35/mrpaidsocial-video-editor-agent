#!/usr/bin/env python3
"""Render a custom B-roll scene (an animation written for one spoken beat) with HyperFrames.

usage: python render_scene.py <scene-dir> <style> --project DIR [--duration S] [--fps N] [--out PATH]

<scene-dir>  a folder with index.html (a HyperFrames composition written for this beat; start from the
             skill's assets/scenes/starter/, see references/scenes.md), scene.json and any local assets
             it uses (svg, png, fonts). Project-relative or absolute.
             scene.json: {id?, brief (what it shows, one line: goes to the posting kit and the review),
             words (the spoken words it illustrates), duration?, variables? (extra template values)}
<style>      a style ref ("podcast-visual@1") or a .json path; "scene" must be in broll.sources

Writes <project>/scenes/<id>.mp4 (opaque, the canvas size, H.264, no audio) and <id>.mp4.json (the
receipt the build checks for a scene insert: brief, words, style, duration, fps, a hash of the
html, render time). Place it as a B-roll insert:
    {"source": "scene", "media": "scenes/<id>.mp4", "word": "...", "duration": 3.0}
The insert is a full-screen cutaway: the caption bed and captions draw over the scene, so keep its
subject between the top UI zone (safe_top) and the caption bed (caption_top), both passed in.
Free and local: HyperFrames from the pack's tools/hyperframes, telemetry off.
"""
import argparse, hashlib, json, os, re, shutil, subprocess, sys, time
from pathlib import Path

SKILL = Path(__file__).resolve().parent
sys.path.insert(0, str(SKILL))
import style as stylelib
import render_graphic as rg

# a scene renders from its own folder only: a remote asset would make the render depend on the network
REMOTE = re.compile(r"""(?:\b(?:src|href)\s*=\s*["']\s*(?:https?:)?//)|(?:url\(\s*["']?\s*(?:https?:)?//)|(?:@import\s+["']?(?:https?:)?//)""", re.I)


def check_html(html):
    """Reasons a scene's index.html would not render as a HyperFrames scene (empty list = fine)."""
    bad = []
    if not re.search(r'data-composition-id="[^"]+"', html):
        bad.append('no root element with data-composition-id="..."')
    if "__timelines" not in html and "hf-seek" not in html:
        bad.append("no timeline registered on window.__timelines (or an hf-seek listener)")
    for m in REMOTE.finditer(html):
        line = html.count("\n", 0, m.start()) + 1
        bad.append(f"line {line}: a remote asset ({m.group(0).strip()}...): copy it into the scene folder")
    if "—" in re.sub(r"<!--.*?-->", "", html, flags=re.S):
        bad.append("an em dash in the scene (on-screen copy rule)")
    return bad


def scene_vars(st, dur, extra=None):
    """The values every scene gets from the style (brand colors and weights, canvas, the zones to keep
    the subject in), merged under the scene's own variables."""
    wt = st["brand"]["weights"]
    var = {"duration": dur, "accent": stylelib.color(st, "accent"), "text": stylelib.color(st, "text"),
           "muted": stylelib.color(st, "muted"), "dark": stylelib.color(st, "dark"),
           "stroke": stylelib.color(st, "stroke"), "w": st["canvas"]["w"], "h": st["canvas"]["h"],
           "safe_top": st["safe_zone"]["top"], "caption_top": st["captions"]["bed"]["y0"],
           "safe_width": st["safe_zone"]["safe_width"], "uppercase": st["captions"]["uppercase"],
           "w_title": stylelib.weight_num(wt["title"]), "w_label": stylelib.weight_num(wt["tag_role"]),
           "w_body": stylelib.weight_num(wt["caption"])}
    var.update(extra or {})
    return var


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("scene"); ap.add_argument("style")
    ap.add_argument("--project", required=True)
    ap.add_argument("--duration", type=float)
    ap.add_argument("--fps")
    ap.add_argument("--out")
    a = ap.parse_args()
    project = Path(a.project).resolve()
    src = Path(a.scene) if Path(a.scene).is_absolute() else project / a.scene
    if not (src / "index.html").exists():
        raise SystemExit(f"no index.html in {src} (start from the skill's assets/scenes/starter/)")
    try:
        st, warns, _ = stylelib.load(a.style, project)
    except stylelib.StyleError as e:
        raise SystemExit(f"style error: {e}")
    for w in warns:
        print(f"style warning: {w}")
    br = st["broll"]
    if not br["enabled"] or "scene" not in br["sources"]:
        raise SystemExit(f"style {st['name']}@{st['version']} does not allow scene inserts (broll.sources)")
    meta = json.loads((src / "scene.json").read_text(encoding="utf-8")) if (src / "scene.json").exists() else {}
    if not str(meta.get("brief", "")).strip():
        raise SystemExit("scene.json needs a brief: one line saying what the scene shows (posting kit, review)")
    sid = meta.get("id") or src.name
    dur = float(a.duration or meta.get("duration") or min(3.0, br["max_len_s"]))
    if dur > br["max_len_s"] + 1e-6:
        raise SystemExit(f"duration {dur} s is longer than broll.max_len_s = {br['max_len_s']}")
    html = (src / "index.html").read_text(encoding="utf-8")
    bad = check_html(html)
    if bad:
        raise SystemExit("scene refused:\n  " + "\n  ".join(bad))

    work = project / "_work" / "scenes" / sid
    if work.exists():
        shutil.rmtree(work)
    shutil.copytree(src, work)
    html = re.sub(r'data-duration="[^"]*"', f'data-duration="{dur:g}"', html)
    (work / "index.html").write_text(html, encoding="utf-8")
    shutil.copy(rg.gsap_file(), work / "gsap.min.js")
    shutil.copy(stylelib.font_path(st, project), work / "font.ttf")
    (work / "variables.json").write_text(json.dumps(scene_vars(st, dur, meta.get("variables")), indent=1),
                                         encoding="utf-8")
    out = Path(a.out).resolve() if a.out else project / "scenes" / f"{sid}.mp4"
    out.parent.mkdir(parents=True, exist_ok=True)
    fps = a.fps or rg.source_fps(project)
    env = dict(os.environ, HYPERFRAMES_NO_TELEMETRY="1", DO_NOT_TRACK="1", HYPERFRAMES_SKIP_SKILLS="1")
    cmd = [rg.hyperframes_bin(), "render", str(work), "--format", "mp4", "--fps", str(fps), "--sdr",
           "--quality", "delivery", "--variables", str(work / "variables.json"), "-o", str(out)]
    print("render:", " ".join(cmd))
    t0 = time.time()
    subprocess.run(cmd, check=True, cwd=str(work), env=env)  # cwd: keep the CLI away from any .env
    secs = time.time() - t0
    info = rg.probe(out)
    v = next(s for s in info["streams"] if s["codec_type"] == "video")
    if any(s["codec_type"] == "audio" for s in info["streams"]):  # B-roll audio is never used
        tmp = out.with_suffix(".noaudio.mp4")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(out), "-map", "0:v", "-c", "copy", str(tmp)], check=True)
        tmp.replace(out)
    W, H = st["canvas"]["w"], st["canvas"]["h"]
    got = float(info["format"]["duration"])
    if (v["width"], v["height"]) != (W, H) or abs(got - dur) > 1.5 / float(eval(str(fps))):
        print(f"WARNING: rendered {v['width']}x{v['height']} {got:.3f} s, expected {W}x{H} {dur:.3f} s")
    # a scene that rendered blank (a script error, a hidden layer) is one flat colour mid-way through
    mid = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{got / 2:.3f}", "-i", str(out), "-frames:v", "1",
                          "-vf", "scale=108:192,format=gray", "-f", "rawvideo", "-"], capture_output=True).stdout
    if mid and max(mid) - min(mid) < 8:
        print("WARNING: the middle frame is one flat colour: the scene may have rendered blank; look at it")
    receipt = {"scene": sid, "brief": meta["brief"], "words": meta.get("words", ""),
               "style": f"{st['name']}@{st['version']}", "duration": dur, "fps": fps,
               "size": [v["width"], v["height"]], "codec": v["codec_name"],
               "html_sha256": hashlib.sha256((src / "index.html").read_bytes()).hexdigest(),
               "render_s": round(secs, 1)}
    Path(str(out) + ".json").write_text(json.dumps(receipt, indent=1), encoding="utf-8")
    print(f"OK: {out} ({v['codec_name']}, {v['width']}x{v['height']}, {got:.3f} s; rendered in {secs:.1f} s)")


if __name__ == "__main__":
    main()
