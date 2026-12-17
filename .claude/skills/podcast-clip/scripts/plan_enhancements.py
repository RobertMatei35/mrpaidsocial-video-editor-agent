#!/usr/bin/env python3
"""Propose a clip's enhancements (punch-ins, B-roll, graphic cards, diagrams, charts) from its words.

usage: python plan_enhancements.py <project-dir> <clipNN> [--style REF] [--gap S] [--cover F]

Reads <clip>/plan.json and the clip's words (the same timing build_clip.py places things against),
then writes <clip>/enhance.json and prints a table:

- the visual-change timeline the plan already has (source camera cuts, the hook join, name tags,
  plan overlays and inserts, the style's automatic punch-ins) and every stretch longer than the gap
  (style planner.gap_s, default 5 s; --gap overrides) with nothing changing on screen;
- candidates, each with its time (segment seconds, and output seconds after the plan's cuts but
  before pause removal; a cut never reads as a stretch or counts in the coverage share), the
  words, why it was picked and a source idea: punch-ins (the style's own proposal), B-roll phrases
  with their source routes in the style's order (stock search terms first; capture / web only for a
  named event, product or place; a scene to animate; generated last), number cards (spoken figures),
  quote cards (short self-contained lines), diagrams (timeline: years named close together; compare:
  a comparison in one sentence; steps: ordinal markers; flow: a cause -> effect link) and charts
  (figures with a measurable quantity);
- `recommended`: a set that fills the long stretches first, inside the style's rules (takeovers
  capped by graphics.max_takeovers and spaced by planner.takeover_gap_s, B-roll gaps by
  broll.min_gap_s), preferring the kinds in planner.prefer; then, while the recommended B-roll and
  graphics cover less than planner.target_cover of the clip (--cover overrides), it adds more.

It proposes only. Show the table to the user, wait for their choice, then copy the approved items
into plan.json (punch / inserts / overlays) and make their media (fetch_broll.py, render_scene.py,
render_graphic.py, render_chart.py, broll-capture). Nothing here generates or downloads anything, so
it costs nothing. `--style` plans against another style than the plan's (e.g. podcast@2 for a v1
plan).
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
# spoken patterns a diagram card can draw
YEAR_RE = re.compile(r"^(?:19|20)\d\d(?:s|'s)?$")
DECADES = {"fifties", "sixties", "seventies", "eighties", "nineties"}
COMPARE_WORDS = {"versus", "vs", "compared", "comparison", "unlike", "whereas"}
COMPARE_PAIRS = {("more", "than"), ("less", "than"), ("fewer", "than"), ("better", "than"), ("worse", "than"),
                 ("bigger", "than"), ("smaller", "than"), ("cheaper", "than"), ("higher", "than"), ("lower", "than"),
                 ("faster", "than"), ("slower", "than"), ("rather", "than"), ("instead", "of"), ("difference", "between")}
ORDINALS = {"first", "firstly", "second", "secondly", "third", "thirdly", "fourth", "fifth", "finally", "lastly"}
CAUSE_PAIRS = {("leads", "to"), ("lead", "to"), ("led", "to"), ("results", "in"), ("resulted", "in"),
               ("which", "means"), ("that", "means")}
CAUSE_WORDS = {"causes", "caused", "drives", "drove", "triggers", "triggered", "fuels", "fueled", "fuelled", "therefore"}
LOOP_WORDS = {"cycle", "spiral", "loop", "vicious", "snowball", "snowballs", "flywheel", "feeds"}
DIAGRAMS = ("compare_card", "timeline_card", "steps_card", "flow_card")
TAKE = ("number_card", "quote_card", "chart") + DIAGRAMS
DIAGRAM_S = {"compare_card": 4.0, "timeline_card": 5.0, "steps_card": 4.5, "flow_card": 4.5}


def low(w):
    return re.sub(r"[^a-z0-9']", "", w.lower())


def diagram_candidates(said, max_on=4.5, fade=0.15):
    """Spoken patterns a diagram card can draw, from the clip's words [(t, word)] (segment seconds):
    timeline (2+ different years or decades within 25 s), compare (a comparison inside one sentence;
    bars when it holds 2+ figures), steps (2+ different ordinal markers within 40 s), flow (a cause ->
    effect link inside one sentence; a cycle word suggests a loop). Returns
    [(kind, t, text, why, proposal, score)]. Labels in the proposals are placeholders with the words
    that follow each marker: write the card's short text from them, never paste the sentence."""
    toks = [(t, w, low(w)) for t, w in said]
    out = []

    def after(i, n=5):
        ws = [w.strip(".,!?;:") for _, w, k in toks[i + 1:i + 1 + 2 * n] if k and k not in FUNCTION]
        return " ".join(ws[:n])

    def timing(ts):
        dur = min(max_on, round(ts[-1] - ts[0] + 1.8, 1))
        return dur, [round(min(fade + 0.1 + x - ts[0], dur - 0.8), 2) for x in ts]

    def runs(marks, within):
        groups, cur = [], []
        for m in marks:
            if cur and m[1] - cur[-1][1] > within:
                groups.append(cur); cur = []
            if all(m[2] != c[2] for c in cur):  # a word said twice counts once
                cur.append(m)
        return groups + ([cur] if cur else [])

    years = [(i, t, k) for i, (t, w, k) in enumerate(toks) if YEAR_RE.match(k) or k in DECADES]
    for g in runs(years, 25.0):
        if len(g) < 2:
            continue
        g = g[:5]
        dur, at = timing([m[1] for m in g])
        out.append(("timeline_card", g[0][1], " / ".join(toks[m[0]][1].strip(".,!?") + " " + after(m[0], 4) for m in g),
                    f"{len(g)} dates named within {g[-1][1] - g[0][1]:.0f} s",
                    {"events": [{"when": toks[m[0]][1].strip(".,!?"), "label": f"<3-5 words: {after(m[0])}>"} for m in g],
                     "at": at, "duration": dur, "word": toks[g[0][0]][1].strip(".,!?"), "near": round(g[0][1], 2)},
                    1.6 + 0.2 * (len(g) - 2)))
    marks = [(i, t, k) for i, (t, w, k) in enumerate(toks) if k in ORDINALS]
    for g in runs(marks, 40.0):
        if len(g) < 2:
            continue
        g = g[:5]
        dur, at = timing([m[1] for m in g])
        out.append(("steps_card", g[0][1], " / ".join(toks[m[0]][1] + " " + after(m[0], 4) for m in g),
                    "ordinal markers: " + ", ".join(m[2] for m in g),
                    {"steps": [f"<3-6 words: {after(m[0])}>" for m in g], "at": at, "duration": dur,
                     "word": toks[g[0][0]][1].strip(".,!?"), "near": round(g[0][1], 2)}, 1.5))
    for sent in sentences(said):
        ks = [low(w) for _, w in sent]
        text = " ".join(w for _, w in sent)
        pairs = set(zip(ks, ks[1:]))
        cmp_hit = sorted(" ".join(p) for p in pairs & COMPARE_PAIRS) + sorted(set(ks) & COMPARE_WORDS)
        if cmp_hit:
            nums = [number_value(w) for _, w in sent if number_value(w) is not None]
            items = [{"label": "<A>", "value": nums[0]}, {"label": "<B>", "value": nums[1]}] if len(nums) >= 2 \
                else [{"label": "<A>"}, {"label": "<B>"}]
            out.append(("compare_card", sent[0][0], text, "comparison: " + ", ".join(cmp_hit),
                        {"items": items, "word": sent[0][1].strip(".,!?"), "near": round(sent[0][0], 2)},
                        1.4 + (0.3 if len(nums) >= 2 else 0.0)))
        cause_hit = sorted(" ".join(p) for p in pairs & CAUSE_PAIRS) + sorted(set(ks) & CAUSE_WORDS)
        if cause_hit or sum(k in ("because", "so") for k in ks) >= 2:
            loop = bool(set(ks) & LOOP_WORDS)
            nodes = ["<cause>", "<effect>"] + (["<what it feeds back into>"] if loop else [])
            out.append(("flow_card", sent[0][0], text, "cause -> effect: " + (", ".join(cause_hit) or "because / so")
                        + (" (a cycle word: loop)" if loop else ""),
                        {"nodes": nodes, "links": [""] * (len(nodes) - 1), "loop": loop,
                         "word": sent[0][1].strip(".,!?"), "near": round(sent[0][0], 2)},
                        1.3 + (0.2 if cause_hit else 0.0) + (0.2 if loop else 0.0)))
    return out


