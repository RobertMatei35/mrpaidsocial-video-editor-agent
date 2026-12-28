---
name: verify
description: >-
  Check that a finished short clip can hold a stranger before it is delivered or posted: runs
  opening_check.py on the render (speech from the first frames, no silent gap or white/black frames in the
  first 8 s, ends on the payoff, length), then a stranger test on the opening frames, then fixes and repeats
  until it passes. Use after every podcast-clip or reel-recut render, on "verify this clip", "is this ready
  to post", "why would people swipe", or when iterating a clip towards a goal. Not for technical QA such as
  clipped words, loudness or captions (video-qa).
---

# verify: would a stranger stay?

`video-qa` asks whether the file is broken. This asks whether the clip does its job
([docs/PRODUCT.md](../../../docs/PRODUCT.md)). A clip needs both.

## Loop

1. **Measure the render**, never the plan:
   `python .claude/skills/verify/scripts/opening_check.py <render.mp4> --sheet <project>/_qa/<clip>-opening.jpg`
   Exit code 1 means at least one FAIL. A clip with a sound layer: add `--voice <clip>/_audio/voice.wav --layer
   <clip>/_audio/layer.wav`, because a bed hides the voice's silences; it also checks the bed's and the sounds' levels.
2. **Look at the sheet** (frames from the first 8 s) and answer in one line each, as someone who has never
   heard of the guest:
   - Frame 1 alone, sound off: what is this about? "A person talking" is a FAIL.
   - The first five words alone: do they name the subject? "Or imagine you have a" is a FAIL.
   - At 1 s: why would I care?
   - At 3 s: what do I now want to know?
   - At the join: does the clip move forward, or start again?
   - Does the title name something I can picture?
   - With the sound off, do the title and the drawings name the topic?
   - With a sound layer, ask the user: on your phone speaker, is every first word clear?
   If an answer is "I can't tell", that is a FAIL, whatever the script says.
3. **Fix the cause** in the plan or the style, not the symptom, and render a new version. Never overwrite a
   delivered file.
4. **Repeat until it passes, at most 3 rounds.** Then stop and show the reviewer what still fails: a moment
   that cannot open well is usually the wrong moment, so go back to `clip-selection`.

A FAIL that comes from a look the reviewer approved is not yours to override: build the alternative as a new
style version, show both, and ask.

## Report

The script's table, the four answers, and one sentence on the biggest reason someone would swipe. Say what was
not checked. Passing means nothing obvious pushes viewers away; it does not predict views. Only
`tools/editor/perf.py` results do that.
