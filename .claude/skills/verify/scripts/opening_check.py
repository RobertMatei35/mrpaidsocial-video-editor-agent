#!/usr/bin/env python3
"""Can this clip hold a stranger? Measures a finished render; needs only ffmpeg/ffprobe.

usage: python opening_check.py clip.mp4 [more.mp4 ...] [--sheet out.jpg] [--json]

FAIL  first sound later than 0.30 s
FAIL  a silence of 0.30 s or more inside the first 8 s
FAIL  two or more nearly white or nearly black frames inside the first 8 s
FAIL  more than 0.35 s of silence at the end
WARN  length 55-60 s (just under the 1 minute some reward programs require) or over 90 s

Silence is below -35 dB. Exit code 1 when any clip fails, 2 when a file cannot be read."""
import argparse
import json
from pathlib import Path
import re
import subprocess
import sys

OPENING_S, ONSET_S, GAP_S, TAIL_S = 8.0, 0.30, 0.30, 0.35
WHITE, BLACK = 225.0, 20.0  # mean luma, 0-255


def run(args):
    return subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace")


def parse_silences(text, duration):
    """[(start, end)] from silencedetect output; a silence still open at the end closes at `duration`."""
    out, start = [], None
    for kind, value in re.findall(r"silence_(start|end): (-?[\d.]+)", text):
        if kind == "start":
            start = max(0.0, float(value))
        elif start is not None:
            out.append((start, float(value)))
            start = None
    if start is not None:
        out.append((start, duration))
    return out


def judge(duration, silences, luma):
    """[(level, message)] from the measurements. `luma` is [(time, mean luma)] of the opening."""
    out = []
    onset = silences[0][1] if silences and silences[0][0] <= 0.02 else 0.0
    if onset > ONSET_S:
        out.append(("FAIL", f"first sound at {onset:.2f} s (max {ONSET_S:.2f})"))
    for a, b in silences:
        if 0.02 < a < OPENING_S and b < duration - 0.05 and b - a >= GAP_S:
            out.append(("FAIL", f"silent for {b - a:.2f} s at {a:.2f} s"))
    for name, hit in (("white", lambda y: y >= WHITE), ("black", lambda y: y <= BLACK)):
        ts = [t for t, y in luma if t < OPENING_S and hit(y)]
        if len(ts) >= 2:
            out.append(("FAIL", f"{len(ts)} {name} frames between {ts[0]:.2f} and {ts[-1]:.2f} s"))
    if silences and silences[-1][1] >= duration - 0.05 and silences[-1][0] > OPENING_S:
        tail = duration - silences[-1][0]
        if tail > TAIL_S:
            out.append(("FAIL", f"{tail:.2f} s of silence at the end (max {TAIL_S:.2f})"))
    if 55 <= duration < 60:
        out.append(("WARN", f"{duration:.1f} s long: just under 1 minute"))
    elif duration > 90:
        out.append(("WARN", f"{duration:.1f} s long"))
    return out


def measure(path):
    probe = run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)])
    try:
        duration = float(probe.stdout.strip())
    except ValueError:
        raise RuntimeError(f"cannot read {path}: {probe.stderr.strip()[:200] or 'no duration'}")
    snd = run(["ffmpeg", "-nostdin", "-hide_banner", "-nostats", "-i", str(path), "-vn", "-af",
               "silencedetect=noise=-35dB:d=0.25", "-f", "null", "-"])
    pic = run(["ffmpeg", "-nostdin", "-hide_banner", "-nostats", "-t", str(OPENING_S), "-i", str(path), "-an", "-vf",
               "scale=108:-2,signalstats,metadata=print:key=lavfi.signalstats.YAVG:file=-", "-f", "null", "-"])
    if snd.returncode or pic.returncode:
        raise RuntimeError(f"ffmpeg could not measure {path} (does it have both picture and sound?)")
    times = [float(x) for x in re.findall(r"pts_time:([\d.]+)", pic.stdout)]
    luma = [float(x) for x in re.findall(r"YAVG=([\d.]+)", pic.stdout)]
    if not luma:
        raise RuntimeError(f"no frames measured in {path}")
    return duration, parse_silences(snd.stderr, duration), list(zip(times, luma))


def sheet(path, out):
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    r = run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-t", str(OPENING_S), "-i", str(path), "-vf",
             "fps=2,scale=216:-2,tile=8x2", "-frames:v", "1", str(out)])
    if r.returncode:
        raise RuntimeError(f"no sheet: {r.stderr.strip()[:200]}")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("videos", nargs="+")
    ap.add_argument("--sheet", help="write a sheet of the first 8 s (one video only)")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    if a.sheet and len(a.videos) > 1:
        ap.error("--sheet takes one video")
    results, failed = [], False
    try:
        for v in a.videos:
            duration, silences, luma = measure(v)
            found = judge(duration, silences, luma)
            bad = any(level == "FAIL" for level, _ in found)
            failed |= bad
            results.append({"video": v, "duration_s": round(duration, 2), "pass": not bad,
                            "findings": [{"level": l, "message": m} for l, m in found]})
        if a.sheet:
            sheet(a.videos[0], a.sheet)
    except (RuntimeError, OSError) as err:
        print(f"ERROR {err}", file=sys.stderr)
        return 2
    if a.json:
        print(json.dumps(results, indent=1))
    else:
        for r in results:
            print(f"{'PASS' if r['pass'] else 'FAIL'}  {Path(r['video']).name}  {r['duration_s']} s")
            for f in r["findings"]:
                print(f"      {f['level']}: {f['message']}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
