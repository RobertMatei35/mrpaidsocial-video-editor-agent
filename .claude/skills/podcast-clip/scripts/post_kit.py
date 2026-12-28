#!/usr/bin/env python3
"""Post text for a clip: TikTok caption + YouTube Shorts title/description, checked before posting.

  post_kit.py inputs <project> clipNN   print what the writer needs (heard transcript, hook title,
                                        payoff, speaker, show, numbers said) and create a skeleton
                                        clipNN/post_kit.json when there is none
  post_kit.py check  <project> clipNN   validate clipNN/post_kit.json (references/post-kit.md § Validator),
                                        fill its computed fields and, when no hard check fails, write the
                                        clip's post-text block into the posting kit (plan.posting)

`check` exits 1 on a hard fail and leaves the posting kit untouched. Stdlib only; ffprobe is optional.
"""
import argparse
import difflib
import json
import re
import subprocess
import sys
from pathlib import Path

CAPTION_API_MAX = 2200      # TikTok Content Posting API, UTF-16 units (the app allows 4000)
CAPTION_VISIBLE = 80        # what the feed shows before "more"
CAPTION_TARGET = 300        # podcast/insight clips; educational clips may run to 500
TITLE_MAX, TITLE_VISIBLE, TITLE_WORDS = 100, 40, 6
SIMILAR = 0.8
BAIT = [r"like for like", r"follow for part ?2", r"comment\b.{0,40}\bto (get|win)\b", r"giveaway",
        r"share to unlock", r"tag \d+ friends"]
WEAK_PROMPTS = [r"\bthoughts\?", r"follow for more"]
BANNED_TAGS = {"#fyp", "#foryou", "#foryoupage", "#viral", "#trending", "#fy", "#xyzbca"}
SENSITIVE = {"news", "elections", "politics", "health", "medicine", "finance", "investing"}
HOOK_TYPES = {"contrarian", "stake", "insider", "question", "warning", "pov"}
STOP = set("a an the of to in on for and or but is are was be it its this that with at by from as why how what "
           "who since about your you my his her their our".split())
NUMWORDS = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve "
                                       "thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split())}
NUMWORDS.update({w: 10 * (i + 2) for i, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split())})
SCALES = {"hundred": 100, "thousand": 1000, "million": 10**6, "billion": 10**9, "trillion": 10**12}
EMOJI = re.compile("[\U0001F000-\U0001FAFF☀-➿⬀-⯿️]")
TAG = re.compile(r"#\w+")


# ---------- text helpers ----------

def norm(s):
    s = s.lower().replace("’", "'").replace("‘", "'")
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s']", " ", s)).strip()


def stem(w):
    w = w.lower().strip("'")
    w = w[:-2] if w.endswith("'s") else w
    return w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w


def content_tokens(s):
    return [stem(t) for t in norm(s).split() if t not in STOP]


def contains_keyword(window, keyword):
    have = {stem(t) for t in norm(window).split()}
    want = content_tokens(keyword)
    return bool(want) and all(t in have for t in want)


def similarity(a, b):
    return difflib.SequenceMatcher(None, norm(a), norm(b)).ratio()


def utf16_len(s):
    return len(s.encode("utf-16-le")) // 2


def numbers_in(text):
    """Every number a text states, as values: digits ("$650", "1,934", "16%") and number words
    ("twenty", "fifteen years", "three hundred")."""
    found = set()
    for m in re.finditer(r"\d[\d,]*(?:\.\d+)?", text):
        v = m.group().replace(",", "")
        found.add(float(v) if "." in v else int(v))
    total = cur = None
    seq = []

    def flush():
        # a lone "one" is a pronoun far more often than a number ("write one to"); not a fact to check
        if (cur is not None or total is not None) and seq != ["one"]:
            found.add((total or 0) + (cur or 0))

    for tok in re.findall(r"[a-z]+", text.lower().replace("-", " ")):
        if tok in NUMWORDS:
            cur = (cur or 0) + NUMWORDS[tok]; seq.append(tok)
        elif tok in SCALES and (cur is not None or total is not None):
            cur = (cur or 1) * SCALES[tok]; seq.append(tok)
            if SCALES[tok] > 100:
                total, cur = (total or 0) + cur, None
        elif tok == "and" and cur is not None:
            continue
        else:
            flush()
            total = cur = None; seq = []
    flush()
    return found


