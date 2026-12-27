#!/usr/bin/env python3
"""How many other channels already posted a candidate moment: a YouTube search, nothing downloaded.

usage: python already_clipped.py <project>/candidates.json [--top 5] [--ids c01,c04] [--n 20]

Needs yt-dlp and network access to YouTube; no key, no cost (about 3 s per search plus about
2 s per matching hit for its upload date). Candidates are the top --top by rank (run
check.py --write first) or the --ids given.

Per candidate it runs two searches of --n results each:
  1. "<episode.guest> <search_terms>": how clip channels title their uploads (this finds them)
  2. the hook line as a quote (search matches titles far better than speech: usually nothing)
A hit counts when its title or description names the guest's last name AND one of the
candidate's search_terms, it is not the episode itself or the episode's channel, and it was
uploaded on or after episode.aired. The count is the number of distinct channels. The matching
hits are stored, so read them: a title match can still be a different moment.

Writes `already_clipped` into each candidate; check.py shows it and does not score it. If the
network refuses, nothing is written and the step is skipped."""
import json, re, subprocess, sys
from datetime import date
from pathlib import Path


def norm(s):
    return re.sub(r"\s+", " ", re.sub(r"[-_‐-―'’\"]", " ", (s or "").lower())).strip()


def term_list(value):
    """search_terms as a list. A plain string is one term: iterating it would search letter by letter."""
    if isinstance(value, str):
        value = [value]
    return [t.strip() for t in value or [] if t and t.strip()]


def search(query, n):
    r = subprocess.run(["yt-dlp", "--flat-playlist", "-J", f"ytsearch{n}:{query}"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
    if r.returncode != 0:
        raise RuntimeError(r.stderr.strip().splitlines()[-1] if r.stderr.strip() else f"yt-dlp exit {r.returncode}")
    return json.loads(r.stdout).get("entries") or []


def uploaded(vid):
    r = subprocess.run(["yt-dlp", "--skip-download", "--print", "%(upload_date)s",
                        f"https://www.youtube.com/watch?v={vid}"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
    d = r.stdout.strip()
    return f"{d[:4]}-{d[4:6]}-{d[6:8]}" if re.fullmatch(r"\d{8}", d) else None


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if not args:
        sys.exit(__doc__)
    opts = dict(zip(sys.argv[1:], sys.argv[2:]))
    path = Path(args[0])
    doc = json.loads(path.read_text(encoding="utf-8"))
    ep = doc.get("episode", {})
    guest, aired = ep.get("guest"), ep.get("aired")
    if not guest:
        sys.exit("episode.guest is needed (the name clip channels put in their titles)")
    m = re.search(r"(?:v=|youtu\.be/|shorts/)([\w-]{11})", ep.get("url", ""))
    ep_id, ep_channel = m.group(1) if m else None, norm(ep.get("channel"))
    last = norm(guest).split()[-1]
    n = int(opts.get("--n", 20))
    cands = doc.get("candidates", [])
    if "--ids" in opts:
        want = opts["--ids"].split(",")
        todo = [c for c in cands if c.get("id") in want]
    else:
        ranked = sorted((c for c in cands if c.get("rank")), key=lambda c: c["rank"])
        if not ranked:
            sys.exit("no ranked candidates: run check.py --write first, or pass --ids")
        todo = ranked[:int(opts.get("--top", 5))]
    if not aired:
        print("warning: episode.aired is not set, so hits of any date count")
    dates = {}
    for c in todo:
        raw_terms = term_list(c.get("search_terms"))
        terms = [norm(t) for t in raw_terms if norm(t)]
        if not terms:
            print(f"{c['id']}: no search_terms, skipped (write 1-3 topic words a clip channel would put in a title)")
            continue
        queries = [f"{guest} {' '.join(raw_terms)}", c["hook_line"]]
        hits, seen = [], set()
        try:
            for q in queries:
                for e in search(q, n):
                    vid = e.get("id")
                    if not vid or vid in seen or vid == ep_id:
                        continue
                    seen.add(vid)
                    text = norm(f"{e.get('title')} {e.get('description')}")
                    if ep_channel and norm(e.get("channel")) == ep_channel:
                        continue
                    if last not in text or not any(t in text for t in terms):
                        continue
                    if vid not in dates:
                        dates[vid] = uploaded(vid)
                    if aired and (dates[vid] is None or dates[vid] < aired):
                        continue
                    hits.append({"id": vid, "title": e.get("title"), "channel": e.get("channel"),
                                 "uploaded": dates[vid], "duration_s": e.get("duration"),
                                 "views": e.get("view_count")})
        except (RuntimeError, subprocess.TimeoutExpired, json.JSONDecodeError) as err:
            print(f"search failed ({err}); nothing written, already_clipped skipped")
            return 1
        channels = sorted({h["channel"] for h in hits if h["channel"]})
        c["already_clipped"] = {"count": len(channels), "channels": channels, "hits": hits, "queries": queries,
                                "since": aired, "searched": date.today().isoformat()}
        print(f"{c['id']}: {len(channels)} channel(s), {len(hits)} hit(s)  {c.get('name', '')}")
        for h in hits:
            print(f"    {h['uploaded']}  {h['duration_s']} s  {h['channel']}: {h['title']}")
    path.write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote already_clipped into {path.name}; re-run check.py --write to show it in moments.md")
    return 0


if __name__ == "__main__":
    sys.exit(main())
