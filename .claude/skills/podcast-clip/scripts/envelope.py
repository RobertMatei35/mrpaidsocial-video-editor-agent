#!/usr/bin/env python3
"""Loudness envelope (dB, 20 ms hops) around segment times, for picking cut points in a gap.
usage: python envelope.py <project-dir> <clipNN> t0 t1 [t0 t1 ...]   (prints the quietest point per window)"""
import sys, wave
from pathlib import Path
import numpy as np
w = wave.open(str(Path(sys.argv[1]).resolve() / sys.argv[2] / "audio16.wav")); sr = w.getframerate()
a = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768
v = [float(x) for x in sys.argv[3:]]
for t0, t1 in zip(v[::2], v[1::2]):
    hop = int(sr * 0.02); s0 = int(t0 * sr)
    db = [20 * np.log10(np.sqrt(np.mean(a[i:i + hop] ** 2)) + 1e-9) for i in range(s0, int(t1 * sr), hop)]
    line = " ".join(f"{t0 + k * 0.02:.2f}:{d:.0f}" for k, d in enumerate(db))
    print(f"[{t0}-{t1}] min {min(db):.0f}dB at {t0 + 0.02 * int(np.argmin(db)):.2f}\n  {line}")
