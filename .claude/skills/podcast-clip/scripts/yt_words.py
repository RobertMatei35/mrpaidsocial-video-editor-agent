#!/usr/bin/env python3
"""YouTube auto-caption words (.json3) -> a flat word list [{"t": episode seconds, "w": word}].
usage: python yt_words.py <episode.en-orig.json3> <project-dir>/source/auto-words.json
Get the .json3 with: yt-dlp --skip-download --write-auto-subs --sub-langs en-orig --sub-format json3 <url>
Each word's time is its event start + its own offset (the platform's word onsets).
Sound tags ([laughter], [music], [snorts]) are dropped: they are not speech, and as words they
became caption text and punch-in targets."""
import json, re, sys

j = json.load(open(sys.argv[1], encoding="utf-8"))
out = []
for e in j.get("events", []):
    for s in e.get("segs") or []:
        w = re.sub(r"\s+", " ", re.sub(r"\[[^\]]*\]", "", s.get("utf8", ""))).strip()
        if w:
            out.append({"t": round((e["tStartMs"] + s.get("tOffsetMs", 0)) / 1000, 3), "w": w})
with open(sys.argv[2], "w", encoding="utf-8") as f:
    json.dump(out, f)
print(f"{len(out)} words -> {sys.argv[2]}")
