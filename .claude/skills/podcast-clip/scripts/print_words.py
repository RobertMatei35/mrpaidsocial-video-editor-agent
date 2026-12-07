#!/usr/bin/env python3
"""Caption words on a segment's timeline, with silence gaps.
usage: print_words.py <project-dir> <clipNN> t0 t1 [t0 t1 ...]   (segment seconds)"""
import subprocess, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_clip as bc

clip, plan = bc.load_clip(sys.argv[1], sys.argv[2])
yt = bc.load_words(plan)
off, n = bc.fit_offset(clip, yt)
print(f"offset {off:.3f} ({n} matches)")
spans = [(float(sys.argv[i]), float(sys.argv[i + 1])) for i in range(3, len(sys.argv) - 1, 2)]
sil = bc.silences(clip / "audio16.wav", d=0.12)
for t0, t1 in spans:
    print(f"--- {t0}-{t1}")
    events = [(w["t"] - off, w["w"]) for w in yt if t0 <= w["t"] - off <= t1]
    events += [(a, f"   [silence {a:.2f}-{b:.2f}]") for a, b in sil if t0 <= a <= t1]
    for t, w in sorted(events): print(f"{t:7.2f} {w}")
