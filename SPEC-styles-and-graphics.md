# SPEC — clip styles + B-roll, punch-ins and graphics (middle route)

Instructions for Claude Code, working in the `mrpaidsocial-video-editor-agent` repo.
Written 2026-12-06. Work through the phases in order. Each phase ends with a STOP: report the
evidence, then wait for the user before starting the next phase.

---

## 0. Read first

1. `CLAUDE.md`, `MASTER_CONTEXT.md`, `ARCHITECTURE.md`, `BACKLOG.md`.
2. `.claude/skills/video-edit-pipeline/SKILL.md`, `.claude/skills/reel-recut/SKILL.md` and
   `references/spec.md`, `.claude/skills/broll-capture/SKILL.md`,
   `.claude/skills/branded-ad-edit/SKILL.md` + `references/composition.md` (HyperFrames patterns),
   `.claude/skills/sound-design/SKILL.md`, `.claude/skills/video-qa/SKILL.md`.
3. The current podcast workflow, which today lives inside a project folder:
   `outputs/doac-cembalest-ai-meltdown/build_clip.py` (+ `env.py`, `track_faces.py`, `make_cover.py`,
   `clip05/plan.json`, `clip05/spec.json`). Reference render:
   `outputs/doac-cembalest-ai-meltdown/renders/clip05-no-real-recession-since-2008-v4.mp4`.

All house rules still apply: verify on the RENDERED file (frames, LUFS, ffprobe), new file per
version (never overwrite a delivered render), generic lessons go into skills, personal/brand values
never go into tracked files, say what any paid API step costs before running it.

## 1. Goal

Two additions:

**A. Styles.** Every clip is built with a named, versioned style. The style defines what the clip
looks and sounds like: layout, fonts and colors, captions, hook, pacing, ending, grade, which
enhancements are on (punch-ins, B-roll, graphics), and audio (music / SFX). A clip's `plan.json`
names its style (`"style": "podcast@1"`); the builder reads every look decision from the style
instead of hard-coded constants. Today there is ONE style: `podcast` (podcast/interview clip,
no music). More styles (with music, other layouts) will be added later, so the schema must allow it.

**B. Middle-route enhancements.** Keep the current ffmpeg/Python pipeline (`build_clip.py` →
`reel-recut`) for reframe, cuts, captions, title, name tags. Add, on top of it:
- **Punch-ins** on emphasis words (ffmpeg, in the reframe).
- **B-roll inserts** on spoken nouns: episode footage, captured web pages/headlines (`broll-capture`),
  and optionally generated clips (paid, ask first).
- **Graphics clips** rendered with **HyperFrames** as short standalone clips with transparency
  (number cards, quote cards, headline cards), then composited over the video by ffmpeg.
  HyperFrames never renders the whole clip.
- **Data charts** rendered with matplotlib (Python) in the style's palette.

Purpose: more visual change per second (retention) and more original material per clip
(YouTube reduced reach for low-transformation clip re-uploads on 2026-10-01).

## 2. Decisions already made (do not re-ask)

- Middle route: ffmpeg/Python stays the main pipeline; HyperFrames only renders graphic clips.
- One style now: `podcast`. No music, no SFX in it.
- `podcast@1` = the currently approved look (clip05 v4), frozen. New features go into `podcast@2`.
- Hook-variant posting is out of scope.
- Brand values (palette, fonts, brand name) are personal: they live in gitignored files. Only a
  generic example style is tracked.

## 3. Open questions — ask the user at the phase where they come up

- Phase 6: should `podcast@2` turn punch-ins ON by default? It conflicts with the 2026-12-03
  reviewer note "never punch in tighter" in `MASTER_CONTEXT.md`. Render one A/B first, then ask.
- Phase 6: which `BACKLOG.md` values go into `podcast@2` (T1 hook join = hard cut, T2 ending without
  hold/fade, T5 brighter grade)? Propose them, ask.
- Title position: `MASTER_CONTEXT.md` says ~10 % from the top, clip05 uses `banner_cy` 1170. Ask
  which one `podcast@2` uses.

---

## 4. Style system design

### 4.1 Where styles live

