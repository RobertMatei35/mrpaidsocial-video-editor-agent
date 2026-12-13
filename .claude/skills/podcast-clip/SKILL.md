---
name: podcast-clip
description: >-
  Cut a 16:9 podcast or interview episode into finished 9:16 short-form clips: a smooth
  face-tracked 9:16 reframe ("lazy camera"), stacked panels for a two-person exchange, the
  source's own graphics shown in a wide window or panels, a spoken cold-open hook under a bold
  title, verbatim word-synced karaoke captions, speaker name tags, gentle pause removal and a
  held ending, all from one plan.json per clip and rendered deterministically on top of
  reel-recut. Use for "clip this podcast", "make shorts / reels from this interview", "cut
  moment N of the episode into a vertical clip", "reframe this 16:9 interview to 9:16", or a
  revision round on such a clip (move a crop, change the hook, add a name tag, show a chart).
  Not for vertical talking-head reels (reel-recut), branded motion-graphics ads
  (branded-ad-edit), or event recaps (recap-video).
---

# podcast-clip — 16:9 interview → 9:16 clip

A podcast clip is built in two passes, both driven by `<clip>/plan.json`:

1. **Reframe** (`scripts/build_clip.py`, ffmpeg + numpy/OpenCV): cut the cold-open hook and
   the body out of the downloaded 16:9 segment, crop each camera shot to 9:16 with a lazy,
   face-tracked camera, stack two panels for a dialogue, show wide source graphics, and add
   the caption bed, hook dip and end fade → `<clip>/vertical-<version>.mp4`.
