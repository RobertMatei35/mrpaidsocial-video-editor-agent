# Clip-selection rubric

How a candidate moment is judged. The gates decide whether it can be a clip at all; the scores
rank what passes. `scripts/check.py` reads the numbers in **Weights** below: edit them there,
nowhere else.

## The test a clip must pass

A stranger who has never heard of the guest scrolls past. The clip has to give them something
in under a minute, and the body has to carry it, not only the title.

**Value: the clip is at least one of these.**

| Type | The viewer gets | Example shape |
|---|---|---|
| `useful` | advice they can apply to their own life this week | "when you negotiate a raise, name the number first, because…" |
| `impressive` | a surprising fact, number or result: "I didn't know that" | "a team turned $5 into $650 by selling the one thing nobody valued" |
| `contrarian` | a common belief challenged, **with the reason** | "saving 3% for retirement is not enough, and here is the arithmetic" |

A story is only the vehicle. A personal anecdote (a relative's papers, a note read at a funeral,
a trip that went wrong) is not value by itself: it counts when the speaker states, inside the
clip, the useful, impressive or contrarian point it proves. Moving or inspiring is not a fourth
type; it can raise relatability, never replace value. A candidate may carry two types: list
both, score the stronger.

**Relatability: the viewer lives this or fears it.** Work, money, career, relationships,
family, health, status, school, ageing, being judged. Or the lesson is said plainly in the clip
so anyone can apply it.

**The title test.** Cover the hook title and watch the body alone. If the lesson only exists
in the title ("ONE THANK YOU NOTE CAN MATTER FOR A LIFETIME" over a story that never says so),
the body does not carry the value: value ≤ 2 and relatability ≤ 2.

**The spark test (reviewer rule, 2026-12-25).** Useful is not enough: the clip must be controversial or spark real
interest. Write one sentence for each candidate: "People will argue about ___" or "People will not believe ___ until
they hear it". If neither can be filled in with something specific, `hook` is at most 2. Shape to look for: "I quit
<famous company>. Here is what the public should know": an insider, a stake, and something withheld until now.

**Controversial, never false.** Check every factual claim in the top picks against independent reports before showing
them, and write the result beside the pick. An opinion is labelled as the speaker's in the caption. When a source
disputes a claim, say so to the reviewer and keep the title inside what is supported.

## Hard gates (fail one = rejected, with the reason)

| Gate | Fails when |
|---|---|
| `stake` | a stranger who has never heard of the guest has nothing at stake: the point matters to the guest, not to the viewer |
| `standalone` | it needs the rest of the episode to be understood (an unexplained "that", "he", "the framework", a term defined earlier) |
| `payoff` | the payoff is not inside the clip, or it ends on a teaser ("and I'll tell you what happened next…") |
| `meaning` | the cut changes what the speaker means, joins words into a sentence they never said, or cuts mid-clause |
| length (computed) | the estimated finished clip is under `length.min_s` |

The `meaning` gate is judged in the original order: write one sentence saying what the speaker
means across the full stretch, then confirm the cut version still says exactly that. Joining
spans from far apart is fine when the second span answers the first in the speaker's own sense
(a setup at minute 20, its payoff at minute 85), never to build a claim they did not make.

## Scores (each 0–5, weighted below)

| Criterion | 5 | 3 | 0–1 |
|---|---|---|---|
| `value` | one sharp useful / impressive / contrarian point, said in the clip, with its reason or number | a real point, but soft or generic ("relationships matter") | anecdote only; the point lives in the title |
| `relatability` | a situation most viewers are in or fear (a boss, debt, a breakup, a parent ageing) | a niche but recognisable group (founders, students) | the guest's own life only |
| `hook` | the cold open is a whole idea a stranger understands alone, with intrigue: a bold claim, a confession or a question and its answer that makes them want the next sentence; it ends where the thought ends (`hook_target_s` 5 s, up to `hook_len_s` 8 s when the idea needs it) | clear and complete, but flat; or longer than it needs | stops mid-thought, needs context, a pronoun with no referent, or a slow build |
| `standalone` | zero context needed; the speaker sets the scene in the first sentence | one small gap a viewer can infer | leans on earlier talk |
| `payoff` | the last line lands the point (a number, a verdict, a reversal) and the clip ends on it | a payoff, then a few seconds of wind-down that can't be cut | weak or trailing ending |
| `condense` | cuts fall at sentence or clause ends and leave a natural flow at the target length | some cuts are tight but clean | only reaches length through choppy or meaning-risky cuts |