```
.claude/skills/podcast-clip/            # the promoted podcast workflow (Phase 1)
  SKILL.md
  scripts/build_clip.py, track_faces.py, make_cover.py, …
  references/style-schema.md            # every key, type, default, which stage reads it
  assets/style.example.json             # generic, tracked, no brand values
styles/                                 # repo root, GITIGNORED except _example/
  _example/style.json                   # tracked copy of the example
  podcast/
    v1.json                             # frozen: reproduces clip05 v4
    v2.json                             # enhancements on
    README.md                           # what this style is for, what changed per version
```

Add `styles/*` and `!styles/_example/` to `.gitignore`. Point `MASTER_CONTEXT.md` at `styles/` and
move the look rules there (keep a one-line pointer in each `MASTER_CONTEXT.md` section so nothing is
lost). Styles are referenced as `name@version`; a missing version = latest.

### 4.2 Schema (starting point — refine, but keep the sections)

```json
{
  "name": "podcast",
  "version": 1,
  "description": "16:9 podcast/interview -> 9:16 clip, verbatim karaoke captions, no music",
  "extends": null,
  "canvas":   { "w": 1080, "h": 1920, "fps": "source" },
  "brand":    { "accent": "#FFD400", "text": "#FFFFFF", "dark": "#111111", "muted": "#8A8A8A",
                "stroke": "#000000", "font": "Montserrat",
                "weights": { "title": "ExtraBold", "caption": "ExtraBold", "tag": "Bold" } },
  "safe_zone":{ "top": 260, "bottom": 320, "safe_width": 760, "button_column_x": 900 },
  "reframe":  { "default_crop": "full_height", "close_up_fit": 0.68, "camera": "lazy",
                "dialogue_layout": "stack", "max_punch": 1.12 },
  "hook":     { "enabled": true, "length_s": [3, 5], "join": "dip", "join_tail_s": 0.3,
                "join_lead_s": 0.3, "title": { "box": true, "cy": 1170, "size": 64,
                "max_lines": 3, "text_color": "dark", "box_color": "accent" } },
  "captions": { "mode": "karaoke", "verbatim": true, "words_per_page": [2, 3], "max_chars": 22,
                "uppercase": true, "size": 76, "stroke": 4, "cy": 1450,
                "active_color": "accent", "active_scale": 1.08, "emphasis_scale": 1.15,
                "bed": { "y0": 1000, "y1": 1700, "peak": 0.8 } },
  "pacing":   { "min_pause": 0.6, "pause_to": 0.3, "edge": 0.15, "noise_db": -35 },
  "ending":   { "hold_s": 1.2, "fade": "dark", "last_caption_hold_s": 0.6 },
  "name_tags":{ "enabled": true, "cy": 1215, "duration_s": 3.0 },
  "grade":    { "enabled": false, "exposure": 0.0, "contrast": 1.0, "saturation": 1.0 },
  "punch_in": { "enabled": false, "scale": 1.08, "in_s": 0.15, "out_s": 0.35,
                "max_per_10s": 2, "min_gap_s": 2.5 },
  "broll":    { "enabled": false, "sources": ["episode", "capture"], "generated": false,
                "max_len_s": 4.0, "min_gap_s": 3.0, "layouts": ["full", "upper"],
                "keep_speaker_audio": true },
  "graphics": { "enabled": false, "engine": "hyperframes",
                "kinds": ["number_card", "quote_card", "headline_card"],
                "templates": "styles/podcast/graphics/", "max_on_screen_s": 3.5 },
  "charts":   { "enabled": false, "engine": "matplotlib" },
  "audio":    { "loudness_lufs": null, "true_peak_db": null,
                "music": { "enabled": false, "prompt": null, "bed_db_under_voice": 19 },
                "sfx":   { "enabled": false, "kit": null } }
}
```

Rules: `extends` lets a future style inherit and override (deep merge). A loader validates the
style against `references/style-schema.md` (unknown key = error, missing key = default + warning)
and prints the resolved style into the clip folder as `style.resolved.json`, so every render
records exactly what it was built with. Colors in other sections may reference brand names
(`"accent"`) or hex. `audio.loudness_lufs: null` means "no extra loudness pass" (how v1 renders
today, ~-14.8 LUFS); `podcast@2` sets -14.5 LUFS / -1 dBFS true peak.

---

## 5. Phases

