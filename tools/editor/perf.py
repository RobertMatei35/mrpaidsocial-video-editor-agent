#!/usr/bin/env python3
"""Results of posted clips: record what each one did, compare groups. Standard library only.

  perf.py add FILE --id ID --views N [--posted 2026-01-31T18:00] [--title T] [--topic T] [--style S]
          [--length-s N] [--avg-watch-s N] [--finished-pct N] [--fyp-pct N] [--top-country CC]
          [--likes N] [--shares N] [--saves N] [--tag name=value ...] [--platform tiktok] [--date YYYY-MM-DD]
  perf.py report FILE [--by style|topic|<tag>]

FILE is personal data: keep it with the media (e.g. outputs/channel-performance.json), never in git.
`add` on a known id updates its facts and appends a dated reading, so growth is kept. Leave out what you
do not know; a missing number stays missing and is never counted as 0.
`report` compares medians and refuses to name a winner while a group has fewer than 5 clips."""
import argparse
from datetime import date
import json
import os
from pathlib import Path
from statistics import median
import sys

FACTS = ("platform", "posted", "title", "topic", "style", "length_s")
METRICS = ("views", "avg_watch_s", "finished_pct", "fyp_pct", "top_country", "likes", "shares", "saves")
MIN_GROUP = 5


def load(path):
    p = Path(path)
    if not p.exists():
        return {"version": 1, "clips": {}}
    doc = json.loads(p.read_text(encoding="utf-8"))
    if doc.get("version") != 1 or not isinstance(doc.get("clips"), dict):
        raise ValueError(f"{path} is not a results file")
    return doc


def save(path, doc):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, p)


def add(doc, clip_id, facts, metrics, tags=None, day=None):
    clip = doc["clips"].setdefault(str(clip_id), {"tags": {}, "readings": []})
    clip.update({k: v for k, v in facts.items() if v is not None})
    clip["tags"].update(tags or {})
    day = day or date.today().isoformat()
    reading = {"date": day, **{k: v for k, v in metrics.items() if v is not None}}
    same = next((r for r in clip["readings"] if r["date"] == day), None)
    if same:
        same.update(reading)
    else:
        clip["readings"].append(reading)
        clip["readings"].sort(key=lambda r: r["date"])
    return clip


def latest(clip, key):
    return next((r[key] for r in reversed(clip["readings"]) if r.get(key) is not None), None)


def groups(doc, by):
    out = {}
    for clip in doc["clips"].values():
        views = latest(clip, "views")
        if views is not None:
            key = clip.get(by) if by in FACTS else clip["tags"].get(by)
            out.setdefault(str(key or "(not set)"), []).append((views, clip))
    return out


def report(doc, by="style"):
    clips = list(doc["clips"].values())
    views = [v for v in (latest(c, "views") for c in clips) if v is not None]
    if not views:
        return "no results recorded yet"
    lines = [f"{len(views)} clips, median {median(views):g} views, best {max(views)}, lowest {min(views)}", ""]
    ranked = sorted(groups(doc, by).items(), key=lambda kv: -median(v for v, _ in kv[1]))
    for key, items in ranked:
        n = len(items)
        lines.append(f"{by} {key}: median {median(v for v, _ in items):g} views, {n} clip{'s' if n > 1 else ''}"
                     + ("" if n >= MIN_GROUP else f"  (too few to judge, need {MIN_GROUP})"))
    solid = [kv for kv in ranked if len(kv[1]) >= MIN_GROUP and kv[0] != "(not set)"]
    lines.append("")
    if len(solid) >= 2:
        lines.append(f"Best so far: {solid[0][0]}. Other things changed too, so test it on purpose before making it a rule.")
    else:
        lines.append(f"No comparison yet: two groups with {MIN_GROUP} or more clips are needed.")
    held = [c for c in clips if latest(c, "avg_watch_s") is not None and c.get("length_s")]
    lines.append(f"Watch time known for {len(held)} of {len(clips)} clips"
                 + ("; without it nobody can tell a weak opening from a reach problem." if len(held) < len(clips) else "."))
    if held:
        lines.append(f"Median share watched: {median(100 * latest(c, 'avg_watch_s') / c['length_s'] for c in held):.0f}%")
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("add")
    a.add_argument("file")
    a.add_argument("--id", required=True)
    a.add_argument("--views", type=int, required=True)
    for f in ("platform", "posted", "title", "topic", "style", "top-country"):
        a.add_argument(f"--{f}")
    for f in ("length-s", "avg-watch-s", "finished-pct", "fyp-pct"):
        a.add_argument(f"--{f}", type=float)
    for f in ("likes", "shares", "saves"):
        a.add_argument(f"--{f}", type=int)
    a.add_argument("--tag", action="append", default=[])
    a.add_argument("--date")
    r = sub.add_parser("report")
    r.add_argument("file")
    r.add_argument("--by", default="style")
    ns = ap.parse_args(argv)
    try:
        doc = load(ns.file)
        if ns.cmd == "report":
            print(report(doc, ns.by))
            return 0
        if any("=" not in t for t in ns.tag):
            raise ValueError("--tag needs name=value")
        if ns.date:
            date.fromisoformat(ns.date)
        clip = add(doc, ns.id, {k: getattr(ns, k) for k in FACTS}, {k: getattr(ns, k) for k in METRICS},
                   dict(t.split("=", 1) for t in ns.tag), ns.date)
        save(ns.file, doc)
        print(f"recorded {ns.id}: {latest(clip, 'views')} views, {len(clip['readings'])} reading(s)")
        return 0
    except (ValueError, OSError) as err:
        print(f"ERROR {err}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
