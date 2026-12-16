#!/usr/bin/env python3
"""Fetch B-roll footage for a clip: stock library search, or one section of a specific web video.

usage:
  python fetch_broll.py stock "<search terms>" --project DIR --id BEAT [--provider pexels|pixabay|both]
                        [--n 6] [--orientation portrait|any] [--min-s 3] [--dry-run]
  python fetch_broll.py web <url> --project DIR --id BEAT --start S --end E --why "<reason>"
  python fetch_broll.py sheet <folder>

stock  Searches the free stock libraries (Pexels videos, Pixabay videos), picks for each hit the
       smallest file that stays sharp when cropped to the 9:16 canvas, downloads the best --n to
       <project>/broll/stock/<BEAT>/<provider>-<id>.mp4 with a receipt next to each
       (<file>.json: page URL, author, licence, query, size, date), and writes sheet.png there: three
       frames per candidate, cropped the way the insert will crop them. LOOK at the sheet, pick one,
       and place it as {"source": "stock", "media": "broll/stock/<BEAT>/<file>.mp4", ...}; the build
       reads credit, licence and URL from the receipt.
       Keys (free): PEXELS_API_KEY (https://www.pexels.com/api/), PIXABAY_API_KEY
       (https://pixabay.com/api/docs/), from the environment or a .env (this folder's, then the pack's).
web    The exception, for footage of the exact event, product or place the speaker names, when stock
       cannot show it. Downloads only START-END (at most 10 s; the style caps the insert at
       broll.web_max_len_s) with yt-dlp, video only, re-encoded to H.264 at
       <project>/broll/web/<BEAT>/web-<BEAT>.mp4, receipt with the title, uploader, URL, date and
       --why (required: what the speaker names that this shows). Borrowed footage is credited in the
       posting kit and kept short.
sheet  Re-makes sheet.png for a folder of candidates.

Costs: none (free API keys; downloads only). Nothing here edits a plan.
"""
import argparse, datetime, json, os, re, shutil, subprocess, sys, tempfile, urllib.parse, urllib.request
from pathlib import Path

SKILL = Path(__file__).resolve().parent
PACK = SKILL.parents[3]
UA = "video-editor-agent/1.0 (+stock b-roll fetch)"
CANVAS = (1080, 1920)
LICENCES = {"pexels": ("Pexels License", "https://www.pexels.com/license/"),
            "pixabay": ("Pixabay Content License", "https://pixabay.com/service/license-summary/")}
WEB_MAX_S = 10.0


# ---------- keys ----------
def env_key(name, dirs=None):
    """A key from the environment, else from the first .env (cwd, then the pack) that sets it non-empty."""
    if os.environ.get(name):
        return os.environ[name]
    for d in dirs or (Path.cwd(), PACK):
        p = Path(d) / ".env"
        if not p.exists():
            continue
        for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
            m = re.match(r"\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)$", line)
            if m and m.group(1) == name:
                val = m.group(2).strip().strip('"').strip("'")
                if val:
                    return val
    return None


# ---------- provider responses -> candidates ----------
def normalize_pexels(resp):
    """Pexels /videos/search JSON -> [{provider, id, page_url, author, author_url, duration, renditions}]."""
    out = []
    for v in resp.get("videos", []):
        rends = [{"url": f["link"], "w": int(f["width"]), "h": int(f["height"]), "fps": f.get("fps")}
                 for f in v.get("video_files", [])
                 if f.get("link") and f.get("width") and f.get("height") and f.get("file_type", "video/mp4") == "video/mp4"]
        user = v.get("user") or {}
        out.append({"provider": "pexels", "id": str(v["id"]), "page_url": v.get("url", ""), "author": user.get("name", ""),
                    "author_url": user.get("url", ""), "duration": float(v.get("duration") or 0), "renditions": rends})
    return out