### Phase 1 — Promote the podcast workflow into a skill (no behavior change)
- Move `build_clip.py` and its helpers from the project folder into
  `.claude/skills/podcast-clip/scripts/`. Project-specific values (source size 3840x2160, FPS 24,
  the project root, the YouTube auto-caption words file) become inputs read from the project or
  probed with ffprobe, not constants.
- New usage: `python .claude/skills/podcast-clip/scripts/build_clip.py <project-dir> <clipNN>`.
- Write `SKILL.md` (when to use, inputs, plan.json schema, outputs, traps from `SESSION_LOG.md`
  2026-12-03/04 entries), add the lane to `video-edit-pipeline/SKILL.md` and `ARCHITECTURE.md`.
- acceptance (regression against clip05 v4, rendered as a NEW file `…-v4-regress.mp4`):
  - [ ] same duration (±1 frame), resolution and fps as v4 (ffprobe)
  - [ ] mean PSNR vs v4 ≥ 45 dB (ffmpeg `psnr` filter), worst frame ≥ 35 dB
  - [ ] integrated loudness within ±0.2 LU of v4 (ebur128)
- STOP: report the numbers.

### Phase 2 — Style system
- Implement §4: `styles/` layout, schema doc, loader with validation + `extends`, `style.resolved.json`.
- Replace every hard-coded look value in `build_clip.py` (TAIL/LEAD, SHADE/GRAD, the `spec["style"]`
  dict, banner/caption/tag positions, hold, min_pause, name-tag timing) with style lookups.
- Create `styles/podcast/v1.json` from today's values and `styles/_example/style.json` (neutral
  colors, no brand name).
- `plan.json` gains `"style": "podcast@1"`; a plan without it defaults to `podcast@1` with a warning.
- Update `MASTER_CONTEXT.md` (pointer to `styles/`) and `.gitignore`.
- acceptance:
  - [ ] clip05 rebuilt with `"style": "podcast@1"` passes the Phase 1 regression checks
  - [ ] changing `captions.size` in a scratch style changes the render (frame check), proving the
        value is read from the style
  - [ ] a style with an unknown key fails with a clear error
- STOP.

### Phase 3 — Punch-ins and overlay compositing (ffmpeg)
- **Punch-ins.** Plan field `punch: [{word|t, scale?}]` plus an automatic proposal from the
  style (emphasis words, numbers, sentence-final stressed words, limited by `max_per_10s` and
  `min_gap_s`). Implement in the reframe: ffmpeg `crop` fixes its output size at init, so use a
  time-varying scale on the cropped frame (e.g. `scale=…:eval=frame` + centered `crop`, or
  `zoompan`) with the ease from the style. Never exceed `reframe.max_punch` (source window width
  must stay ≥ 1080 px). No punch during inserts, graphics or stacked layouts.
- **Video overlays.** Extend `reel-recut`'s `overlays` to accept video with alpha (MOV ProRes 4444
  or WebM VP9 alpha) in addition to PNG: `{media, start|at_word, duration (output s), fade,
  x, y, scale}`, mapped through the cuts like the existing overlays. Document in
  `references/spec.md`.
- acceptance:
  - [ ] test clip: each punch reaches its scale within ±1 frame of the word onset (frame extract)
  - [ ] face fully inside frame at peak punch (YuNet box inside the canvas)
  - [ ] alpha overlay test: background pixels outside the graphic equal the base video (PSNR ≥ 45
        dB in the masked region)
- STOP.

### Phase 4 — B-roll inserts
- New shot type in `plan.json`: `insert: {at_word | start, duration, media, layout: full|upper,
  fit: cover|contain, keep_speaker_audio: true}`. `upper` = media in the top band above the
  speaker's eyeline (use the face track), captions unchanged.
- Sources:
  1. `episode` — other footage of the same episode (reuse the `panels[].from` decoder).
  2. `capture` — `broll-capture` stills/scroll recordings (headlines, data pages). Stills get a
     slow 3–5 % push so they are not frozen. Record each source URL in `posting.md`.
  3. `generated` — `openart-broll` / `arcads-broll`, only when `broll.generated` is true AND the
     user approved the quoted cost.
- B-roll audio is muted; the speaker's audio continues.
- acceptance:
  - [ ] inserts start within ±0.2 s of the word onset
  - [ ] no insert longer than `broll.max_len_s`; gaps ≥ `broll.min_gap_s`
  - [ ] every inserted media file has a source line in `posting.md`
- STOP.