**Long is not a penalty.** A strong story told over four minutes, or a setup and payoff an hour
apart, scores on how cleanly it condenses, not on how much was cut. Condense hard: keep the
setup sentence, the turn and the payoff; drop retellings, asides, the host's interjections and
every example after the first. Cuts land between whole clauses.

**Over-length is a penalty.** A clip may run past `length.target_max_s` but loses
`length.penalty_per_step` points for every started `length.step_s` over it.

**5 is rare.** On one episode the top ten all scored 93-100, and posted views did not follow the order. When
most picks score alike, the score ranks nothing. Compare candidates with each other, not with the scale: give a
5 on `hook` or `value` to at most three per episode, then name the three you would post first and why. Prefer a
moment whose title can name something concrete (a phrase people say, a sum, a person, an act) over an
abstract noun (purpose, failure, decisions). This preference is a hypothesis from a small sample; check it
against `tools/editor/perf.py report`.

## Weights

```json
{
  "weights": {"value": 25, "relatability": 20, "hook": 20, "standalone": 15, "payoff": 10, "condense": 10},
  "scale_max": 5,
  "length": {"min_s": 10, "target_max_s": 60, "step_s": 5, "penalty_per_step": 2},
  "hook_max_words": 30,
  "hook_len_s": [3, 8],
  "hook_target_s": 5,
  "min_candidates": 20,
  "top_n": 10
}
```

Total = Σ weight × score / `scale_max`, minus the length penalty (100 = perfect).

## Where candidates hide

Read the whole transcript before judging any. Good candidates come from:

- a number, date or result said out loud ("12 months to 3 days", "$650")
- "most people think… but", "the mistake is…", "nobody talks about…"
- direct advice ("if you're in your 20s, do…", "the one thing I'd tell…")
- a question from the host that the guest answers in one breath
- a story whose point the speaker states plainly at its end
- a thread that comes back later: the setup early, the answer or proof much later
- the host's own story, when it passes the gates (name-tag the host)

## already_clipped

Optional, shown only: how many other channels uploaded the moment since the episode aired,
found by YouTube search on the guest's name plus the moment's `search_terms` (the hook quote is
searched too, but search matches titles far better than speech, so it rarely finds anything).
It does not change the score. The count is a lower bound; read the stored hits before trusting it.

## Calibrated examples

Anonymised verdicts from the reviewer, added as picks are judged.

- **Cold opens (2026-12-13, first new-episode run): all five rejected, the moments kept.** Each
  had been trimmed to fit 3-5 s. A guest saying he still doubts himself stopped before "...yeah,
  but still, there's days where I question"; a childhood story stopped on "and I was eight,";
  a line about the self no one sees stopped before its last word; and "in racing, if I could
  win, I could see a smile on my dad's face" meant nothing to a stranger without the point that
  follows it. Accepted instead: the whole sentence through its end (7 s), the host's question
  "what's the worst advice you ever received?" with the guest's "Give up." and laugh (4 s, the
  reviewer's own pick), and the line that states the point ("first was everything, in order to
  be accepted, in order to fit in"). Lesson: a cold open is scored as an idea a stranger hears
  alone; its length bends to the idea, never the reverse. On the rebuild the 7 s one was judged
  "a bit long, but better than before": a whole idea beats a short fragment, and a shorter whole
  idea beats both.