def normalize_pixabay(resp):
    """Pixabay /api/videos JSON -> the same candidate shape."""
    out = []
    for h in resp.get("hits", []):
        rends = [{"url": r["url"], "w": int(r["width"]), "h": int(r["height"]), "fps": None}
                 for r in (h.get("videos") or {}).values() if r.get("url") and r.get("width") and r.get("height")]
        out.append({"provider": "pixabay", "id": str(h["id"]), "page_url": h.get("pageURL", ""), "author": h.get("user", ""),
                    "author_url": f"https://pixabay.com/users/{h.get('user', '')}-{h.get('user_id', '')}/",
                    "duration": float(h.get("duration") or 0), "renditions": rends})
    return out


def cover_width(w, h, canvas=CANVAS):
    """Source pixels across the canvas width after a cover crop to the canvas aspect (>= canvas w = sharp)."""
    cw, ch = canvas
    return min(w, h * cw / ch)


def pick_rendition(rends, canvas=CANVAS):
    """The smallest rendition that stays sharp after the 9:16 cover crop; else the sharpest there is.
    Returns (rendition, sharp: bool) or (None, False)."""
    if not rends:
        return None, False
    sharp = [r for r in rends if cover_width(r["w"], r["h"], canvas) >= canvas[0]]
    if sharp:
        return min(sharp, key=lambda r: r["w"] * r["h"]), True
    return max(rends, key=lambda r: (cover_width(r["w"], r["h"], canvas), -r["w"] * r["h"])), False


def rank(cands, min_s, canvas=CANVAS):
    """Candidates with their picked rendition, best first: sharp, long enough, portrait, longer."""
    out = []
    for c in cands:
        r, sharp = pick_rendition(c["renditions"], canvas)
        if r is None:
            continue
        out.append(dict(c, pick=r, sharp=sharp, portrait=r["h"] > r["w"]))
    return sorted(out, key=lambda c: (not c["sharp"], c["duration"] < min_s, not c["portrait"], -c["duration"]))


def stock_receipt(c, query, file_name):
    lic, lic_url = LICENCES[c["provider"]]
    name = c["provider"].capitalize()
    return {"source": "stock", "provider": c["provider"], "id": c["id"], "page_url": c["page_url"],
            "source_url": c["page_url"], "file_url": c["pick"]["url"], "file": file_name,
            "author": c["author"], "author_url": c["author_url"],
            "credit": f"{c['author']} / {name}" if c["author"] else name,
            "license": lic, "license_url": lic_url, "query": query, "width": c["pick"]["w"],
            "height": c["pick"]["h"], "duration": c["duration"], "sharp_9x16": c["sharp"],
            "retrieved": datetime.date.today().isoformat()}


# ---------- network ----------
def get_json(url, headers=None):
    req = urllib.request.Request(url, headers={"User-Agent": UA, **(headers or {})})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))


def download(url, dest):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    tmp = dest.with_suffix(".part")
    with urllib.request.urlopen(req, timeout=120) as r, open(tmp, "wb") as f:
        shutil.copyfileobj(r, f)
    tmp.replace(dest)


def search(provider, query, n, orientation, dry):
    if provider == "pexels":
        q = {"query": query, "per_page": min(80, n * 3)}
        if orientation == "portrait":
            q["orientation"] = "portrait"
        url = "https://api.pexels.com/videos/search?" + urllib.parse.urlencode(q)
        if dry:
            print("GET", url, "(Authorization: $PEXELS_API_KEY)"); return []
        key = env_key("PEXELS_API_KEY") or sys.exit("PEXELS_API_KEY is not set (free key: https://www.pexels.com/api/; "
                                                     "put it in .env). Or use --provider pixabay")
        return normalize_pexels(get_json(url, {"Authorization": key}))
    q = {"q": query[:100], "per_page": max(3, min(200, n * 3)), "safesearch": "true"}
    shown = "https://pixabay.com/api/videos/?" + urllib.parse.urlencode(q)
    if dry:
        print("GET", shown, "(&key=$PIXABAY_API_KEY)"); return []
    key = env_key("PIXABAY_API_KEY") or sys.exit("PIXABAY_API_KEY is not set (free key: https://pixabay.com/api/docs/; "
                                                  "put it in .env). Or use --provider pexels")
    return normalize_pixabay(get_json(shown + "&" + urllib.parse.urlencode({"key": key})))


