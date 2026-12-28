# Clip style schema

A **style** is one JSON file holding every look decision of a podcast clip: canvas, brand colors
and font, safe zone, reframe behaviour, hook and title, captions, pacing, ending, name tags, and the
switches for the enhancements (grade, punch-ins, B-roll, graphics, charts, audio). A clip's
`plan.json` names it: `"style": "podcast@1"`. `build_clip.py` reads every look value from the
resolved style and writes it to `<clip>/style.resolved.json`, so each render records what it was
built with.

## Where styles live and how a ref resolves

- `name@N` → `styles/<name>/vN.json`; a bare `name` → its highest `vN.json` (or `style.json`).
  A path ending in `.json` is used as is (a scratch style).
- Search order: `<project>/styles/`, `$VIDEO_STYLES_DIR`, then the pack's `styles/`.
- The pack's `styles/` is **gitignored**: styles carry brand values (palette, font) and are
  personal. Only `styles/_example/style.json` is tracked; it equals `assets/style.example.json`
  and holds the schema defaults with neutral colors. Copy it to start a style.
- A published version is **frozen**: it reproduces the renders made with it. A change of look
  is a new version (`v2.json`), usually `"extends": "<name>@<previous>"` plus only what changes.

## Rules

- `extends` deep-merges this file over its parent (objects merge key by key, everything else
  replaces). `name`, `version`, `description` are the child's own.
- The merged style is validated: an **unknown key is an error** (a typo never silently does
  nothing), a wrong type or a value outside its choices is an error, a **missing key takes its
  default with a warning**.
- Sections marked `reserved` are in the schema so future styles can carry them, but their
  feature is not built yet: they must stay disabled (`enabled: false`: music and SFX today), or
  the build refuses the style instead of ignoring it.