def broll_routes(phrase, proper, sources):
    """Where a B-roll phrase's footage could come from, best first, among the style's allowed sources.
    Stock comes first (decided 2026-12-13); a named event, product or place may justify a capture or the
    web exception, which stock cannot show."""
    order = (["capture", "web", "stock", "scene"] if proper else ["stock", "scene", "capture", "generated"]) + ["episode"]
    idea = {"stock": f"stock: fetch_broll.py stock \"{phrase}\"",
            "scene": f"scene: animate \"{phrase}\" (render_scene.py)",
            "capture": f"capture: the official page or headline for \"{phrase}\"",
            "web": f"web (exception): footage of \"{phrase}\" itself, only if stock cannot show it",
            "generated": f"generated: an AI clip of \"{phrase}\" (quote the cost first)",
            "episode": "episode: a cutaway / the other person listening"}
    routes = [r for r in order if r in sources]
    return routes, "; ".join(idea[r] for r in routes[:3])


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


def cut_map(pieces):
    """The vertical still holds what the plan cuts (the finish removes it with the pauses), so a cut
    must not read as a long stretch without a change, nor count in the coverage share. Returns the
    cut windows in vertical seconds, squeeze(v) (vertical s -> output s after the plan's cuts, before
    pause removal) and in_cut(v)."""
    removed = sorted((p["offset"] + max(c0, p["p0"]) - p["p0"], p["offset"] + c1 - p["p0"])
                     for p in pieces for c0, c1 in p["cuts"] if c1 > p["p0"])
    def squeeze(v):
        return v - sum(max(0.0, min(v, r1) - r0) for r0, r1 in removed)
    def in_cut(v):
        return any(r0 < v < r1 for r0, r1 in removed)
    return removed, squeeze, in_cut


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    opts = dict(zip(sys.argv[1:], sys.argv[2:]))
    if len(args) < 2:
        raise SystemExit(__doc__)
    project, clip_name = args[0], args[1]
    clip = Path(project).resolve() / clip_name
    plan = json.loads((clip / "plan.json").read_text(encoding="utf-8"))
    if "--style" in opts:
        plan["style"] = opts["--style"]
    bc.setup(project, plan)
    ST = bc.ST
    PL = ST["planner"]
    gap_s = float(opts.get("--gap", PL["gap_s"]))
    cover_target = float(opts.get("--cover", PL["target_cover"]))
    words = bc.clip_words(clip, plan)
    said = bc.spoken(plan, words)
    pieces, total = bc.pieces_of(plan)
    body = pieces[-1]
    a, b = plan["range"]
    def piece_of(t):
        return body if a - 0.2 <= t <= b + 0.5 else pieces[0]
    removed, squeeze, in_cut = cut_map(pieces)
    def vt(t):
        p = piece_of(t)
        return round(squeeze(p["offset"] + t - p["p0"]), 2)

    # -- the visual-change timeline the plan already has --
    raw = [(0.0, "start")]
    for p in pieces:
        if p["offset"] > 0:
            raw.append((p["offset"], "hook -> body"))
        shots = plan.get("hook_shots", plan["shots"]) if p["kind"] == "hook" else plan["shots"]
        for s in shots:
            if p["foot_start"] < s["start"] < p["foot_end"]:
                raw.append((p["offset"] + s["start"] - p["p0"], "camera cut"))
    raw += [(r0, "plan cut (jump)") for r0, _ in removed]
    for tg in bc.name_tags(clip, plan, pieces, lambda pc, t: pc["offset"] + t - pc["p0"]):
        raw += [(tg["start"], "name tag in"), (tg["start"] + tg["duration"], "name tag out")]
    events = [(round(squeeze(v), 2), k) for v, k in raw if not in_cut(v)]
    total = squeeze(total)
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
    broll_s = min(PL["broll_s"], ST["broll"]["max_len_s"])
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
                    routes, idea = broll_routes(phrase, proper, ST["broll"]["sources"])
                    add("broll", run[0][0], phrase, "proper noun / acronym" if proper else "concrete phrase",
                        {"word": run[0][1], "near": round(run[0][0], 2), "duration": broll_s,
                         "source": routes[0] if routes else "episode"}, idea, 0.8 + sc)
                    cands[-1]["routes"] = routes
                run = []

    # diagrams: timelines, comparisons, steps, cause -> effect
    for kind, t, text, why, proposal, score in diagram_candidates(said, ST["graphics"]["max_on_screen_s"],
                                                                  ST["graphics"]["fade_s"]):
        add(kind, t, text, why, proposal, "drawn from the speaker's words (render_graphic.py " + kind + ")", score)

    # -- recommended: fill the longest stretch, recompute, repeat (inside the style's rules) --
    take_cap = ST["graphics"]["max_takeovers"] if (ST["graphics"]["enabled"] or ST["charts"]["enabled"]) else 0
    gr = ST["graphics"]
    allowed = {"punch": ST["punch_in"]["enabled"], "broll": ST["broll"]["enabled"], "chart": ST["charts"]["enabled"]}
    allowed.update({k: gr["enabled"] and k in gr["kinds"] for k in ("number_card", "quote_card") + DIAGRAMS})
    pi = ST["punch_in"]
    length = {"punch": pi["in_s"] + pi["hold_s"] + pi["out_s"], "broll": broll_s, "chart": ST["charts"]["max_on_screen_s"],
              "number_card": 3.0, "quote_card": 3.0}
    length.update({k: min(s, gr["max_on_screen_s"]) for k, s in DIAGRAM_S.items()})
    for c in cands:  # a diagram proposes its own length (from the spacing of what it draws)
        if c["kind"] in DIAGRAMS and c["proposal"].get("duration"):
            c["len"] = c["proposal"]["duration"]
    clen = lambda c: c.get("len", length[c["kind"]])
    prefer = PL["prefer"]
    pref = lambda c: 0.12 * (len(prefer) - prefer.index(c["kind"])) if c["kind"] in prefer else 0.0
    rec = [c for c in cands if c["kind"] == "punch"]  # the style's own proposal, already in the timeline
    base = sorted({t for t, _ in events} | {round(total, 2)})
    def marks():
        m = set(base)
        for c in rec:
            if c["kind"] != "punch":
                m |= {c["vt"], round(min(total, c["vt"] + clen(c)), 2)}
        return sorted(m)
    def ok(c):
        if not allowed[c["kind"]] or c in rec:
            return False
        span = (c["vt"], c["vt"] + clen(c))
        if any(r["kind"] != "punch" and r["vt"] < span[1] and span[0] < r["vt"] + clen(r) for r in rec):
            return False  # never two elements at once
        if c["kind"] in TAKE:
            n_take = sum(r["kind"] in TAKE for r in rec)
            if n_take >= take_cap or any(r["kind"] in TAKE and abs(r["vt"] - c["vt"]) < PL["takeover_gap_s"] for r in rec):
                return False
        if c["kind"] == "broll" and any(r["kind"] == "broll" and abs(r["vt"] - c["vt"]) < ST["broll"]["min_gap_s"]
                                        + clen(r) for r in rec):
            return False
        return True
    def covered():
        """Share of the clip under a recommended insert or graphic (punch-ins excluded)."""
        spans = sorted((c["vt"], min(total, c["vt"] + clen(c))) for c in rec if c["kind"] != "punch")
        tot, end = 0.0, 0.0
        for a0, a1 in spans:
            tot += max(0.0, a1 - max(a0, end)); end = max(end, a1)
        return tot / total if total else 0.0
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
        rec.append(max(pool, key=lambda c: c["score"] + pref(c) - abs(c["vt"] - mid) / 6))
    # a visual-first style: keep adding the best that fits until the target share is covered
    while covered() < cover_target:
        pool = [c for c in cands if c["kind"] != "punch" and ok(c)]
        if not pool:
            break
        rec.append(max(pool, key=lambda c: c["score"] + pref(c)))
    left = [(t0, t1) for t0, t1 in zip(marks(), marks()[1:]) if t1 - t0 > gap_s]
    share = covered()
    rec = [c["id"] for c in rec]
    for c in cands:
        c["recommended"] = c["id"] in rec
        c["allowed"] = allowed[c["kind"]]

    out = {"clip": clip_name, "style": f"{ST['name']}@{ST['version']}", "total_s": round(total, 2),
           "note": "times: t = segment s (use in plan.json), vt = output s after the plan's cuts, before pause removal",
           "timeline": [{"vt": t, "event": k} for t, k in events],
           "gaps": [{"from": g0, "to": g1, "len": round(g1 - g0, 2)} for g0, g1 in gaps],
           "candidates": cands, "left_after_recommended": [[x, y] for x, y in left],
           "cover": {"target": cover_target, "recommended": round(share, 3)}}
    (clip / "enhance.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    print(f"\n{clip_name}: style {out['style']}, {total:.1f} s after the plan's cuts; {len(events)} visual changes, "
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
    if cover_target > 0:
        print(f"B-roll and graphics cover {share:.0%} of the clip (target {cover_target:.0%})"
              + ("" if share >= cover_target else ": short of the target, nothing else fits the style's spacing rules"))
    off = sorted({c["kind"] for c in cands if not c["allowed"]})
    if off:
        print(f"\n(not listed: {', '.join(off)}; the style has them off)")
    print(f"\nwrote {clip / 'enhance.json'}")


if __name__ == "__main__":
    main()
