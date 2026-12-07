#!/usr/bin/env python3
"""Map a vertical (pre-cut) time to the final render's time via the QA manifest's cut events.
usage: outmap.py <project-dir> <clipNN> t [t ...]
       outmap.py <project-dir> <clipNN> --src t [t ...]   final time -> vertical -> source segment"""
import json, sys
from pathlib import Path

clip = Path(sys.argv[1]).resolve() / sys.argv[2]
m = json.loads((clip / "spec.qa-manifest.json").read_text(encoding="utf-8"))
cuts = sorted((e["src"]["start"], e["src"]["end"]) for e in m["events"] if e["kind"] == "cut")


def out(t):
    return t - sum(min(b, t) - a for a, b in cuts if t > a)


def back(o):
    """final-render time -> vertical time"""
    t = o
    for a, b in cuts:
        if t >= a: t += b - a
    return t


if __name__ == "__main__":
    if sys.argv[3] != "--src":
        print(" ".join(f"{out(float(x)):.3f}" for x in sys.argv[3:]), "| total", m["expectedDuration"])
    else:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import build_clip as bc
        _, plan = bc.load_clip(sys.argv[1], sys.argv[2])
        ps, _ = bc.pieces_of(plan)
        for x in sys.argv[4:]:
            v = back(float(x)); p = [p for p in ps if p["offset"] <= v][-1]
            print(f"out {x} -> vertical {v:.2f} -> {p['kind']} src {p['p0'] + v - p['offset']:.2f}")
