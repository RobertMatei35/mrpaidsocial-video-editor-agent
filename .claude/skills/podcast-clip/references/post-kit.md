# Post text: TikTok caption + YouTube Shorts title and description

The text the uploader types for each clip, not the burned-in captions. One `clipNN/post_kit.json`
per clip, checked by `scripts/post_kit.py`, which writes the clip's block into the posting kit.
Research basis and sources: bottom of this file (platform data as of Dec 2026).

## Why the text matters, and what it cannot do

- **Viewer behaviour makes a clip spread, not text.** Both feeds test a clip on a small audience
  and widen it on watch time, completion, rewatches, shares, saves and comments (TikTok) or
  viewed-vs-swiped-away and retention (Shorts). The caption is a medium signal on TikTok, a minor
  one on Shorts.
- **What the text does:** (1) *classification*: caption, hashtags, the spoken words and the
  on-screen text decide who the clip is tested on; vague text means the wrong testers, swipes
  and a dead clip. (2) *search*: TikTok is a search engine for about half of US users, and
  search-matched clips keep getting views for months, while a For You spike fades in ~48 h.
  (3) *comments*: a real question about the claim pulls comments, which weigh more than likes.
- **Penalties:** engagement bait (TikTok: not eligible for For You), a title the clip doesn't
  deliver (YouTube clickbait policy, strictest on news and finance), more than 60 hashtags
  (YouTube then ignores all of them).

**The rule that follows:** one searchable topic phrase, said in the clip, on screen, and early in
the caption and title. Accurate beats clever.

## Workflow (step 8 of the clip workflow, once the render is final)

1. `python scripts/post_kit.py inputs <project> clipNN` prints what the clip says as heard
   (reel-recut's word list minus the plan's `cuts`), the hook title, the spoken hook, the first
   5 s after it, the payoff line, speaker / host / show (from `plan.people` and
   `source/*.info.json`), the render's duration, and every number said. It creates a skeleton
   `clipNN/post_kit.json` the first time.
2. **Core claim.** One sentence: what the speaker claims or reveals, and why a stranger should
   care. It must be something the clip says; read it against the printed transcript.
