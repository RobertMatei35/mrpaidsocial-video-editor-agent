#!/usr/bin/env python3
"""Propose a clip's enhancements (punch-ins, B-roll, graphic cards, charts) from its words.

usage: python plan_enhancements.py <project-dir> <clipNN> [--style REF] [--gap S]

Reads <clip>/plan.json and the clip's words (the same timing build_clip.py places things against),
then writes <clip>/enhance.json and prints a table:

- the visual-change timeline the plan already has (source camera cuts, the hook join, name tags,
  plan overlays and inserts, the style's automatic punch-ins) and every stretch longer than --gap
  (default 5 s) with nothing changing on screen;
- candidates, each with its time (segment seconds, and vertical seconds before pause removal), the
  words, why it was picked and a source idea: punch-ins (the style's own proposal), B-roll phrases
  with search terms, number cards (spoken figures), quote cards (short self-contained lines) and
  charts (figures with a measurable quantity);
- `recommended`: a set that fills the long stretches first, inside the style's rules (takeovers
  capped by graphics.max_takeovers, B-roll gaps by broll.min_gap_s).

It proposes only. Show the table to the user, wait for their choice, then copy the approved items
into plan.json (punch / inserts / overlays) and make their media (render_graphic.py,
render_chart.py, broll-capture). Nothing here generates or downloads anything, so it costs nothing.
`--style` plans against another style than the plan's (e.g. podcast@2 for a v1 plan).
"""
import json, re, sys
from pathlib import Path

SKILL = Path(__file__).resolve().parent
sys.path.insert(0, str(SKILL))
import build_clip as bc

# a sentence opening with one of these points back at something said before it: not a quote card
LEANS_BACK = {"that", "this", "these", "those", "it", "its", "it's", "they", "them", "he", "she", "so", "and",
              "but", "because", "which", "then", "there", "now", "not", "also", "or", "yeah", "well"}
FUNCTION = bc.STOPWORDS | {"a", "an", "the", "and", "or", "but", "so", "of", "to", "in", "on", "at", "for", "by",
                           "is", "are", "was", "be", "do", "did", "does", "not", "no", "it", "its", "i", "you",
                           "he", "she", "we", "us", "our", "my", "me", "his", "her", "as", "if", "up", "out",
                           "over", "under", "again", "can", "now", "one", "who", "how", "why", "all", "any",
                           "had", "has", "get", "got", "say", "said", "says", "lot", "kind", "sort", "people",
                           "right", "well", "yeah", "okay", "much", "many", "even", "still", "here", "those",
                           "these", "other", "only", "most", "every", "into", "onto", "off", "didn't", "don't",
                           "doesn't", "isn't", "wasn't", "haven't", "hasn't", "there's", "what's", "let's"}
# common verbs end a B-roll phrase (no part-of-speech tagger here: a phrase is a run of content words)
VERBS = {"goes", "go", "going", "gone", "went", "happen", "happens", "happened", "lose", "loses", "losing", "lost",
         "take", "takes", "taking", "took", "think", "thinks", "means", "mean", "meant", "protect", "protects", "made",
         "make", "makes", "forget", "forgets", "breeds", "breed", "throwing", "throw", "defaulting", "want", "wants",
         "need", "needs", "gets", "getting", "come", "comes", "came", "look", "looks", "seen", "see", "tell", "told",
         "start", "started", "stop", "stopped", "keep", "kept", "give", "gave", "happening", "become", "became"}
MEASURES = {"percent", "rate", "rates", "spread", "spreads", "years", "year", "months", "dollars", "trillion",
            "billion", "million", "debt", "inflation", "growth", "default", "defaults", "unemployment", "gdp",
            "yield", "price", "prices", "double", "doubles", "doubled", "triple", "triples", "tripled"}