2. **Finish** (`reel-recut`'s `build_reel.py`, called by `build_clip.py`): hook title,
   verbatim karaoke captions, name tags, pause removal → `renders/<slug>-<version>.mp4`.

`build_clip.py` writes the reel-recut `spec.json` itself; do not hand-edit it, edit the plan.

## Requirements

ffmpeg/ffprobe, Python 3 with numpy, Pillow and `opencv-python-headless`, the YuNet face model
(`face_detection_yunet_2023mar.onnx` from opencv_zoo; set `YUNET_MODEL` or put it in
`%LOCALAPPDATA%/opencv-models/` on Windows, `~/.cache/opencv-models/` elsewhere), whisper.cpp
(`WHISPER_CLI` / `WHISPER_MODEL`) and yt-dlp for the download. Graphic cards also need Node 20+
and the HyperFrames lane (`bash scripts/setup.sh --lane hyperframes`); charts and the style font's
static weights need matplotlib and fontTools (SETUP.md § 7b). No paid API. Everything is local.

## Project layout

```
<projects dir>/<project-slug>/
  source/segNN.mkv            16:9 segments of the episode (yt-dlp --download-sections, best quality, 4K when offered)
  source/<episode>.json3      the platform's auto-captions
  source/auto-words.json      yt_words.py output: [{t, w}] in EPISODE seconds
  clipNN/plan.json            the edit (below)
  clipNN/audio16.wav          16 kHz mono of the segment (offset fitting, silence detection)
  clipNN/words.json           whisper.cpp word JSON of audio16.wav (segment seconds)
  clipNN/faces.json           track_faces.py output
  clipNN/post_kit.json        the post text (TikTok caption, YouTube title + description) and its check
  renders/<slug>-<version>.mp4    deliverables (never overwritten: bump `version`)
  review/  _qa/  covers/  posting.md
```

## Workflow

1. **Pick moments with the `clip-selection` skill**: it maps the episode, judges 20+ candidates
   against its rubric and writes the ranked `candidates.json` + `moments.md` with three hook title
   options per moment. The user picks a title per moment; a clip is not planned until its title
   is picked. Each picked candidate gives the plan its spans, cuts and cold-open line (episode
   seconds: subtract the fitted offset for segment seconds). A candidate with far-apart spans is
   built from a joined segment (see "Far-apart spans").
2. **Download** each moment as a segment with a few seconds of margin:
   `yt-dlp --download-sections "*START-END" -f "bv*+ba" -o source/segNN.mkv <url>`. The section
   starts at a keyframe, not at START, so never assume the segment's zero; the offset is fitted
   per clip (step 4).
3. **Words.** `yt-dlp --skip-download --write-auto-subs --sub-langs en-orig --sub-format json3 <url>`,
   then `python scripts/yt_words.py <episode>.en-orig.json3 source/auto-words.json`. Per clip:
   `ffmpeg -i source/segNN.mkv -vn -af aresample=async=1:first_pts=0 -ac 1 -ar 16000 clipNN/audio16.wav`
   and `"$WHISPER_CLI" -m "$WHISPER_MODEL" -f clipNN/audio16.wav -ml 1 -sow -ojf -of clipNN/words`.
   The `aresample` pad keeps the wav on the segment file's clock: a section download can start
   its audio seconds after its picture (2.3 s seen), and a plain extraction drops that lead-in, so
   every word time and the fitted offset would be off by it. After a download, also compare the
   last audio and video packet times (`ffprobe -select_streams a|v -show_entries packet=pts_time`):
   one download came back with its sound ending 72 s before its picture; download it again.
4. **Read the segment.** `analyze_seg.py <project> clipNN segNN.mkv [t0 t1]` prints the camera
   cuts and burned-in lower-third box intervals and writes `shots-grid.png` (gridded frame per
   shot, for choosing crops). `print_words.py <project> clipNN t0 t1` lists the words on the
   segment timeline with the silences; `envelope.py` gives a 20 ms loudness envelope for
   placing a cut inside a gap. `tile_src.py` makes a 1 fps contact sheet of the clip's source
   spans: scan it for burned-in graphics before designing any frame.
5. **Write `plan.json`** (schema below). `plan.hook` is the cold open the reviewer approved
   (`hook_ok` in clip-selection; its `hook_line`), its edges placed on the segment's audio. Use the
   hook title the user picked in step 1 as
   `banner` (word for word, split into short lines), then `track_faces.py <project> clipNN`. With a style
   that has enhancements on, run `plan_enhancements.py`, curate its table, get the user's yes, and
   copy the approved items into the plan (see "Planning the enhancements").
6. **Build.** `python scripts/build_clip.py <project> clipNN` (`--reframe-only` stops after
   the vertical; the vertical is rebuilt by itself when anything it is made from changed (plan
   shots, punches, inserts, style; `vertical-<version>.key` records it), `--force-reframe`
   rebuilds it anyway (after a code change);
   `--propose-punches` prints the automatic punch-in proposal and builds nothing).
7. **Verify on the render**: frame sheets at every shot change and the hook join
   (`sheet.py video.mp4 out.png t1 t2 …`), loudness (ebur128), then `video-qa`. Map a render time
   back to the source with `outmap.py <project> clipNN --src t`.
8. **Deliver** on the review canvas (`video-review-canvas`, every version beside the last),
   make the cover with `make_cover.py`, and add the clip to the project's post kit: its heading,
   video and cover lines by hand, then the **post text** from `clipNN/post_kit.json`, following
   [references/post-kit.md](references/post-kit.md): `post_kit.py inputs` →
   core claim → one searchable primary keyword, spoken in the clip → a TikTok caption (the
   keyword in the first 80 chars, 150–300 chars, 3–5 tags) and a separate YouTube Shorts title
   (3–6 words, keyword in the first 40 chars, adds to the on-screen title) and description (with
   the source credit) → `post_kit.py check`, which refuses unsupported numbers and quotes, bait,
   banned tags and text that repeats the hook title, and only then writes the clip's block.

## plan.json

Times are **segment seconds** (the downloaded file's timeline) unless noted. Crop values are
fractions of the 16:9 source.

| key | meaning |
|---|---|
| `style` | the look, `"name@version"` (e.g. `"podcast@1"`); missing = `podcast@1` with a warning. See "The look" |
| `seg` | file in `source/` |
| `slug`, `version` | output name `renders/<slug>-<version>.mp4`; a new version is a new file |
| `range` `[a, b]` | the body: `a` = first word, `b` = end of the last word |
| `hook` `[h0, h1]` | optional cold open: a whole idea with intrigue (target 3–5 s, up to 8 s; clip-selection, "The cold open"), played first, then the body from `a`. `h1` is after the last word's full decay, never on its whisper end |
| `hook_shots`, `hook_cuts` | shots / cuts for the hook when they differ from the body's |
| `cuts` `[[a, b], …]` | removals inside the body (a host aside, a false start) |
| `hold`, `hold_until` | silent beat after the last word (default 1.2 s); footage runs to `hold_until` (next camera cut − 0.1 s), then the last frame holds |
| `end_fade` | picture fade into the dark at the end (default 0.6 s) |
| `shots` | one entry per source camera shot, see below |
| `banner` `["LINE", …]` | the hook title, shown over the cold open: the bold claim the clip argues, in short lines |
| `banner_cy`, `banner_end` | title centre y; `banner_end` = output seconds when there is no hook |
| `safe_width` | max text width in px (≈760 keeps text off the right-hand button column) |
| `emphasis` `[word, …]` | words drawn bigger, in the accent, for their whole caption page |
| `corrections` `{heard: right}` | caption fixes (may be two words); `drop` `[{text, near, piece?}]` removes a misheard word (`piece: "hook"` only from the cold open's captions, e.g. the next sentence's first word caught by the 0.15 s onset tolerance); `keep_together` `["phrase"]` keeps a phrase on one page |
| `min_pause` | pauses longer than this shrink to 0.3 s (default 0.6) |
| `people`, `tags` | `people.<key> = {name, role: [lines], org: [lines]}`; `tags = [{who, at, dur, cy, piece}]`, default: the guest as the body starts |
| `shades` `[{from, to, y0}]` | an extra dark fade over a burned-in source graphic (prefer showing it, see below) |
| `offset` | measured episode − segment offset, overriding the fitted one; `local_timing: true` opts into per-event correction (measured worse) |
| `caption_words` | project-relative episode word list (default `source/auto-words.json`) |
| `punch` `[{word\|t, n?, near?, scale?, piece?}]` | punch-ins by hand (style `punch_in` must be enabled); without the key, the style's automatic proposal. `[]` = none. See "Punch-ins and overlays" |
| `inserts` `[{word\|t, duration, source, from\|media, src?, fit?, source_url, …}]` | B-roll over the picture on a spoken word (style `broll` must be enabled). See "B-roll inserts" |
| `posting` | the posting kit inserts write their source lines and `post_kit.py` the post text into (default `posting.md`) |
| `overlays` `[{media, word\|t, n?, near?, lead?, piece?, duration, fade, x, y, scale}]` | graphics over the finished clip: a PNG or a video with alpha (project-relative path) placed at a spoken word. `duration` = output seconds (a video defaults to its own length); a `render_graphic.py` card takes `fade: 0`. See "Graphic cards" |

**Shots** (`start`, `end` in segment seconds, matching the source's camera cuts):

- `crop: [cx, top, h(, cx_end)]`: a 9:16 window; `h` 1.0 = full height (the default framing);
  a 4th value slides the window with an ease. With `faces.json` the lazy camera overrides `cx`
  (`lock: true` keeps the fixed crop; `follow: true` tracks closely when the source camera pans).
- `fit: true` marks the source's close-up camera. The style's `reframe.close_ups` decides the
  framing: `full` = the plain full-height 9:16 crop, picture to the bottom; `fit` = a wider window
  (`true` = `reframe.close_up_fit`, or the shot's own number, e.g. 0.68) over a dark band. Either
  way a close-up takes no punch-in.
- `stack: [[cx, top, h], [cx, top, h]]`: two 9:8 panels, top and bottom (a two-shot dialogue).
- `wide: [x0, x1, top]`: a source graphic too wide for 9:16, shown at full height scaled to
  the canvas width on the dark, with `ease_in` / `ease_out` zooms (0.5 s) from the neighbours.
- `panels: [{src: [x0, y0, x1, y1], dst: [x, y, w(, h)], from?: {seg, t, rate}}]`: several
  source windows placed on the dark (chart on top, speaker below). `from` plays other footage
  (a listening shot), slowed by `rate`.
- `caption_cy`: caption centre for that shot (stacks put captions on the seam automatically).

## Punch-ins and overlays

**Punch-ins** zoom on the speaker for one word. They are a style feature (`punch_in.enabled`).
`podcast@1` has them off because the reviewer's rule is "never a tighter punch-in". A style that
turns them on needs the reviewer's yes; show an A/B first.

- **Where.** A word is placed by `word` (+ `n` for its n-th occurrence, or `near` = segment
  seconds) or by `t`. The zoom reaches its scale exactly on the word's onset frame: it ramps in
  over `in_s` before the onset (0 = a hard punch cut), holds for `hold_s`, then eases out over
  `out_s`.
- **Cut, don't bounce.** A 0.15 s zoom in, a 1 s hold and a 0.35 s zoom out read as a digital
  zoom; the reviewer called it fake. The reviewer's style cuts in on the word (`in_s` 0) at 1.12, holds
  until the speaker's next break (`hold_until: "pause"`, at least `hold_s`, at most
  `max_hold_s`), and cuts back in the middle of that break (`out_s` 0). It reads like a second
  camera. The break is the first pause ≥ `pause_s`, else the short breath before the next
  sentence, else any break. A cut back less than 0.6 s before a camera cut flashed one frame of
  the wider framing, so the punch now holds to the camera cut instead. A hard cut in waits 0.6 s
  after a camera cut. `punches.json` records each hold. Check every cut on the render with a
  scene detect (`select='gt(scene,0.03)'`): one change per intended cut, landing between words.
- **Only on plain 9:16 crop shots.** Never on close-ups (`fit` shots: the camera is already tight,
  WIDER), stacks, wide or panels shots. Never within 0.05 s of a camera cut, across a plan cut, or
  under a plan overlay or insert. A dropped punch prints its reason.
- **Scale.** Capped by `reframe.max_punch` AND by the source window: the cropped 4K window
  (1216 px wide for a full-height crop) must stay at least the canvas width, so a punch never
  upscales. A 1080p source cannot punch a full-height crop at all.
- **Anchor.** The zoom centres on the tracked face (`anchor: "face"`), so the face keeps its
  screen position and stays in frame. Without `faces.json`, it centres on the frame.
- **Automatic proposal** (no `punch` key, `punch_in.auto`). In `punch_in.candidates` priority
  order, it picks plan `emphasis` words, spoken numbers, and stressed phrase-final words (≥ 4
  letters, ≥ 0.7 s to the next word, ≥ 2 dB above the clip's median word loudness). Picks are
  limited by `min_gap_s` between punches and `max_per_10s`. Close-up-heavy clips get few picks,
  because their emphasis words sit in `fit` shots. A hook word is also in the body, so a punch
  there plays in both (`piece: "hook"|"body"` limits a hand-placed one).
- **The record.** `<clip>/punches.json` lists every applied punch with its vertical time, scale
  and anchor. A punch is baked into `vertical-<version>.mp4`; a changed punch list rebuilds it.

**Overlays** (`plan.overlays`) pass through to reel-recut's overlays, mapped through the pause
removal. Use them for HyperFrames cards (ProRes 4444 / VP9 alpha), charts or PNGs. The media
plays in output time; transparent pixels leave the video untouched. Keep text inside the safe
width and off the captions band.

## B-roll inserts

`plan.inserts` lays other footage over the picture on a spoken word. It is a style feature
(`broll.enabled`; `podcast@1` has it off). The speaker's audio continues untouched: an insert's own
audio is never used, and the render's audio stays bit-identical to a build without inserts.

- **Entry:** `{word|t (+ n / near / lead), duration, source, layout: "full", fit: cover|contain,
  src: [x0, y0, x1, y1]}`. `src` crops the media first (fractions), e.g. a chart out of a page
  screenshot or one person out of a wide shot. `duration` is source seconds (at most
  `broll.max_len_s`); pause removal can only shorten it on screen.
- **Sources** (allowed by `broll.sources`):
  - `episode`: `from: {seg, t, rate?}`, other footage of the same episode (the `panels[].from` shape).
  - `capture`: `media` (a project-relative still or recording from `broll-capture`) plus `source_url`,
    `credit`, `captured`. A still gets a slow push (`broll.still_push`, 4 %) so it never sits frozen.
  - `generated`: like capture, only when the style sets `broll.generated` AND the entry carries
    `approved_quote`: the cost the user said yes to. The builder never generates anything itself.
- **Layout:** `full` only: the media fills the picture (`cover`), or sits as a box on the dark
  above the captions (`contain`, `broll.contain_w` / `contain_cy`). The caption bed is drawn back
  over it, so captions stay legible. An "upper band above the eyeline" layout was tried and
  dropped: on a full-height crop the eyes sit ~520 px down, and the top 260 px are under the app's
  UI.
- **Rules the build enforces:** the source must be allowed by the style, `source_url` is present
  for captures, the length is at most `max_len_s`, and the gap is at least `min_gap_s` between
  inserts. A warning prints when an insert runs under a name tag. No punch-in fires under an insert.
- **After the finish:** the build maps each insert through the pause removal, warns when an
  output gap fell under `min_gap_s`, writes `<clip>/inserts.json` (output times), and writes a
  `<!-- broll-sources:<clip> -->` block into the posting kit with one source line per media file.
  The block belongs to the build; edit the plan, not the block.
- **A contained insert fills the width and enough of the height (reviewer rule, 2026-12-09).** A
  whole 16:9 wide shot of the room in a box (960 x 540, dark all around) read as small and empty.
  The build refuses a contained insert narrower than the canvas or shorter than
  `broll.contain_min_h` (810 = a 4:3 crop at full width). The box sits between the top safe zone and
  the captions (~1000 px), so crop the media (`src`) to between about 4:3 and 1:1. Crop to the one
  element that matters, or use a graphics card or chart drawn for 9:16.
- **Two people in a wide shot: a split screen instead.** A `panels` shot over the span: the
  speaker live on top (a 9:8 window of the current camera, lips in sync), the listener below
  (`from`, borrowed and slowed, visibly silent; the listener gate checks it). A wide two-shot is
  still a good source for the listener panel: crop the listener out of it (a ~1000 px wide 4K window
  fills a 1080 x 960 panel). Never take the speaker's panel from other footage: their lips would not
  match the words. Run the split to the next camera cut rather than back to the same camera for
  half a second.

## Far-apart spans (joined segments)

A clip can join 2-3 spans from anywhere in the episode, in the speaker's order (a setup at minute
20, its payoff at minute 85). Download each span as its own segment (step 2), then
`python scripts/join_segs.py <project> join01 seg06.mkv:<a>-<b> seg07.mkv:<a>-<b>` (episode
seconds, as `candidates.json` gives them). It fits each segment's offset (whisper on its first
60 s; `--offset seg=<s>` reuses a known one), cuts each span with `--pad` 0.3 s either side, and
writes `source/join01.mkv` (H.264 CRF 12, FLAC, a 10 ms audio fade at each join),
`source/join01-words.json` (the caption words on the joined timeline) and
`source/join01.mkv.join.json` (sections and join times).

From there the joined file is an ordinary segment: plan `seg: "join01.mkv"` and
`caption_words: "source/join01-words.json"`, then audio16 + whisper, `analyze_seg.py` and
`track_faces.py` as usual (the fitted offset comes out near 0). The source camera cut at a join
shows up as a shot change.

- **Cut on the source's clock.** A section download's video starts later than its audio (at a
  keyframe: 1.6-4.1 s in seen files). `join_segs.py` keeps the files' own timestamps (`-copyts`),
  starts each section on its first real frame at or after the span start, starts the sound at that
  same instant, and trims the picture by frame count. Measured: each joined frame is the source
  frame for that instant (mean pixel difference 0.10 against ~2 for its neighbours), the audio
  within 0.5 ms, the frame count exactly the sidecar's. Seeking with `-ss` alone left picture and
  sound up to a frame apart, and a duration-based trim let one extra frame through.
- **Captions break at a join.** A caption page never spans a join, exactly as it never spans a plan
  cut: the last words of one moment and the first of the next are on separate pages.
- **Every join is hidden under an insert** (reviewer decision): a listening cutaway or B-roll over
  the join, at least 0.1 s each side. A join inside a plan cut moves the seam to that cut, so the
  insert covers the whole cut. The build refuses an uncovered join and a cold open that crosses one.
- Plain segments have no `.join.json`, so neither the check nor the caption break applies: an
  existing plan builds byte-identical to before (verified by rebuilding a delivered clip before and
  after each change).
- **Verify on the render:** a frame sheet across the insert with the join inside it, the caption
  pages either side of the join, and the 3 kHz+ energy at the join (it sits in the pause between
  sentences, with a 10 ms fade each side, so it should be at the level of the silence).

## Graphic cards (HyperFrames)

A card is a short designed moment (a figure counting up, a quote that stands on its own, a
captured headline with its source) rendered once per clip as a transparent ProRes 4444 `.mov` and placed with
`plan.overlays`. It is a style feature (`graphics.enabled`; `podcast@1` has it off).

```
python scripts/render_graphic.py number_card|quote_card|headline_card <input.json> <style> --project <dir>
```

- **Input** (`<input.json>`; `id` names the output, default the file's stem): `number_card`
  `{value (a number), decimals?, prefix?, suffix?, label, count_s?}`; `quote_card` `{text (2–20 words,
  the speaker's own, one whole sentence), highlight?, attribution?}`; `headline_card` `{image (a project-relative
  `broll-capture` still), crop? [x0, y0, x1, y1], source ("Publisher, date"; required)}`. All take
  `duration` (at most `graphics.max_on_screen_s`) and `cy`.
- **Output:** `graphics/<id>.mov` (1080x1920, `yuva444p12le`, the clip's own fps, no audio) and
  `<id>.mov.json` (input, style, render seconds). Place it:
  `{"media": "graphics/<id>.mov", "word": "COVID", "fade": 0}`. The card brings its own fades, so
  set `fade: 0`. Without `duration`, a video overlay runs its own length.
- **Layout `takeover`** (the only one; chosen over a card on the picture, which
  covered the face): the card fills the frame with the brand dark, fades in from the picture and
  back out over `graphics.fade_s`, and holds opaque in between. The captions draw over it
  (reel-recut order: title, name tags, plan overlays, captions, callouts). The speaker's audio
  continues. A card placed over the hook title or a name tag hides it, and the build warns.
  Content is centred on `graphics.cy` inside `min(safe_width, 2 × (button_column_x − 540))`.
- **How many:** cards plus charts are capped per clip by `graphics.max_takeovers`. The build
  refuses more, and refuses a card or chart whose feature the style has off. It writes a source
  line per card or chart into the posting kit. A headline card takes `source_url` too; a number or
  quote card without a `source` is listed as the speaker's own words.
- **What earns a quote card.** Read the quote with nothing around it. It has to make sense
  alone, and it has to inform, argue or inspire: "The longer you go without a recession, the
  institutional memory of what it's like to lose money goes away." A fragment ("doubles or
  triples") or a line that leans on the sentence before ("That breeds…", "So people's…") was
  rejected as meaningless on its own. Quote a whole sentence, cut only a false start, and
  highlight the words that carry the idea. Time the card to start on the sentence's first word
  (`lead`) and run up to `graphics.max_on_screen_s`. If no sentence in the clip passes, use no
  quote card: a punch-in or a cutaway fills the gap instead.
- **On-screen copy** follows the user's copy rules (MASTER_CONTEXT): the templates carry no em
  dashes; the attribution is a muted line under the quote.
- **Brand:** colors, weights and the font come from the style. The script copies the style's
  font file next to the template as `font.ttf`, so a render never falls back to a system font.
- **Templates:** the skill's `assets/graphics/<kind>/index.html` (neutral), or the folder named
  by `graphics.templates` (a style's own copy, e.g. `styles/<name>/graphics/`). A template is plain
  HTML + GSAP: a root `data-composition-id` / `data-duration`, one paused timeline registered on
  `window.__timelines`, timed elements `class="clip"`, values read from
  `window.__hyperframes.getVariables()`, and only local assets (fonts, gsap, images). Positions
  are measured in JS before the timeline is built (shrink-to-fit long lines, never ellipsis).
- **Cost and setup:** local and free. `bash scripts/setup.sh --lane hyperframes` installs the CLI
  into the pack's `tools/hyperframes/`. The first render downloads HyperFrames' own Chrome (~190 MB,
  `~/.cache/hyperframes/chrome`). The script runs it with `HYPERFRAMES_NO_TELEMETRY=1`,
  `DO_NOT_TRACK=1`, `HYPERFRAMES_SKIP_SKILLS=1`, from inside the card's work folder. A render takes
  ~30 s per card. Renders are deterministic: the same input gives a bit-identical file.
- **Verify** each card over a checkerboard and over a real frame. Alpha 0 on the first frame;
  ~255 while it holds. An ffmpeg `overlay` composite equals `rgb·α + bg·(1−α)` (straight alpha).
  The text crop matches the style font, not a fallback.

## Data charts

`render_chart.py <chart.json> <style> --project <dir>` draws a line or bar chart with matplotlib in
the style's palette and font. It writes `charts/<id>.mov` (ProRes 4444 with alpha) and a receipt,
and it is placed like a card (`plan.overlays`, `fade: 0`). It is a style feature
(`charts.enabled`), uses the same takeover layout (brand dark, fades, captions on top), and counts
toward `graphics.max_takeovers`.

- **A chart without a source is refused.** `source: {name, url, date}`: `name` is the on-screen
  line, `url` is where the data is, and `date` is when it was read. The build writes it into the
  posting kit.
- **Spec:** `kind` line|bar, `title` (`\n` breaks it), `subtitle`, `x`/`y`, `y_format`, `highlight`
  (one x drawn in the accent, with its value labelled), `bands` (shaded spans), `x_ticks`.
  The data draws on over `charts.draw_s`, then holds.
- **Pick data that the speaker's claim and the series both support.** Check the series before
  charting it. A long-history proxy can show the opposite of the line it illustrates. Example: a
  credit spread that also doubled in the "not real" recession. Prefer the official record of the
  thing said, such as recession dates and lengths from the dating committee.
- **Fetch the data where the site answers.** Some data sites refuse or time out for scripted
  clients from some machines. Free series can also be cut to the last few years (licensed index
  data). Read the first and last dates of what you got before charting a period.
- matplotlib draws a variable font's default instance (Montserrat's is Thin), so the script cuts
  static weights with fontTools (`style.font_static`). The fade is composited in numpy: content
  layer at its opacity over the dark at its opacity. Axes alpha does not reach their children.

## Planning the enhancements

`plan_enhancements.py <project> <clip> [--style podcast@2] [--gap 5]` proposes and changes
nothing:

- It writes `<clip>/enhance.json` and prints a table.
- It builds the visual-change timeline the plan already has: source camera cuts, the hook join,
  name tags, plan overlays and inserts, and the style's automatic punch-ins. It flags every
  stretch longer than `--gap` with no visual change.
- Candidates: punch-ins, B-roll phrases with search terms, number cards (spoken figures), quote
  cards (whole sentences of 5–20 words that don't open by pointing back, such as "that", "so" or
  "they"; you still judge whether each one makes sense alone and says something), and charts
  (figures next to a measured quantity).
- It recommends a set that fills the longest stretch first, then recomputes. It stays inside the
  style's rules: never two elements at once, takeovers within `graphics.max_takeovers` and
  ≥ 8 s apart, and B-roll spaced by `broll.min_gap_s`.

The phrase picker has no part-of-speech tagger, so curate the table before showing it. Swap
weak phrases for real sources: a silent listening shot of the other person from the episode, an
official page capture, a sourced chart. Show the user the curated table, wait for approval, then
copy the approved items into `plan.json`. A close-up stretch takes no punch-ins (`fit` shots), so
a cutaway is usually what fills it.

Listening shots for cutaways: run `analyze_seg.py` and an ffmpeg `scene` detect on other
segments to find the cuts. Check frames across the whole window you'll use: closed mouth, no
hand of the speaker entering the frame. Slow the window (`from.rate` ≈ 0.75) instead of reusing
footage, and don't use the same seconds twice.

- **The listener never talks in a cutaway** (reviewer rule, 2026-12-09). A borrowed shot of the
  host whose lips move while the guest's voice plays reads as broken lip sync, and it shipped
  twice: a host shot right after a `>>` turn mark, where the host was repeating the guest's line.
  The build now measures every borrowed window (episode inserts and `panels[].from`) with
  `listener_check.py` and refuses a talking one (style `broll.listener_check`,
  `listener_mouth_max`). It aligns the face on its landmarks and scores how much the lips open and
  close. Frame-to-frame change is not used: pursed lips, nods and a head lifting from notes scored
  as talking. Find a window with `listener_check.py <project> <seg> <shot start> <shot end>
  --scan <len> --src <crop>`. The best source is a pause in the conversation (no words for a
  few seconds), where the host is reacting. A face too small or turned away to measure (a wide
  shot) is refused until the plan entry carries `listener_checked`: what you looked at (the
  listener's mouth in the frames, and who speaks in the source words). Never sync the host's own
  audio under it instead: those are words from another moment.
- **Check the words too, not only the frames.** A window just past a clip's range looked silent on
  the frame sheet (hand on chin), but the transcript had the listener saying "Yeah, it's really
  made me think about…" over it. Print the words across the window (`print_words.py`) and drop it
  if any are the listener's. End a window before the listener's next word starts.
- **Budget the windows for the whole project before planning clips.** An episode has few silent
  listening shots and wide shots. List them all once: the start of each downloaded segment, and the
  footage inside the plans' `cuts`. Then give each clip its own seconds. A side angle of the
  speaker talking is not a cutaway, even when the shot detector calls it "wide".

## The look: styles

Every look value (canvas, palette, font, caption size/position/paging, caption bed, title, hook
join, hold and fade, name tags, pacing thresholds) comes from the clip's **style**, a versioned
JSON file the plan names (`"style": "podcast@1"`). Nothing look-related is hard-coded in the
scripts. Full key list, defaults and resolution rules: `references/style-schema.md`.

- Styles live in the pack's `styles/<name>/vN.json` (gitignored: they carry brand values) or a
  project's `styles/`. Start one from `assets/style.example.json` (neutral colors, all keys).
- A published version is frozen. A new look is a new version, usually `"extends"` the previous
  one and lists only what changes. Rebuilding an old clip with its old version reproduces it.
- The build writes `<clip>/style.resolved.json` (the merged, validated style) next to each
  render's spec. An unknown key or a wrong type stops the build; a missing key takes the default
  and warns. Sections of features not built yet must stay disabled.
- A plan may still override a few values for one clip (`banner_cy`, `safe_width`, `hold`,
  `end_fade`, `min_pause`, `last_caption_hold`, a tag's `cy`/`dur`, a punch's `scale`): framing
  differs per clip. The commonest is `banner_cy`: a title at the top sits on the face when the
  hook's crop puts the face high, and the build warns ("the hook title … sits on the speaker's
  face") from the face track. Move it to the chest, above the captions (about 1170 on a 1920
  canvas with captions at 1450); check the hook frames.
- `python scripts/style.py resolve podcast@1` prints a resolved style.

Reviewer-approved rules this lane follows (keep them unless the reviewer changes them). A later
style version can replace a rule only with the reviewer's yes, after an A/B render of the change.
The rule then changes in that version only; older versions keep reproducing their clips.

- Full-height 9:16 crop by default, whole head in frame. A source close-up is never zoomed
  further (no punch-in on it).
- **Close-ups run picture to the bottom (reviewer rule, 2026-12-09).** The wider close-up window
  left a flat dark band under the picture (~330 px plus a 340 px fade) whenever the source cut to its
  close-up camera, up to a third of a clip. The reviewer read it as a grey glitch. An A/B of a full-height
  crop against a narrower band picked the full-height crop. It matches how the show's own channel
  cuts the same camera (face about 0.4 of the frame height, eyes about a third of the way down).
  Styles from then on set `reframe.close_ups: "full"`; older versions keep `"fit"` and reproduce
  their clips. A layout choice that leaves part of the frame empty needs the reviewer's yes on an
  A/B, not an editor's judgment that it "blends in".
- Punch-ins are a style switch: off in the first look, and turned on only after an A/B render.
- Reframes are rare and smooth: one crop per camera shot, changes only at the source's camera
  cuts, in-shot moves eased. Pause removal only shortens real pauses (> 0.6 s → 0.3 s); 24
  jump cuts in a clip read as "rough reframes", 4–8 did not.
- Picture to the bottom with a soft dark caption bed, no blank band.
- Cold open: the speaker SAYING the claim the title states, as a whole idea a stranger follows
  with intrigue (reviewer rule 2026-12-13; clip-selection, "The cold open"); its last word ends
  before the join starts. The join is a style choice: `dip`
  (into the dark over a 0.3 s silent tail, rising out over a 0.3 s lead), `cut` (a hard cut;
  the tail and lead only protect the words' edges) or `flash` (below).
- **The flash join** (`hook.join: "flash"`, `hook.flash`; `scripts/flash.py`). A hard cut under a
  flash of solid colour. It was modelled on a reference reel: one frame of light leak rising
  from the bottom over the hook, `white_s` (0.25 s) of solid flash with the cut in its middle, one
  frame of the flash burning out over a band of light leak, and one frame of leak fading at the
  top of the clip. The colours come from the style: `color` (white), `glow` (the accent), and an
  optional `edge` fringe for a film-burn look. The sound is synthesized, not lifted from the
  reference: air and a low swell rise for 0.22 s, a sub boom (pitch dropping 80 -> 36 Hz) with a
  thump and a click hits on the flash's first frame, and it stops 0.12 s after the flash. Its
  peak sits `sfx_gain_db` from the speech peak. The overlay goes to reel-recut with
  `layer: "top"` (above the title and captions; the white must be white) and `flash: true`
  (declared to video-qa as `intentional.flashRegions`, or the flash fails QA as a `flash_frame`
  at the seam). The sound is mixed in the loudness pass's single encode.
  `flash.py preview <style> <dir>` shows the frames and writes the sound to judge on its own. Check
  on the render: the audio differs from a `cut` build only around the join, and QA L1 reports no
  flash frame.
- Speakers named the first time they appear.
- A cutaway to the listener shows them listening: mouth closed or still, never talking over the
  speaker's voice. The build enforces it (`broll.listener_check`); see "Planning the enhancements".
- **The hook title is the bold idea the clip argues**, not a line copied from the episode
  description and not the cold open's own words. Write the claim the speaker is making, with its
  stakes, in a few words: a clip arguing that twenty calm years bred careless investors and a
  reset is due gets "A REAL RECESSION IS COMING", not "THERE HASN'T BEEN A REAL RECESSION SINCE
  2008". It may paraphrase, but it must be a claim the speaker actually makes or clearly implies,
  never a stronger one. Give three title options per moment when the moments are selected, and
  the user picks which one goes on the clip.
- End where the idea ends (never on a teaser). The ending is a style choice: hold ~1.2 s and fade
  to dark, or cut on the payoff (`ending.hold_s` ≈ 0.2, `fade_s` 0) so the clip loops.
- `grade` (gamma at mid-grey: whites and blacks stay put, so it cannot clip a face) and
  `audio.loudness_lufs` (a two-pass loudnorm on the final file, video copied) are style switches.

## Traps (each one cost a review round)

- **A cold open trimmed to a length plays half an idea, and a flash over its last word sounds
  cut off.** Five cold opens chosen to fit 3-5 s stopped mid-thought ("...and I was eight,"
  before "nine"; "...that no one ever gets to" before "see"), and a sixth stated a line only the
  episode's context explained. The reviewer's rule: the cold open is a whole idea a stranger
  understands, with intrigue (clip-selection, "The cold open"); 3-5 s is a target, never a reason
  to cut a thought. Separately, the flash join's whoosh rises 0.22 s before the white, which
  starts ~0.17 s before the cut: with a 0.08 s tail it played over the hook's last word and the
  word's decay was faded out under it ("rushed"). Put `h1` after the last word's full decay on the
  envelope (not whisper's end), and keep `join_tail_s` long enough that the whoosh starts after
  it (`podcast@2` since 2026-12-13: 0.5 s; the build warns when it does not). Listen to the hook alone on the
  render: the last word must finish before the whoosh starts.
- **Whisper stretches a word's end to the next word's onset in running speech.** A cold open
  ended at whisper's end of "see" (25.24) took in the onset of the next "And", and its caption
  page showed "And". Put the hook's end (and the range's end) at the dip in `envelope.py` after
  the last word, and check that the hook's last caption page ends on the hook's last word.
  The other edge: a caption word stamped more than 0.2 s before the hook's start is left off
  ("There's" 0.24 s early). Start the hook in the silent dip just before the first word, and
  read `post_kit.py inputs`: its transcript must open with the hook's first word.
- **A hook edge in the wrong pause drops spoken words, and the caption checks cannot see it.**
  A question had a pause in its middle ("What's the worst ... advice"); the hook was started in
  that pause, taken for the gap before the question, and the platform's (correct) caption times
  were then "fixed" to match. Captions and `post_kit.py inputs` agreed, and the render opened on
  "advice". Both read caption words. The build now transcribes the render's cold open with
  whisper and warns when what is heard does not start with the captions' or the picked hook
  line's first words. Before moving a hook edge or retiming a caption word, transcribe the
  excerpt from the new edge on its own; never retime platform captions from an envelope gap.
- **A cut a few frames from a camera cut flashes the other camera.** A plan cut starting 0.09 s
  after the source cut to the host left two frames of him mid-sentence (QA: flash_frame). The
  build warns ("only 0.09 s of the shot … shows"); move the cut edge onto the camera cut.
- **The episode's own graphics live in its teaser and its end.** A show's cold-open teaser
  carried a burned-in subscribe animation (86-94 % of the height, 7 s), and its end screen fades
  in 0.1 s after the last word. Scan `tile_src.py` before planning (step 4); keep such a graphic
  out of frame with a shorter crop (`crop: [cx, 0, 0.85]` on the shots it spans), and end the
  footage (`hold_until`) before an end screen.
- **Platform captions carry sound tags.** `[laughter]` became a caption page and a punch-in
  target. `yt_words.py` now drops bracketed tags; a word list made before that needs plan `drop`
  entries.

- **A loudness target is a ceiling on the delivered file, not on the filter.** loudnorm aimed at
  TP -1.0 gave -0.9 dBTP after the AAC encode (the encoder overshoots a few tenths). The pass now
  aims 0.5 dB under the ceiling, measures the encoded file, and re-runs from the untouched audio
  with more margin until the encoded file holds. Measure true peak with ebur128 on the MP4.
- **A punch dropped "under a plan overlay / insert" when it wasn't.** The busy window after an
  insert was padded by a 1.4x guess for pause removal, which blocked a punch 1.2 s after the
  insert ended. The window is now mapped exactly through the clip's measured pauses and plan
  cuts, with a 0.1 s margin. An overlay without `duration` uses its media's real length.
- **A takeover card reads as "black frames" to QA.** Its first frames are the brand dark with a
  quote mark and a few small words. The build marks takeovers `dark_background`, and reel-recut
  declares those output windows (and only those) as intentional dark regions in the QA manifest.
  Check the card's opening frames yourself.
- **A cached intermediate must know its inputs.** A punch added to the plan printed in the build
  log and was missing from the render: the vertical of that version already existed and was
  reused. The vertical now carries a key of everything it is made from.
- **Measure "a visual change every N seconds" on the render, not from the plan.** List scene
  cuts (ffmpeg `select='gt(scene,0.18)'`), overlay and insert edges and punch onsets, sort, and
  take the largest gap. A scene detect alone misses the punch-ins (a 1.12 hard cut scores under
  0.06) and over-counts gestures at 0.03, so take the punch and insert times from the build's
  `punches.json` / `inserts.json` and only the camera cuts from the detector. A plan approved with one gap the planner still flagged
  (`left_after_recommended`) shipped a 7.7 s stretch between two inserts; a punch on a stressed
  word in the middle fixed it. Close every flagged gap before the build.

- **HyperFrames card traps.**
  - A card's last frame sits 1/fps before its end, so a fade-out tween ending at `duration`
    leaves the last frame part-faded. That is fine: the next frame is the picture, and the ramp
    is symmetric (0, 71, 142, 212, 255 … 212, 142, 71, gone).
  - The lint warning `nested_structure_needs_subcomposition` only affects the Studio timeline
    view. The render is correct; ignore it.
  - When compositing a card over a looped still to check it, give the still `-framerate <card
    fps>`. At ffmpeg's default 25 fps, output frame n is a different card frame, and a correct
    alpha looks wrong.
  - A long source line clipped with `text-overflow: ellipsis` ("GREAT RECESSI…") shipped once.
    Shrink to fit instead.
- **A time-varying zoom is not `scale=…:eval=frame` + `crop`.** `crop` keeps the input size it
  was configured with, so its `iw`/`ih` stay at the un-zoomed size and x/y clamp to 0. The zoom
  then pivots on the top-left corner, while the output size and frame count look perfect. The
  punch-in uses `perspective` (`eval=frame`, fixed frame size; its frame counter `in` is
  1-based). Verify a zoom by fitting it against an un-zoomed render of the same frames (ECC
  affine: scale AND fixed point), not by checking output dimensions.

- **Source graphics fade in ~0.5 s before a detector sees them.** Crop the whole shot around
  them, and scan the source (`tile_src.py`) before designing the frame: a permanent mask for
  occasional boxes costs a third of the picture.
- **Show the source's graphics, don't shade them.** A shaded box read as "blurred"; a tweet or
  chart gets a `wide` window or `panels`, inside the platform safe zone (reel-recut § "Clips
  cut from a 16:9 interview"). A question and its answer get a 50/50 stack with a borrowed,
  visibly silent listening shot (reel-recut § "A question and its answer").
- **A stack needs a source two-shot**, or a real listening shot via `panels[].from`. Never fake a
  two-shot from unrelated moments; never trust auto-caption `>>` turn marks to find the listener.
- **Shot edges go on the exact cut frame.** 40 ms late showed one frame of an empty wall.
  Find the cut on the crop chain's own frame grid, the segment opened the way the build opens it:
  `ffmpeg -ss <piece start> -i seg -vf "trim=…,select='gte(scene,0)',metadata=print"`. A detector
  run on the raw file can be a frame off. A layout change (a split, a wide shot) shows that frame;
  two similar crops hide it.
- **A wide or split shot holds exactly the frames a crop shot would.** It is rendered apart and
  used to seek to its start time on its own. That grid was up to a frame off the crop chain's: the
  split repeated the previous shot's last frame, and the picture ran one frame late against the
  audio to the end of the clip. It now decodes the piece the crop chain's way (same seek, same
  trim). Check a new layout on the render: the audio is bit-identical to the version before it, and
  the frames after the shot match it with no offset (PSNR at a ±1 frame shift).
  Lock the crop (`lock`) when a second, partial face wins the largest-face vote.
- **The end hold must stop ≥ 0.1 s before the next camera cut**, then freeze; check the hold
  frames, not just the last word. A shade over a source graphic must cover the frozen hold and
  outlast the graphic's own fade-out (~0.7 s) or a ghost shows.
- **Caption timing:** platform auto-captions + one fitted offset beat whisper word times
  (±0.15 s vs ±0.2 s); `yt-dlp` sections start at a keyframe, so the offset is fitted per clip.
  When they disagree on a fast phrase, the 50 ms energy envelope settles it.
- **Protect a deliberate pause from the last spoken word**, not from a span's end mark, or the
  pause trimmer leaves a jump cut just before the dip. (`build_clip.py` does this for the hook
  join and the end hold.)
- **Anything that must be read gets its time in output seconds** (name tags use `duration`):
  pause removal shortens a window authored in source time.
- **ffmpeg `tpad=start` after a concat adds frames without shifting later timestamps**;
  re-stamp with `setpts=N/(FPS*TB)` (already done in the reframe) or the vertical comes out short.
- End a clip on a complete line: a trailing "Okay" orphans a caption (QA HIGH). A host's
  interjection inside a long pause ("Wow.") does the same once pause removal shortens it: `drop` it.
- **Rebuilding a version nobody has seen yet.** The finish refuses to overwrite the render and
  reel-recut's `_reel_work/cuts-<slug>-<version>/` base. When the first render was only checked by
  you, move both to `_qa/drafts/` and rebuild, so the reviewer's first version is still v1. Once a
  version is on the canvas, bump `version` instead.
- When a word runs straight into the next one ("invisible.Like"), end `range` at the envelope's
  minimum between them and `drop` the next word's caption. Check the render's last 0.3 s is
  silence (≤ -50 dB), not the next word's onset.
- A title that only fits by dropping below the banner's minimum size runs past `safe_width`
  (reel-recut warns): break it into three shorter lines.
- New covers for every version that changes the title or the frame (`make_cover.py`).
