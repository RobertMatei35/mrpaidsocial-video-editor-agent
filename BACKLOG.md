# BACKLOG — podcast-clip retention changes

Source: review of a 60 s podcast clip against comparable YouTube Shorts / TikTok clips
(2026-12-06). Full write-up lives outside this repo (Claude Doc "Clip agent review").

## How an agent uses this file

1. Read `CLAUDE.md` and `MASTER_CONTEXT.md` first. Their rules still apply (verify pixels and dB
   on the RENDERED file, new file per version, generic lessons go into skills, no client names).
2. Take the first task whose `status` is `todo` and whose `blocked_by` is empty. One task per session
   unless the user says otherwise.
3. Do the change, then prove every `acceptance` line with a measurement on a rendered MP4
   (ffprobe / ffmpeg ebur128 / silencedetect / extracted frames / whisper words). Paste the numbers
   into the task under `evidence`.
4. Set `status: done` (or `blocked` with a reason), append a dated entry to `SESSION_LOG.md`, and fold
   the process change into the owning skill (`SKILL.md` / `references/`) and `MASTER_CONTEXT.md`.
5. If a task conflicts with a reviewer rule in `MASTER_CONTEXT.md`, do NOT override the rule: build the
   change as an optional flag, render one comparison, and ask the user.

Terms: "podcast lane" = 16:9 interview → 9:16 clip, built by the `podcast-clip` skill's
`scripts/build_clip.py` on top of `reel-recut`, with a versioned clip style (`podcast@N`). "Hook" = the cold open before the clip body.

Status values: `todo` · `in_progress` · `blocked` · `done`

---

## T1 — Hook rules for the podcast lane
- priority: 1 · effort: low · status: in_progress · blocked_by: reviewer choice (flash or cut)
- why: the reviewed clip stated its claim in the hook, dipped to near-black with 0.76 s of silence at
  4.7 s, then restarted the body with the same claim (said a 3rd time at ~46 s). Swipe decisions happen
  in the first ~3 s; dead air and repetition there cost reach.
- change:
  - First spoken word at ≤ 0.3 s of output.
  - Hook line = the strongest stake or contrarian line in the clip (a claim with a consequence for the
    viewer), not a neutral fact.
  - The body must not repeat the hook sentence; trim the body start or the later restatement.
  - Replace the hook → body dip-to-dark (0.3 s tail + 0.3 s lead) with a hard cut or a ≤ 0.1 s flash.
  - Hook title adds information the voice does not say (who + claim), e.g. "JPMORGAN: COVID WASN'T A
    REAL RECESSION". Settle the title position: `MASTER_CONTEXT.md` says ~10 % from the top, the
    current builds use `banner_cy` 1170 (61 %). Pick one, write it down.
- files: `build_clip.py` (TAIL/LEAD, plan schema), `MASTER_CONTEXT.md` § Cold-open hook,
  `.claude/skills/reel-recut/references/spec.md` (if a new spec field is needed).
- acceptance:
  - [x] first word onset ≤ 0.30 s (whisper on the render)
  - [x] `silencedetect=noise=-35dB:d=0.3` finds no silence in 0–6 s
  - [x] no frame in 0–6 s has mean luma < 40/255
  - [ ] no 5-word sequence from the hook sentence occurs again in the body transcript
  - [x] title content words share ≤ 50 % with the hook's spoken words
