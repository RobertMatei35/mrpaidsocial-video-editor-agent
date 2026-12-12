# candidates.json

One file per episode, at `<project>/candidates.json`. Times are **episode seconds**, matching the
caption word list (`source/auto-words.json`, `{t, w}` per word). `check.py` reads it, adds the
computed fields, ranks it and renders `moments.md`. Edit this file, never `moments.md`.

```json
{
  "episode": {"title": "…", "url": "…", "duration_s": 6545, "aired": "2026-12-07",
              "guest": "First Last", "channel": "The show's channel"},
  "words": "source/auto-words.json",
  "style": "podcast@2",
  "skipped": [{"span": [0, 133], "what": "intro teaser"}],
  "map": [{"topic": "…", "spans": [[1338, 1460], [5390, 5600]], "note": "comes back at 1:29:50"}],
  "candidates": [ { …candidate… } ]
}
```

`guest`, `channel` and `aired` are only needed by `already_clipped.py` (the name clip channels
title uploads with; the episode's own channel is never counted; hits before `aired` are not).

`style` sets the pause shrink, cold-open padding and end hold used in the length estimate
(podcast-clip's `styles/`); without it the style schema defaults apply.

## Candidate

| key | meaning |
|---|---|
| `id` | stable id, `c01`, `c02`, … (never renumbered) |
| `name` | short working name of the moment |
| `spans` | `[[a, b], …]` in the speaker's order: `a` = first word's start, `b` = last word's end. Two or three spans may sit far apart |
| `cuts` | `[[c0, c1], …]` removals inside the spans (words starting in `[c0, c1)` go) |
| `value_types` | one or two of `useful`, `impressive`, `contrarian` |
| `who_relates` | one line: who lives or fears this and why a stranger cares |
| `hook_line` | the cold-open line, **verbatim** from the transcript, inside the spans, 3-5 s spoken (`hook_len_s`) |
| `payoff_line` | the line that lands the point, **verbatim**, inside the spans |
| `meaning_check` | one sentence: what the speaker means in the original order, and that the cut version still says it |
| `gates` | `{stake, standalone, payoff, meaning}`, each `{"pass": true\|false, "why": "…"}` |
| `scores` | `{value, relatability, hook, standalone, payoff, condense}`, each `{"s": 0–5, "why": "…"}` (not needed when a gate fails) |
| `titles` | three hook title options (the bold claim the clip argues), needed for the top `top_n` |
| `pick` | `1`–`3` once the reviewer picks a title, else `null` |
| `boundary_waivers` | `[{"t": seconds, "reason": "…"}]` for a span or cut edge the boundary check flags but that is clean (captions missed the punctuation) |
| `search_terms` | 1-3 words naming the moment as a clip channel would title it (for `already_clipped.py`) |
| `already_clipped` | written by `already_clipped.py`: `{count, channels, hits: [{id, title, channel, uploaded, duration_s, views}], queries, since, searched}`; `count` = distinct other channels |

**Computed by `check.py --write`** (do not hand-edit): `est_length_s` (finished length: body
after pause removal + cold open + its join padding + end hold), `total`, `status`
(`ranked` / `rejected`), `rank`. Measured against five delivered clips, `est_length_s` came
within 3 s of the render (−2.7 to +0.4 s; captions carry word onsets only, so word lengths are
estimated).
