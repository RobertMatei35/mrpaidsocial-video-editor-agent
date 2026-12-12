#!/usr/bin/env python3
"""Caption words -> a readable episode transcript for mapping and picking moments.

usage: python transcript.py <auto-words.json> <out.txt> [--para 20] [--gap 1.0]

Input is podcast-clip's yt_words.py output: [{"t": episode seconds, "w": word}]. Each paragraph
starts with "[h:mm:ss | seconds]". A new paragraph begins at a speaker turn (">>"), after a
silence of 2 s or more, or at the first sentence end once a paragraph is --para seconds long.
Gaps of --gap seconds or more between word starts are marked inline as "(1.4s)", so pauses and
candidate cut points are visible without opening the audio."""
import json, re, sys


def hms(t):
    t = int(t)
    return f"{t // 3600}:{t // 60 % 60:02d}:{t % 60:02d}"


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    opts = dict(zip(sys.argv[1:], sys.argv[2:]))
    if len(args) < 2:
        sys.exit(__doc__)
    para, gap = float(opts.get("--para", 20)), float(opts.get("--gap", 1.0))
    words = json.load(open(args[0], encoding="utf-8"))
    out, cur, start = [], [], None
    for i, w in enumerate(words):
        t, text = w["t"], w["w"]
        prev = words[i - 1] if i else None
        g = t - prev["t"] if prev else 0.0
        new = start is None or text.startswith(">>") or g >= 2.0 or (
            t - start >= para and re.search(r"[.?!][\"')\]]*$", prev["w"]))
        if new and cur:
            out.append(f"[{hms(start)} | {start:.1f}] " + " ".join(cur))
            cur = []
        if new:
            start = t
        elif g >= gap:
            cur.append(f"({g:.1f}s)")
        cur.append(text)
    if cur:
        out.append(f"[{hms(start)} | {start:.1f}] " + " ".join(cur))
    with open(args[1], "w", encoding="utf-8") as f:
        f.write("\n".join(out) + "\n")
    print(f"{len(words)} words, {len(out)} paragraphs -> {args[1]}")


if __name__ == "__main__":
    main()