3. **Primary keyword.** The 2–5 words (never one) a viewer would type into search to find this clip:
   "Google Pentagon AI deal", not "risk". The on-screen title or the speech must name the topic too,
   not only the caption. Prefer a
   phrase spoken in the clip (ideally early) or on screen; concrete topic nouns ("recession
   2008", "how to negotiate salary"), not "mindset", "truth", "crazy". Long-tail beats broad.
   Up to 3 secondary keywords: the speaker's name (people search guests) and a broader topic.
4. Write the TikTok caption, then the YouTube title and description (below), from the same claim
   and keyword. Never the same text on both.
5. `python scripts/post_kit.py check <project> clipNN`. A hard fail exits 1 and writes nothing to
   the posting kit: fix the json and re-run. On a pass it fills the computed fields
   (`hook_line`, `hashtags`, `char_count_utf16`, `checks`) and writes a
   `<!-- post-text:clipNN -->` block into the posting kit (before the clip's sources block). The
   block is the build's: edit the json, not the block. Read every warning; keep one only on
   purpose.
6. **After posting (the user).** In TikTok Studio, open the post and look for "Manage search keywords"
   (some accounts do not have it yet). Block wrong keywords, suggest the primary keyword, and send a
   screenshot with the results. Record the attached keywords with the clip's numbers:
   `python tools/editor/perf.py add outputs/channel-performance.json --id <post id> --views <n> --tag "search_keywords=<a; b>"`.

If the speaker's or show's name is missing or uncertain, leave it out; never guess (the check
warns).

## TikTok caption (also used for Instagram Reels unless the channel says otherwise)

Structure:

```
[hook line with the primary keyword, ≤ 80 chars]
[context: who said it + one detail that adds information]
[optional: one genuine question about the claim]
[3–5 hashtags]
```

- **Length:** the feed shows only the first ~55–100 chars, so the first line is the caption.
  Total 150–300 chars for a podcast clip; up to 500 only for an explicitly educational clip
  (`"educational": true`). Hard limit 2,200 UTF-16 units through the posting API (4,000 in the
  app). Line breaks render only in the mobile app on a truncated caption; don't rely on layout.
- **Hook line:** keyword inside the first ~50 chars, never after a joke, emoji or slogan. Add
  information, don't repeat the on-screen title: the title states the claim, the caption gives
  who / the stake / why it matters. Sentence case; 0–1 emoji, never before the keyword (the
  channel's copy rules may say none). Pick one hook type and record it as `hook_type`:
  - `contrarian`: "{Speaker} says there hasn't been a real recession since 2008"
  - `stake`: "Why {N}% of {group} will {outcome}, per {speaker}"
  - `insider`: "What {role}s know about {topic} that most people don't"
  - `question` (search-shaped): "Is a {topic} coming in 2027? {Speaker} answers"
  - `warning` (a warning or a command the speaker gives): "Don't trust {thing}, says {speaker}"
  - `pov` (entertainment only): "POV: {common experience}"
- The hook may open a question; the clip must answer it. No promised reveal, number or name the
  clip doesn't contain.
- **Question (max 1):** open and about this claim ("Do you think he's right about house
  prices?"). Banned as bait: "like for like", "follow for part 2" with no part 2
  (`"part_2_exists": true` allows it), "comment X to get…", giveaways, "share to unlock",
  invented stakes. "Thoughts?" and "Follow for more" add nothing.

## YouTube Shorts title

- 3–6 words, 20–40 chars (the mobile feed cuts at ~40; hard limit 100). Topic or payoff first,
  primary keyword inside the first 40 chars.
- Case from the channel's choice, recorded as `youtube.title_case`: `"upper"` (ALL CAPS, the
  check enforces it) or `"title"` (default).
- **Adds information to the on-screen hook title, never restates it** (the check fails ≥ 0.8
  similar). Patterns: `{CLAIM AS QUESTION}?`, `{SPEAKER}: {CLAIM}`, `WHY {OUTCOME}`,
  `{NUMBER} {THING} {OUTCOME}`.
- No hashtags in the title (they eat the 40 visible chars; YouTube shows the description's
  first 3 above the title anyway).
- **Clickbait guard:** every word literally supported by the clip. Never BREAKING, "X resigned",
  "it's over" unless the clip says so.

## YouTube Shorts description

2–3 sentences, then a blank line and the hashtags. Only the first ~150 chars show on mobile.

1. Expand the keyword in a natural sentence (not a copy of the title).
2. Credit: speaker + role + show + host ("From {Show} with {Host}."). Present the content as the
   speaker's, never the channel's.
3. Optional: one sentence of context the clip assumes.

No keyword lists, no "tags:" blocks, no pasted 30-tag sets.

**Originality is the edit's job, not the text's.** Since 1 Oct 2026 YouTube gives less reach to
channels that mostly re-upload others' clips with little change, and excludes such Shorts from
revenue sharing. Text can't fix that; commentary, B-roll, graphics and story structure can
(the plan's inserts, cards and charts).

## Hashtags

| | TikTok | YouTube Shorts |
|---|---|---|
| Count | 3–5 (from the 6th on they render as plain text) | 3 (only the first 3 show above the title); 5 max |
| Where | the caption's last line | the description's end, never the title |

Pick in this order: **topic** (the keyword as a tag, `#recession`), **niche** (`#investing`),
**entity** (speaker or show, `#janedoe`), and on TikTok 1–2 more specific ones. Every tag must
describe this clip. No `#fyp #foryou #foryoupage #viral #trending` (they categorise nothing);
`#shorts` only in a free slot. Lowercase, no spaces or punctuation, names spelled right.

## What `check` enforces

**Hard fails** (nothing is written to the posting kit):
- primary keyword (or one of `keywords.variants`, for a deliberate close variant) in the
  caption's first 80 chars and the title's first 40; all its content words, any order
- every number in caption/title/description is said in the clip (digits and number words both
  count: "$5" matches "five dollars"), and every "quoted" passage is in the transcript word for
  word; a true fact from outside the clip goes in `verified_outside_clip` with its source
  (`{"16": "said at 41:10 in the episode"}`)
- caption ≤ 2,200 UTF-16 units and ≤ 5 hashtags; ≤ 1 emoji, none before the keyword
  (`"strict_copy": true` for a channel whose copy rules allow no emoji and no em dash at all)
- title ≤ 100 chars and ≤ 6 words, no hashtag, ALL CAPS when `title_case` is `upper`;
  description ≤ 5 hashtags
- no engagement bait, no banned tags
- caption hook line and YouTube title each < 0.8 similar to the on-screen hook title; caption
  and description < 0.8 similar to each other

**Warnings:** primary keyword of a single word; no main word of it in the on-screen title or the speech;
keyword never spoken; a capitalised name not in the transcript or episode metadata;
speaker or show unknown; a news/politics/health/finance niche (re-read every claim); caption over
300 chars (non-educational); hook line over 80 or title over 40 chars; fewer than 3 caption
hashtags or more than 3 description hashtags; ALL-CAPS hook line; caption without the speaker's
name; description without the speaker or show credit; uppercase tags; weak prompts.

Names, roles and employers are only *warned* about: the check reads them from the metadata, but
a claim about what the speaker meant is yours to read against the transcript.

## post_kit.json

```json
{
  "clip_id": "clip05",
  "niche": "finance",
  "educational": false,
  "hook_type": "contrarian",
  "strict_copy": false,
  "core_claim": "one sentence",
  "keywords": {"primary": "…", "secondary": ["…"], "variants": []},
  "tiktok": {"caption": "full text including hashtags",
             "hook_line": "(computed)", "hashtags": ["(computed)"], "char_count_utf16": 0},
  "youtube": {"title": "…", "title_case": "upper", "description": "… including hashtags",
              "hashtags": ["(computed)"]},
  "verified_outside_clip": {},
  "render": "(computed)", "duration_s": 0, "style": "(computed)",
  "checks": {"passed": true, "hard_fails": [], "warnings": []}
}
```

`hook_type`, keyword, hashtag count and caption length are recorded so they can be compared
against each clip's analytics later.

## Worked example (anonymised)

A bank strategist on a business podcast: no real recession since 2008, so investors got sloppy,
and a recession is "the great reset". On-screen hook title: `A REAL RECESSION IS COMING`.

- Primary keyword `recession since 2008` (spoken); secondary `jane doe`, `investing`.
- TikTok caption (≈ 210 chars):
  ```
  No real recession since 2008? Jane Doe says that is why investors got sloppy.
  Her test: default rates never doubled, not even in 2020.
  Do you think a reset is coming?
  #recession #investing #janedoe #economy
  ```
- YouTube title: `NO RECESSION SINCE 2008?` (24 chars, 4 words, adds the fact behind the title's claim).
- Description:
  ```
  Bank strategist Jane Doe explains why the US hasn't had a real recession since 2008 and why that left investors unprepared for a reset.
  From Example Show with Sam Host.

  #recession #investing #janedoe
  ```

Bad: `This is CRAZY 🤯 #fyp #viral` (no keyword, wasted tags); `RECESSION CONFIRMED: MARKET CRASH
COMING` (the clip doesn't say it); the on-screen title pasted as the caption (adds nothing); a
600-char retelling of the story with the keyword in sentence three (nobody sees past 80 chars).

## Measure, then tune

Effects of text are small and noisy. Per clip, keep `post_kit.json` and, from analytics, TikTok
search-traffic share and 3-s hold, YouTube viewed-vs-swiped and average percentage viewed. After
~20 clips per platform compare hook types and with/without the question, one variable at a time.
TikTok search traffic near 0 % means the keywords are too vague or not spoken.

Tag every new post in `tools/editor/perf.py`: `--tag hook=<hook_type>` and `--tag audio=voice` or `--tag audio=cues` (a
clip with a sound layer). To compare the two, alternate them at similar hours and places, never post one clip twice, and
read average watch time as a share of length and the share still watching at 3 s, not views alone.

## Sources (accessed Dec 2026)

- YouTube spam, deceptive practices & scams policy: https://support.google.com/youtube/answer/2801973
- YouTube egregious clickbait enforcement: https://blog.google/intl/en-in/products/platforms/strengthening-enforcement-against-egregious-clickbait-on-youtube/
- YouTube reused content policy: https://support.google.com/youtube/answer/1311392
- TikTok Community Guidelines on engagement manipulation (For You eligibility): https://www.tiktok.com/community-guidelines/integrity-authenticity/
- Shorts ranking and the Oct 2026 originality update: https://outlierkit.com/resources/youtube-shorts-algorithm/ , https://searchenginejournal.com/youtube-original-shorts-reposted-clips-reach/591774/
- Buffer, 9.5M TikTok posts, hashtag reach lift and the 5-tag cap: https://buffer.com/resources/tiktok-hashtags-data/
- Metricool TikTok study 2026: https://metricool.com/press-release-tiktok-study-2026/
- Practitioner guides: https://blog.hootsuite.com/tiktok-algorithm/ , https://www.toptal.com/creator/post/tiktok-seo , https://vidiq.com/blog/post/youtube-shorts-titles/ , https://fliki.ai/blog/youtube-shorts-hashtags , https://recurpost.com/tiktok-scheduler/tiktok-character-limits-and-hashtags/