def quotes_in(text):
    return [q.strip() for q in re.findall(r"[\"“]([^\"”]{3,})[\"”]", text)]


def hashtags(text):
    return TAG.findall(text)


def strip_tags(text):
    return TAG.sub(" ", text)


# ---------- project inputs ----------

def load_json(p, default=None):
    p = Path(p)
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else default


def heard_words(clip):
    """The clip's words as the viewer hears them: reel-recut's word list minus the plan cuts."""
    spec = load_json(clip / "spec.json", {})
    words = load_json(clip / spec.get("words", "words-vertical.json"), [])
    cuts = spec.get("manual_cuts", [])
    keep = [w for w in words if not any(a <= w["start"] < b for a, b in cuts)]
    return keep, spec


def episode_info(root):
    for p in sorted((root / "source").glob("*.info.json")):
        return load_json(p, {})
    return {}


def gather(root, clip):
    plan = load_json(clip / "plan.json", {})
    words, spec = heard_words(clip)
    text = " ".join(w["text"].strip() for w in words).strip()
    hook_end = spec.get("banner_until") or 0
    hook_spoken = " ".join(w["text"].strip() for w in words if hook_end and w["start"] < hook_end)
    body = [w for w in words if w["start"] >= hook_end]
    early = " ".join(w["text"].strip() for w in body if body and w["start"] < body[0]["start"] + 5)
    sentences = [s for s in re.split(r"(?<=[.!?])\s+", text) if s.strip()]
    people = plan.get("people", {})
    host = people.get("host", {})
    speaker = people.get("guest") or next((v for k, v in people.items() if k != "host"), {})
    info = episode_info(root)
    show = info.get("channel") or (host.get("org") or [None])[0]
    render = spec.get("output") or str(root / "renders" / f"{plan.get('slug', clip.name)}-{plan.get('version', 'v1')}.mp4")
    duration = None
    try:
        if not Path(render).exists():
            raise FileNotFoundError(render)
        duration = round(float(subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", render],
            capture_output=True, text=True, timeout=30).stdout.strip()), 2)
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return {
        "clip_id": clip.name,
        "render": render,
        "duration_s": duration,
        "style": plan.get("style"),
        "hook_text": " ".join(plan.get("banner", [])),
        "hook_spoken": hook_spoken,
        "first_5s_after_hook": early,
        "payoff": sentences[-1] if sentences else "",
        "speaker": {"name": speaker.get("name"), "role": " ".join(speaker.get("role", [])),
                    "org": " ".join(speaker.get("org", []))},
        "host": host.get("name"),
        "show": show,
        "episode": {"title": info.get("title"), "url": info.get("webpage_url")},
        "numbers_said": sorted(numbers_in(text), key=float),
        "transcript": text,
    }


SKELETON = {
    "niche": "", "educational": False, "hook_type": "", "strict_copy": False,
    "core_claim": "",
    "keywords": {"primary": "", "secondary": [], "variants": []},
    "tiktok": {"caption": ""},
    "youtube": {"title": "", "title_case": "title", "description": ""},
    "verified_outside_clip": {},
}


# ---------- validator ----------

