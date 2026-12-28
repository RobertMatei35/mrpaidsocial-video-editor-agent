# SESSION LOG — Video Editor Agent

## 2026-11-12 — New skill: pre-shoot-edit (the split-screen edit built before filming)

**Goal:** turn a real pre-shoot build into a skill: a split-screen reel whose B-roll, panel graphics, captions,
storyboard and stand-in previews were all made the day before the speaker filmed, so edit day is only the take.

**Done:** `.claude/skills/pre-shoot-edit/`: `SKILL.md` (clips → comp → stand-in → beats → build/check/look → canvas →
hand-off, plus edit day), references (`comp-patterns.md`, `edit-day.md`, `lessons.md`), `agents/openai.yaml`, a
comp template (`lib.mjs` SPLIT/FULL/VIS with a `card()` builder whose `push()` zooms a post or page card in on the
spoken phrase as far as the safe text area allows, `build.mjs`, `preview.sh`, `framing.json`, a worked example
section), a clip spec example, and scripts `cut_clips.py`, `clip_strips.py`, `standin.py`, `storyboard.py`,
`line_times.py`. `video-edit-pipeline` routes "script ready, no footage yet" to it (Stage 0 lane + routing table).

**Verification:** against the original project, the scripts reproduced its three stand-in word lists and the
placeholder frame byte for byte (and the placeholder's duration), its 28-element storyboard and its canvas beat times
exactly, and two of its clips frame for frame. The template plus the example section built, passed `hyperframes check` (0 errors; warnings of the
same kinds the original build had) and `qa:storyboard`, and rendered; frames were inspected.

**Bugs the tests found, fixed before shipping:** a wall with odd cells (465 px) came out 929 px tall and x264 refused
it (walls now lay out on even cells and pad back to the requested size); the strip sheet crashed on a one-clip group;
a failed section still wrote an empty `index.html`, and `preview.sh` hid the failure behind `| tail` (the build now
refuses to write; pipefail on).

**Also:** `preview.sh` takes `TAG=r2`, because a preview already on the review canvas is never overwritten: a fix
after publishing renders to a new file and goes up as a new version on the same link.

**Lesson (in the skill):** a crop that dodges a creator's burned-in caption in one clip has to be carried to every
other window cut from that source. The strip sheets caught the caption still showing in two montage walls.

## 2026-10-26 — New skill: edits-hook-overlay (native Instagram text, made once, reused on many videos)

**Goal:** Get the Edits app's native text hook onto many videos without opening each one in Edits.

**Done:** `.claude/skills/edits-hook-overlay/`: `make_plate.sh` (black|white plate), `edits_hooks.py` (drives a
template project in Edits over WebDriverAgent: retype, verify label, export, Download, pull the one new camera-roll
MP4), `extract_overlay.py` (difference matte from the two halves: exact alpha incl. anti-aliasing and rounded boxes,
self-checks re-composite error and motion), `apply_overlay.py` (scale/place/time, HLG kept via a generated
SDR709->HLG2020 LUT, SDR -> H.264, audio copied), `make_hlg_lut.py` (reproduces the 0.91-white LUT used on earlier
HDR edits exactly, max diff 0.0, so the 7 MB .cube is not committed). Routed from video-edit-pipeline.

**Validation:** live on a USB iPhone: 3 hooks exported (2 by the script unattended), re-composite error 0.013-0.014/255,
motion 0.2/255; burned onto two 1440x2560 HLG takes, frames checked through an AVFoundation SDR grab; pixels outside
the box within ~1/255 of the source. Owner approved the test output before packaging.

**Gotchas found:** WDA typing at default speed drops letters in Edits (use frequency ~6); new text clips are 3 s (stretch
across the plate); Edits may prompt "export at higher resolution anyway"; ffmpeg filter paths break on apostrophes.

## 2026-10-16 — LF frame checks in the QA engine (TypeSafe Jev)

Added an optional per-frame layer to `qa:video`: overlay text inside a vertical frame's
platform-UI zones (top 14% / bottom 26%), a pasted graphic over a visible face, caption over a
face (LOW), and likeness against a reference photo for AI-clone edits. One Jev request per sampled
frame (1 fps + caption/graphic midpoints, cap 90); ~$0.006–0.011 and 2–5 s per 55–90-frame reel.
The CLI runs it when `TYPESAFE_API_KEY` is set; without the key it is skipped and not counted as
missing coverage. New CLI flags: `--skip-frames`, `--frames-fps`, `--frames-max`, `--frames-size`,
`--safe-zone`, `--no-face-check`, `--likeness-ref`, `--likeness-threshold`; `--require-layers`
accepts `frames`.

Calibration: 48 synthetic composites with exact truth (24/24 text-zone, 24/24 face-cover) and five
finished 9:16 reels. Text-zone hits on the reels were real titles/captions inside the zones
(including several already-delivered cuts); a 2% box tolerance removed line-grazing hits.
Covered-face false alarms came from faces inside screen recordings (p 0.56–0.69) and fell below
the 0.75 bar set from the composites (true covers 0.77+). An independent second-model review found eight edge cases, all fixed with regression tests: a few failed
frame requests no longer produce a cached clean pass (the layer reports degraded, keeps its findings and is
retried next run); a short caption's midpoint now wins over a nearby regular sample and the frame cap thins
regular samples first; `--no-face-check` no longer disables likeness drift; cached findings are keyed to the
output directory and recomputed when their evidence frames are gone; small likeness references and extreme
aspect ratios are fitted/letterboxed to the API's 280 px minimum. Validation: 83 offline tests (82 pass, 1
existing opt-in live skip, 0 fail; 15 frame tests), typecheck clean, scrub grep clean.

Current state: pushed to main on the owner's go after the scrub hook passed. No dependency added.

## 2026-09-28 — A reviewer's ear beat two Whisper passes: read voiced-vs-fricative bands before cutting a stutter

**What happened:** the previous stutter fix kept the first of three bursts as the article "a"; the reviewer heard the word start twice. A 10 ms band-energy read (energy < 1 kHz vs 3–8 kHz, numpy rfft) showed each burst is a fricative followed by a vowel, i.e. an aborted first syllable of the next word, while the article was already inside the voiced tail of the previous word. Whisper large-v3 transcribed both candidate cuts identically on isolated slices, so it cannot arbitrate this. Fixed by cutting from the end of the voiced tail to the true onset; seam verified on the render.

**Lessons (generic; fold after sign-off):**
1. **Stutter anatomy check:** per 10 ms window compute low-band (< 1 kHz) and high-band (3–8 kHz) energy; "fricative then vowel" repeated = false starts of the next word; the cut runs from the end of the last clean voiced stretch to the real onset. Add to `reel-recut` 5b next to the bleep-placement recipe, which uses the same bands.
2. **Whisper is not a tiebreaker between two cuts that differ by one syllable.** When two variants transcribe the same, trust the envelope and the reviewer, not the transcript.
3. **A reviewer note on a seam gets the band read first,** before a re-listen at word level; it is faster and it is the evidence.

**Skills touched:** none edited.

## 2026-09-28 — Applying a two-model audit: stutter fix by isolated A/B, takeover motion rule, phone-scale recordings