- Colors are a brand name (`"accent"`, `"text"`, `"dark"`, `"muted"`, `"stroke"`) or `#RRGGBB`.
- A clip's plan can override a few values for that clip only: `banner_cy`, `banner_end`,
  `safe_width`, `hold`, `end_fade`, `min_pause`, `last_caption_hold`, a tag's `cy`/`dur`, a shot's
  `fit` (marks the source's close-up camera; with `reframe.close_ups: "fit"` a number is its window
  aspect and `true` the style's `reframe.close_up_fit`; with `"full"` it only marks it), `ease_in`/`ease_out`,
  `caption_cy`, a punch's `scale` (still capped by `reframe.max_punch`).
- `python scripts/style.py resolve <ref> [--project DIR]` prints the resolved style;
  `style.py example` the example; `style.py doc` regenerates the table below.

## Keys

"read by": `reframe` = the 9:16 reframe pass (`build_clip.py` → `vertical-<version>.mp4`),
`finish` = the reel-recut pass it drives (title, captions, name tags, pause removal), `graphics` =
the card renderer (`render_graphic.py` → `graphics/<id>.mov`), `charts` = the chart renderer
(`render_chart.py` → `charts/<id>.mov`), `planner` = the enhancement planner (`plan_enhancements.py`;
it proposes, it never draws), `reserved` = not built yet, `-` = metadata.

| key | type | default | read by | notes |
|---|---|---|---|---|
| `name` | str | `required` | - | style name (the folder under styles/) |
| `version` | int | `required` | - | version number (the vN.json file); a published version is frozen |
| `description` | str | `""` | - | what the style is for |
| `extends` | str or null | `null` | - | parent style ref; this file deep-merges over it |
| `canvas.w` | int | `1080` | reframe, finish | output width, px |
| `canvas.h` | int | `1920` | reframe, finish | output height, px |
| `canvas.fps` | num or source | `"source"` | finish | output frame rate; "source" keeps the segment's rate |
| `brand.accent` | color | `"#4DA3FF"` | reframe, finish | title box, active/emphasis caption words, tag role line |
| `brand.text` | color | `"#FFFFFF"` | finish | caption and tag text |
| `brand.dark` | color | `"#14171C"` | reframe, finish | background: caption bed, bars, dips, fades, tag plate |
| `brand.muted` | color | `"#8A8F98"` | graphics | secondary text: a card's source line / attribution |
| `brand.stroke` | color | `"#000000"` | finish | caption outline |
| `brand.font` | str | `"Montserrat"` | - | font family name (documentation; the file comes from font_url) |
| `brand.font_url` | str | `"https://github.com/google/fonts/raw/main/ofl/montserrat/Montserrat%5Bwght%5D.ttf"` | finish | TTF to download; a VARIABLE font so the named weights work |
| `brand.weights.title` | str | `"ExtraBold"` | finish | hook title weight (variable-font named instance) |
| `brand.weights.caption` | str | `"ExtraBold"` | finish | caption weight |
| `brand.weights.tag_name` | str | `"ExtraBold"` | finish | name-tag name line |
| `brand.weights.tag_role` | str | `"Bold"` | finish | name-tag role lines |
| `brand.weights.tag_org` | str | `"SemiBold"` | finish | name-tag organisation lines |
| `safe_zone.top` | int | `260` | graphics | px kept free of information at the top (platform tabs); a headline image stays under it |
| `safe_zone.bottom` | int | `320` | reserved | px kept free at the bottom (description, buttons) |
| `safe_zone.safe_width` | int | `760` | finish, graphics | widest any text runs, centred (plan.safe_width overrides) |
| `safe_zone.button_column_x` | int | `900` | graphics | x where the right-hand button column starts; a card stays left of it |
| `reframe.camera` | str | `"lazy"` | reframe | lazy = face-tracked, moves only when the face leaves a dead zone; fixed = the plan's crop only (one of "lazy", "fixed") |
| `reframe.close_ups` | str | `"full"` | reframe | how a shot marked "fit" (the source's close-up camera) is framed: full = the full-height 9:16 crop, picture to the bottom; fit = a wider window (close_up_fit) over a dark band (one of "full", "fit") |
| `reframe.close_up_fit` | num | `0.68` | reframe | window aspect for a close-up camera when close_ups is "fit" |
| `reframe.close_up_seam_px` | int | `340` | reframe | height of the fade from a fit shot's picture into the dark band |
| `reframe.wide_ease_s` | num | `0.5` | reframe | zoom time into/out of a wide shot (shot ease_in/ease_out override) |
| `reframe.max_punch` | num | `1.12` | reframe | largest punch-in scale; also capped so the source window stays >= the canvas width (no upscaling) |
| `hook.enabled` | bool | `true` | reframe, finish | play the plan's cold-open hook; false ignores plan.hook |
| `hook.length_s` | list[num] | `[3, 5]` | reframe | expected hook length [min, max]; outside it warns |
| `hook.join` | str | `"dip"` | reframe, finish | hook -> body join: dip = into the dark and back out over the tail/lead; cut = a hard cut (keep tail/lead short: they only protect the words' edges); flash = a hard cut under a white flash with a light leak and a whoosh-into-boom sound (hook.flash) (one of "dip", "cut", "flash") |
| `hook.join_tail_s` | num | `0.3` | reframe, finish | silent tail after the hook's last word (dipping to dark with join dip) |
| `hook.join_lead_s` | num | `0.3` | reframe | silent lead-in before the body's first word (rising from dark with join dip) |
| `hook.flash.white_s` | num | `0.25` | finish | how long the frame is solid flash colour, centred on the cut |
| `hook.flash.color` | color | `"#FFFFFF"` | finish | the flash |
| `hook.flash.glow` | color | `"accent"` | finish | the light leak: rises from the bottom over the hook's last frame, burns a band at the bottom of the flash's last frame, tints the body's first frame at the top |
| `hook.flash.edge` | color or null | `null` | finish | a fringe at the light leak's leading edge (a film-burn look, e.g. dark); null = a plain glow |
| `hook.flash.sfx` | bool | `true` | finish | a whoosh into a sub boom under the flash, synthesized (flash.py; no API) |
| `hook.flash.sfx_gain_db` | num | `-4.0` | finish | the sound's peak relative to the speech's peak, dB |
| `hook.title.cy` | int | `1170` | finish | title box centre y (plan.banner_cy overrides) |
| `hook.title.size` | int | `64` | finish | title base size, px (auto-shrinks to fit) |
| `hook.title.max_lines` | int | `3` | finish | plan.banner with more lines warns |
| `hook.title.text_color` | color | `"dark"` | finish | title text |
| `hook.title.box_color` | color | `"accent"` | finish | title box fill |
| `hook.title.no_hook_end_s` | num | `2.6` | finish | title end (output s) when the clip has no hook (plan.banner_end overrides) |
| `captions.mode` | str | `"karaoke"` | finish | one caption state per spoken word (one of "karaoke") |
| `captions.verbatim` | bool | `true` | finish | the speaker's real words; only fillers and stutters drop (one of true) |
| `captions.max_words` | int | `3` | finish | words per page |
| `captions.max_chars` | int | `22` | finish | characters per page |
| `captions.keep_together_max_chars` | int | `26` | finish | page length allowed to keep a plan.keep_together phrase whole |
| `captions.page_break_pause_s` | num | `0.35` | finish | a pause longer than this starts a new page |
| `captions.uppercase` | bool | `true` | finish | uppercase every caption |
| `captions.size` | int | `76` | finish | caption size, px |
| `captions.stroke` | int | `4` | finish | outline width, px |
| `captions.cy` | int | `1450` | finish | caption centre y (stacked shots use the seam; shot caption_cy overrides) |
| `captions.text_color` | color | `"text"` | finish | caption fill |
| `captions.stroke_color` | color | `"stroke"` | finish | caption outline |
| `captions.active_color` | color | `"accent"` | finish | word being spoken |
| `captions.emphasis_color` | color | `"accent"` | finish | plan.emphasis words |
| `captions.active_scale` | num | `1.08` | finish | active word size vs the page |
| `captions.emphasis_scale` | num | `1.15` | finish | emphasis word size vs the page |
| `captions.bed.y0` | int | `1000` | reframe | caption bed: transparent above this y |
| `captions.bed.y1` | int | `1700` | reframe | caption bed: at `peak` from this y down (smoothstep between) |
| `captions.bed.peak` | num | `0.8` | reframe | caption bed opacity at y1 |
| `captions.bed.color` | color | `"dark"` | reframe | caption bed color |
| `pacing.min_pause` | num | `0.6` | finish | pauses longer than this are shortened (plan.min_pause overrides) |
| `pacing.edge` | num | `0.15` | finish | speech kept each side of a shortened pause: what remains is 2 x edge |
| `pacing.noise_db` | num | `-35` | finish | silence threshold, dBFS (pause removal, caption onsets) |
| `ending.hold_s` | num | `1.2` | reframe | silent beat after the last word (plan.hold overrides) |
| `ending.fade_s` | num | `0.6` | reframe | picture fade at the end; 0 = none (plan.end_fade overrides) |
| `ending.fade_color` | color | `"dark"` | reframe | end fade color |
| `ending.last_caption_hold_s` | num | `0.6` | finish | last caption stays up this long into the hold (plan.last_caption_hold overrides) |
| `name_tags.enabled` | bool | `true` | finish | name speakers from plan.people / plan.tags |
| `name_tags.cy` | int | `1170` | finish | plate centre y (a tag's cy overrides) |
| `name_tags.duration_s` | num | `3.2` | finish | on screen, OUTPUT seconds (a tag's dur overrides) |
| `name_tags.fade_s` | num | `0.3` | finish | fade in/out |
| `name_tags.plate_color` | color | `"dark"` | finish | plate fill |
| `name_tags.plate_alpha` | int | `220` | finish | plate opacity 0-255 |
| `name_tags.name_color` | color | `"text"` | finish | name line |
| `name_tags.role_color` | color | `"accent"` | finish | role lines |
| `name_tags.org_color` | color | `"#EBEBEB"` | finish | organisation lines |
| `name_tags.name_size` | int | `60` | finish | px (shrinks to fit the safe width) |
| `name_tags.role_size` | int | `34` | finish | px |
| `name_tags.org_size` | int | `30` | finish | px |
| `name_tags.min_size` | int | `28` | finish | smallest a line may shrink to; longer is an error |
| `shade.fade_px` | int | `320` | reframe | height of a plan.shades fade over a burned-in source graphic |
| `shade.color` | color | `"dark"` | reframe | shade color |
| `grade.enabled` | bool | `false` | reframe | color grade on the picture (never on the brand-dark pads, bars or dips) |
| `grade.exposure` | num | `0.0` | reframe | stops at mid-grey, as a gamma curve: black and white stay put, so it never clips |
| `grade.contrast` | num | `1.0` | reframe | multiplier (ffmpeg eq, pivots on mid-grey) |
| `grade.saturation` | num | `1.0` | reframe | multiplier (ffmpeg eq) |
| `punch_in.enabled` | bool | `false` | reframe | punch-ins (a zoom on the speaker) on plain crop shots; never on stacked, wide/panels or fit shots, nor under a plan overlay or insert |
| `punch_in.auto` | bool | `true` | reframe | a plan without a "punch" list gets the automatic proposal (build_clip.py --propose-punches prints it) |
| `punch_in.candidates` | list[str] | `["emphasis", "numbers", "stressed"]` | reframe | what the proposal picks, in priority order: plan emphasis words, spoken numbers, loud phrase-final words |
| `punch_in.scale` | num | `1.08` | reframe | punch scale (plan punch[].scale overrides; capped by reframe.max_punch) |
| `punch_in.in_s` | num | `0.15` | reframe | ramp in, ending exactly on the word onset; 0 = a hard punch cut |
| `punch_in.hold_s` | num | `1.0` | reframe | time held at full scale after the onset |
| `punch_in.out_s` | num | `0.35` | reframe | ramp back out; 0 = cut back |
| `punch_in.ease` | str | `"smooth"` | reframe | ramp curve (one of "smooth", "linear") |
| `punch_in.anchor` | str | `"face"` | reframe | zoom centre: the tracked face (it stays put on screen) or the frame centre (one of "face", "center") |
| `punch_in.max_per_10s` | int | `2` | reframe | density cap: punches in any 10 s of the source |
| `punch_in.min_gap_s` | num | `2.5` | reframe | minimum time from the end of one punch to the start of the next |
| `punch_in.hold_until` | str | `"fixed"` | reframe | how long a punch holds: hold_s, or until the speaker's next pause (at least hold_s, at most max_hold_s), so a hard cut back lands between words (one of "fixed", "pause") |
| `punch_in.max_hold_s` | num | `3.5` | reframe | longest hold with hold_until "pause" |
| `punch_in.pause_s` | num | `0.25` | reframe | shortest silence that counts as a pause for hold_until |
| `broll.enabled` | bool | `false` | reframe | B-roll inserts (plan.inserts): media over the picture on a spoken word, captions and the speaker's audio unchanged |
| `broll.sources` | list[str] | `["episode", "capture"]` | reframe | allowed insert sources: episode footage, broll-capture stills/recordings, stock library footage (fetch_broll.py stock: a licence receipt), a specific web clip (fetch_broll.py web: needs a reason, see web_max_*), a local animated scene (render_scene.py), AI-generated clips (items from "episode", "capture", "stock", "web", "scene", "generated") |
| `broll.generated` | bool | `false` | reframe | allow generated clips; each also needs an approved cost quote in its plan entry (approved_quote) |
| `broll.max_len_s` | num | `4.0` | reframe | longest insert, seconds |
| `broll.web_max_len_s` | num | `3.0` | reframe | longest web insert (a clip of the exact event/product the speaker names; borrowed footage, so kept short), seconds |
| `broll.web_max_per_clip` | int | `2` | reframe | most web inserts in one clip; stock and scenes come first |
| `broll.min_gap_s` | num | `3.0` | reframe | shortest gap between two inserts, seconds |
| `broll.layouts` | list[str] | `["full"]` | reframe | allowed layouts: full = the whole picture, caption bed kept (an upper band was tried and dropped: on a full-height crop the eyes sit ~520 px down, half of that under the app's top UI) (items from "full") |
| `broll.fit` | str | `"cover"` | reframe | default media fit (plan insert fit overrides) (one of "cover", "contain") |
| `broll.contain_w` | int | `1080` | reframe | box width for a contained full insert, px; the build refuses a contained insert narrower than the canvas, so below the canvas width every contained insert is refused |
| `broll.contain_min_h` | int | `810` | reframe | shortest a contained insert may be, px: crop the media to at most canvas width / this (810 = 4:3); a 16:9 wide shot in a box read as small (reviewer, 2026-12-09) |
| `broll.contain_cy` | int | `760` | reframe | box centre y for a contained full insert, px (above the captions) |
| `broll.still_push` | num | `0.04` | reframe | slow push-in over a still's time on screen (0.04 = 4 %), so it never sits frozen |
| `broll.keep_speaker_audio` | bool | `true` | reframe | the speaker's audio continues under inserts (B-roll audio is never used); false is not built (one of true) |
| `broll.listener_check` | bool | `true` | reframe | a borrowed listening shot (an episode insert, a panel's from) must show the listener silent: listener_check.py measures the lips opening and closing in the window and the build refuses a talking or unjudged one (a moving mouth over the other person's voice reads as broken lip sync); applies with broll off too |
| `broll.listener_mouth_max` | num | `11.0` | reframe | listener_check.py score above which the listener counts as talking (listening 4-7, pursed lips up to ~10, the listener talking 15-22) |
| `graphics.enabled` | bool | `false` | graphics | HyperFrames graphic cards (render_graphic.py), placed with plan.overlays; render_graphic.py refuses a style with this off |
| `graphics.engine` | str | `"hyperframes"` | graphics | renderer (one of "hyperframes") |
| `graphics.kinds` | list[str] | `["number_card", "quote_card", "headline_card"]` | graphics | templates this style may use: the figure / quote / headline cards, and the diagrams drawn for a clip: compare (A vs B), timeline, steps, flow (cause -> effect) (items from "number_card", "quote_card", "headline_card", "compare_card", "timeline_card", "steps_card", "flow_card") |
| `graphics.templates` | str | `""` | graphics | template folder (<dir>/<kind>/index.html), project- or pack-relative; a kind missing there comes from the skill's assets/graphics/; empty = the skill's assets/graphics/ |
| `graphics.max_on_screen_s` | num | `3.5` | graphics | longest a graphic stays up |
| `graphics.max_takeovers` | int | `2` | graphics, finish | most takeover graphics (cards + charts) in one clip; the build refuses more |
| `graphics.layout` | str | `"takeover"` | graphics | takeover = the card replaces the picture on the brand dark for its time on screen (captions stay on top, the speaker's audio continues) (one of "takeover") |
| `graphics.cy` | int | `800` | graphics | content centre y, px (between the top UI zone and the captions) |
| `graphics.fade_s` | num | `0.15` | graphics | takeover fade in from / out to the picture, seconds |
| `graphics.radius` | int | `28` | graphics | corner radius of a headline image, px |
| `charts.enabled` | bool | `false` | charts | data charts (render_chart.py), placed with plan.overlays; render_chart.py refuses a style with this off |
| `charts.engine` | str | `"matplotlib"` | charts | renderer (one of "matplotlib") |
| `charts.kinds` | list[str] | `["line", "bar"]` | charts | chart types this style may use (items from "line", "bar") |
| `charts.draw_s` | num | `1.2` | charts | the draw-on (line reveal / bars growing), seconds |
| `charts.max_on_screen_s` | num | `4.0` | charts | longest a chart stays up |
| `charts.layout` | str | `"takeover"` | charts | takeover = full frame on the brand dark, like the graphic cards (one of "takeover") |
| `charts.cy` | int | `820` | charts | chart block centre y, px |
| `charts.fade_s` | num | `0.15` | charts | takeover fade in from / out to the picture, seconds |
| `planner.gap_s` | num | `5.0` | planner | longest stretch without a visual change the enhancement planner leaves (plan_enhancements.py --gap overrides) |
| `planner.target_cover` | num | `0.0` | planner | share of the clip (0-1) the recommended B-roll and graphics should cover; after the gaps are closed the planner keeps adding until it is reached; 0 = only close the gaps |
| `planner.prefer` | list[str] | `[]` | planner | kinds the planner picks first when several fit, in order; empty = by score only (items from "broll", "punch", "number_card", "quote_card", "compare_card", "timeline_card", "steps_card", "flow_card", "chart") |
| `planner.broll_s` | num | `2.5` | planner | planned length of a B-roll insert, seconds (at most broll.max_len_s) |
| `planner.takeover_gap_s` | num | `8.0` | planner | shortest time between two takeover graphics the planner recommends, seconds |
| `audio.loudness_lufs` | num or null | `null` | finish | integrated loudness target of the final render (two-pass loudnorm, video copied); null = no extra loudness pass |
| `audio.true_peak_db` | num or null | `null` | finish | true-peak ceiling, dBFS (with loudness_lufs; null = -1) |
| `audio.music.enabled` | bool | `false` | finish | a quiet synthesized drone under the voice (audio_layer.py; plan.audio.bed false = none) |
| `audio.music.prompt` | str or null | `null` | reserved | music prompt |
| `audio.music.bed_db_under_voice` | num | `19` | finish | bed level under the voice, dB (both as integrated loudness) |
| `audio.sfx.enabled` | bool | `false` | finish | the sounds of the scenes and the plan's own cues, each on a visible event (audio_layer.py, plan.audio) |
| `audio.sfx.kit` | str or null | `null` | reserved | SFX kit |
