---
name: clip-selection
description: >-
  Pick which moments of a long podcast or interview episode become short-form clips, BEFORE any
  clip is planned or cut: map the whole episode, generate 20+ candidates (single spans, spans
  with internal cuts, or 2-3 far-apart spans joined in the speaker's order), reject those that
  fail the hard gates (no stake for a stranger, needs the episode, no payoff, cut changes the
  meaning), score the rest on a weighted rubric (value, relatability, hook, standalone, payoff,
  clean condensing), and hand the reviewer a ranked top 10 with verbatim hook and payoff lines
  and three hook titles each. Use for "find the best clips in this episode", "which moments
  should we cut", "shortlist this podcast", "pick moments", "what's clippable here", or before
  podcast-clip's planning on any new episode. Not for cutting or rendering a chosen moment
  (podcast-clip) or for splitting a recording of separate takes (hook-splitter).
---

# clip-selection: episode → ranked moments

Runs once per episode, before podcast-clip plans any clip. The output is `candidates.json`
(machine-readable, the source of truth) and `moments.md` (rendered from it) in the project
folder. The judging is yours, by the rubric; `scripts/check.py` checks the mechanics and ranks.

**Read [references/rubric.md](references/rubric.md) before judging anything.** The schema is in
[references/candidates-schema.md](references/candidates-schema.md).

## Process

1. **Words and transcript.** Get the episode's caption words as podcast-clip does
   (`yt-dlp --skip-download --write-auto-subs --sub-langs en-orig --sub-format json3 <url>`, then
   podcast-clip's `yt_words.py` → `source/auto-words.json`). Then
   `python scripts/transcript.py source/auto-words.json source/transcript.txt`.
2. **Map the episode.** Read the whole transcript. In `candidates.json` write `map` (topics and
   stories with their spans, including threads that come back later) and `skipped` (intro
   teaser, ad reads, subscribe asks). No candidate keeps a word from a `skipped` part: the
   checker refuses it.
3. **Generate broadly, judge later.** Write at least `min_candidates` (20) candidates before
   scoring any. A candidate is one span, one span with internal cuts, or 2-3 spans from anywhere
   in the episode joined in the speaker's order. Do not drop a strong story because it is long
   or needs heavy cuts: condense it (rubric, "Long is not a penalty").
4. **Fill each candidate:** spans and cuts (episode seconds), value types, who relates, the hook
   line and payoff line copied **verbatim** from the transcript (the hook inside the spans: it
   becomes the cold open; see "The cold open" below; not the body's first line, which would then play twice in a row; the checker warns), an alternate cold open from the same clip (`hook_alt`), one line on why the cold open hooks (`hook_why`), the meaning check, the four gates with reasons, and, for those that
   pass, the six scores with a one-line reason each.
5. **Check and rank:** `python scripts/check.py <project>/candidates.json`. Fix every error
   (a line not verbatim, a span or cut edge mid-clause, a missing reason). It prints the ranking
   and each candidate's estimated finished length.
6. **Titles.** For the top `top_n` (10), write three hook title options each, following
   podcast-clip's rule: the bold idea the clip argues, with its stakes; it may paraphrase but
   must stay a claim the speaker makes or clearly implies. No dashes.
7. **Write:** `python scripts/check.py <project>/candidates.json --write` ranks and renders
   `moments.md`. It refuses to overwrite a hand-written `moments.md`.
8. **Already clipped** (optional; YouTube search, no download, no key, ~25 s per candidate):
   give each top candidate `search_terms` (1-3 words naming the moment as a clip channel would
   title it: "thank you note", "Costa Rica", not "luck"), set `episode.guest` and `aired`, then
   `python scripts/already_clipped.py <project>/candidates.json --top 5` and re-run `--write`.
   Read the hits it stores: a title match can be a whole-episode summary or another moment. The
   count is shown, never scored. If the network refuses, skip the step and say so.
9. **Show the reviewer** the ranked table (rank, score, value type, length, cold open, payoff
   line, why a stranger cares, already clipped) and the rejected list with reasons. For every
   moment, show its **proposed cold open**: the exact quote, a link that plays it in the episode
   (`moments.md` builds it: the episode URL at 1 s before the line), its length and why it hooks,
   plus the alternate. The reviewer picks a title per moment and **approves the cold open, takes
   the alternate, or names another line from the clip**; never choose either for them. Record
   the title as `pick` (1-3); for the cold open, put the chosen line in `hook_line` (verbatim,
   re-checked) and set `hook_ok: true`; re-run `--write`. **A clip is not planned or rendered
   until its title is picked and its cold open approved** (reviewer rule 2026-12-13). This holds
   on a run asked to go end to end without stopping: ask for these two answers together, once,
   unless the reviewer explicitly waives them.

Then podcast-clip plans each picked moment: `range`, `cuts` and `hook` come from the candidate
(convert episode seconds to segment seconds with the fitted offset). A candidate with far-apart
spans needs each join hidden under a cutaway or B-roll insert.

## The first second

Most viewers leave within 1-3 s, so judge the first five words of every opening before the whole line. For each top
candidate, compare the cold open with starting the clip directly on its own first strong line, and recommend
one with the reason; the reviewer chooses (`hook_ok`). Name what frame 1 will show: the subject itself (an
object, amount, date, or drawn scene) beats a neutral talking head. A hypothesis under test: record which opening each
post used (`perf.py add ... --tag opening=cold_open|direct|visual`).

## The cold open

The cold open is the first thing a stranger hears, with no context. It must be a **whole idea
with intrigue**: a claim, a confession, or a question and its answer (the host's question and the
guest's two-word reply and laugh is a fine cold open) that makes the viewer want the next
sentence. Test it alone: could someone who never saw the episode repeat the idea, and do they
want to know more?

- It ends where the thought ends. Never trim a line to fit a length: a cold open that stops on
  "and I was eight," (the next word was "nine") or before the speaker's "yeah, but still..."
  plays half an idea. The checker refuses one that ends mid-sentence or starts mid-clause.
- 3-5 s is the target; up to 8 s when the idea needs every word (the checker warns above 5 s,
  refuses outside 3-8 s). If no whole idea fits, pick another line, not a shorter fragment.
- It must make sense to a general audience: a line that leans on the speaker's world ("in
  racing, if I could win...") without its point loses a stranger; the version that states the
  point ("first was everything, in order to be accepted") keeps them.

**Rank a cold open or first line higher when it is one of these** (a guess until posted results agree):

- a host question the guest answers at once: the question 3 s or shorter, the answer starting within 0.3 s after it, so
  a second voice arrives early. It must be the real answer to that question, never one from another place;
- a warning or a command;
- a claim that sounds wrong but is true;
- a number with a consequence.

The first line makes sense with no context: no "yeah", "so", "for example", or a pronoun nobody can place. The spoken
line is the audio hook: an added sound never rescues a weak one. Record which it was as `hook_type` in the post kit.

## Rules

- The checker measures the cold open on the platform captions, which can run up to ~0.5 s off
  the audio. podcast-clip measures the plan's `hook` on the segment's own audio; that number decides.
  A line that only starts cleanly a word earlier (a restart such as "Their parents were saying...
  Their parents, a grown man...") can open the plan's hook at the clean start.

- The value has to be in the body. If only the title turns a story into a lesson, the
  candidate scores low (rubric, "The title test").
- Every quoted line is verbatim. The checker string-matches it against the kept words.
- Cuts remove whole clauses. Never join words into a sentence the speaker did not say.
- Over-length is scored down, not rejected (rubric, `length`).
- When the reviewer judges picks good or bad, add an anonymised example to the rubric's
  "Calibrated examples" (the shape of the moment and why, never a show, guest or client name).
