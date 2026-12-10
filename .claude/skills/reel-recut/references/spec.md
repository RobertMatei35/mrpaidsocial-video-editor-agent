# Edit spec fields (`spec.json`)

Paths are relative to the spec file unless absolute. See `../assets/spec.example.json`
for a full working example.

| field | type | notes |
|---|---|---|
| `source` | path | input vertical mp4 (default canvas 1080x1920) |
| `output` | path | rendered mp4 destination |
| `work_dir` | path | scratch dir for the font, overlay.mov, filt.txt (default `_reel_work`) |
| `font` | path | TTF to use; auto-downloaded from `style.font_url` if missing |
| `width` / `height` | number | canvas size (defaults 1080 / 1920) |
| `duration` | number | source seconds; omit to auto-probe with ffprobe |
| `style` | object | brand styling — see the style table below. Omit to accept the example-brand defaults |
| `banner` | [string] | **optional** — omit it (along with `captions`/`callouts`) for a graphics-free raw cut; the overlay pass is skipped entirely |
| `banner` (styling) | [string] | 1-2 pre-broken lines, uppercased automatically; auto-shrinks to fit width |
| `banner_cy` | number | banner box vertical center (default 320, ~13-23% from top) |
| `banner_end` | number | optional OUTPUT seconds after which the banner disappears (a hook title for the opening beat only); omit for a persistent banner |
| `banner_until` | number | same, in ORIGINAL seconds (mapped through the cuts like captions) — use it when the title must end exactly at a source point, e.g. the end of a cold-open hook, whatever the pause removal takes out before it |
| `banner_fade` | number | seconds the banner takes to fade out before `banner_end` / `banner_until` (default 0 = it pops off). Match it to a dip or transition under it so the title leaves with the picture |
| `overlays` | [{media\|image, start\|at_word, end\|duration, fade, x, y, scale, lead, layer, flash}] | graphics drawn above the banner, under the captions (`layer: "top"`: above everything). `media` (or the older `image`) is a PNG with alpha **or a video with alpha** (ProRes 4444 `.mov`, VP9 `.webm` with alpha, or qtrle `.mov`); see "Overlays" below |
| `captions` | [{start,end,text}] | times in ORIGINAL seconds; text is the cleaned phrase. <= ~6 words, <= 2 lines |
| `captions[].active` | int | optional word-level karaoke: index of the word being spoken, drawn in `highlight_color` at `active_scale`. Emit one caption entry per word state of a page (same text, consecutive windows) |
| `captions[].emphasis` | [int] | optional word indices drawn in `emphasis_color` at `emphasis_scale` for the whole page |
| `captions[].cy` | number | optional per-caption vertical center (e.g. the seam of a stacked split-screen) |
| `callouts` | [{start,end,text,cy,size,suppress_captions}] | accent box shown over `[start,end]` (original time). `cy` default 620; `suppress_captions` = caption indices to hide while it's up so words aren't doubled |
| `silence_cut` | {enabled,noise_db,min_pause,edge,protect} | remove pauses for the tight feel. defaults noise_db -30, min_pause 0.13, edge 0.035 (speech kept each side of a removed pause). `protect` = [[start,end]] ORIGINAL seconds no silence cut may enter — a deliberate pause such as the held beat after the last line |
| `manual_cuts` | [[start,end]] | explicit removals in ORIGINAL seconds (stumbles, bad takes, VAD-planned cuts); merged with silence cuts |
| `words` | path | optional word-timing JSON of the SOURCE (whisper.cpp `-ojf` output, OpenAI `verbose_json`, or a flat `[{text,start,end}]` array). When set, the QA manifest includes source words remapped onto the output timeline — the input seam checks need |
| `fps` | number or `"source"` | output frame rate (default 30). `"source"` probes the input — use it when handing a 60fps master to a client's editor |
| `crf` / `preset` | number / string | x264 quality/speed (defaults 18 / veryfast) |
| `qa_intentional` | object | free-form notes passed through to the QA manifest (things a checker should not flag) |

An overlay with `"dark_background": true` (a full-frame takeover on a near-black brand color) adds
its output window to the manifest's `intentional.blackRegions`, so the QA black-frame check does not
flag the card's sparse first frames. Only that window is excused.

## `style` fields (all optional; defaults are the EXAMPLE brand)