def number_value(tok):
    """A spoken figure as a number, or None."""
    t = tok.lower().strip(".,!?;:")
    m = re.fullmatch(r"[$]?(\d+(?:[.,]\d+)?)(%|k|m|bn)?", t)
    if m:
        return float(m.group(1).replace(",", ""))
    words = {"two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
             "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "hundred": 100, "thousand": 1000}
    return words.get(t)


def sentences(said):
    """said [(t, text)] -> [[(t, text), ...]] split at . ? ! endings."""
    out, cur = [], []
    for t, w in said:
        cur.append((t, w))
        if re.search(r"[.?!]$", w):
            out.append(cur); cur = []
    if cur:
        out.append(cur)
    return out


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    opts = dict(zip(sys.argv[1:], sys.argv[2:]))
    if len(args) < 2:
        raise SystemExit(__doc__)
    project, clip_name = args[0], args[1]
    gap_s = float(opts.get("--gap", 5.0))
    clip = Path(project).resolve() / clip_name
    plan = json.loads((clip / "plan.json").read_text(encoding="utf-8"))
    if "--style" in opts:
        plan["style"] = opts["--style"]
    bc.setup(project, plan)
    ST = bc.ST
    words = bc.clip_words(clip, plan)
    said = bc.spoken(plan, words)
    pieces, total = bc.pieces_of(plan)
    body = pieces[-1]
    a, b = plan["range"]
    def piece_of(t):
        return body if a - 0.2 <= t <= b + 0.5 else pieces[0]
    def vt(t):
        p = piece_of(t)
        return round(p["offset"] + t - p["p0"], 2)

    # -- the visual-change timeline the plan already has (vertical seconds) --
    events = [(0.0, "start")]
    for p in pieces:
        if p["offset"] > 0:
            events.append((p["offset"], "hook -> body"))
        shots = plan.get("hook_shots", plan["shots"]) if p["kind"] == "hook" else plan["shots"]
        for s in shots:
            if p["foot_start"] < s["start"] < p["foot_end"]:
                events.append((p["offset"] + s["start"] - p["p0"], "camera cut"))
    for tg in bc.name_tags(clip, plan, pieces, lambda pc, t: pc["offset"] + t - pc["p0"]):
        events += [(tg["start"], "name tag in"), (tg["start"] + tg["duration"], "name tag out")]
    for o in plan.get("overlays", []) + plan.get("inserts", []):
        t = bc.find_word(said, o, "overlay")
        events.append((vt(t), "overlay/insert " + str(o.get("word", t))))
    punches = []
    if ST["punch_in"]["enabled"]:
        punches = bc.punch_plan(clip, plan, words, propose=True)
        events += [(vt(p["t"]), f"punch-in '{p['word']}'") for p in punches]
    events = sorted(set((round(t, 2), k) for t, k in events if 0 <= t <= total))
    ts = sorted({t for t, _ in events} | {round(total, 2)})
    gaps = [(t0, t1) for t0, t1 in zip(ts, ts[1:]) if t1 - t0 > gap_s]

    def in_gap(v):
        return next((i for i, (g0, g1) in enumerate(gaps) if g0 + 0.5 <= v <= g1 - 0.5), None)

    loud = bc.word_loudness(clip, said)
    ref_db = sorted(loud.values())[len(loud) // 2] if loud else 0.0
    emph = bc.emphasis_words(plan)
    cands = []
    def add(kind, t, text, why, proposal, source_idea="", score=0.0):
        cands.append({"id": f"{kind[:2]}{len([c for c in cands if c['kind'] == kind]) + 1}", "kind": kind,
                      "t": round(t, 2), "vt": vt(t), "words": text, "why": why, "proposal": proposal,
                      "source_idea": source_idea, "score": round(score, 2), "gap": in_gap(vt(t))})

    for p in punches:
        add("punch", p["t"], p["word"], p["why"], {"word": p["word"], "near": round(p["t"], 2)},
            "the speaker (zoom)", 1.0)

    sents = sentences(said)
    for sent in sents:
        toks = [(t, w) for t, w in sent]
        clean = [w for _, w in toks]
        # spoken figures -> number cards; with a measured quantity nearby -> chart candidates
        for i, (t, w) in enumerate(toks):
            v = number_value(w)
            if v is None:
                continue
            ctx = " ".join(clean[max(0, i - 5):i + 6])
            after = [x.strip(".,!?").lower() for x in clean[i + 1:i + 5] if bc.norm(x) not in FUNCTION]
            label = " ".join(after[:4])
            add("number_card", t, ctx, "spoken figure", {"value": v, "label": f"<3-6 words: {label}>",
                "word": w.strip(".,!?"), "near": round(t, 2)}, "the speaker's own figure; check it", 1.5 + (bc.norm(w) in emph))
            near = {x.strip(".,!?").lower() for x in clean[max(0, i - 6):i + 7]}
            if near & MEASURES:
                add("chart", t, ctx, "figure with a measurable quantity: " + ", ".join(sorted(near & MEASURES)),
                    {"kind": "line", "title": "<what is measured>", "word": w.strip(".,!?"), "near": round(t, 2)},
                    "an official series for '" + " ".join(sorted(near & MEASURES)) + "' (FRED, BLS, central bank...)",
                    1.2)
        # whole sentences that stand on their own -> quote cards. A fragment ("doubles or triples")
        # or a line that leans on what came before ("That breeds...", "So people's...") tells a
        # viewer nothing on a card; the user still judges whether it informs, argues or inspires.
        n = len([w for w in clean if bc.norm(w)])
        whole = bool(re.search(r"[.?!]$", clean[-1]))
        if 5 <= n <= 20 and whole and bc.norm(clean[0]) not in LEANS_BACK:
            sc = sum(2 for w in clean if bc.norm(w) in emph) + sum(1 for t, _ in toks[-2:] if loud.get(t, -99) > ref_db + 2)
            sc += 0.1 * len({bc.norm(w) for w in clean if bc.norm(w) not in FUNCTION and len(bc.norm(w)) >= 5})
            add("quote_card", toks[0][0], " ".join(clean), "a whole sentence that stands on its own: CHECK it "
                "makes sense read alone and informs, argues or inspires", {"text": " ".join(
                re.sub(r"[.?!,]+$", "", w) for w in clean), "word": clean[0].strip(".,!?"), "near": round(toks[0][0], 2),
                "duration": min(ST["graphics"]["max_on_screen_s"], round(0.25 * n + 0.6, 1))},
                "the speaker's own words", 1.0 + sc)
        # B-roll: proper nouns / acronyms, and runs of 2-3 content words (a showable thing)
        run = []
        for i, (t, w) in enumerate(toks + [(None, ".")]):
            k = bc.norm(w)
            content = (t is not None and k and k not in FUNCTION and k not in VERBS and len(k) >= 4
                       and number_value(w) is None)
            if content:
                run.append((t, w.strip(".,!?")))
            if (not content or re.search(r"[.,?!]$", w)) and run:
                if len(run) >= 2 or (run[0][1][:1].isupper() and i - len(run) > 0) or run[0][1].isupper():
                    phrase = " ".join(x for _, x in run[:3])
                    proper = any(x[:1].isupper() for _, x in run)
                    sc = sum(loud.get(t0, -99) > ref_db for t0, _ in run) * 0.5 + (1.0 if proper else 0.0)
                    add("broll", run[0][0], phrase, "proper noun / acronym" if proper else "concrete phrase",
                        {"word": run[0][1], "near": round(run[0][0], 2), "duration": 2.5},
                        ("capture: a headline or official page for " if proper else "search: ") + f"\"{phrase}\""
                        + "; or episode: a cutaway / the other person listening", 0.8 + sc)
                run = []

    # -- recommended: fill the longest stretch, recompute, repeat (inside the style's rules) --
    take_cap = ST["graphics"]["max_takeovers"] if (ST["graphics"]["enabled"] or ST["charts"]["enabled"]) else 0
    allowed = {"punch": ST["punch_in"]["enabled"], "broll": ST["broll"]["enabled"],
               "number_card": ST["graphics"]["enabled"] and "number_card" in ST["graphics"]["kinds"],
               "quote_card": ST["graphics"]["enabled"] and "quote_card" in ST["graphics"]["kinds"],
               "chart": ST["charts"]["enabled"]}
    pi = ST["punch_in"]
    length = {"punch": pi["in_s"] + pi["hold_s"] + pi["out_s"], "broll": 2.5, "chart": ST["charts"]["max_on_screen_s"],
              "number_card": 3.0, "quote_card": 3.0}
    TAKE = ("number_card", "quote_card", "chart")
    rec = [c for c in cands if c["kind"] == "punch"]  # the style's own proposal, already in the timeline
    base = sorted({t for t, _ in events} | {round(total, 2)})
    def marks():
        m = set(base)
        for c in rec:
            if c["kind"] != "punch":
                m |= {c["vt"], round(min(total, c["vt"] + length[c["kind"]]), 2)}
        return sorted(m)
    def ok(c):
        if not allowed[c["kind"]] or c in rec:
            return False
        span = (c["vt"], c["vt"] + length[c["kind"]])
        if any(r["kind"] != "punch" and r["vt"] < span[1] and span[0] < r["vt"] + length[r["kind"]] for r in rec):
            return False  # never two elements at once
        if c["kind"] in TAKE:
            n_take = sum(r["kind"] in TAKE for r in rec)
            if n_take >= take_cap or any(r["kind"] in TAKE and abs(r["vt"] - c["vt"]) < 8 for r in rec):
                return False
        if c["kind"] == "broll" and any(r["kind"] == "broll" and abs(r["vt"] - c["vt"]) < ST["broll"]["min_gap_s"]
                                        + length["broll"] for r in rec):
            return False
        return True
    dead = set()
    while True:
        m = marks()
        open_gaps = sorted(((t1 - t0, t0, t1) for t0, t1 in zip(m, m[1:]) if t1 - t0 > gap_s and (t0, t1) not in dead),
                           reverse=True)
        if not open_gaps:
            break
        _, g0, g1 = open_gaps[0]
        mid = (g0 + g1) / 2
        pool = [c for c in cands if g0 + 0.8 <= c["vt"] <= g1 - 0.8 and ok(c)]
        if not pool:
            dead.add((g0, g1)); continue
        rec.append(max(pool, key=lambda c: c["score"] - abs(c["vt"] - mid) / 6))
    left = [(t0, t1) for t0, t1 in zip(marks(), marks()[1:]) if t1 - t0 > gap_s]
    rec = [c["id"] for c in rec]
    for c in cands:
        c["recommended"] = c["id"] in rec
        c["allowed"] = allowed[c["kind"]]

    out = {"clip": clip_name, "style": f"{ST['name']}@{ST['version']}", "total_s": round(total, 2),
           "note": "times: t = segment s (use in plan.json), vt = vertical s before pause removal",
           "timeline": [{"vt": t, "event": k} for t, k in events],
           "gaps": [{"from": g0, "to": g1, "len": round(g1 - g0, 2)} for g0, g1 in gaps],
           "candidates": cands, "left_after_recommended": [[x, y] for x, y in left]}
    (clip / "enhance.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    print(f"\n{clip_name}: style {out['style']}, {total:.1f} s vertical; {len(events)} visual changes, "
          f"{len(gaps)} stretches > {gap_s:g} s without one:")
    for g in out["gaps"]:
        print(f"  {g['from']:6.2f} - {g['to']:6.2f}  ({g['len']:.1f} s)")
    print("\n| id | kind | vt (s) | words | why | source idea | rec |\n|---|---|---|---|---|---|---|")
    for c in sorted(cands, key=lambda c: c["vt"]):
        if not c["allowed"]:
            continue
        print(f"| {c['id']} | {c['kind']} | {c['vt']:.1f} | {c['words'][:60]} | {c['why']} | "
              f"{c['source_idea'][:70]} | {'yes' if c['recommended'] else ''} |")
    print(f"\nwith the recommended set: {len(left)} stretch(es) > {gap_s:g} s left"
          + "".join(f"  [{x:.1f}-{y:.1f}]" for x, y in left))
    off = sorted({c["kind"] for c in cands if not c["allowed"]})
    if off:
        print(f"\n(not listed: {', '.join(off)}; the style has them off)")
    print(f"\nwrote {clip / 'enhance.json'}")


if __name__ == "__main__":
    main()