def validate(kit, inp):
    hard, warn = [], []
    tt = kit.get("tiktok", {}); yt = kit.get("youtube", {}); kw = kit.get("keywords", {})
    caption = (tt.get("caption") or "").strip()
    title = (yt.get("title") or "").strip()
    desc = (yt.get("description") or "").strip()
    primary = (kw.get("primary") or "").strip()
    variants = [primary] + [v for v in kw.get("variants", []) if v]
    transcript = inp["transcript"]
    verified = {str(k).lower(): v for k, v in (kit.get("verified_outside_clip") or {}).items()}
    for name, val in (("tiktok.caption", caption), ("youtube.title", title), ("youtube.description", desc),
                      ("keywords.primary", primary), ("core_claim", kit.get("core_claim", ""))):
        if not val.strip():
            hard.append(f"{name} is empty")
    if hard:
        return hard, warn

    # keyword windows
    if not any(contains_keyword(caption[:CAPTION_VISIBLE], v) for v in variants):
        hard.append(f"primary keyword '{primary}' (or a listed variant) is not in the caption's first {CAPTION_VISIBLE} chars")
    if not any(contains_keyword(title[:TITLE_VISIBLE], v) for v in variants):
        hard.append(f"primary keyword '{primary}' (or a listed variant) is not in the title's first {TITLE_VISIBLE} chars")
    if not contains_keyword(transcript, primary):
        warn.append(f"primary keyword '{primary}' is never spoken in the clip: put it on screen or pick a spoken phrase")

    if len(norm(primary).split()) < 2:
        warn.append(f"primary keyword '{primary}' is a single word: use at least two, as a person would type it into search")
    shown = {stem(t) for t in norm(f"{inp['hook_text']} {transcript}").split()}
    if not any(t in shown for t in content_tokens(primary)):
        warn.append(f"no main word of the primary keyword '{primary}' is in the on-screen title or the spoken words: "
                    "only the caption names the topic")

    # facts against the transcript
    said = numbers_in(transcript)
    post = re.sub(r"https?://\S+", " ", "\n".join((caption, title, desc)))  # a link states no facts
    for n in sorted(numbers_in(strip_tags(post)) - said, key=float):
        if str(n).lower() not in verified:
            hard.append(f"the number {n} is not said in the clip (list it in verified_outside_clip with its source if it is true)")
    heard = norm(transcript)
    for q in quotes_in(post):
        if norm(q) not in heard and q.lower() not in verified:
            hard.append(f"quote not in the transcript word for word: \"{q}\"")
    known = norm(" ".join(filter(None, [transcript, inp["speaker"]["name"], inp["speaker"]["role"],
                                         inp["speaker"]["org"], inp["host"], inp["show"],
                                         inp["episode"]["title"] or ""] + list(verified))))
    known_tok = set(known.split()) | {stem(t) for t in known.split()}
    for text in (caption, desc):
        for sent in re.split(r"(?<=[.!?:\n])\s+", strip_tags(text)):
            for tok in re.findall(r"\b[A-Z][\w'’.&-]*", sent)[1:]:
                t = norm(tok).split()
                if t and t[0] not in known_tok and stem(t[0]) not in known_tok and t[0] != "i":
                    warn.append(f"name '{tok}' is not in the transcript or episode metadata: check it")
    if not inp["speaker"]["name"]:
        warn.append("speaker name unknown (plan.people): left out, do not guess")
    if not inp["show"]:
        warn.append("show name unknown (source/*.info.json or plan.people.host.org): left out, do not guess")
    if (kit.get("niche") or "").lower() in SENSITIVE:
        warn.append(f"niche '{kit['niche']}': re-read every claim's wording against the clip")

    # TikTok caption
    tags = hashtags(caption)
    if utf16_len(caption) > CAPTION_API_MAX:
        hard.append(f"caption is {utf16_len(caption)} UTF-16 units; the posting API takes {CAPTION_API_MAX}")
    if len(tags) > 5:
        hard.append(f"caption has {len(tags)} hashtags; TikTok renders 5")
    elif len(tags) < 3:
        warn.append(f"caption has {len(tags)} hashtags; 3-5 recommended")
    lines = [l for l in caption.splitlines() if l.strip()]
    if any(hashtags(l) for l in lines[:-1]):
        warn.append("hashtags belong on the caption's last line")
    hook_line = lines[0] if lines else ""
    if len(hook_line) > CAPTION_VISIBLE:
        warn.append(f"hook line is {len(hook_line)} chars; the feed shows ~{CAPTION_VISIBLE}")
    if hook_line.isupper():
        warn.append("hook line is ALL CAPS: use sentence case")
    emojis = EMOJI.findall(caption)
    if len(emojis) > 1:
        hard.append(f"caption has {len(emojis)} emoji; at most 1")
    elif emojis and primary:
        m = EMOJI.search(caption)
        if not any(contains_keyword(caption[:m.start()], v) for v in variants):
            hard.append("an emoji comes before the primary keyword")
    if similarity(hook_line, inp["hook_text"]) >= SIMILAR:
        hard.append("caption hook line repeats the on-screen hook title: add who / stake / why instead")
    if len(caption) > CAPTION_TARGET and not kit.get("educational"):
        warn.append(f"caption is {len(caption)} chars; {CAPTION_TARGET} is the target for a non-educational clip")
    if inp["speaker"]["name"] and not contains_keyword(caption, inp["speaker"]["name"].split()[-1]):
        warn.append("caption does not name the speaker")

    # YouTube title + description
    if len(title) > TITLE_MAX:
        hard.append(f"title is {len(title)} chars; YouTube takes {TITLE_MAX}")
    if len(title.split()) > TITLE_WORDS:
        hard.append(f"title is {len(title.split())} words; {TITLE_WORDS} at most")
    if len(title) > TITLE_VISIBLE:
        warn.append(f"title is {len(title)} chars; the Shorts feed shows ~{TITLE_VISIBLE}")
    if "#" in title:
        hard.append("hashtag in the title: hashtags go in the description")
    case = yt.get("title_case", "title")
    if case == "upper" and title != title.upper():
        hard.append("title_case is 'upper' but the title is not ALL CAPS")
    if case != "upper" and title.isupper():
        warn.append("title is ALL CAPS but title_case is not 'upper'")
    if similarity(title, inp["hook_text"]) >= SIMILAR:
        hard.append("YouTube title repeats the on-screen hook title: it must add information")
    dtags = hashtags(desc)
    if len(dtags) > 5:
        hard.append(f"description has {len(dtags)} hashtags; 5 at most")
    elif len(dtags) > 3:
        warn.append(f"description has {len(dtags)} hashtags; only the first 3 show above the title")
    first = next((l for l in desc.splitlines() if l.strip()), "")
    if similarity(first, title) >= SIMILAR:
        warn.append("description's first line copies the title")
    for who in (inp["speaker"]["name"], inp["show"]):
        if who and norm(who) not in norm(desc):
            warn.append(f"description does not credit '{who}'")

    # both
    for name, text in (("caption", caption), ("description", desc)):
        low = text.lower()
        for pat in BAIT:
            if re.search(pat, low) and not (pat.startswith("follow") and kit.get("part_2_exists")):
                hard.append(f"engagement bait in the {name}: /{pat}/")
        for pat in WEAK_PROMPTS:
            if re.search(pat, low):
                warn.append(f"weak prompt in the {name} (/{pat}/): ask a real question about the claim or drop it")
        for t in hashtags(text):
            if t.lower() in BANNED_TAGS:
                hard.append(f"banned tag {t} in the {name}: it categorises nothing")
            if t != t.lower():
                warn.append(f"tag {t} should be lowercase")
    if kit.get("strict_copy"):  # the channel's own copy rules: no emoji, no em dash
        for name, text in (("caption", caption), ("title", title), ("description", desc)):
            if EMOJI.search(text):
                hard.append(f"strict_copy: emoji in the {name}")
            if "—" in text:
                hard.append(f"strict_copy: em dash in the {name}")
    if similarity(caption, desc) >= SIMILAR:
        hard.append("TikTok caption and YouTube description are (nearly) the same: write each for its platform")
    if kit.get("hook_type") and kit["hook_type"] not in HOOK_TYPES:
        warn.append(f"hook_type '{kit['hook_type']}' is not one of {sorted(HOOK_TYPES)}")
    return hard, list(dict.fromkeys(warn))