| key | default | notes |
|---|---|---|
| `accent_color` | `#8030F8` | banner + callout box fill (the example brand's purple — use yours) |
| `text_color` | `#FFFFFF` | all text |
| `stroke_color` | `#000000` | caption outline color |
| `font_url` | Montserrat variable TTF (Google OFL) | downloaded to `work_dir` on first run; use a VARIABLE font so named weights work |
| `banner_weight` | `Black` | variable-font named instance for the banner |
| `caption_weight` | `ExtraBold` | for captions and callout text |
| `banner_size` | 76 | base px; auto-shrinks until the pre-broken lines fit |
| `caption_size` | 64 | base px; auto-shrinks/wraps to <= 2 lines |
| `callout_size` | 66 | base px; a callout's own `size` field overrides |
| `caption_stroke` | 11 | caption outline width, px |
| `caption_cy` | 1560 | caption block vertical center (bottom third of 1920) |
| `highlight_color` | accent | active-word fill for word-level karaoke captions |
| `emphasis_color` | accent | emphasis-word fill |
| `active_scale` / `emphasis_scale` | 1.08 / 1.15 | size of the active / emphasis word relative to the page |
| `caption_uppercase` | false | uppercase every caption (also switches captions to the per-word renderer) |
| `banner_text_color` | text_color | banner text; use a dark color on a light accent box |
| `safe_width` | none | px, centered: the widest any caption line, banner box or callout box may run. Set it to keep text off a platform's right-hand button column (TikTok/Reels: about 760 on a 1080 canvas); omit for the plain side margins |

Capture these values off a reference reel when matching an existing style: sample the
box color from a frame, identify the font, note the banner/caption positions as a
fraction of frame height.

## How timing works when cutting
All caption/callout/manual times are in the ORIGINAL timeline. The script removes the
cut spans, then maps every caption/callout window through `new_t()` (cumulative kept
duration) onto the shortened timeline — so captions stay in sync with the tightened
audio automatically. You author times against the raw clip; the script handles the rest.

## Tuning the "talking over myself" feel
- Tighter: lower `edge` (e.g. 0.03) and/or `min_pause` (e.g. 0.11).
- Looser: raise `edge`.
- If the join clicks because of a music bed, raise/lower `noise_db` or set `silence_cut.enabled:false`
  and rely on `manual_cuts` only.
- For literal voice OVERLAP (one phrase crashing into the next), that needs an
  acrossfade chain — not built in; tell the user if they ask for more than butt-together.

## Overlays

`overlays` places pre-rendered graphics (name tags, source credits, HyperFrames cards, charts) on the
cut. Each entry:

| key | notes |
|---|---|
| `media` / `image` | path to a PNG (RGBA) or a video with alpha: ProRes 4444 `.mov` (`-c:v prores_ks -profile:v 4444 -pix_fmt yuva444p10le`), VP9 `.webm` with alpha (`-c:v libvpx-vp9 -pix_fmt yuva420p`), or qtrle `.mov`. VP9 is decoded with libvpx, because ffmpeg's built-in VP9 decoder drops the alpha |
| `start` | ORIGINAL seconds, mapped through the cuts like captions |
| `at_word` | instead of `start`: `"word"` (the first time it is said), or `{"text": "one or more words", "n": 2, "near": 31.5}`, looked up in the spec's `words` file (ORIGINAL time). `lead` = seconds to start before the word |
| `duration` | OUTPUT seconds on screen. Prefer it to `end`, because pause removal shortens an ORIGINAL window. For a video, the default is the video's own length |
| `end` | ORIGINAL seconds, mapped through the cuts |
| `fade` | alpha fade in/out, seconds (default 0.3) |
| `x`, `y` | top-left on the canvas, px. The default centres the media; a full-frame PNG sits at 0,0 |
| `scale` | resize the media first (default 1) |
| `layer` | `"under_captions"` (default: above the banner, under captions and callouts) or `"top"`: above everything, for a transition that must cover the captions too (a white flash) |
| `flash` | `true` declares the overlay's OUTPUT window as `intentional.flashRegions` in the QA manifest: a deliberate flash is two scene spikes a few frames apart, which video-qa otherwise reports as a `flash_frame` |

- A video plays in OUTPUT time from its first frame at the overlay's start, at the output frame rate. Pause removal inside its window does not cut the graphic. If the video is shorter than the window, its last frame holds.
- Pixels where the media is transparent are left exactly as the base video. Verify with a masked PSNR against a render without the overlay.
- Each overlay is recorded in the QA manifest as an `overlay` event with its OUTPUT window.