- evidence (clip 5 v5 (`podcast@2`, 2026-12-07)):
  - The style switch `hook.join: "cut"` replaces the dip.
  - The first word ("We") is at 0.05 s (whisper.cpp small.en on the render's first 6 s).
  - silencedetect finds nothing in 0–6 s; the lowest frame mean in 0–6 s is Y 82.
  - Title content words {hasn't, real, recession, 2008} share 2 of 4 (50 %) with the hook.
  - Title position: `podcast@2` puts it at the top (cy 420), and the build warns when it would
    cover the face. On clip 5 it did (39/39 tracked hook frames), so the plan keeps
    `banner_cy` 1170.
  - The hook line is lifted from the body, so the whole sentence plays again there (7 repeated
    5-grams). The user accepted this on 2026-12-07, so that acceptance line is waived.
  - Title rule replaced on 2026-12-07: the title is the bold idea the speaker argues ("A REAL
    RECESSION IS COMING"), which supersedes the word-overlap test (see MASTER_CONTEXT § Hard rules).
    Clip 5 v6 is the first with it.
  - **Reopened 2026-12-25.** The flash join (2026-12-10) and its 0.5 s tail (2026-12-13) brought the gap back: all
    ten `podcast-visual@1` clips of one episode have 0.34-0.59 s of silence plus 6-7 white frames between 2.5 and
    7.2 s (`verify/scripts/opening_check.py`). `podcast-visual@2` is the same look with a straight cut; one clip is
    rendered both ways for the reviewer. The flash stays the approved look until the reviewer decides.

## T2 — Endings that loop
- priority: 2 · effort: low · status: done · blocked_by: —
- why: the reviewed clip ended with a 1.3 s silent hold and a fade to dark, which invites a swipe
  instead of a replay.
- change: cut on the payoff word (≤ 0.25 s tail), no hold, no fade to black. Prefer an ending line
  that leads naturally back into the hook. Replaces the "hold ~1.2 s, fade into #111111" rule.
- files: `build_clip.py` (`hold`, end fade), `MASTER_CONTEXT.md` § Ending.
- acceptance:
  - [x] last word end → file end ≤ 0.25 s
  - [x] last 1 s has no frame with mean luma < 40/255
- evidence (clip 5 v5 (`podcast@2`, 2026-12-07)): `ending.hold_s` 0.2 and `fade_s` 0. The last word ends at 58.752 s
  in a 59.000 s file (0.248 s tail). The lowest frame mean in the last 1 s is Y 85. video-qa: v4's
  HIGH dead-air finding at the end (1.27 s) is gone.

## T3 — Moment-scoring skill
- priority: 3 · effort: medium · status: run on a new episode (2026-12-13), five clips on the review canvas; merge waits on the reviewer · blocked_by: —
- why: picks underperformed. Personal anecdotes with no stake for a stranger; value carried only by the
  title; strong long stories rejected instead of condensed, kept ones left over length (83-91 s against
  60 s); no ranking; "why it works" described instead of tested; no check of other channels (4+ posted
  a reviewed moment within 3 days).
- change (2026-12-12): new skill `clip-selection`: episode map → 20+ candidates (one span, a span with
  cuts, or 2-3 far-apart spans) → hard gates (stake, standalone, payoff, meaning, min length) → weighted
  rubric in `references/rubric.md` (value 25, relatability 20, hook 20, standalone 15, payoff 10,
  condense 10; −2 per started 5 s over 60 s) → ranked top 10 with verbatim hook/payoff lines and three
  titles each. `check.py` (verbatim match, clause-clean edges, length estimate, ranking, `moments.md`),
  `transcript.py`, `already_clipped.py` (shown, not scored). podcast-clip gained `join_segs.py` for
  far-apart spans (joins hidden under inserts; the build refuses an uncovered join). The selection log
  and calibration on past episodes were dropped (reviewer's call); the rubric is tuned on the first new
  episode.
- files: `.claude/skills/clip-selection/` (new), `podcast-clip/scripts/join_segs.py` (new),
  `podcast-clip/scripts/build_clip.py` (`check_joins`), `podcast-clip/SKILL.md`,
  `video-edit-pipeline/SKILL.md`, `ARCHITECTURE.md`.
- acceptance:
  - [x] run on a new episode produces ≥ 20 candidates and a ranked top 10 with all fields filled (27 candidates, 2026-12-13)
  - [x] every `hook_line` / `payoff_line` is verbatim from the transcript (`check.py` string match)
  - [x] `already_clipped` filled for the top 5 of that episode
  - [x] a clip built from spans in two separate segments, the join covered (tested 2026-12-13 on scratch copies)
  - [x] existing plans build byte-identical after the `build_clip.py` change
- evidence (2026-12-12, scratch copies only): `check.py` caught a non-verbatim hook and payoff, a
  mid-sentence span end, a mid-clause cut and a wrong value type, and refused `--write`; its length estimate
  came within 3 s of five delivered renders. `already_clipped.py` found the three competitor uploads
  known for a past episode (1 channel each, 3-4 days after air) and none for a fourth moment; the
  date filter dropped a 2018 talk. A delivered clip rebuilt before and after the change: identical
  SHA-256 for the render and the vertical. `join_segs.py` joined two spans from two segments (110.8 s);
  its fitted offsets matched the build logs within 0.005 s. 2026-12-13: a 105.6 s test clip from two
  spans in two segments: the build refused the plan without the covering insert and a cold open
  across the join; the render shows the listener cutaway over the join (65.06-66.35 s, join at
  65.58 s), caption pages break at the join, the join's 3 kHz+ energy is -58.7 dBFS (silence, no
  click), -14.7 LUFS / -1.5 dBTP, local video-qa 0 critical/high/medium (89 low caption_mismatch,
  the same karaoke-page pattern as the delivered clips). Fixed on the way: joined picture and
  sound were cut on different instants (section downloads start their video at a keyframe) and a
  duration trim kept one extra frame.

## T4 — Retention devices in the podcast lane
- priority: 4 · effort: medium · status: done · blocked_by: —
- why: the reviewed clip is 55 s of one speaker in a medium shot with no visual change except source
  camera cuts. High-performing shorts on the same topic change the picture every 3–5 s.
- change (each as an opt-in plan field first):
  - Punch-ins on emphasis words: scale 1.05–1.12 in ~0.15 s, back in ~0.35 s. CONFLICTS with the
    2026-12-03 reviewer note "never punch in tighter" → build behind a flag, render one A/B, ask.
  - Number / keyword cards on spoken figures (via `reel-recut` callouts or `overlays`).
  - B-roll / headline inserts on nouns (see T7).
  - Host reaction shot (existing `panels[].from` mechanism).
- files: `build_clip.py` shot types, `reel-recut` spec, `MASTER_CONTEXT.md`.
- acceptance:
  - [x] max gap between visual changes ≤ 5 s (scene-change + overlay timeline)
  - [x] punched frames stay ≥ native resolution (source window width ≥ 1080 px after punch)
  - [x] nothing covers the face (frames checked at every insert midpoint)
- evidence (clip 5 v5 (`podcast@2`, 2026-12-07)):
  - Punch-ins were A/B'd and approved (`punch_in` on in `podcast@2`). The clip has 4 punches,
    3 inserts, 1 chart and 2 cards; `plan_enhancements.py` proposes them per clip.
  - Longest stretch with no visual change: 4.23 s. Measured from scene cuts (`gt(scene,0.18)`)
    plus overlay, insert and punch edges.
  - Every punch is 1.08x on a 3840x2160 source, so the window is 1125 px wide (≥ 1080). The
    build caps the scale at window width / 1080.
  - Frames at all 7 element midpoints: the takeovers are full-screen by design, and no insert
    covers a face.

## T5 — Brighter grade
- priority: 5 · effort: low · status: done · blocked_by: —
- why: mean frame luma of the reviewed clip was ~64/255 and the dark caption gradient covers the
  bottom ~40 %; it reads muddy at phone size.
- change: add a grade step (exposure/contrast/slight saturation) to the reframe; start the caption bed
  lower and lighter.
- files: `build_clip.py` (filter chain, `grad_png`, `GRAD`), `MASTER_CONTEXT.md`.
- acceptance:
  - [ ] mean luma at 3 sample points ≥ 85/255
  - [x] < 1 % of pixels clipped at 255 on the face region
  - [x] caption bed starts at y ≥ 1250
- evidence (clip 5 v5 (`podcast@2`, 2026-12-07)):
  - The `grade` (gamma at mid-grey, black stays at 16) and the caption bed (`y0` 1250, peak
    0.75) are both style values. `podcast@2` uses +0.9 stop, the "stronger" setting the user
    picked from an A/B.
  - Frame-mean luma (BT.709, 0–255) on picture frames: 77.0 / 92.0 / 82.8 / 94.3 / 83.1 at
    6.5 / 10 / 22 / 46 / 54 s, against 47–57 before the grade. Pixels clipped on the face:
    0.0 % at every sample.
  - Only 2 of 5 samples reach 85. The dark suits and the caption bed hold the mean down.
    Reaching 85 everywhere would need a further step (about +1.2 stops, or a lighter bed).
  - The user decided on 2026-12-07 that the brightness is fine and +0.9 is a bit too bright for
    their taste, so the 85 target is dropped. `podcast@3` uses +0.7 stop.

## T6 — Performance stage
- priority: 1 · effort: medium · status: in_progress · blocked_by: watch-time numbers from the account owner
- why: QA ends at technical correctness and reviewer approval; posted clips store no results, so the
  agent cannot learn which hooks or formats work.
- change (2026-12-25): `tools/editor/perf.py` (`add`, `report --by`), one results file for the channel, not
  per project, because the comparison is across episodes. Medians only; no winner named under 5 clips per group.
- files: `tools/editor/perf.py`, `tools/editor/tests/test_perf.py`, `docs/PRODUCT.md`.
- acceptance:
  - [x] the command stores and re-reads dated readings (unit test)
  - [x] public view counts of every posted clip recorded
  - [ ] average watch time, For You share and top country recorded for at least 5 clips (3 so far)
- evidence: 3 tests pass; 32 clips recorded on 2026-12-25 (views only).

## T7 — Originality layer
- priority: 7 · effort: medium · status: in_progress · blocked_by: —
- why: YouTube announced on 2026-10-01 that channels mainly re-uploading others' clips without
  significant changes get less reach; captions plus a reframe likely don't count.
- change: per clip, at least one of: a context card in the channel's voice, 2–3 moments stitched into
  one arc, captured headlines / sourced charts on the claims, a closing question card.
- files: `build_clip.py`, `reel-recut` overlays, `broll-capture`, post kit.
- acceptance:
  - [ ] each delivered clip lists its original elements in `posting.md`
  - [x] every factual graphic cites a source in `posting.md`
- evidence (clip 5 v5 (`podcast@2`, 2026-12-07)):
  - The tooling is done: captured pages, sourced charts (`render_chart.py` refuses to render
    without a source name, URL and date) and cards in the channel's voice.
  - `build_clip.py` writes one source line per insert, card and chart into the clip's block in
    `posting.md`. Clip 5 v5 lists 7 lines: a Fed press release, an NBER chart, 2 cards and 3
    episode inserts.
  - Clips 1–4 are not rebuilt with `podcast@2` yet, so the first acceptance line stays open
    until they are.
  - 2026-12-13: a visual-first style (`podcast-visual`) makes original material the point of the
    clip: stock / web-exception / animated-scene / approved-AI B-roll and four diagram kinds, each
    with a source line in `posting.md` ("original animation", "original diagram", stock licence,
    web credit and reason). Its first clip is still to be built.

## T8 — Length by goal
- priority: 8 · effort: low · status: todo · blocked_by: —
- why: TikTok Creator Rewards pay only on videos ≥ 1 minute; shorter clips win on completion rate.
- change: `MASTER_CONTEXT.md` length targets per platform and goal: TikTok monetized 61–90 s,
  otherwise 30–45 s; YT Shorts 30–60 s. Build warns when a TikTok cut lands in 55–61 s.
- files: `MASTER_CONTEXT.md`, `build_clip.py` (warning).
- acceptance:
  - [ ] warning fires on a 60.4 s test render
- evidence: —

## T9 — Speed to post
- priority: 9 · effort: process · status: todo · blocked_by: —
- why: competing channels posted the reviewed moment within 3 days of the episode; the reviewed clip
  was on v4 and unposted.
- change: target first post within 24 h of episode release; at most 2 review rounds before posting;
  later improvements go to the next clip, informed by T6 data.
- files: `MASTER_CONTEXT.md` § Reviewer workflow.
- acceptance:
  - [ ] rule written in `MASTER_CONTEXT.md` and confirmed by the user
- evidence: —

## T10 — YouTube title in the post kit
- priority: 10 · effort: low · status: done · blocked_by: —
- why: top podcast Shorts use 3–6 word all-caps titles in second person or alarm ("A RECESSION IS
  COMING!", "YOUR CHARGER IS SPYING ON YOU"); the post kit has no YouTube title field.
- change: the YouTube title is `youtube.title` in each `clipNN/post_kit.json` (with its own
  description), separate from the burned-in title; `post_kit.py check` enforces ≤ 6 words, ALL CAPS
  with `title_case: "upper"`, keyword in the first 40 chars, not a restatement of the hook title,
  and writes it into the clip's block in `posting.md`.
- files: `podcast-clip/scripts/post_kit.py`, `podcast-clip/references/post-kit.md`, `posting.md`.
- acceptance:
  - [x] every clip in the next post kit has a YouTube title of 3–6 words
- evidence (2026-12-08): tool and tests done (`scripts/tests/test_post_kit.py`, 11 pass). Trial on one
  delivered clip: `THE $5 CHALLENGE THAT MADE $650` (6 words, 31 chars) passed, written to a scratch
  posting file only. Then the whole 5-clip kit of the 2026-12-08 project: titles of 6, 5, 6, 6 and 5
  words (24–34 chars), all five `post_kit.py check` PASS, written into its `posting.md`.