**What shipped:** V3.2 of the proof-cards reel with every verified audit defect fixed (see the internal working repo's log for the beat list). Both QA lanes 0 high; whole-file freezedetect clean.

**Lessons (generic; fold after sign-off):**
1. **Fixing a smoothed stutter:** map the cut-time bursts back to source, read a 10 ms envelope, then A/B the candidate cuts as isolated concatenated wavs (keep the first burst as the vowel vs drop all) and transcribe each before choosing; verify the seam on the rendered base by isolated re-transcription. Candidate for `reel-recut` workflow 5b.
2. **Every takeover carries motion, including video takeovers.** A founder's demo clip held on a chat bubble for ~1 s and tripped `freezedetect` even though it is a video; add a slow scale (1.06–1.12 over the window) to any full-frame layer and check the whole file with `freezedetect=n=0.003:d=0.5` before QA.
3. **Screen recordings for 9:16 overlays: 540 px viewport × device scale 2,** not 1080 px at scale 1. Same output size, double the text.
4. **Legibility crops:** a headline card survives the 2.8× phone shrink; body text, charts and desktop layouts do not. Crop to the one sentence that carries the beat and give a still ≥ 1.5 s.
5. **"Proof in frame 1":** when the hook's first frames are messy (hand, blink), a big headline card over the top band covers it and states the conflict before the first word lands.

**Skills touched:** none edited.

## 2026-09-28 — Second-model audit of a delivered master caught a blown take every automated check passed

**What happened:** the reviewer asked for Gemini and ChatGPT audits of the V3.1 master. Gemini 3.1 Pro (video + audio through the Files API) flagged a stutter at 22.8 s; the 20 ms envelope confirms three ~60 ms false starts before "phenomenon". verify_cuts.py, both QA lanes (Gemini flash at 5 fps on a 480p proxy included) and a full large-v3 re-transcription of the master had all passed it: Whisper smooths a stutter into one long vowel. ChatGPT (frame sheets + transcript, no audio) caught a semantic mismatch instead: a founder's demo of a different task playing under a first-person claim about an Amazon order.

**Lessons (generic; fold after sign-off):**
1. **Long function words are the stutter tell.** In the cloud word list, a function word ("a", "the", "of") with a duration > 0.6 s marks a smoothed false start. Add the scan to `reel-recut` step 5b and to `video-qa` layer 2; then re-listen to that window at 20 ms resolution.
2. **Audit the master with a model that hears the audio at full rate,** not only the 5 fps proxy pass; and with a second model that sees frames + transcript for semantic mismatches (a B-roll clip that shows a different task than the sentence claims). Candidate: a `video-qa` "audit" mode with the two prompts in `Videos/meta-muse-bots-0928/audits/prompt-*.txt` (generic parts).
3. **Judge legibility at 390 px, not on the 1080 px comp.** Screenshot cards need the headline to survive a 2.8× shrink; charts and desktop-layout screen recordings do not. Record scrolls at a 540 px viewport with device scale 2.
4. **`codex exec` needs `< /dev/null`** when driven from a non-TTY shell or it waits on stdin forever.
5. **GIFs from brand channels carry watermarks**; check the loop's last frame before using it as a reaction.

**Skills touched:** none edited.

## 2026-09-28 — V3.1 of the proof-cards reel: no text, GIF loops on words, five clips, takeover drift

**What shipped:** the same 63 s cut with every overlay in the top band, no text at all (the creator adds native platform text): 15 screenshot cards up to 1040 px wide, 7 reaction GIF loops timed to the word they answer, 5 video clips (press clips, a founder's product demo as a portrait takeover, a scripted scroll recording of a marketplace results page), three takeovers. Both QA lanes 0 high after one fix.

**Lessons (generic; fold after sign-off):**
1. **A static full-frame takeover is a frozen-frame defect to the QA engine, and it reads dead to a viewer too.** V2 passed only because karaoke captions were animating under it. Rule: every takeover carries motion (a slow scale/translate drift on its cards, a moving glow), verified with `freezedetect=n=0.003:d=0.5` on the rendered window. Candidate for `video-qa` (what to do with a frozen_frames HIGH) and the takeover recipe in `mr-paid-social-short-form-edit`.
2. **GIF sourcing without an API key:** GIPHY's published beta key is banned and Tenor's API is discontinued. The giphy.com site calls `api.giphy.com/v1/gifs/search` with a key visible in its own requests; read it from a headless page (`page.on("request")`) and search from there, rating pg-13, then loop the mp4 to the beat length with `-stream_loop`. Prefer brand/creator/artist GIFs over film and TV frames. Candidate for `broll-capture`.
3. **X post video** is in the syndication JSON (`cdn.syndication.twimg.com/tweet-result?id=…&token=a` → `video.variants`, pick the highest bitrate); portrait 1080×1920 variants exist for phone-shot posts and drop straight in as takeovers.
4. **Scroll recordings:** when Playwright's browser is missing, Puppeteer's `page.screencast()` at a 1080×1920 viewport with an eased `scrollTo` loop gives a clean 30 fps portrait recording; re-encode with a dense GOP before the comp.
5. **A reviewer's "the spot where I say X multiple times" may not exist in the audio.** Check both transcripts for the word and for adjacent repeats, re-listen to the candidate windows in isolation at word level, and if nothing turns up, ask for the timecode on the canvas instead of guessing a cut.

**Skills touched:** none edited. Project scripts: `_capture/giphy-search.mjs`, `_capture/record-scroll-pptr.mjs`, `comp/build-v3.mjs`.

## 2026-09-28 — V2 of the proof-cards reel in a reference creator's grammar (top-band graphics, takeovers, karaoke captions)

**What shipped:** the same 63 s cut re-dressed in the grammar of a reference reel the reviewer named: every graphic in the top ~30% (blue serif pills for hook / section headers / a CTA that holds through the outro, screenshot cards over the cap), three full-frame takeovers (an X thread on dark, a live marketplace page scrolling, an official post on dark), bottom-third karaoke captions with the current word in a blue box, two punch-ins, no SFX. Reviewer explicitly allowed face blocking for this edit. Both QA lanes 0 high; canvas updated in place with both versions in the picker.

**Lessons (generic; fold after sign-off):**
1. **Age-gated reference reels.** A logged-out fetch fails on every route (embed page, share-token URL, yt-dlp, the Apify direct-URL run answers `restricted_page`). The Instagram scraper in PROFILE mode still returns `videoUrl` for the creator's non-restricted posts: pull two same-week reels as style proxies, run the reel-style-clone forensics on them, and say on the canvas which reels were measured. Candidate for `reel-style-clone` §1 (obtain the reference).
2. **The measured system for this grammar** (two reels agree): graphics band = top 30%, pill = blue rounded box + white serif Title Case (two lines, hook has a white sub-pill), cards/stills centred at the top and held 1.5–3 s, takeovers are dark full-frame layers or screen recordings, captions = bold sans 2–4 words at y ≈ 0.76 with the current word boxed in the same blue, few hard cuts, no visible SFX. Reproduced in HyperFrames with GSAP `set` calls per word for the highlight (2 sets per word, ~500 tweens for 234 words: fine).
3. **Captions need punctuation from the segments.** Cloud word lists are bare; align the punctuated segment tokens to the word list (difflib, assign punctuation only on exact normalised matches) to get sentence-aware chunking. Drop trailing periods, keep commas and question marks.
4. **A pop-in reads as a "corrupted title card" to the Gemini layer at 5 fps.** Frame-check the first 15 frames of the render before acting on an L3 visual_glitch in the first 0.3 s.
5. **Downscaled QA tiles lie about glyphs.** A 300 px tile showed "The?"; the full-resolution frame read "The". Confirm any text defect at 1:1 before touching a build.

**Skills touched:** none edited. Project scripts: `_capture/*.mjs`, `_capture/tighten-seams.py`, `comp/build-v2.mjs`.

## 2026-09-28 — Organic "proof cards" reel on HDR phone footage: --sdr render, remuxed audio, a seam-tightening pass

**What shipped:** a 63 s organic talking-head reel (V1 on the review canvas): VAD-planned pause cuts at a 30 ms residual gap, then a second pass measured on the rendered cut that reclaims near-silent room tone the VAD counted as speech (0–50 ms of quiet at every join, from up to 165 ms); 14 image/video "proof" cards (headline crops, X post embeds, the vendor's own press clip, a live marketplace search) floating in the chest band on the nouns that name them; no captions, banner or SFX. Lane: reel-recut raw cut → one HyperFrames comp → both QA lanes (PASS_WITH_WARNINGS, 0 high; Gemini 0 issues) → canvas.

**Lessons (generic; fold into the skills after the reviewer signs off):**
1. **HDR phone footage flips HyperFrames (0.8.86) into an "HDR layered composite" that drops DOM image layers.** The log warns `HDR auto-promotion triggered by assets/base.mp4`; only native `<video>` layers survived and every `<img>` card was missing from the MP4 while `snapshot` showed them all. `render --sdr` restores the standard capture (H.264 BT.709). Verify in pixels caught it: tile frames from the RENDER; a snapshot is not a render.
2. **The renderer's audio mixdown came out 2.6 dB under the base** (−16.2 vs −13.6 LUFS) in both pipelines. For a reel that keeps the recorded level, stream-copy the render's video and mux the cut's own AAC from the assembler (`-map 0:v -map 1:a -c copy`), then re-measure I and true peak.
3. **VAD over-includes room tone at segment edges.** `plan_cuts.py` reclaims only within 3 dB of the floor, so 7 of 23 joins kept 100–165 ms of −43 dB "air". A second pass on the rendered cut (walk out from each join while the 5 ms RMS stays under floor + 9 dB, keep 15 ms a side, extend the source cut, rebuild) reads as one continuous take. Candidate: a `--reclaim-db` option on plan_cuts, or the pass as a script in `reel-recut/scripts/`.
4. **X posts without a login:** `platform.twitter.com/embed/Tweet.html?dnt=true&id=<id>&theme=light` renders any public post; `cdn.syndication.twimg.com/tweet-result?id=<id>&token=a` returns its text, likes and parent for triage. Capture at a 420 px viewport so the text wraps large enough for a phone, and clip from the `User-Name` row to the FIRST `tweetText` (the last one is a quoted post). Candidate for `broll-capture`.
5. **`verify_cuts.py` "CHANGES WORDS" flags at the window edge are artifacts:** a flagged word 0.9 s or more from the seam is the shorter cut window truncating it. Confirm with an isolated 5 s re-transcription of the render around the seam before touching a cut.
6. **Card geometry on a tight selfie:** measure the beard bottom on a 1 fps gridded sheet AND on a 0.33 s strip of the render through the tallest cards' windows; cap card height so the top edge stays below the beard tip when the speaker leans in (here y 1436 of 1920).

**Skills touched:** none edited (fold after sign-off). Project-local scripts live with the media (`_capture/`).

## 2026-09-24 — Reference-grammar edit of an AI-clone clip; canvas symlink guard + single-collection fallback

**What shipped:** a 25 s creator clip (an AI clone of the creator, generated in a node workflow) re-edited in the grammar of a
reference reel: two native-style text stickers, three real-UI devices (cutaway with the base as an inset, a floating node card,
a screenshot dissolve into a top-panel split with rings landing on the three nouns he lists), no captions, no music, source audio
untouched. reel-style-clone forensics → one HyperFrames comp on the untouched base; 4-layer QA PASS; signed off on the canvas.

**Skill changes (this commit):**
- `video-review-canvas/scripts/build-canvas.mjs`: the `argv[1] === import.meta.url` entry guard compared a symlink path with the
  real path, so a working repo that links this pack got exit 0, no output and no `review/`. Now compares real paths.
- `video-review-canvas/assets/data-single.json` + gotchas 9–10: some here.now accounts reject a second Site Data collection
  ("Invalid Site Data manifest"); copy the single-collection manifest over `.herenow/data.json` before publishing.
- `reel-style-clone/references/method.md`: public IG reels via the `/embed/captioned/` page when the downloader is login-walled;
  transpose text positions by the subject's face (a sticker at the reference's y landed on the eyes of a high-framed clone);
  the native text-sticker lookalike as a named device (measured pill geometry, hard on/off).

**QA lessons:** a translucent screenshot fading elsewhere than the panel it introduces reads as "tiled slices"; a 4-frame fade on a
white sticker reads as "a dark box". Both fixed with hard swaps at the exact position.

## 2026-09-17 — Fifth round on the 3:00 organic edit: a censor bleep is placed from the waveform, not from any transcript

The bleep lesson written earlier today (place it from an isolated slice) failed the reviewer the
same way again: whisper large-v3 put the swear 100–150 ms early on the full file and on three
isolated slices alike, and the leading /f/ was almost silent, so a tone timed from a transcript
ended on the vowel. A 5 ms band-energy map (total, <1 k, 1–3 k, 3–6 k, 6–8 k) reads the phonemes
directly — vowel = loud low band, stop closure = fall to the floor, /t/ release = high-band burst —
and the window runs from the end of the previous vowel to the next word's burst. reel-recut's
paragraph is rewritten to say so. Also: a shared element's exit tween from one window overran the
next window's entrance (the takeover backdrop was invisible under the brand wall for a whole round);
the "key off the next window's start" rule in video-edit-pipeline now names shared elements.

## 2026-09-17 — Fourth round on the 3:00 organic edit: two more generic lessons

A range replace between two section comments in a generated composition deleted a third block that
sat between them; `hyperframes check` passed and the render was clean, the overlay was simply
absent until the frame sheet was read against the storyboard. video-edit-pipeline Stage 6 now says:
patch by unique markers, then grep the generated page for every element id the storyboard names,
and read the sheet for what should be there, not only for defects. Same round: two overlay windows
150 ms apart let the first one's banner re-show land inside the second — key exits and re-shows
off the next window's start. reel-recut's long-take traps gained the censor-bleep twin of the
transcript-drift trap (bleep 350 ms early from the full-file pass; the slice emitted "fuck-ton" as
one token, so match by prefix).

## 2026-09-17 — "Glitchy" meant the seams: measure clicks, declick in one graph, cut both streams from one grid

A reviewer's "super glitchy, skips around" on a 116-cut organic reel was neither the render nor the
bitrate (both measured first). It was the butt-joins: 47 of 116 seams jumped >0.05 full-scale.
Whisper-based seam QA cannot hear a click. Fixed by building the audio in one filter graph with
per-span fades and cutting the video frame-exact against the source's real frame grid; the two
streams now agree to the sample. Two wrong turns are recorded in reel-recut's new section so they
are not repeated: per-segment encodes + stream-copy concat (AAC padding stalls every seam), and
cutting audio and video with different rounding (drift). video-review-canvas gained "cap the
review encode" (a 21 Mbps peak stutters on a phone even when the file is perfect).

## 2026-09-17 — Revision round on the 3:00 organic edit: two generic lessons

Working-repo project; details in that repo's log. Kept here as process:

- **Many concurrent `<video>` players break caption clip-gating in the renderer** — ~30 players
  stacked every past caption; 5 did not. Pre-composite walls into one video (ffmpeg `xstack`).
  Added to video-edit-pipeline's culture rules.
- **Never index a list you have sorted** — takeover blocks read `TK[2]`/`TK[3]` after the list
  was sorted by time; a grep of the generated timeline (exit scheduled before entrance) caught it
  before render. Look up by id.
- Public-profile listing via `yt-dlp --flat-playlist` (dates + view counts, no login) is a reliable
  source of a creator's own back catalogue when the platform's grid page refuses automation.

## 2026-09-17 — A 4:18 → 3:00 organic edit exercised reel-recut and broll-capture at length

Working-repo project (the retrospective reel); details and the canvas in that repo's log. Generic
lessons folded into the skills:

- **reel-recut**: `build_reel.py` cannot render past ~120 keep spans (ffmpeg expression parser
  limit) — recovered via the concat demuxer from the manifest's cut events. The manifest's
  remapped words drop edge words; the render's own fresh transcription is the word map. Manual-cut
  edges must come from isolated source slices, not the full-file pass; six of six edges were wrong
  from the full file and exact from slices. Each is now a gotcha in the skill.
- **broll-capture**: tsx's `__name` helper breaks `page.evaluate(fn)` (pass strings); TikTok's
  grid never renders for automation; Instagram's grid scroll is an inner container (static take);
  frame-tiling every take caught both.
- **Composition**: a keep-callouts-apart rule must sort callouts by their word time first — the
  script order is not the list order ("superpower" precedes "focused"), and an unsorted rule
  scheduled a callout's exit before its entrance so it never left. Measure chin position through
  every callout window with face landmarks on the RENDER; v1 clipped the chin on 8 of 14.
- Follow-up: make `build_reel.py` render via the concat demuxer itself (task chip filed).

## 2026-09-16 — Recap Video skill from a completed event edit

**Goal:** Turn the complete production and revision workflow of an event recap
into a reusable skill in this pack.

**Done:** Added `recap-video` with reference forensics, B-roll cataloging,
per-line multi-take selection, disfluency-aware editing, split/full composition,
source-anchored revisions, SDR/HLG handling, measured sound finishing and QA
adjudication. Added a portable Python assembler with versioned EDLs/word maps,
explicit veto/raw ranges, exact frame/sample trims and protected outputs. Wired
the lane into `video-edit-pipeline`, ARCHITECTURE and the README catalog.

**Decisions:** Use final implementation and reviewer corrections ahead of
superseded reference directives. Treat crop coordinates, colors, music gain and
montage counts as adaptable settings. Preserve approved substantive copy and
require actual clearance for restricted slide content. Keep source media,
private session history and client details outside this public pack.

**Validation:** Skill frontmatter, UI metadata and reference links pass. An
independent scenario review checked multi-take selection, restricted slides,
quiet tails, partial repeats and revisions; its approved-ending clarification
was applied. Assembler synthetic tests pass at 30 fps / 44.1 and 48 kHz, including
cross-rate resampling, exact frames/PCM samples, rendered reorder pixels, repeated
source word occurrences, overlap/veto/raw behavior and overwrite refusal. The
original edit's inputs also pass planning in an isolated temporary project;
no source media was modified. Independent code review found the existing QA
adapter's forward-source-order and fixed-geometry assumptions; the skill now
requires an occurrence-based seam audit for reordered/reused takes and avoids
the generic chronological pacing helper on recap revisions.

**Failed / why:** The system Python lacked PyYAML for the skill validator; used
an isolated temporary validation environment. No runtime dependency was added
to the assembler.

**Current state at a glance:** Recap Video is implemented, validated and linked
into the pipeline. Repository changes are scoped to this skill and its catalog,
route and documentation. Remote publication is separate from this local addition.
**Next:** Use `recap-video` on the next event recap; retain the documented QA
adapter limitation until per-occurrence boundary support is implemented.

## 2026-09-16 — New skill: `talking-head-image-overlays`, deconstructed from a reference reel and proven on unrelated footage

A creator-supplied reference reel (82 s, 720x1280) was taken apart by measurement, the style was
rebuilt on a completely different talking-head video, and the result became a new skill. Five
forensic passes ran in parallel over ffmpeg evidence (2 fps contact sheets, full-res before/after
pairs at every detected change, spectrogram + waveform + word-level transcript), then three
adversarial checks.

**The headline: the reference has ZERO camera cuts.** One continuous 82 s take; every visual
change is a composite. Scene detection returning nothing was the finding, not a failure — the
lesson is now in `method.md` §1, along with the fact that the events list built that way missed
6 of 34 container transitions.

**What the measurement overturned.** The naive read (a persistent serif title, overlays that
never touch the face) was wrong on both counts. The serif appears exactly twice — an opening
plate 0.000–2.533 s and a CTA banner from 75.400 s to the final frame — with a bare top band for
the 73 s between. The designed cards are opaque 80%x80% takeovers that bury the speaker for ~35%
of the runtime, and two image rects cut straight through his eyebrows: **the reference has no
face-avoidance logic at all.**

**Two measured rules worth keeping.** Captions are not centred per line — each *sentence* is a
block centred on its widest line with every line left-aligned to that edge (verified on 11
sentences, predicted-vs-measured left edge within 1 px). And the CTA banner leads its own keyword
by 3.34 s: it lands on the first CTA verb of the outro and never leaves.

**The audio finding was the most surprising: there is no sound design at all.** No music bed (gap
floor varies 20.5 dB across 35 pauses; a bed pins it to 2–3 dB) and zero SFX on any of the 28
overlay events — seven overlays pop into near-digital silence. −14.8 LUFS, −0.6 dBTP, and 15.3%
of runtime retained as pauses with breaths left in.

**Proving it on other footage surfaced what the deconstruction could not.** The test video's base
cut had been silence-cut to *zero* air, the exact inverse of the style, so a new base was built by
capping each pause at 0.25 s rather than removing it (44.8% silence → 12.5%, 88.6 s → 57.4 s).
Four renders to solid:

1. **v1** — a guessed face floor of 402 px squeezed portrait inserts to a 163 px sliver.
   Measuring the real thing over 57 frames gave min eye line 704 → floor 680, a 278 px error.
   That measurement is now `scripts/measure-face-band.py`.
2. **v2** — the pill overflowed its fixed box and the CTA ran off frame; both auto-size now.
3. **v3** — a narrow insert bottom-anchored to the eye floor landed on the subject's cap and read
   as a hat. Hence two floors: wide sources may reach `EYE_FLOOR`, narrow ones must clear
   `HEAD_FLOOR`. The reference never hit this because its inserts were all landscape.
4. **v4** — captions still ran off frame because widths were measured before the webfonts
   loaded. Gating on `document.fonts.ready` fixed it. This bug survived two full renders and is
   now a named trap.

Mastering to −14.5 LUFS took the QA engine from PASS_WITH_WARNINGS to PASS, and hit the repo's
own logged zsh trap (`$M:linear` → `Invalid chars 'inear=true'`) on the way.

**Skills touched.** New `talking-head-image-overlays/` (SKILL.md, `references/style-system.md`,
`references/method.md`, `scripts/measure-face-band.py`). `video-edit-pipeline` gained the lane in
its routing table, its Stage-0 lane list and its description. ARCHITECTURE.md updated.

**Follow-up the same session — the measurement script was wrong and got replaced.** An
independent pass using Apple's Vision framework on all 1722 frames (not a 1 fps sample)
validated the eye floor (708.7 vs my 704) but broke the head floor: true min cap top was 452,
not the 528 a 1 fps luminance grid reported. The delivered render is unaffected — its two narrow
inserts run 10.0-15.6 s where the cap floors at 560 and 548, so a bottom edge of 520 clears by
28-40 px, verified per-window — but the RULE as first coded was unsafe on any take whose
highest-head transient falls inside an insert.

Two attempts to patch the heuristic both failed loudly, which is the useful part: taking the
first dark row from the top grabbed a framed print on the wall (124 px too high), and anchoring
on "densest dark row" grabbed a black t-shirt. `scripts/face-landmarks.swift` (Vision, compiled
on demand) is now the primary measurer, with the luminance path kept only as a gated fallback.
The gate is a rigid-head invariant: `(eye-cap)/(chin-cap)` must be near-constant for one person,
so a high CV proves the segmenter measured something that is not a head. Vision scores 3.4 % on
this footage; the two heuristics scored 9.3 % and 50.5 % and are correctly refused.

**Lessons kept (generic):** (1) a validation invariant that is independent of the thing being
measured catches silent failure that eyeballing three frames does not; (2) the binding constraint
in a talking-head take is almost always a sub-second transient at record start or stop, so a 1 fps
grid is not a measurement; (3) flooring each insert over its own window rather than the whole take
buys back real height, here ~100 px.

**Lesson kept (generic):** *a style's geometry is two different things.* Card geometry was rigid
to the pixel across seven instances and transfers verbatim; the image band was never fixed and
must be re-derived from each subject's own eye line. Copying the second kind is how a clone ends
up with a 163 px sliver, or a graphic hat.

## 2026-09-02 — This pack becomes the only home for video editing; the working repo symlinks in

**Decision (the user):** every video-editing skill, script and process lives here, and only
here. The private working repo keeps the videos (its `Videos/<project>/` folders, organised as
before) and exposes this pack's skills through relative symlinks (`.claude/skills/<name> →
../../../../Video Editor Agent/.claude/skills/<name>`, a `link-video-editor-skills.sh` helper
there re-links new skills). Improvements from real edits are written here as generic process;
the personal layer (brand, machine paths, reviewer habits, clients, fees) lives in the gitignored
`MASTER_CONTEXT.md`. **Flipped public later the same day** (see below).

**Done**
- **Merged** the working repo's newer `branded-ad-edit` content into this copy: the automated
  4-layer QA step (with mastering + the SFX-only audit), canvas delivery via
  `video-review-canvas`, and gotchas 21–30 (empty card hosts, SFX-only render, kit scaling,
  narrow-viewport captures, PNG scroll b-roll, true-peak mastering…). `reel-recut` and
  `video-review-canvas` here were already generic supersets; the user-specific values they
  had dropped (accent colour, fonts, canvas eyebrow/author) now live in MASTER_CONTEXT.
- **Moved in three skills**, genericized: `hook-splitter` (one long composite → N hooks),
  `arcads-video-edit` (multi-take demo → EDL base cut → graphics pass; absolute paths →
  `GEN`/`OUT`/`PROJECT_DIR` env, workspace ids → `ARCADS_PRODUCT_ID`/`ARCADS_PROJECT_ID`, the
  reviewer's name and pronouns → "the creator / the reviewer", the internal copy-review bot →
  "a copy review"), `ai-audio-sound-design` (AI-actor ambience/reverb/bleeps).
- **Ported the QA engine** as `tools/video-qa` — a standalone node package (tsx, zod, dotenv)
  with its own `package.json`, `cli/qa-video.ts` + `cli/inspect-video.ts`, and `src/env.ts`
  (reads `.env` from the invoking directory up to root, then this pack; resolves CLI paths
  against `INIT_CWD` so `npm --prefix … run qa:video` works from any working repo).
  `openai-transcribe.ts` replaces the working repo's shared OpenAI service; the layer cache
  moved under the engine dir. **Verified:** typecheck clean, 14/14 tests, and a parity run on a
  real 100.7 s reel (33 dialogue cuts) reproduced the previous engine's report exactly
  (PASS — 0 critical / 0 high / 0 medium / 24 low).
- **Projects directory** concept: MASTER_CONTEXT § Projects directory + `VIDEO_PROJECTS_DIR`;
  `video-edit-pipeline` Stage 0 now picks the lane (branded / reel-recut / arcads-video-edit /
  hook-splitter / ai-audio-sound-design) and creates `<projects dir>/<slug>/`.
- **Public hygiene:** `scripts/scrub-check.sh` (secrets, private hosts, personal paths,
  e-mails, review slugs, fee amounts, media, gitignored deny-list) wired as `.githooks/`
  pre-commit + pre-push; `MASTER_CONTEXT.md` is now gitignored (it was designed as the
  personal layer but was never ignored — a public flip would have shipped it).
- Homebrew ffmpeg/ffprobe fallbacks in `reel-recut`, `video-review-canvas`, `hook-splitter`
  (non-login shells on a Mac often lack `/opt/homebrew/bin`).
- README, CLAUDE.md, ARCHITECTURE.md, SETUP.md (§0, §6b, §10c, §12, §13), `check-setup.sh`,
  `.env.example`, `MASTER_CONTEXT.template.md` (projects dir, hard rules, machine/keys) rewritten
  for working-folder mode. The earlier uncommitted `hook-variations` + `naming-convention` work
  is included in this commit.

- **GPT review (Codex) of the commit:** 11 findings, 9 applied — the scrub check now scans the
  STAGED blobs (not the working tree), the secret / e-mail / review-slug patterns are broader and
  the deny-list matches case-insensitively; `arcads_gen.py` resolves `ARCADS_PRODUCT_ID` /
  `ARCADS_PROJECT_ID` after the `.env` is loaded (they were read at import time and the legacy
  `PRODUCT_ID` name was the only one honoured); `transcode-clips.sh` is bash + nullglob;
  `inspect-video --out` resolves from the invoker; three all-caps brand eyebrows and one internal
  project path genericized. Declined: renaming the `palmier` QA lane (a third-party editing tool,
  not a client) — kept.

**Lessons kept**
- BSD `sed` has no `\b`: a rename silently did nothing; only the typecheck caught it. Always
  typecheck a ported package before trusting a green install.
- A scrub script must exclude itself from the scan, and a deny-list must not contain the
  public org's own name.
- "Verify in the medium the reviewer consumes, with a different tool than you built with" is
  now a CLAUDE.md rule, not just a hook-variations note.

**Public flip (same day).** Before flipping, every unique blob in the repo's history (180 blobs, 9
commits) was scanned for secrets, private hosts, personal paths, e-mails, review slugs, fee amounts
and deny-list names: no hits beyond the scrub script's own regex text and brand eyebrows in old
versions of files already genericized; `.env`, `MASTER_CONTEXT.md`, the deny-list and media were
never committed. `gh repo edit --visibility public`, verified anonymously. From here on **every push
publishes** — the pre-commit/pre-push scrub is the gate; `SCRUB_ALLOW=1` only with a stated reason.

**Next**
- The working repo is writing a user-specific wrapper skill for its organic-reel takeover lane;
  once that session finishes, distil the generic lane (base cut first, one comp, speaker in a
  circle PIP, "pointing at the screen" sections untouched) into `reel-recut/references/`.
- Run the pipeline end-to-end from the working repo on the next real edit and log what breaks.

Append a short dated entry after every significant session: what was
edited/decided/shipped/broken, skills touched, lessons kept.

---

## 2026-09-02 — two new skills: hook-variations + naming-convention

Both distilled from a real batch job in the private working repo: 21 hooks × 2 body cuts = 42
ad variants, built, verified, renamed and delivered on two review canvases.

**`hook-variations`** — one body + N hooks → one standalone video per hook. The join is four
lines of ffmpeg; the skill exists because those four lines produce files that are broken on
the user's disk while looking correct in every tool you would naturally reach for. Four
traps, three of them silent:
1. the concat demuxer does not rescale the second file's timebase (a 121s file reported 236s)
2. AAC audio overruns its video, and the offset comes from the container, so the body lands
   off the frame grid and stays lip-sync drifted
3. **different SPS/PPS between the halves** — one `avcC` cannot describe both, so the file
   plays in ffmpeg and FREEZES after the hook in QuickTime. This one shipped
4. hooks off a raw mix sit 10–20 LU under a loudnormed body

**The QA lesson is the reason the skill is worth having.** The broken batch had passed a
thorough check: every frame decoded, pixel-identical to source, constant 30fps, zero audio
lag. Build and check both used libavcodec, which honours in-band parameter sets that
AVFoundation ignores. *A check that shares a blind spot with the thing it checks proves
nothing.* `verify_variants.py` now shells out to `avtest`, a small Swift
`AVAssetImageGenerator` probe, and decodes 12 points per file with QuickTime's own decoder.
This is the repo's "verify pixels, not intentions" rule sharpened: **verify in the medium the
user consumes, with a different tool than you built with.**

Also captured: `ProcessPoolExecutor` workers do not inherit module globals under `spawn`, so
a verifier reading its paths from globals checked the wrong folder while printing the right
labels — 21 confident "ALL PASS" lines about files nothing had opened.

**`naming-convention`** — the filename carries every axis that varies, plus a stable sort
key. `hook-07-lookalike-cinematic-body-unedited.mp4`. The load-bearing half is
*verify the facts before baking them into 40 files*: two products in that batch were
mislabelled upstream (a "sparkling water" hook was really a cap — the upstream title had
named the reference **video**, i.e. the style reference, not the product; a "Gut Check" hook
was really the Thumb-Stopper bar). The reliable source was the generation tool's own prompt
panel, not the ad frames, which are close-ups that crop wordmarks.

**Scripts are tested, not just written.** `probe_join.py` ran against the real 21-hook set and
reproduced the manual findings exactly; `build_variants.py` + `verify_variants.py` built and
passed a variant end to end (12/12 AVFoundation, body pixel-identical, PSNR 54.7 dB);
`rename_batch.py` renamed and then reported "already named" on a second run. Two bugs were
caught in that testing and fixed: ffprobe returns fields in its own order, so positional csv
unpacking mis-assigns them (use key=value or json), and a leftover dead call.

Improvement over the original session code: the builder now **stream-copies hooks whose
`avcC` already matches the body** and only re-encodes the ones that differ — the session
version always re-encoded.

Registered both in `video-edit-pipeline` (routing table + a new Stage 6b) and ARCHITECTURE.md.
Upstream for producing the hooks themselves is `hook-splitter` (now in this pack).

Append a short dated entry after every significant session: what was
edited/decided/shipped/broken, skills touched, lessons kept.

---

## 2026-08-29 — Repo created

Skill pack distilled from a real production edit: a 4-round talking-head ad
edit that was style-cloned from a reference reel, sound-designed with
ElevenLabs (SFX kit + music bed), tightened with 5 surgical EDL cuts, and
shipped through a here.now canvas review loop (timeline comments read back
per round, new file per version, same review slug) to sign-off.

Skills written (9):

1. `video-edit-pipeline` — master orchestrator for the end-to-end pipeline
2. `branded-ad-edit` — raw talking head → finished branded motion-graphics ad
3. `reel-style-clone` — reference reel → STYLE-GUIDE.md + build directives
4. `sound-design` — ElevenLabs SFX/music, audit, style-matching, mixing math
5. `video-qa` — 4-layer QA on compositions and rendered MP4s
6. `video-review-canvas` — here.now review page + notes readback
7. `edl-tighten` — silence/pacing cuts with full timeline remap
8. `reel-recut` — spec-driven short-form recut style
9. `capcut-export` — layered CapCut draft export (schema patch WIP)

Also created: README.md, CLAUDE.md, ARCHITECTURE.md,
MASTER_CONTEXT.template.md, .env.example, .gitignore, footage/ and outputs/
placeholders.

## 2026-09-02 — organic reel from a generated likeness, two looks, one generator; reel-recut gains `map-words.py`

Two organic reels built from the SAME 30 s script, each a Seedance 2.5 talking head generated from
a different reference clip (a locked-off studio shot and a handheld selfie), so the only variable
between the two edits was the footage. Lane: `reel-recut` raw cut (silence cut to a ~50 ms residual
gap, 22 cuts per look) → one HyperFrames generator shared by both projects (`build.mjs <project>`,
per-look geometry in a `look.json`: PIP scale/anchor, split anchor, clip names) → both QA lanes →
review canvas. Six beats: face-only hook, PIP reveal with the real reference clip and voice card
wired into a model node, full-face breath, a split with 30 s vs 15 s bars + a strip of output
frames, a PIP terminal receipt, the comment callout with a DM mock. 44 SFX hits, no music bed.

**Skill change — `reel-recut/scripts/map-words.py` + workflow.md § 3b.** The manifest-lane seam QA
reported 4 HIGH "clipped word" issues on the studio cut; isolated re-probes heard every word
intact. Root cause was the word map, not the cut: a full-file whisper.cpp large-v3 pass smeared
onsets INTO the silences (a phrase-initial word placed 0.7 s inside a silencedetect span), and
transcribing each 1–2 s keep span in isolation was worse (token offsets collapse to the segment
start on short clips; it hallucinated words). Cloud whisper-1 word times ran a consistent ~0.15 s
late and never smeared; the silencedetect edges are the true onset of every phrase-initial word.
The script combines the two (shift, assign to keep spans, snap span heads, drop words that only
exist past the media end) and writes the cut-time word map a comp anchors on plus the QA-lane
shapes. Same cuts, regenerated manifest: 0 issues on 22 cuts, both looks.

**Lessons kept (generic):**
1. **A caption whose window straddles a mode change lands in the wrong mode.** A full-mode caption
   that starts before a PIPIN stays at the bottom through the takeover and crosses the circle (the
   face). Split the phrase at the boundary or null it when the graphic already carries the words.
2. **Full-mode chips must sit above the video layer.** Anything below the `#vclip` z-index is
   invisible whenever the video is full frame; it only shows inside takeovers.
3. **Two CSS classes with the same name in one generator** (a reveal chip wrapper and the terminal
   rail chips both called `.rchip`) silently override each other; the flex centring vanished.
4. **A hit anchored on the last word before a silence cut never plays.** The studio cut left 0.09 s
   between "voice" and the next phrase; everything anchored there fired after the PIPOUT. Anchor on
   the word two or three back and let it hold.
5. **zsh eats `$var:l`** (`offset=$off:linear=true` reached ffmpeg as `0.37inear=true`). Brace every
   variable that is followed by a colon.
6. **The hyperframes QA lane over-flags silence-derived cuts** (it treated a 30 ms "came out" word
   pair as a repeated word); the manifest lane with accurate source words is the authority there.
   Verify any flag with an isolated re-probe of the RENDER before touching a cut.
7. AI-actor audio arrived at −27 LUFS on one look and −16 on the other; normalise the base to
   −14 LUFS before the comp so one SFX gain table serves both, then limiter-master the render
   (`-c:v copy`) and re-measure — the SFX sum pushed the raw render to −0.1 dBTP.

## 2026-09-18 — Repository improvement audit

Reviewed the pipeline, setup, review canvas, recent production lessons, and QA engine
to recommend additions; no implementation changes were requested. Highest-value candidates:
review-note resolution with version comparisons and rendered evidence; storyboard coverage
validation; offline regression fixtures for real editing failures; resumable project state;
a reusable footage catalog; and a one-command setup/demo path. QA follow-ups include
configuration-sensitive cache keys and explicit reporting of incomplete layer coverage.
The long-cut renderer limitation and recap per-occurrence seam checks remain open concerns.

Validation: the existing QA engine TypeScript check passes. Full media tests, generation,
publishing, and external API calls were not run. Existing review-canvas edits were preserved;
this audit only appends this log entry. Architecture is unchanged.

## 2026-09-18 — Implemented the six repository improvements

Added a versioned review canvas with replies, resolution history, paired rendered
evidence and synchronized comparison; retained existing download support and
append-only shared notes, plus an explicitly local offline mode. Added storyboard
ID/timing coverage with actual MP4 samples, a resumable project ledger with hashed
artifacts and immutable render approvals, and a searchable local footage catalog
with transcripts, tags, restrictions, usage history and contact sheets.

Added idempotent setup, an offline synthetic demo, a seek-capable local review
server, a unified regression runner and CI. Hardened QA cache identity, partial
coverage reporting, reordered/reused EDL boundaries, caption overlap detection and
fresh frame evidence. Replaced the long-cut render graph with bounded batches,
exact frame/sample accounting and a single final AAC encode. Updated pipeline,
recut, recap, QA and review skills, setup instructions and architecture.

Validation: 85 tests passed, with one live transcription test explicitly skipped;
TypeScript and recap media smoke checks passed. Real renders exercised 128 spans,
single-frame rational-FPS cuts and both recap sample rates. A fresh-copy setup/demo
and idempotent rerun passed. Browser inspection verified frame-aligned before/after
comparison and note persistence after reload. Storyboard samples are evidence for
human inspection, not an automatic claim that CSS/GSAP content is visibly rendered.
Live hosted review storage and external AI services were not exercised; nothing
was published, committed or pushed. Existing workspace edits were preserved.

Lessons: static HTTP servers need byte-range support for reliable video seeking;
failed frame extraction must never reuse an earlier PNG; and one-frame concat
segments need explicit frame-derived timestamps to preserve exact duration.

## 2026-09-18 — GitHub publication authorized

User requested committing and pushing the completed repository improvements to
`origin/main`. Refreshed the remote and confirmed the branch has no incoming
commits; publication also includes eleven previously unpushed local commits.
Retained the successful 85-test integration result, TypeScript/media checks and
five skill validations. Rechecked whitespace and public-repository hygiene before
committing. Media, credentials, local review storage and personal configuration
remain ignored. No architecture or implementation changes were needed for this
publication step.

## 2026-12-03 — Windows setup; ffmpeg 9 filtergraph-file fix

New-machine setup on Windows (Git Bash): video-qa deps installed, whisper.cpp CPU build
plus `ggml-small.en` installed outside the repo and exposed via WHISPER_CLI / WHISPER_MODEL.
ffmpeg 9 rejects `-filter_complex_script` ("Unrecognized option"), which broke every
reel-recut and recap-video assembly. `cut_timeline.py` (reused by `build_reel.py`) and
recap `assemble.py` now emit `-/filter_complex <file>` on ffmpeg >= 7.0 and the old
option below that. Validation: video-qa 47 pass / 1 skip (was 45 pass / 2 fail); the
integration demo's recap assembly now renders and verifies. Remaining integration
failures (symlinks, chmod 0600, Python spawning `npm` without `.cmd`, serve-review setup)
are pre-existing Windows portability gaps, unchanged by this fix.

Lesson: version-gate ffmpeg CLI flags; a dropped option fails every render at once.

## 2026-12-03 — Podcast → top-5 vertical clips (reel-recut + local review canvas)

Five 9:16 clips (32–52 s) cut from a public 16:9 interview podcast, delivered on the local
review canvas (`scripts/serve-review.py`), all video-qa PASS_WITH_WARNINGS (low only),
−14.3 to −14.9 LUFS. Built with a per-project reframe script (shot-cut detection, per-shot
crop boxes, linear pans, top/bottom stacks for dialogue when the source has a two-shot)
feeding reel-recut. reel-recut `build_reel.py` gained per-word karaoke captions
(`captions[].active` / `emphasis` / `cy`), `caption_uppercase`, `banner_end` (hook title
for the opening beat only) and `banner_text_color` — documented in `references/spec.md`,
not yet committed.

Lessons:
- Podcast sources burn in their own graphics (fact-check boxes in the lower third, tweet
  cards, charts on one half). They fade in ~0.5 s before a detector sees them: crop the
  whole shot around them, not just the detected window.
- A stacked dialogue layout needs a source two-shot; single-camera dialogue gets the
  crop on whoever is on camera. Don't borrow footage from other moments to fake a stack.
- Platform auto-captions + one global offset beat whisper.cpp word times (±0.15 s vs
  ±0.2 s; DTW was worse) for karaoke timing. `yt-dlp --download-sections` starts at a
  keyframe, so fit the offset per segment.
- End a clip on a complete line; a trailing "Okay" orphans a caption (QA HIGH).

## 2026-12-03 — Podcast clips v2 (first reviewer round, applied to all five)

Reviewer notes: reframes too frequent and rough; close-ups over-zoomed with the head cut; endings
rushed; wants a spoken cold-open hook matching the bold-claim title; cleaner colour use. v2 of all
five clips delivered beside v1 on the local canvas (canvas `versions` list), video-qa
PASS_WITH_WARNINGS (only finding above low: the deliberate end hold read as dead air), −14.3 to
−14.9 LUFS. reel-recut `build_reel.py` gained `silence_cut.protect` (a pause no silence cut may
enter) and `banner_until` (title end in ORIGINAL seconds); documented in `references/spec.md`,
not yet committed.

Lessons:
- Full-height 9:16 crop is the default; hide burned-in source graphics with a bottom fade into the
  brand background rather than zooming past them. A source close-up camera gets a wider (3:4)
  window padded with the background, so the head stays whole.
- Rough reframes were mostly pause cuts, not crop changes: min_pause 0.6 / edge 0.15 took clips
  from up to 24 jump cuts to 4–8.
- Long single-camera shots need face tracking (OpenCV YuNet, 8 samples/s) and a "lazy camera":
  fixed crop while the face fits, a smoothed push only when it leaves a dead zone. When the source
  camera itself pans, follow the face closely instead. Lock the crop when a second, partial face
  wins the "largest face" vote.
- An end hold must stop before the next camera cut with ≥0.1 s margin (shot detection jitters by
  a frame), then freeze the last frame; check the hold frames, not just the last word.
- Transcript corrections can be two words ("to9month" → "to 9-month"); the caption cleaner must
  keep inner spaces.

## 2026-12-04 — Podcast clips v3 (second reviewer round)

Reviewer: the blank dark band under the picture, a rough hook -> clip cut, and no speaker names.
v3 of all five on the local canvas (v1/v2 still selectable): picture to the bottom with a soft
caption bed (solid fade only under the source's burned-in boxes, eased with them), the hook dips
into the brand dark and the clip rises out of it (0.3 s silent tail + 0.3 s lead), name tags from
the episode description. QA: only the intended silences (join dip 0.64–0.75 s, end hold) flagged;
−14.3 to −15.0 LUFS. reel-recut `build_reel.py` gained `banner_fade` and `overlays`
(`duration` in output seconds); documented in `references/spec.md`, not yet committed.

Lessons:
- Scan the source for burned-in graphics (1 fps contact sheet + a white-pixel metric) before
  designing the frame; a permanent mask for occasional boxes costs a third of the picture.
- A shade that hides a source graphic must cover the frozen end hold too, and must outlast the
  graphic's own fade-out (measure it; ~0.7 s here) or a ghost shows for a few frames.
- Anything that must be READ (a name tag) gets its on-screen time in output seconds; pause
  removal silently shortens a window authored in source time (one tag fell to 1.7 s).
- ffmpeg `tpad=start` after a concat adds frames without shifting later timestamps; re-stamp
  with `setpts=N/(FPS*TB)` or the frames collapse at the encoder (vertical came out short).
- Protect a deliberate join pause from the last spoken word, not from the hook's end mark, or
  the pause trimmer leaves a jump cut just before the dip.
- A name tag over a stacked layout lands on the lower panel's face: place it per layout.
- Post kit (same day): covers = a cold-open frame with the hook title, the karaoke strip patched
  from the pre-caption vertical at the mapped time (feathered mask) so only the title shows;
  post captions from the clip's own transcript, credit line in each, no emojis / em dashes.

### 2026-12-04 (later): clip 2 v4 test: show source graphics instead of shading them
- Reviewer asked: include the tweet / on-screen graphic, with bars if 9:16 can't hold it; used a
  TikTok safe-zone explainer as a loose reference (safe box x 120-960, y 280-1600; right-hand
  button column from ~x 875 below y 680; top 260 / bottom 320 are UI).
- Project build script: new `wide` shot (source window at full height, scaled to the canvas
  width, on the brand dark; captions/title in the dark under it), rendered from 4K in YUV with a
  0.5 s eased zoom out of / back into the neighbouring 9:16 crop; the caption bed fades across
  the zoom so it never pops. Applied to the Elon tweet and the DOAC context box; shades removed.
- reel-recut `build_reel.py`: new `style.safe_width` (centered max width for captions, banner,
  callouts); clip 2 uses 760. Documented in references/spec.md.
- Hook moved 2.3 s earlier so the tweet is on screen under the title; two pauses tightened.
- Lessons: fit the graphic inside the button-column-free width, not just the frame (the first
  tweet window put "appealing" under the like button); auto-caption onsets and whisper word
  times both disagreed about a fast "so, you know" - the 50 ms energy envelope settled it.
- Pending the reviewer's verdict before rolling out to clips 1, 3-5 or into the skills.

### 2026-12-04 (later): v4 style approved, applied to clips 3-5 (1-2 already posted)
- Clip 3: its chart (a split speaker + chart layout in the source) is now stacked panels: chart
  in the safe zone, caption band under it, speaker below (`panels` shot in the project script).
  Clips 4 and 5 have no source graphics; they get the safe-width text only.
- Titles: two-line titles could not fit `safe_width` 760 above the 50 px floor (the floor won
  silently, box ran to x~990); broke them into 3 lines (56-63 px, larger than before). build_reel
  now warns when the floor overrides `safe_width`.
- New covers from the v4 renders (`covers/*-cover-v4.jpg`); posting.md points at v4 for 3-5.
- Skill: reel-recut SKILL.md gains "Clips cut from a 16:9 interview: show its graphics, inside
  the platform safe zone". MASTER_CONTEXT framing rules updated.

### 2026-12-04 (later): clip 4 v5, reviewer notes on the hook
- Notes: grey mask over half the hook; host question + guest answer should be a 50/50 split in
  the hook and the body. Fix: the question/answer exchange (and the whole hook) is now two
  1080x960 panels, host top, guest bottom, captions at the seam. The silent panel is a real
  listening shot from elsewhere in the episode, slowed to fit (`panels[].from` in the project
  script runs a second decoder). Fit-to-width shot and its shade removed.
- Two traps caught in frames: the first borrowed host shot had parted lips (read as talking),
  replaced with an over-the-shoulder listening shot; the panel edge sat 40 ms after the source
  camera cut and flashed one frame of empty wall, fixed by measuring the cut frame.
- Post caption for clip 4 corrected: the comms-team framing is the host's, the guest agrees.
- Skill: reel-recut SKILL.md gains "A question and its answer: a 50/50 split".

## 2026-12-06 — Clip styles and enhancements (SPEC-styles-and-graphics), phases 1–5

Work from `SPEC-styles-and-graphics.md` on the podcast-clip lane, one phase at a time, each
verified on the rendered file. Phases 6–7 (charts, the enhancement planner, a `podcast@2` style
and the docs/test pass) are still to come.

- **Styles (phases 1–2):** every look value of a podcast clip now comes from a named, versioned
  style (`styles/<name>/vN.json`, `extends`, validated, `style.resolved.json` per build;
  `podcast-clip/scripts/style.py`). Rebuilding the reference clip with `podcast@1` is
  pixel- and audio-identical to the delivered render.
- **Punch-ins and alpha overlays (phase 3):** a face-anchored zoom that reaches its scale on the
  word's onset frame. The first try with `scale(eval=frame)` + `crop` pivoted on the top-left
  corner (crop keeps its configured `iw`). Only an ECC fit against an unzoomed render showed it,
  and `perspective` fixed it. reel-recut overlays now take ProRes 4444 / VP9 alpha video placed
  at a word.
- **B-roll inserts (phase 4):** episode, capture or generated media on a spoken word, full
  layout only. The upper band was dropped: the eyes sit too high on a full-height crop. Source
  lines go into the posting kit; the audio stays bit-identical.
- **HyperFrames graphic cards (phase 5):** `podcast-clip/scripts/render_graphic.py` +
  `assets/graphics/{number,quote,headline}_card`.
  - Install: HyperFrames 0.10.15 into `tools/hyperframes` via `setup.sh --lane hyperframes`.
    On Windows, `setup.py` failed to start `npm` (WinError 2, `npm.cmd`); fixed by resolving the
    program with `shutil.which`. The first render downloads HyperFrames' own Chrome (~193 MB).
  - Transparency: `render --format mov` = ProRes 4444 `yuva444p12le`, straight alpha. Verified
    by an ffmpeg `overlay` composite over a real frame matching `rgb·α + bg·(1−α)` within 1.5/255
    on fade and hold frames.
  - Layout decision: a card on the picture covered the speaker's face; the user chose a
    full-screen **takeover** (brand dark, 0.15 s fades, captions on top, speaker audio continues).
  - Render time per card (1080x1920, 24 fps, wall clock incl. Chrome start): number 29.7 s
    (3.0 s card; the very first render, cold, 64.6 s), quote 30.0 s (3.0 s), headline 31.9–32.4 s
    (3.5 s). Renders are deterministic (two renders, same MD5).
  - Font check: the rendered label's ink matches the style font (IoU 0.93) and not Arial Bold
    (0.37).
  - Caught: a headline source line cut with an ellipsis (now shrink-to-fit). An alpha check
    first "failed" because the looped background still ran at ffmpeg's default 25 fps against a
    24 fps card. Placed on a test clip, the three cards start on their words to the frame; the
    audio MD5 is unchanged.
- **Skills touched:** podcast-clip (SKILL.md, style-schema.md, scripts), reel-recut (overlays in
  `build_reel.py`, spec.md, SKILL.md); `scripts/setup.py`.

## 2026-12-07 — Clip styles and enhancements, phase 6 (charts, planner, podcast@2, clip 5 v5)

- **Charts:** `podcast-clip/scripts/render_chart.py` (matplotlib, bar/line, alpha ProRes 4444
  takeover). It refuses to render without a source name, URL and date. FRED did not answer from
  this machine, so the demo chart uses the NBER recession chronology.
- **Planner:** `plan_enhancements.py` maps every visual change, lists the gaps longer than 5 s,
  and proposes punches, cards, charts and B-roll to fill them (`enhance.json` + a table for
  approval).
- **podcast@2** (personal style): punch-ins, B-roll, cards and charts on; stronger grade
  (+0.9 stop of gamma; black stays at 16); hook joined with a hard cut; ends on the payoff;
  title at the top; up to 4 takeovers; −14.5 LUFS / −1 dBTP. A podcast@1 rebuild stays
  bit-identical.
- **Clip 5 v5** delivered on the local canvas. Acceptance, measured on the MP4:
  - longest stretch without a visual change: 4.2 s;
  - −14.7 LUFS, −1.5 dBTP;
  - first word at 0.07 s; file ends 0.25 s after the last word;
  - no element midpoint covers a face;
  - video-qa: PASS_WITH_WARNINGS, 0 high / 0 medium; v4's dead-air HIGH and MEDIUM are gone.
- **Caught on the way:**
  - The true peak came out at −0.9 dBTP because the AAC encode overshot. The loudness pass now
    aims 0.5 dB under the ceiling and checks the encoded file.
  - A punch added to the plan never reached the render, because the cached vertical was reused.
    The vertical now has an input key.
  - The top title sat on the guest's eyes. The build now warns about this from the face track,
    and clip 5 keeps `banner_cy` 1170.
  - The QA manifest's `overlay` events were rejected by video-qa's schema. They are now
    `graphic` events.
- **Skills touched:** podcast-clip (`build_clip.py`, `render_chart.py`, `plan_enhancements.py`,
  `style.py`, SKILL.md, style-schema.md), reel-recut (`build_reel.py` manifest events).

## 2026-12-07 — Clip styles and enhancements, phase 7 (housekeeping)

- **Docs updated:**
  - ARCHITECTURE: styles/, tools/hyperframes, the podcast-clip graphics lane, a "Clip styles"
    section, dependencies.
  - video-edit-pipeline: routing rows for styles, the planner, cards and charts.
  - SETUP § 7b: HyperFrames cards and charts, each with a CHECK and a FIX, run on this machine.
  - podcast-clip requirements.
- **Tests:** `scripts/tests/test_styles_and_overlays.py`, 13 offline tests:
  - style validation (unknown key, wrong type, bad choice, missing key → default + warning,
    features not built must stay off);
  - the `extends` merge, latest-version refs, an extends loop;
  - the shipped example being complete, and the schema doc being current;
  - reel-recut overlay windows through pause removal (seconds, `at_word` with `n` and `lead`,
    a start inside a cut, a duration clamped to the end);
  - `plan_overlays`: word → piece timeline, the takeover cap, the charts gate.
  A mutation check (mapping and cap broken on purpose) failed 2 tests as intended.
- **Suite results:**
  - `bash scripts/test.sh` stops on 3 failures in the scripts suite that MASTER_CONTEXT already
    lists as Windows-only (symlink privilege ×2, 0600 file mode).
  - The suites after it pass when run directly: editor 26, review canvas 14/14, video-qa typecheck
    plus 47 pass / 1 live test skipped.
- **BACKLOG:**
  - T2 and T4 done.
  - T7 in progress: tooling done; clips 1–4 are not rebuilt with `podcast@2` yet.
  - T1 blocked: the cold-open line is lifted from the body and plays again there.
  - T5 blocked: frame-mean luma reaches 85 on 2 of 5 samples at the approved "stronger" grade.
  - T1 and T5 each need the user's call; the evidence is in each task.

## 2026-12-07 — Clip 5 v6: reviewer notes on v5 (quote card, hook title, grade)

- **User decisions:**
  - T1: the hook line may repeat in the body.
  - T5: the brightness is fine but +0.9 stop is a bit too bright, so `podcast@3` uses +0.7.
  - Quote cards must make sense on their own and be useful, informational or inspiring;
    "doubles or triples" was meaningless.
  - Hook titles are the bold idea the speaker portrays ("A REAL RECESSION IS COMING"), not a
    line from the description.
  - Test files deleted; no commit yet.
- **Changes:**
  - Quote cards take a whole sentence of up to 20 words (sizes down to 60 px). The planner
    only proposes whole sentences that don't open by pointing back.
  - The templates' em dash before the attribution is gone. It broke the user's no-em-dash
    rule and was in v5 too.
  - Busy windows are mapped exactly through pause removal; the old 1.4x guess blocked a valid
    punch.
  - Takeovers are declared as intentional dark regions in the QA manifest.
- **Clip 5 v6** on the local canvas, measured on the MP4:
  - longest stretch without a visual change: 4.6 s;
  - −14.7 LUFS, −1.5 dBTP;
  - first word at 0.07 s; file ends 0.25 s after the last word;
  - the title sits under the face;
  - video-qa: PASS_WITH_WARNINGS, 0 high. Its one HIGH (black frames at the quote card's
    opening) was cleared by the dark-region declaration.
- **Tests:** 14 in `test_styles_and_overlays.py`, including the exact busy-window mapping and the
  dark-region declaration.
- **Skills touched:** podcast-clip (`build_clip.py`, `plan_enhancements.py`, `render_graphic.py`,
  quote_card template, SKILL.md), reel-recut (`build_reel.py`, spec.md).

## 2026-12-07 — Clip 5 v7: darker, meaning colors, punch-ins as cuts (podcast@4)

- **Reviewer notes on v6:**
  - darken one more step;
  - color emphasized words by meaning (red / green / blue);
  - the punch-ins "look kinda fake".
- **podcast@4:**
  - grade +0.5 stop;
  - punch-ins as hard cuts at 1.12 (the most the 4K source gives without upscaling), held to
    the speaker's next break (`hold_until: "pause"`, 1.2–3.5 s) and cut back inside that break;
  - new caption colors `negative_color` / `positive_color` / `neutral_color`.
  - Plans give `emphasis` and `punch` entries a `tone`. A toned word keeps its color while it is
    the spoken word (reel-recut `captions[].tones`). The planner suggests a tone.
- **Caught on the render:**
  - **A missed sentence break.** The first hold rule needed a ≥ 0.25 s pause, and the break
    after "wrong." is 0.13 s, so it held the full 3.5 s. It now falls back to the breath before
    the next sentence, and counts a pause still going when the minimum hold ends.
  - **A one-frame flash.** A cut back 0.04 s before a camera cut flashed one frame of the wider
    framing (scene detect: 56.417 and 56.458). Now a cut back within 0.6 s of a camera cut
    holds to it, and a hard cut in waits 0.6 s after one. The rebuild shows only 56.458.
- **v7 measured:**
  - longest stretch without a visual change 4.6 s;
  - −14.7 LUFS / −1.5 dBTP;
  - all 6 toned words in their exact colors (pixel counts, no yellow);
  - Y 75 vs v6's 81 on the same frame;
  - video-qa PASS_WITH_WARNINGS, 0 high.
- **Tests:** 15 in `test_styles_and_overlays.py`.
- **Skills touched:** podcast-clip (`style.py` schema, `build_clip.py`, `plan_enhancements.py`,
  SKILL.md, style-schema.md, examples), reel-recut (`build_reel.py` tones, spec.md).

## 2026-12-07 — Meaning colors removed after the v7 review

- **Reviewer on v7:** keep the darker grade and the cut punch-ins; drop the red / green / blue
  emphasis colors. v7 was not re-rendered (asked for), so the delivered v7 still shows them.
- **Removed:** the `captions.negative_color` / `positive_color` / `neutral_color` style keys,
  `tone` on plan `emphasis` and `punch` entries (`tone_marks`), reel-recut `captions[].tones`,
  and the planner's tone guess. Emphasis words are back to the accent color. A leftover `tone`
  in an old plan is ignored.
- **Tests:** 14 in `test_styles_and_overlays.py` (the tone test went with the feature).
- **Skills touched:** podcast-clip (`style.py`, `build_clip.py`, `plan_enhancements.py`,
  SKILL.md, style-schema.md, examples), reel-recut (`build_reel.py`, spec.md).

## 2026-12-07 — Title picks at moment selection; drafts deleted

- **Process change (podcast-clip):** each moment chosen from the full episode now gets three
  hook title options in `moments.md`. The user picks one per clip before it is planned, and the
  plan's `banner` uses the pick word for word (workflow steps 1 and 5, reviewer rule). Was:
  two or three titles offered with the plan. Also in MASTER_CONTEXT.
- Deleted the undelivered clip 5 drafts (v6-draft1, v6-draft2, v7-draft1) and their reel-recut
  work folders.

## 2026-12-07 — Podcast styles merged down to v1 and v2

- The user kept two looks: `podcast@1` (frozen original) and the approved look, renamed
  `podcast@2`. The old v2, v3 and v4 (one per review round) were merged into one `v2.json`
  that extends `podcast@1` directly. Its resolved values match the old v4's exactly (checked
  with `style.load`). The old files were deleted.
- Clip 5's live plan now names `podcast@2`. The archived `plan-v5.json` / `plan-v6.json` name
  the deleted intermediate looks, so v5 and v6 cannot be rebuilt exactly.
- SKILL.md no longer names a personal style version in the punch-in rule.

## 2026-12-08 — Five podcast@2 clips from one episode, delivered v1 on the local canvas

**Done:** five 9:16 clips (48-84 s) from a DOAC interview, built with podcast-clip in podcast@2: cold-open hooks
under titles the user picked, 3-14 hand-placed punch-ins per clip, 10 cutaways from other seconds of the episode
(silent listening shots and a contained wide of the room, slowed 0.75), one official-page capture, four HyperFrames
cards (one quote, three numbers), covers and a post kit with source credits. Local review canvas on its own port, so
the previous project's canvas stays up. Everything was local and free.

**Verification on the renders:** frames at every hook, cutaway, card and ending; -14.5 to -14.6 LUFS and true peak
≤ -1.4 dBTP measured with ebur128 on the MP4s; video-qa (local layers) PASS_WITH_WARNINGS on all five, only the
expected karaoke-page `caption_mismatch` lows; the largest stretch without a visual change is 5.4 s, plus 6.2 s on
one clip's payoff line, kept on the speaker's face.

**Found and fixed before delivery:** the hook title on the speaker's eyes in two clips (moved to the chest); a
title too wide for the safe width (three lines); the next sentence's first word ("Like") leaking into the captions
at a hook end and a clip end (dropped; the audio tail measured silent); a host "Wow." left captioned after pause
removal (QA HIGH, dropped); a listening window where the frames looked silent but the transcript had the host
talking (replaced); cutaways closer than `broll.min_gap_s` (the build refused, moved).

**Lessons (in podcast-clip):** check listening windows against the words, not only frames; budget the episode's few
silent windows across all clips before planning; measure gaps from the build receipts plus camera cuts, since a
1.12 punch-in barely registers on a scene detect; rebuild an unseen v1 by moving the draft render and the reel-recut
cut base aside instead of bumping the version.

## 2026-12-08 — Post text: TikTok caption + YouTube Shorts title/description, checked

From a caption research guide the user supplied (platform data Dec 2026). Before this, the post kit
was one hand-written caption per clip for TikTok and Reels, about 600 chars, usually with the
topic word in sentence two or three. There was no YouTube title or description and nothing was
checked.

- **podcast-clip `references/post-kit.md`** (new): core claim → one searchable primary keyword,
  spoken in the clip → TikTok caption (keyword in the first 80 chars, 150–300 chars, 3–5 tags, one
  real question) and a separate YouTube title (3–6 words, keyword in the first 40, adds to the
  on-screen title) and description (credit line, 3 tags). Hook types, bait list, hashtag formula,
  clickbait guard, measurement plan, sources. The worked example is anonymised and passes the check.
  The guide's own example did not (its caption keyword was missing from the first 80 chars).
- **`scripts/post_kit.py`** (new): `inputs` prints the heard transcript (reel-recut words minus
  plan cuts), the hook title, the spoken hook, the payoff, speaker/show from `plan.people` and
  `info.json`, and the numbers said, then writes a skeleton `clipNN/post_kit.json`. `check` runs the
  hard checks: keyword windows, numbers (digits and number words) and quotes against the
  transcript, limits, bait, banned tags, similarity to the hook title and between platforms, and
  `strict_copy` for no emoji / em dash. Only a pass writes a `post-text:clipNN` block into
  `posting.md`, before the sources block. Stdlib only.
- `scripts/tests/test_post_kit.py`: 11 offline tests pass. The suite's 3 setup/review-server
  failures were already there before this change (Windows symlink privilege, file mode 0600).
- Trial on a delivered clip: the old caption fails (keyword not in 80 chars, 620 chars). A new kit
  passed with one kept warning ("challenge" is not spoken), written to a scratch posting file
  only. The project's delivered `posting.md` was not changed.
- BACKLOG T10 in progress (tool done; acceptance needs a whole shipped kit). MASTER_CONTEXT: ALL
  CAPS titles, `strict_copy`, Reels reuse the TikTok caption.
- Same day, user said yes: all five clips of the project now have post text from `post_kit.json`
  (strict_copy, ALL CAPS titles). All pass; one warning kept ("$5 challenge" is not said word for
  word). The old hand-written captions were removed from `posting.md`; a copy of the file as it
  was is in the project's `_qa/posting-before-post-kit.md`. Captions run 249–298 chars, against
  about 600 before. The checker read "write one to" as the number 1; a lone "one" no longer
  counts as a number (test added). BACKLOG T10 done.

## 2026-12-09 — Listening cutaways must show a silent listener; clips 1 and 4 v2

**Note:** in clip 1 (0:29) and clip 4 (1:11) the host's mouth moved while the guest's voice played.
Both used the same borrowed shot (seg03 88.8 s). It sits right after a `>>` turn mark, and there
the host is repeating the guest's line ("So they ignored the $5"). The frame sheet from the
earlier session had passed it.

**Fix:** a silent window from a pause in the conversation (seg01 187.15–191.64 s, no words; the
host moved, lips pressed). Clip 1 has 188.45–190.25 and clip 4 has 190.3–191.5, in seconds that
don't overlap. Both are new versions, v2. The audio is bit-identical to v1 (same MD5), durations
are the same, frames outside the cutaway are identical (PSNR inf, or 49–52 dB of encoder noise),
-14.6/-14.5 LUFS, -1.5/-1.4 dBTP. Local video-qa gave PASS_WITH_WARNINGS with the same LOW
karaoke-page counts as v1. Both are on the local canvas (port 8766) beside v1.

**Rule, enforced:** new `podcast-clip/scripts/listener_check.py`. It aligns each frame's face on
its YuNet landmarks to the person's median shape, drops frames that turn away, and scores how far
the lips open and close: the valley between them, relative to the lips, p90 − p10. `build_clip.py`
`check_listeners` measures every borrowed window (episode inserts, `panels[].from`) before the
reframe. It refuses a talking one, and an unmeasurable one (a wide shot) unless the entry carries
`listener_checked`. New style keys `broll.listener_check` / `listener_mouth_max` (11) are in
`styles/podcast/v1.json` (so v2 inherits them), the example and the schema table. They are a
gate, not a look, so renders are unchanged. `--scan LEN` finds a silent window.

**Calibration (one episode):** listening 4.3–7.2 (one with pursed lips), the host talking
15.5–22, the guest talking 39.5. First tried frame-to-frame change: pursed lips, a nod and a head
lifting from notes all scored as talking. The valley's width came next, but pressed lips widen the
seam. Depth relative to the lips separates them. Crop placement moves a score by about ±1.5: the
first clip-1 window passed at 10.1 with my crop and was refused at 12.8 with the plan's. The gate
caught it in the real build, so the window was moved past the host's smile instead of raising the
limit.

**Tests:** `scripts/tests/test_listener_check.py` (5, measure mocked), plus the style and
post-kit suites: 30 pass. Docs: podcast-clip SKILL.md (rules list, listening-shot section),
`styles/podcast/README.md`, MASTER_CONTEXT hard rule, ARCHITECTURE.

## 2026-12-09 — Close-ups run picture to the bottom (podcast-clip)

The reviewer asked about a grey band under the picture (clip 1, 0:42-0:45, and in other clips).
Root cause: the close-up framing. A shot marked `fit` (the source's close-up camera) was drawn in a
wider 0.68 window that, scaled to the canvas width, is only ~1590 px tall; the rest was the brand dark
with a 340 px fade. This had been kept after the 2026-12-04 "no blank band" note on the editor's
judgment that it blended in, never as an A/B. A reference clip from the show's own channel frames the
same camera as a plain full-height crop (face ~0.4 of the frame height, the same as our crop). A/B on
clip 1 (v3a full height, v3b a 0.60 window): the reviewer picked v3a. No clip re-edited (reviewer's call).

- New style key `reframe.close_ups` (`full` | `fit`, default `full`): `fit` on a shot now only marks
  the close-up camera; the style decides the framing. A close-up never takes a punch-in either way.
- `styles/podcast/v1.json` pins `"fit"`. A scratch rebuild of clip 1 with `"full"` is pixel-identical to v3a.
- Follow-up the same day: the reviewer had `podcast@2` changed in place to `"full"` and the short-lived
  `podcast@3` deleted, so v2 no longer reproduces clips delivered before 2026-12-09 (their close-ups).
- Skill, schema, style README and MASTER_CONTEXT updated; `scripts/tests/test_close_ups.py`.

Lesson: a layout that leaves part of the frame empty needs the reviewer's yes on an A/B; "it blends
in" is the editor's guess, and the reviewer found it in every clip.

## 2026-12-09 — Split screen instead of the small wide shot; a frame-slip fix (podcast-clip)

Reviewer: at 0:45 in clip 1 the wide shot of the room sat small in a box with dark all around; a split
screen of both people would be better, and a wide shot should fill the width every time and more of the
height. Clip 1 v4 (on the canvas, beside v1–v3b): v3a + a split screen from "decided" to the next camera cut,
the guest live on top (9:8 window of the close-up camera), the host below, cropped from the same wide
two-shot (seg04 0.30, slowed 0.6, mouth closed, checked by eye). Audio bit-identical to v2/v3a.

- New style key `broll.contain_min_h` (810), `contain_w` default 1080; `check_contain` refuses a
  contained insert narrower than the canvas or shorter than the minimum. podcast@2 changed in place
  (the reviewer's choice for this style). Clips 2–4 (the same wide shot) and clip 5 (a page capture,
  1024 x 1000) would now be refused on a rebuild; not re-edited.
- Bug found on the render: `render_wide` (wide and split shots) seeked to fs + s0 on its own, a grid
  up to a frame off the crop chain's. The first v4 draft repeated the previous shot's last frame and
  ran the picture a frame late against the audio to the end. It now decodes the piece as the crop
  chain does (same -ss, same trim); the shot has the same frame count as a crop shot over the span.
  Cache key bumped ("piece-grid"). No delivered clip in this project had a wide or split shot.
- The plan's camera cut at 139.92 was a frame late on the crop chain's grid: one frame of the next
  camera inside the split. Moved to 139.875; the other cuts in clip 1 checked fine.
- `scripts/tests/test_contain.py`.

Lesson: compare a new version against the one before it with a frame-shift test (PSNR at ±1 frame),
not only by watching the changed span: the slip showed only as "everything after differs".

## 2026-12-09 — The flash join (podcast-clip, reel-recut, video-qa)

The reviewer asked for the hook -> story transition of a reference reel, in white and yellow (maybe
black) instead of its white and red. Measured on the reference (25 fps): one frame of red light leak
rising from the bottom, six frames of solid white over the cut, one frame burning out over a red band,
one frame of tint at the top. The sound: air and a sub swell rising ~0.2 s before the white, a sub boom
on its first frame, a noise wash through it, the low end stopping ~0.1 s after.

- podcast-clip: `hook.join: "flash"` + `hook.flash` (white_s, color, glow, edge, sfx, sfx_gain_db);
  `scripts/flash.py` draws the frames (qtrle with alpha, cached) and synthesizes the sound (numpy, no API,
  not the reference's audio). `build_clip.py` places the overlay on the cut and mixes the sound in the
  loudness pass's one encode. New schema type `color|null`. `scripts/tests/test_flash.py`.
- reel-recut: overlay `layer: "top"` (above captions and callouts) and `flash: true` (QA manifest
  `intentional.flashRegions`).
- video-qa: `intentional.flashRegions` exempts a deliberate flash from the flash-frame check; test added.
- Clip 1 v5a (white + yellow) and v5b (+ a black film-burn edge) on the canvas for the reviewer's pick,
  built with two scratch styles in the project (`styles/podcast-flash/`), to fold into podcast@2 after.
  Audio differs from v4 only in 5.05-5.5 s; loudness unchanged; QA L1 0 issues.
- Two drafts were replaced before the reviewer saw them (a 5 ms tail on the sound that could click): the
  canvas's receipts for the two unsent versions were removed so it would take the rebuilt files.

- 2026-12-10: the reviewer kept clip 1 v5b (with the black edge). podcast@2 changed in place to the flash
  join with `edge: "dark"` (it resolves exactly like the scratch style v5b was built with); the scratch
  styles `podcast-flash@1/@2` were deleted, `clip01/plan.json` (v5b) now names podcast@2, so v5a's plan no
  longer resolves. No other clip edited or rendered. Post kit and canvas point at v5b.

## 2026-12-10 — Clips 4 and 5 rebuilt with the updated podcast@2 (podcast-clip)

The reviewer asked for clips 4 and 5 in the current podcast@2 look (flash join, full-height close-ups,
inserts that fill the width, the listener gate). New versions, no code change.

- Clip 4 v3: the contained wide shot on a spoken word would now be refused (too short), so it became a
  split screen for the same words. The speaker's own close-up camera fills a 9:8 top panel, and the
  listener comes from the episode's wide shot below, slowed to 0.75. The split starts on the word and
  ends in the next pause, not at a camera cut: the borrowed wide shot ran out before the cut.
- Clip 5 v2: the page capture was cropped to fill the width at ~970 px tall. The listener cutaway
  had run into the listener's own "Here": its last 0.3 s covered the word, while he was mid-movement
  passing a book. It now ends 0.5 s before that word, slowed to 0.6 to keep its length.
  The meter judged it "unclear" (the head was down), so it was cleared by eye at 0.1 s steps.
- Lesson: with full-height close-ups in the hook, the face sits higher and a top title touches the
  forehead (the build warns). Moving the title to the chest would cover the mouth in a close-up, so
  it stays at the top when the eyes are clear; check the frames, not only the warning.
- Verified: durations equal the previous versions, -14.6 LUFS, TP -1.4, split and insert edges on the
  render's scene cuts, flash frames match clip 1 v5b, local video-qa 0 critical/high/medium.
  The post kit still points at the delivered versions until the reviewer picks.
- 2026-12-10: the reviewer kept clip 4 v3 and clip 5 v2; the post kit points at them (post text checks pass).

## 2026-12-12 — Moment selection reworked: clip-selection skill; far-apart spans (podcast-clip)

The reviewer found the picked moments underperforming: personal anecdotes with nothing at stake for a
stranger, the lesson carried only by the hook title, strong long stories dropped as "needing heavy
cuts" while kept ones ran 83-91 s against 60 s, no ranking, no check of other channels.

- New skill `clip-selection` (runs once per episode, before podcast-clip): episode map → 20+
  candidates (a span, a span with cuts, or 2-3 far-apart spans) → hard gates → weighted rubric →
  ranked top 10 with verbatim hook/payoff lines and three titles each. A clip must be useful,
  impressive or contrarian; a story is only the vehicle. Over 60 s is scored down (−2 per started
  5 s), not rejected. Weights and limits live in `references/rubric.md`.
- Scripts: `transcript.py`, `check.py` (verbatim match, clause-clean span/cut edges, length
  estimate, ranking, renders `moments.md`, refuses to overwrite a hand-written one),
  `already_clipped.py` (YouTube search by guest + topic words; shown, never scored).
- podcast-clip: `join_segs.py` joins spans from separate segments into one segment; `build_clip.py`
  refuses a join no insert covers (reviewer: joins hidden under a cutaway or B-roll). Step 1 now
  routes to clip-selection. Routing, ARCHITECTURE.md and BACKLOG T3 updated.
- Reviewer decisions: new skill (not a podcast-clip section); no selection log; no calibration on
  past episodes; past projects and delivered videos are not touched; the rubric is tuned on the first
  new episode.
- Verified on scratch copies: a delivered clip rebuilt before and after the build change is
  byte-identical (render and vertical); the length estimate is within 3 s of five delivered renders;
  `already_clipped.py` found the known competitor uploads. Not yet tested: a full render from a
  joined segment, and a whole-episode run (both on the first new episode).
- Lesson: YouTube search on a spoken quote finds nothing; clip channels title uploads with the
  guest's name and the topic, so search by those and read the hits.

## 2026-12-13 — Far-apart spans tested end to end; two join fixes (podcast-clip)

Finished the test the 2026-12-12 session stopped: one clip built from spans in two separate
segments (scratch copies of a past episode; no project or delivered video touched).

- Fix 1 (`join_segs.py`): the picture was trimmed by duration rounded to 6 decimals and kept one
  extra frame (2660 for 2659). Now trimmed by frame count.
- Fix 2 (`join_segs.py`): section downloads start their video at a keyframe 1.6-4.1 s after the
  audio, so seeking with `-ss` cut picture and sound on different instants. Now cut with the files'
  own timestamps (`-copyts`) on the first real frame, sound from the same instant. Verified by
  pixels (joined frame = source frame at that pts, mean diff 0.10) and audio cross-correlation
  (within 0.5 ms).
- Fix 3 (`build_clip.py`): a caption page spanned the join ("THING 20 YEARS"). Joins now break
  caption pages like plan cuts. Plain plans unaffected: a delivered clip still renders
  byte-identical.
- Verified on the render: the build refused a plan without the covering insert and a cold open
  across the join; the listener cutaway covers the join; no click (-58.7 dBFS 3 kHz+ at the join);
  -14.7 LUFS / -1.5 dBTP; local video-qa 0 critical/high/medium.
- Lesson: a probe that seeks without the file's own timestamps can report a one-frame error that
  is not there. Compare frames by their pts (`-copyts`, select by time), not by `-ss` alone.

## 2026-12-13 — clip-selection run on a new episode; five clips delivered (podcast-clip fixes)

First whole-episode run of `clip-selection` (a 4K, 23.976 fps interview episode with a
celebrity guest), then five clips built with `podcast@2`, end to end to the local review canvas
and the post kit. No paid generation: the extras were punch-ins and one listener cutaway from
the episode itself.

- Selection: 27 candidates; 19 failed the checker at first (cold opens outside 3-5 s,
  mid-sentence edges) and were fixed by moving them to other verbatim lines; 3 were rejected by
  the gates. The top 5 picks included two condensed spans, one joined pair of far-apart spans and
  one moment already posted by two clip channels (shown, not scored).
- New check (`check.py`): a cold open that is the body's first line plays twice in a row; the
  checker now warns.
- Fix (`join_segs.py`, podcast-clip Step 3): a section download can start its sound 2.3 s after
  its picture, and a plain wav extraction drops that lead-in, shifting every word time. Extraction
  now pads with `aresample=async=1:first_pts=0` (byte-identical when the sound starts at 0).
  Another download came back with its sound ending 72 s early; the skill now says to compare the
  last audio and video packet times.
- Fix (`build_clip.py`): the flash join crashed at fractional fps (a `Fraction` in the JSON).
- New warning (`build_clip.py`, `check_slivers`): a cut a few frames off a camera cut showed two
  frames of the other camera (video-qa flagged one; the check found two more). Drops can now name
  their piece (`piece: hook`).
- Fix (`yt_words.py`): platform captions carry sound tags (`[laughter]`) that became caption words
  and punch-in targets; they are now dropped.
- Lessons in podcast-clip Traps: whisper stretches a word's end to the next onset, so hook and
  range ends go on the envelope dip; a hook that starts more than 0.2 s before its first caption
  word loses that word; the episode's burned-in teaser graphics (a subscribe animation) and end
  screen need a `tile_src` scan before the plan; the hook title sat on the face at the default
  height on these framings (`banner_cy` lower).
- QA: all five at -14.6/-14.7 LUFS, peaks -1.1 to -1.5 dBTP; video-qa local layers pass with
  warnings on four. One clip reports a HIGH orphaned "And" that is a false positive: the source
  whisper gave the word zero length, while the render has it audible and whisper on the render
  hears it.
- The branch is not merged; it waits for the reviewer's word on these clips.

## 2026-12-13 — Round 2 on the five clips: cold opens rebuilt as whole ideas (clip-selection, podcast-clip)

The reviewer rejected all five cold opens (the moments themselves stayed): two stopped
mid-thought, two sounded rushed with their last word cut off, and one could not be understood
by someone who had not seen the episode. The rule: a cold open is a whole idea with intrigue that
a stranger follows, taken from the clip.

- Cause 1, selection: hooks had been picked to fit a hard 3-5 s window, so whole ideas were
  trimmed. Now `check.py` refuses a cold open that ends mid-sentence or starts mid-clause, the
  length window is 3-8 s (target 5 s, warned above), and clip-selection has a "The cold open"
  section with the stranger test. The new check flagged 15 of the episode's 27 candidates. It
  cannot catch every case, because the platform captions put a full stop where the speaker
  went on ("...titles." / "And I'm like, yeah, but still..."), so the test is also done by
  reading the next sentence.
- Cause 2, build: the flash join's whoosh rises 0.22 s before the white, which starts about
  0.17 s before the cut, so with v2's 0.08 s tail it played over the hook's last word, and the
  word's decay was faded under it. New style `podcast@3` (extends v2): `hook.join_tail_s` 0.55,
  `hook.length_s` [3, 8]. `build_clip.py` warns when the tail is shorter than the whoosh's rise.
  Verified on all five renders: the last word falls below -60 dB 0.1-0.15 s before the whoosh starts.
- Captions: on one hook, the platform captions stamped the first three words 1.2 s early, so the
  hook's captions opened mid-sentence. Fixed with a project copy of the word list, retimed to
  the audio envelope (`caption_words`).
- v2 renders: -14.6/-14.7 LUFS, -1.5 dBTP. video-qa passed on four clips. The fifth again shows
  the known false positive for a zero-length "And" (heard on the render). The v1 cuts stay on the
  canvas for comparison.

## 2026-12-13 — Round 3: one cold open lost its first words (podcast-clip)

The reviewer signed off four of the five clips. On the fifth, the cold open was audible only
from "advice"; "What's the worst" was missing. The hook start had been placed in the pause
inside the question ("What's the worst ... advice"), taken for the gap before it. Then the
platform's caption times, which were correct, were "retimed" to match. The captions and the
post-kit transcript both read caption words, so they agreed with the mistake. Rebuilt as v3
from the silence before "What's", with the original captions; the render now transcribes as
"What's the worst advice you ever heard or received? Give up." (0 critical, high or medium QA
findings; -14.6 LUFS).

- New check (`build_clip.py`, `check_hook_heard`): whisper on the render's cold open must start
  with the hook captions' first words and the picked candidate's hook line. Tested: it flags
  both wrong builds and passes v3.
- Reviewer on the 7 s cold open: "a bit long, but still better than it was before". Added to
  the clip-selection rubric's calibrated example.

## 2026-12-13 — Cold opens are approved before anything is cut (clip-selection)

Reviewer's process change after the round on cold opens: when the moments are presented,
each one comes with its proposed cold open, so the reviewer can check it and approve it or name
another line before any planning or rendering.

- `check.py`: candidates gain `hook_alt` (a second cold open from the clip, same checks),
  `hook_why` (needed for the top 10) and `hook_ok` (the reviewer's approval). `--write` stores
  each cold open's episode time and length. `moments.md` shows the cold open with a link that
  plays it in the episode (1 s early), its length, why it hooks, the alternate, and whether it
  is approved.
- clip-selection step 9: no clip is planned until its title is picked and its cold open approved,
  even on a run asked to go end to end without stopping (one combined question, unless waived).
  podcast-clip step 5 takes `plan.hook` from the approved line; the pipeline lane says the same.
- Tested on a scratch copy of the episode's candidates: links, lengths, alternate and approval
  render correctly; `--write` refuses a top-10 candidate without `hook_why`.

## 2026-12-13 — podcast@3 folded into podcast@2 (styles)

Reviewer's call: the separate v3 has no place. `podcast@2` changed in place: `hook.join_tail_s`
0.08 -> 0.5 (the cold open's last word finishes before the flash's whoosh, which rises ~0.39 s
before the cut). The expected cold open stays 3-5 s, a little longer only when the idea needs the
extra words to finish (the clip-selection checker targets 5 s and refuses past 8 s). `v3.json`
deleted; the first new-episode run's plans now name `podcast@2`. Their delivered round-2/3
renders were made with v3's 0.55 s tail, so a rebuild today differs by 0.05 s at the flash.
Build messages updated (the length warning says longer is for finishing an idea; the
flash warning suggests at least 0.5 s).

## 2026-12-13 — A visual-first podcast style (podcast-clip)

Asked for: a new podcast clip style for originality, built around B-roll that depicts what the
guest says (found online), graphs the agent draws, and B-roll the agent makes. The user's calls:
stock libraries first and a web clip only by exception (the exact event / product / place named);
full-screen cutaways only (a split screen with the speaker below was offered and not picked);
local animated scenes by default and AI video only on an approved quote; all four diagram kinds.

- Schema (`style.py`): `broll.sources` gains `stock`, `web`, `scene`; `broll.web_max_len_s` /
  `web_max_per_clip`; `graphics.kinds` gains `compare_card`, `timeline_card`, `steps_card`,
  `flow_card`; a new `planner` section (`gap_s`, `target_cover`, `prefer`, `broll_s`,
  `takeover_gap_s`), read only by the planner and left out of the vertical's cache key. A personal
  style `podcast-visual@1` extends `podcast@2`.
- `fetch_broll.py`: `stock` searches Pexels / Pixabay, picks per hit the smallest file that stays
  sharp after a 9:16 cover crop, downloads the best few with licence receipts and a contact sheet;
  `web` cuts one section (at most 10 s, `--why` required) with yt-dlp and writes a receipt.
- `render_scene.py` + `assets/scenes/starter/` + `references/scenes.md`: an animation written per
  beat as a HyperFrames composition, rendered opaque; refuses remote assets and a missing
  composition id or timeline; the build refuses a scene insert without its receipt.
- `render_graphic.py`: the four diagrams (input checks in `diagram_data`: item counts, text length,
  no em dash, rising `at` times, loop needs 3 nodes); a kind missing from a style's own template
  folder falls back to the neutral template.
- `build_clip.py`: gates per source (stock: credit + licence; web: why, length, count; scene:
  receipt); a receipt fills an entry's missing fields and stops the build when it names another
  source than the plan; posting-kit lines per source; diagrams listed as original.
- `plan_enhancements.py`: detects timelines (years), comparisons, steps (ordinals) and cause ->
  effect (with a loop on cycle words); B-roll routes in the decided order; kind preference and a
  coverage target.
- Verified on renders (synthetic inputs, ~30-38 s each): five diagram cards and the starter scene,
  frames composited with the safe-zone guides; alpha 0 on the first frame, 255 while holding.
  Found and fixed on the pixels: the timeline's line drawn half-way on frame 0 (several tweens of
  one property: the last one created applied its start value); a round line cap drew a dot where an
  undrawn stroke starts (scene, flow arrows); the scene's camera push lifted its price tag into
  the top UI zone (push origin moved to the subject); rows of one list fitted one by one came out
  in different sizes (one shared size now, balanced wrapping). Lessons folded into
  `references/scenes.md`.
- Tests: `scripts/tests/test_visual_style.py` (24). Suite: 75 tests; only the 3 known Windows
  failures.
- Not run: a live stock search (no key set yet), `fetch_broll.py web` against a real URL, AI video
  (no provider set up), and a clip built with the style (its first clip is the A/B against
  `podcast@2`).

## 2026-12-16 — Diagram cards in the channel's look (podcast-clip)

The reviewer confirmed the visual-first style's density (6 takeovers, 45 % coverage, 1.5 s of the
speaker between inserts) and asked for the diagram cards to match the podcast's and the channel's
look. The existing podcast cards turned out to be the neutral templates with brand colors and font
passed in, so "matching" meant the channel's shapes and motion, not its colors: brand copies of the
four diagram templates went into the personal style's template folder (the logo's two-tone headline
over the number card's accent bar, the logo's pill for VS and the outcome box, round-ended bars, the
number card's pop). Checked on scratch renders beside a number card; no clip rebuilt.

- `render_graphic.py`: a diagram title may mark its key words `*like this*`; `diagram_data` returns
  the plain title plus `title_key` (refuses an unmatched marker; length counts the words only).
  Neutral templates ignore it. Test added (suite: 76, the 3 known Windows failures only).
- Neutral diagram templates: title words in no-wrap spans.
- Lessons (pixels showed each; folded into SKILL.md "Diagrams"): `text-wrap: balance` broke
  "WAGE-PRICE" at its hyphen; a pill bar grown with `scaleX` squashes its round ends (grow `width`);
  a fade as long as the grow reads as a muddy color mid-grow (keep the fade short and separate).

## 2026-12-17 — First five clips in podcast-visual@1 (podcast-clip, clip-selection)

Selected 10 moments from a new episode (clip-selection, 33 candidates); the reviewer picked a title
and cold open for the top five, and asked for B-roll and diagrams only where they add value. Built
all five with `podcast-visual@1`: nine original scenes (posture cave/rise, 100 W / 30 W bulb, the
failure path, stage, balance beam, traffic merge, driveways) and two diagram cards (compare, steps);
no stock B-roll (no Pexels/Pixabay key yet). Delivered on the local canvas; QA 0 critical/high on
three, two HIGH findings checked as false alarms on the audio.

- `plan_enhancements.py`: the planner's timeline now drops the plan's cuts (`cut_map`); it showed a
  44 s cut aside as a 45 s stretch with no visual change. Test added.
- `build_clip.py`: (a) scene inserts are declared as `intentional.blackRegions` in the QA manifest
  (a scene on the brand dark read as CRITICAL black frames); (b) `edge_words_dropped`: the
  neighbouring sentence's word at a piece edge is left off the captions ("true." ghosting under the
  flash, "No" closing a cold open). Tests added (29 in test_visual_style).
- Found on the renders: two cold opens ended wrongly with no warning: one in the dip between
  "I'm" and "full" (last word lost), one on an uncaptioned "So" after its last caption word. Both
  fixed by moving `h1`; the method (burst counting, corrected stamps, a fade simulation) is in
  SKILL.md Traps. The heard check still compares only the start: an end check is a candidate.
- A sliver of the other camera at a join: an episode cutaway failed the listener gate (the host
  talks through every shot of the segment); ending the cut earlier in the silence let the source's
  own reaction shot play 0.36 s instead. SKILL.md bullet rewritten.
- Skills touched: podcast-clip (SKILL.md, references/scenes.md, build_clip.py,
  plan_enhancements.py).

## 2026-12-19 — Five clips from a second episode in podcast-visual@1 (podcast-clip, video-review-canvas)

Built the top five moments of a new episode with the reviewer's titles and cold opens: 14 original
scenes and 3 compare cards, no stock B-roll (no Pexels/Pixabay key). Delivered on the local canvas.
QA 0 critical; one HIGH clipped word judged a false alarm (silence before the cut, Whisper hears it).

- Two builds passed with the picture frozen for the last 10-19 s: the plans left out the camera shots
  inside a long plan cut. `check_shot_cover` in `build_clip.py` now refuses a shot list with a hole.
  freezedetect on the top of the picture finds it; a frame sheet alone hid it (the captions changed).
- Two hand-placed punch-ins that overlapped added their zooms and cropped a head. The build now drops
  the later one with a warning. Tests added for both rules (35 in test_visual_style).
- Masked swears (`f*ck`) survive into the captions through `corrections`.
- A render check that started before the render existed reported nothing wrong: a check script must
  fail when its input is missing.
- video-review-canvas: beat names were black on the dark card (a button's default colour); fixed.
- Skills touched: podcast-clip (SKILL.md, build_clip.py), video-review-canvas (canvas-template.html).

## 2026-12-20 — Clips 6-10 of the same episode in podcast-visual@1 (podcast-clip, video-review-canvas)

Built moments 6-10 with the reviewer's titles and cold opens: 14 original scenes and one compare
card, 26-39 % of each clip covered. QA 0 critical/medium; two HIGH "orphaned caption" hits on a
drawn-out "And" were false alarms (voiced at -11..-19 dB, Whisper hears it). Delivered on the local
canvas next to clips 1-5; all five played in the page's own player in headless Chrome.

- A host shot of 3 s in the source played 1.75 s after a plan cut and pause removal, and the host's
  name tag ran on over the guest's face (two clips). `build_clip.py` now warns after the render when
  a tag is still up at a camera change, in output seconds from the QA manifest, and prints the `dur`
  that fits. It also warns when the last insert ends a few frames before the clip (a scene ended
  0.12 s early: three frames of the speaker, then the end). 4 tests (39 in test_visual_style).
- A caption correction that added a missing "I" doubled it: the cut's midpoint rule had kept the
  word after all. Read the dry-run captions after every correction.
- Whisper on a whole 48 s clip skipped 27 s of speech and on another dropped "someone else";
  transcribed alone, both were there. A gap in a long Whisper pass is a reason to re-listen to that
  span, not proof the audio is missing.
- Scene fixes found on frame sheets before any build: a GSAP scale with `svgOrigin` on the end
  values only moved a figure off centre (set it on both, or use `popIn`); a pill above the 260 px
  safe line; a label landing on another; an element waiting off frame that peeked in.
- Skills touched: podcast-clip (SKILL.md, build_clip.py), tests.

## 2026-12-25 — Results first: verify skill, perf tool, principles docs (clip-selection, podcast-clip)

The reviewer's clips stall at a few hundred views, so the session started from posted results, not from the edit.

- 32 posted clips read from the public profile: median 546 views for the first 8, 206.5 for the 24 since. The later,
  more polished clips did not do better. Topic, account age and style all changed at once, so this shows no cause.
- The opening regressed: the flash join plus its silent tail left a gap in the first 8 s of all ten clips of the
  latest episode. The backlog's own rule (T1) forbade it, but nothing re-checked it after later style changes.
  Lesson: an acceptance line that is checked once is not a rule; `verify` now measures every render.
- New: `verify` skill, `tools/editor/perf.py`, `docs/PRODUCT.md`, `docs/DESIGN.md`, a test style
  `podcast-visual@2` (straight cut), one clip rendered with it.
- Fix (`already_clipped.py`): `search_terms` written as text was searched letter by letter, so "0 channels" for that
  episode means nothing. Text and lists both work now; re-run it before trusting those counts.
- Rubric: "5 is rare" (the top ten had all scored 93-100).
- Not done: watch time, For You share and viewer country are visible only to the account owner.

## 2026-12-25 (later) — Private analytics change the diagnosis: the first second, not the join

- Three clips, owner's analytics: 94-99.7 % of views from For You, average watch 19.6-22.7 % of the length, 5.4-8.1 %
  finished, "most viewers stopped" at 1 s, 1 s and 3 s. Read off the curves (approximate): a bit over half left at 3 s,
  about a third or less by 5-6 s.
- So the clips are shown to strangers, and strangers leave before the flash plays (5.2 s and 5.75 s in the two clips
  that have it). The entry above overrated the flash. Removing it still makes sense, but it is a small fix.
- Viewers are mostly in English-speaking countries (UK, Ireland, US), so posting from Romania is not hiding the clips there.
- VPN: about 90 % of posts via the Netherlands; the two best clips of the last episode via Singapore (medians 509.5 of
  2 against 207 of 7). Neither country is where the viewers are. Those two also had concrete titles and evening posting
  times, so the VPN is not shown to be the cause.
- Built: clip 8 v3, no cold open, calendar and title on frame 1, first words "it's on January 1st" (28.8 s). Its plan is
  `clip08/plan-v3.json`. DESIGN, `verify` and `clip-selection` now judge the first second first.

## 2026-12-25 (handoff) — Continue in Claude Code

All changes of this date were made from a chat, not from Claude Code, and are uncommitted. The next task and the
decisions behind it are in `MASTER_CONTEXT.md` (last changelog entries and "Current task"). Only the new unit tests and
the editor suite were run (Python 3.10); run `bash scripts/test.sh` before committing.

## 2026-12-25 (Claude Code): three clips from a solo speaker, first in podcast-visual@2 (podcast-clip)

- Source: a Creative Commons studio interview, one locked 4K camera, interviewer off camera. Clips of 26, 35 and 7.6 s,
  no cold open, six drawn scenes. Delivered as v1 on the local review canvas.
- New in `build_clip.py`: `plan.gain` lifts one stretch of the sound. The interviewer sat 8 dB under the speaker; on
  the render the two are within about 1 dB. `post_kit.py` no longer reads digits inside a link as claimed facts.
- Found on frames, after the opening check had passed: captions under the title, the tag on the beard, and a punch 0.15 s
  after a scene. The opening check does not see overlaps.
- A 15 s estimate from caption lines became 7.6 s once the pauses were cut: estimate length on the audio.
- QA's one HIGH ("It's" orphaned) is a false alarm: the word is audible and Whisper hears it.
- **Punch-ins never rendered on 23.976 / 29.97 fps sources.** `punch_filter` wrote the time as `(in-1)/24000/1001`,
  which divides twice, so no zoom fired while the build log listed them all. Fixed with brackets; a pixel test now
  covers 25, 23.976 and 29.97 fps. The v1 clips of this project have no zooms (24 fps sources were never affected).
  The v1 check read the log and did not measure the picture: compare a render with its source to prove a zoom.
- Clip 3 v2 (24.4 s): v1 plus an earlier explanation, in reversed order on the reviewer's written exception
  (`join_segs.py --out-of-order "reason"`), the join under a drawn scene. His "might" and "if" are kept.
- Also in `build_clip.py`: `punch.until`, and an insert blocks punches for its source seconds only (it was stretched
  over plan cuts).
- Last round (clips 1 and 2 v2, clip 3 v3): keywords and on-screen labels. Rules in `post-kit.md`, `scenes.md`, `docs/DESIGN.md`
  and `verify`: the primary keyword has two words or more, drawn scenes carry 1-2 labels naming the real thing, and the
  user checks TikTok's "Manage search keywords" after posting. `post_kit.py` warns on a one-word keyword and on a topic
  that only the caption names.
- A company the speaker does not name went on a label only after its source was read and recorded in `verified_outside_clip`.
  A second label that turned the speaker's claim into a stated fact was removed.
- With the zooms working, a title and a name tag placed on the plain framing covered the chin: check both on a zoomed frame.
- Skills touched: podcast-clip (SKILL.md, post-kit.md, scenes.md, build_clip.py, join_segs.py, post_kit.py), verify, tests.

## 2026-12-28 — Sound layer, step 1 of a listening test (podcast-clip)

- New `audio_layer.py`: a quiet synthesized bed and at most two effects, each tied to a scene insert (`plan.audio`). Wired
  into `build_clip.py` behind `audio.music` / `audio.sfx`, which no style has on, so existing styles build as before.
- An effect can name the scene variable its event happens on (`cue`): the sound starts with the scene and lands on the event.
- One finished clip was made twice, voice only and with the layer: same video stream, voice within 0.1 dB in both files.
- Waiting for the reviewer to listen on a phone. The test style, the `verify` checks and the results tags come only after a yes.
- Three tests in `test_setup` / `test_serve_review` fail on this Windows machine, on the commit before this change too.

## 2026-12-28 — Sounds inside the scenes, steps 1-3 of a listening test (podcast-clip)

- The reviewer liked the opening hit and asked for more, so "at most 2 effects per clip" is replaced by the limits in
  `audio_layer.py`: 26 kinds (`sfx_kit.py` has 22), roles set the level, and the build refuses a second peak, a second riser,
  an eighth kind, a third use of one kind and events under 0.8 s apart.
- A scene names its own sounds in `scene.json` (`references/scenes.md`, "Sounds"). A scene's second goes through the cut list;
  a scene with a `cuts` variable is already in output time and does not.
- The test reads the sounds from the plan (`audio.sounds`), so the existing scene files stay as they were. After a yes they
  move into each `scene.json`.
- Every strike was checked on the frames of the finished file (cue sheet in `_audio/`), and whisper heard the same words near
  each effect as in the voice-only file.
- New test style `podcast-visual@3` (gitignored). Waiting for the reviewer: keep, softer, change or remove, per sound.

## 2026-12-28 — Sound layer approved by ear; the remaining steps (podcast-clip, verify, clip-selection)

- The reviewer listened on a phone and liked the version with sounds in the scenes. The sounds now stand in each `scene.json`,
  and a style with `audio.sfx` on plays them by default. The taste rules are in `references/scenes.md`.
- The other two clips of the project got the same treatment as full builds in new clip folders. Whisper heard the same words
  near every sound as in the versions without them.
- The build saves the voice and the layer apart, and `opening_check.py --voice --layer` measures silences on the voice and the
  added levels: a bed hides a silence from the plain check (a test shows a 0.6 s gap passing without `--voice`).
- `clip-selection` says which first lines to rank higher; `post_kit.py` has the hook type `warning`; posts are tagged
  `audio=voice|cues` and `hook=<type>` for the comparison.