### Phase 5 — HyperFrames graphics clips
- Install HyperFrames for the pack (`bash scripts/setup.sh` hyperframes lane, or the CLI) and
  record the version and install path in `MASTER_CONTEXT.md` § Machine. This machine is Windows 10;
  if anything fails on Windows, write it down in `SESSION_LOG.md`.
- Find out how HyperFrames can output transparency (`npx hyperframes render --help`). Preferred:
  a transparent video (ProRes 4444 / VP9 alpha) or a PNG sequence with alpha. Fallback if none:
  render on flat `#000000` and composite with Screen blend (bright elements only), or render cards
  as full-frame takeovers on the style's dark color (no alpha needed). Report which path works.
- Build a small template kit in `styles/podcast/graphics/` (personal, gitignored) with a generic
  copy in the skill's `assets/`: `number_card` (count-up to a figure + label), `quote_card`
  (2–8 words, word-by-word reveal), `headline_card` (captured headline image + source line).
  Each template takes a JSON input and the style's brand block. Sizes respect `safe_zone`.
- Script: `render_graphic.(mjs|py) <template> <input.json> <style> -> graphics/<id>.mov`, then the
  clip's `plan.json` places it with the Phase 3 overlay.
- Known HyperFrames traps from `SESSION_LOG.md` / `video-edit-pipeline`: HDR sources drop DOM
  layers (render `--sdr`); its audio mixdown can be ~2.6 dB low (graphics carry no audio, keep it
  that way); a passing `check` or `snapshot` is not proof — tile frames from the rendered file.
- acceptance:
  - [ ] each template renders at 1080 wide, correct duration, and its alpha (or fallback) is
        verified by pixel check over a test background
  - [ ] fonts in the render are the style's font (frame zoom check)
  - [ ] render time per graphic recorded in `SESSION_LOG.md`
- STOP.

### Phase 6 — Charts, enhancement planner and `podcast@2`
- **Charts.** `render_chart.py <spec.json> <style> -> charts/<id>.mp4|.mov`: line/bar chart in the
  style palette, animated draw-on over 1–1.5 s, then hold. Every chart spec carries `source`
  (URL + date); refuse to render without it.
- **Planner.** `plan_enhancements.py <project> <clip>` reads the clip's words and proposes
  `enhance.json`: punch-in words, B-roll candidates (nouns that can be shown, with search terms),
  number/quote cards, chart candidates (spoken figures), each with time, reason and source idea.
  The agent shows it to the user as a table and waits for approval; approved items are copied into
  `plan.json`. No paid generation without an explicit yes and a cost quote.
- **`podcast@2`.** `extends: "podcast@1"`, turns on `punch_in`, `broll`, `graphics`, `charts`;
  ask the §3 questions and apply the answers (hook join, ending, grade, title position).
- **Demo.** Rebuild clip05 as `clip05-…-v5.mp4` with `podcast@2`, deliver on the local review
  canvas like every other version, and add the posting kit entry with source lines.
- acceptance:
  - [ ] v5: longest stretch without a visual change ≤ 5 s (scene detect + overlay timeline)
  - [ ] no graphic or insert covers the face (frame at every element midpoint)
  - [ ] all text inside the safe zone; captions not covered by graphics
  - [ ] -14.5 LUFS ±0.5, true peak ≤ -1 dBFS
  - [ ] `video-qa` run on v5: PASS or PASS_WITH_WARNINGS with no HIGH issues
- STOP: deliver the canvas URL first, then the evidence table.

### Phase 7 — Housekeeping
- Update `ARCHITECTURE.md` (styles, podcast-clip skill, graphics lane), `video-edit-pipeline`
  routing table, `SETUP.md` (HyperFrames for the graphics lane), `BACKLOG.md` statuses (T4, T5, T7,
  and T1/T2 if done via `podcast@2`), `SESSION_LOG.md` entry with lessons.
- Run `bash scripts/test.sh`; add tests for the style loader (validation, `extends` merge) and the
  overlay time mapping.
- Run `scripts/scrub-check.sh` before suggesting any commit; do not commit unless the user asks.

## 6. Out of scope for now

- Music and SFX in any style (the schema carries the fields; leave them disabled).
- Hook-variant posting.
- Porting the whole clip to HyperFrames.
- A second style. The schema must support it; don't build one.