# ---------- posting kit ----------

def write_block(posting, clip_id, kit):
    tag = f"post-text:{clip_id}"
    w = kit["checks"]["warnings"]
    rows = [f"<!-- {tag} (written by post_kit.py from {clip_id}/post_kit.json; edit the json, not this block) -->",
            f"**TikTok caption** (also Instagram Reels; {kit['tiktok']['char_count_utf16']} chars, keyword: "
            f"*{kit['keywords']['primary']}*)", "", "```", kit["tiktok"]["caption"].strip(), "```", "",
            f"**YouTube Shorts title**: `{kit['youtube']['title']}`", "",
            "**YouTube Shorts description**", "", "```", kit["youtube"]["description"].strip(), "```"]
    if w:
        rows += ["", "Warnings (checked, kept):"] + [f"- {x}" for x in w]
    rows.append(f"<!-- /{tag} -->")
    block = "\n".join(rows)
    text = posting.read_text(encoding="utf-8") if posting.exists() else ""
    m = re.search(rf"<!-- {re.escape(tag)} .*?<!-- /{re.escape(tag)} -->", text, re.S)
    if m:
        text = text[:m.start()] + block + text[m.end():]
    else:
        src = re.search(rf"<!-- broll-sources:{re.escape(clip_id)} ", text)
        if src:
            text = text[:src.start()] + block + "\n\n" + text[src.start():]
        else:
            text = text.rstrip("\n") + ("\n\n" if text else "") + block + "\n"
    posting.parent.mkdir(parents=True, exist_ok=True)
    posting.write_text(text, encoding="utf-8")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["inputs", "check"])
    ap.add_argument("project")
    ap.add_argument("clip")
    ap.add_argument("--posting", help="posting kit to write (default: plan.posting, else posting.md)")
    a = ap.parse_args(argv)
    root = Path(a.project).resolve(); clip = root / a.clip
    if not (clip / "plan.json").exists():
        sys.exit(f"no {clip / 'plan.json'}")
    inp = gather(root, clip)
    kit_path = clip / "post_kit.json"
    if a.cmd == "inputs":
        print(json.dumps(inp, indent=1, ensure_ascii=False))
        if not kit_path.exists():
            kit_path.write_text(json.dumps({"clip_id": a.clip, **SKELETON}, indent=1), encoding="utf-8")
            print(f"skeleton -> {kit_path}", file=sys.stderr)
        return 0
    kit = load_json(kit_path)
    if kit is None:
        sys.exit(f"no {kit_path}: run `post_kit.py inputs` first")
    hard, warn = validate(kit, inp)
    cap = (kit.get("tiktok", {}).get("caption") or "").strip()
    kit.setdefault("tiktok", {}).update(hook_line=(cap.splitlines() or [""])[0], hashtags=hashtags(cap),
                                        char_count_utf16=utf16_len(cap))
    kit.setdefault("youtube", {})["hashtags"] = hashtags(kit["youtube"].get("description") or "")
    kit.update(render=inp["render"], duration_s=inp["duration_s"], style=inp["style"],
               checks={"passed": not hard, "hard_fails": hard, "warnings": warn})
    kit_path.write_text(json.dumps(kit, indent=1, ensure_ascii=False), encoding="utf-8")
    for x in hard:
        print(f"FAIL  {x}")
    for x in warn:
        print(f"WARN  {x}")
    if hard:
        print(f"{len(hard)} hard fail(s): fix {kit_path.name} and re-run; posting kit not written")
        return 1
    plan = load_json(clip / "plan.json", {})
    posting = Path(a.posting) if a.posting else root / plan.get("posting", "posting.md")
    write_block(posting, a.clip, kit)
    print(f"PASS ({len(warn)} warning(s)) -> {posting}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