# ---------- contact sheet ----------
def probe_duration(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                       capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except ValueError:
        return 0.0


def make_sheet(folder):
    """sheet.png: one row per clip in the folder, three frames each, cover-cropped to 9:16 like the insert."""
    from PIL import Image, ImageDraw
    clips = sorted(p for p in Path(folder).glob("*.mp4"))
    if not clips:
        return None
    tw, th, pad, label = 180, 320, 12, 34
    sheet = Image.new("RGB", (pad + 3 * (tw + pad), pad + len(clips) * (th + label + pad)), (17, 17, 17))
    draw = ImageDraw.Draw(sheet)
    with tempfile.TemporaryDirectory() as tmp:
        for row, clip in enumerate(clips):
            dur = probe_duration(clip)
            y = pad + row * (th + label + pad)
            rec = Path(str(clip) + ".json")
            meta = json.loads(rec.read_text(encoding="utf-8")) if rec.exists() else {}
            soft = "" if meta.get("sharp_9x16", True) else "  SOFT at 9:16"
            draw.text((pad, y + 6), f"{row + 1}. {clip.name}  {dur:.1f}s{soft}", fill=(255, 212, 0))
            for k, frac in enumerate((0.2, 0.5, 0.8)):
                png = Path(tmp) / f"{row}-{k}.png"
                subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{dur * frac:.2f}", "-i", str(clip), "-frames:v", "1",
                                "-vf", f"scale={tw}:{th}:force_original_aspect_ratio=increase,crop={tw}:{th}", str(png)])
                if png.exists():
                    sheet.paste(Image.open(png).convert("RGB"), (pad + k * (tw + pad), y + label))
    out = Path(folder) / "sheet.png"
    sheet.save(out)
    return out


# ---------- commands ----------
def cmd_stock(a):
    project = Path(a.project).resolve()
    folder = project / "broll" / "stock" / a.id
    providers = ["pexels", "pixabay"] if a.provider == "both" else [a.provider]
    cands = []
    for p in providers:
        cands += search(p, a.query, a.n, a.orientation, a.dry_run)
    if a.dry_run:
        return
    ranked = rank(cands, a.min_s)
    if not ranked:
        raise SystemExit(f"no results for {a.query!r}: try plainer, more visual terms (what the camera would see)")
    folder.mkdir(parents=True, exist_ok=True)
    print(f"| # | file | size | s | sharp 9:16 | author |\n|---|---|---|---|---|---|")
    for i, c in enumerate(ranked[:a.n]):
        name = f"{c['provider']}-{c['id']}.mp4"
        dest = folder / name
        if not dest.exists():
            download(c["pick"]["url"], dest)
        Path(str(dest) + ".json").write_text(json.dumps(stock_receipt(c, a.query, name), indent=1), encoding="utf-8")
        print(f"| {i + 1} | {name} | {c['pick']['w']}x{c['pick']['h']} | {c['duration']:.0f} | "
              f"{'yes' if c['sharp'] else 'SOFT'} | {c['author']} |")
    sheet = make_sheet(folder)
    print(f"\ncontact sheet: {sheet}\nLook at it, pick one, place it as a stock insert; delete the rest when the clip ships.")


def cmd_web(a):
    if not a.why or len(a.why.strip()) < 8:
        raise SystemExit("--why is required: what the speaker names that this footage shows (the web exception)")
    if not 0 <= a.start < a.end:
        raise SystemExit("--start must be before --end")
    if a.end - a.start > WEB_MAX_S:
        raise SystemExit(f"{a.end - a.start:.1f} s requested: a web section is at most {WEB_MAX_S:.0f} s (borrowed footage "
                         "stays short; the style caps the insert at broll.web_max_len_s)")
    ytdlp = shutil.which("yt-dlp") or sys.exit("yt-dlp not found (SETUP.md)")
    info = json.loads(subprocess.run([ytdlp, "-J", "--skip-download", "--no-playlist", a.url],
                                     capture_output=True, text=True, check=True).stdout)
    project = Path(a.project).resolve()
    folder = project / "broll" / "web" / a.id
    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run([ytdlp, "--no-playlist", "-f", "bv*[height<=2160]/b", "--download-sections",
                        f"*{a.start}-{a.end}", "--force-keyframes-at-cuts", "-o", str(Path(tmp) / "section.%(ext)s"),
                        a.url], check=True)
        got = next(Path(tmp).glob("section.*"))
        dest = folder / f"web-{a.id}.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(got), "-map", "0:v:0", "-an", "-c:v", "libx264",
                        "-crf", "16", "-preset", "medium", "-pix_fmt", "yuv420p", "-g", "30", str(dest)], check=True)
    site = info.get("extractor_key") or urllib.parse.urlparse(a.url).netloc
    who = info.get("channel") or info.get("uploader") or site
    receipt = {"source": "web", "provider": site, "page_url": info.get("webpage_url", a.url),
               "source_url": info.get("webpage_url", a.url), "title": info.get("title", ""), "uploader": who,
               "upload_date": info.get("upload_date", ""), "section": [a.start, a.end], "why": a.why.strip(),
               "credit": f"{who} ({site})", "license": info.get("license") or "borrowed footage, credited",
               "file": dest.name, "retrieved": datetime.date.today().isoformat()}
    Path(str(dest) + ".json").write_text(json.dumps(receipt, indent=1), encoding="utf-8")
    sheet = make_sheet(folder)
    print(f"OK: {dest} ({probe_duration(dest):.2f} s) from {receipt['title']!r} by {who}\ncontact sheet: {sheet}")
    print("Place it as {\"source\": \"web\", \"media\": \"" + dest.relative_to(project).as_posix() + "\", \"why\": ...}")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("stock")
    s.add_argument("query"); s.add_argument("--project", required=True); s.add_argument("--id", required=True)
    s.add_argument("--provider", choices=["pexels", "pixabay", "both"], default="both")
    s.add_argument("--n", type=int, default=6)
    s.add_argument("--orientation", choices=["portrait", "any"], default="portrait")
    s.add_argument("--min-s", type=float, default=3.0)
    s.add_argument("--dry-run", action="store_true")
    w = sub.add_parser("web")
    w.add_argument("url"); w.add_argument("--project", required=True); w.add_argument("--id", required=True)
    w.add_argument("--start", type=float, required=True); w.add_argument("--end", type=float, required=True)
    w.add_argument("--why", required=True)
    sh = sub.add_parser("sheet")
    sh.add_argument("folder")
    a = ap.parse_args()
    if a.cmd == "stock":
        if a.provider == "both" and not a.dry_run:
            have = [p for p, k in (("pexels", "PEXELS_API_KEY"), ("pixabay", "PIXABAY_API_KEY")) if env_key(k)]
            if not have:
                raise SystemExit("no stock key set: PEXELS_API_KEY (https://www.pexels.com/api/) and/or PIXABAY_API_KEY "
                                 "(https://pixabay.com/api/docs/), free, in .env")
            if len(have) == 1:
                print(f"note: searching {have[0]} only (the other key is not set)")
            a.provider = "both" if len(have) == 2 else have[0]
        cmd_stock(a)
    elif a.cmd == "web":
        cmd_web(a)
    else:
        print(make_sheet(a.folder) or "no .mp4 in that folder")


if __name__ == "__main__":
    main()
