# ARCHITECTURE — Video Editor Agent

## What this is

A Claude Code skill pack that turns raw footage into finished, reviewed short-form video.
Editing workflows live in `.claude/skills/`; QA, storyboard checks, durable project state
and the footage catalog live in `tools/`; media and renders live in a **projects directory** that is
usually outside this repo. The pack is generic on purpose: a user's brand, machine, reviewer
habits and clients live in the gitignored `MASTER_CONTEXT.md`, and the pack gets better from
every real edit without ever carrying the edit's private details.

## Repo layout

```
.claude/skills/            # the skills (each: SKILL.md + references/ scripts/ assets/)
  video-edit-pipeline/     # MASTER orchestrator — start here; routes to everything below
  branded-ad-edit/         # raw talking head → branded motion-graphics ad (HyperFrames)
  reel-recut/              # spec-driven creator reel: banner, karaoke captions, callouts, silence cuts
  podcast-clip/            # 16:9 interview → 9:16 clips: lazy face-tracked reframe, stacks, wide source
                           #   graphics, cold-open hook, name tags; plan.json → build_clip.py → reel-recut.
                           #   Versioned clip styles (style.py), punch-ins, B-roll inserts, HyperFrames
                           #   cards (render_graphic.py), sourced charts (render_chart.py), and an
                           #   enhancement planner (plan_enhancements.py); join_segs.py joins far-apart
                           #   spans into one segment (joins hidden under inserts). Visual-first clips:
                           #   fetch_broll.py (stock search + the web exception, receipts), render_scene.py
                           #   (custom animated B-roll), diagram cards (compare/timeline/steps/flow)
  clip-selection/          # long episode → ranked moments BEFORE podcast-clip: episode map, 20+ candidates,
                           #   hard gates, weighted rubric (references/rubric.md), check.py (verbatim lines,
                           #   clean cut edges, length estimate, ranking, moments.md), already_clipped.py
  reel-style-clone/        # reference reel → STYLE-GUIDE.md + build directives
  arcads-video-edit/       # multi-take screen+camera+mic demo → EDL base cut → motion-graphics pass
  recap-video/            # event recap: per-line takes, supplied B-roll, split/full layouts, exact assembly
  pre-shoot-edit/          # split-screen edit built from the script BEFORE filming: clip/wall cutter, split comp
                           #   template (card push-ins), stand-in timing over a placeholder take, storyboard,
                           #   previews; on edit day the real take's words re-time every beat
  hook-splitter/           # one long composite of many hooks → N tightened standalone videos
  hook-variations/         # one body × N hooks → N standalone variants (lossless + AVFoundation-verified)
  edits-hook-overlay/      # native IG Edits text typed once (USB iPhone) → exact PNG (difference matte) → burned on N videos, HLG-safe
  naming-convention/       # descriptive filenames for a batch of deliverables
  edl-tighten/             # silence/pacing cuts with a full timeline remap
  sound-design/            # ElevenLabs SFX kit + music bed, audit, mixing math
  ai-audio-sound-design/   # AI-actor footage → location ambience, room reverb, bleeps, watermark removal
  talking-head-image-overlays/  # uncut take + hard-cut overlays on nouns: title plate, inserts
                           #   above the eyeline, skeleton-UI cards, early CTA banner. No SFX.
  broll-capture/           # real-website screenshots and scroll recordings
  openart-broll/           # generated b-roll / overlays via the OpenArt MCP
  arcads-broll/            # generated b-roll / overlays via the Arcads REST API
  verify/                  # would a stranger stay? opening_check.py on the render + a stranger test, fix and repeat
  video-qa/                # the 4-layer QA procedure (what tools/video-qa automates)
  video-review-canvas/     # here.now review page + timeline-comment readback
  capcut-export/           # layered export to a CapCut draft (WIP)
tools/video-qa/            # the QA ENGINE: a standalone node package (tsx/zod), own package.json
  cli/qa-video.ts          #   4-layer run: --manifest | --lane hyperframes --edl … | --video
  cli/inspect-video.ts     #   Layer-4 inspection packet for one window
  cli/qa-storyboard.ts     #   planned IDs/timing checks + actual-render evidence
  src/                     #   layer1-technical, layer2-transcript, layer3-semantic, inspect, report,
                           #   manifest/{schema,adapter-hyperframes}, transcribe, gemini, cache, env
  src/__tests__/           #   offline deterministic + real-media regressions; live ASR opt-in
docs/                      # PRODUCT.md (the job, what earns a place) and DESIGN.md (how a clip feels): read every session
tools/editor/              # Python stdlib project state, stage resume and footage library
  editor.py               #   project init/status/resume/checkpoint/render/approve/note/import-review
                          #   catalog ingest/search/annotate/use
  project.py              #   hashed receipts, stale-state detection, locks, immutable render versions
  catalog.py              #   probe, thumbnails, sidecar/local transcription and content IDs
  tests/                  #   state, failure, cache, media and review-import regressions
scripts/
  setup.sh                # idempotent local setup + optional relative skill symlinks
  check-setup.sh           # offline lane-aware doctor; never downloads through npx
  demo.sh                 # synthetic footage → edit → QA → canvas/catalog/state
  serve-review.py         # localhost preview with byte ranges for accurate video seeking
  test.sh                 # offline suites; --integration adds demo and recap regression
  scrub-check.sh           # public-repo hygiene gate (secrets, paths, names, media)
  scrub-denylist.example.txt   # copy → scrub-denylist.local.txt (gitignored) with your own names
.githooks/                 # pre-commit (staged) + pre-push (all) → scrub-check.sh
.github/workflows/        # Linux offline regression and synthetic integration CI
styles/                    # clip styles <name>/v<N>.json; only _example/ is tracked, a user's own
                           #   styles (brand palette, fonts, graphic templates) stay gitignored
tools/hyperframes/         # HyperFrames CLI installed by setup.sh --lane hyperframes (node_modules ignored)
footage/  outputs/         # gitignored conveniences for a standalone setup
CLAUDE.md                  # session rules
MASTER_CONTEXT.template.md # → MASTER_CONTEXT.md (gitignored): brand, defaults, projects dir, learnings
SESSION_LOG.md             # dated session history
SETUP.md                   # every tool + API with a CHECK and a FIX
.env                       # keys (gitignored; .env.example lists them)
```

## How the skills relate (the pipeline)

`video-edit-pipeline` is the only entry point users need. It decides the lane at intake:

- **Talking head + brand** → `reel-style-clone` (if a reference exists) → `branded-ad-edit`
  (crops/transcribe/storyboard/compose) → `sound-design` (SFX + bed) → QA loop with
  `video-qa` (snapshot → look → fix → render → verify the MP4 with the engine) → deliver via
  `video-review-canvas` → revision rounds (notes readback, frame-evidence per note,
  `edl-tighten` for pacing, new file per version, same slug) → optional `capcut-export`.
- **The creator's own signature reel look** → `reel-recut` (one JSON spec, deterministic).
- **Which moments of an episode to clip** → `clip-selection`, once per episode: the agent maps the
  transcript and judges 20+ candidates against an editable rubric (gates, then weighted scores);
  `check.py` verifies the quoted lines are verbatim, cut edges fall at clause ends, estimates the
  finished length and renders the ranked `moments.md` from `candidates.json`. `already_clipped.py`
  counts other channels' uploads of a moment (YouTube search, no download). The picks feed podcast-clip.
- **A 16:9 podcast or interview episode → vertical clips** → `podcast-clip`: per clip a
  `plan.json` (range, cold-open hook, camera shots, title, people) drives `build_clip.py`, which
  reframes the segment to 9:16 (YuNet face track, lazy camera, stacks, wide/panel source
  graphics) and writes the reel-recut spec for the captions, title, name tags and pause
  removal. Python (numpy, Pillow, OpenCV), ffmpeg, whisper.cpp and yt-dlp; no cloud dependency.
  The look comes from a **clip style** (`podcast@N`, below), not from the script. Enhancements
  are planned per clip with `plan_enhancements.py` (visual-change gaps → proposed punch-ins,
  inserts, cards, charts), approved by the user, then copied into the plan. Cards are
  HyperFrames compositions rendered to alpha ProRes 4444, and charts are matplotlib frames to
  the same format. Both play as full-screen takeovers with the captions on top, and each one's
  source line is written into the project's posting kit. A visual-first style (`podcast-visual`)
  adds diagram cards (compare, timeline, steps, flow: four more HyperFrames templates), B-roll from
  stock libraries (`fetch_broll.py stock`: Pexels / Pixabay search, the sharpest small file for a
  9:16 crop, a licence receipt and a contact sheet), one short web section by exception
  (`fetch_broll.py web`: yt-dlp, a stated reason, capped per clip), and scenes: animations written
  per beat as HyperFrames compositions and rendered opaque by `render_scene.py`. Every fetched or
  rendered file carries a receipt (`<media>.json`); the build fills the insert's credit, licence and
  reason from it, refuses a receipt that names another source than the plan, and writes the posting
  kit's source lines from it. Every borrowed listening shot is
  measured by `listener_check.py` (YuNet landmarks, lips opening and closing) before the reframe,
  and the build refuses one where the listener is talking (style `broll.listener_check`). The `flash` hook join (`flash.py`) draws a white flash with a light leak over the hook -> body cut
  as a reel-recut overlay on the top layer, and mixes in a synthesized whoosh-into-boom in the loudness pass. The sound
  layer (`audio_layer.py`, `sfx_kit.py`; style `audio.music` / `audio.sfx`) adds a quiet bed and the sounds each scene names in
  its `scene.json`, all synthesized locally and mixed in that same pass. The post text (TikTok caption, YouTube
  Shorts title and description) is one `clipNN/post_kit.json` per clip, written from the clip's
  heard transcript and checked by `post_kit.py` (keyword placement, numbers and quotes against the
  transcript, platform limits, bait) before it writes the clip's block into the posting kit
  (`references/post-kit.md`).
- **Multi-take screen + camera + mic recordings** → `arcads-video-edit` (EDL base cut the
  reviewer locks, then a motion-graphics pass).
- **Event/conference/travel recap with spoken takes + supplied B-roll** → `recap-video`
  (reference forensics, line selection, B-roll catalog, exact base assembly, source-anchored
  captions/graphics, render/QA and review revisions). Its portable Python assembler writes
  versioned EDL/word maps; it needs Python and ffmpeg/ffprobe, with no new cloud dependency.
- **A script with its beats table and no footage yet** → `pre-shoot-edit`: B-roll clips and
  pre-composited walls cut from a spec (`cut_clips.py`, checked on `clip_strips.py` sheets), a
  split-screen HyperFrames comp keyed to the script's words (template `lib.mjs` SPLIT/FULL/VIS
  with `card().push()`), stand-in timing at the speaker's pace over a placeholder camera layer
  (`standin.py`), `storyboard.py` ids shared by stand-in and real builds, stand-in previews on
  the review canvas. On edit day the Stage 0 intake runs on the real take, its words replace the
  stand-in list, every beat re-times, then QA and delivery as usual. Python, ffmpeg/ffprobe and
  HyperFrames; no cloud dependency.
- **One long recording of many hooks** → `hook-splitter`; an approved body plus many hooks →
  `hook-variations`; any batch of more than two files → `naming-convention` before delivery.
- **AI-actor footage that sounds sterile** → `ai-audio-sound-design` (audio-only pass).
- **An uncut take carrying stacked image overlays** → `talking-head-image-overlays`. This lane
  inverts the usual base cut (keeps ~15% of runtime as pauses) and ships no audio assets.
- B-roll comes from `broll-capture` (real screens) or `openart-broll` / `arcads-broll`
  (generated).

The specialist skills are also independently invocable for narrowly scoped requests.

## The QA engine (`tools/video-qa`)

The `video-qa` skill documents the four layers as a procedure; `tools/video-qa` implements
them. It is a self-contained node package: `npm --prefix tools/video-qa install` once, then
`npm --prefix tools/video-qa run qa:video -- …` from anywhere (relative paths resolve
against the directory you ran it from via `INIT_CWD`, and `.env` is read from there first,
then from this repo's root). Reports land next to the video in `_qa/<stem>/`; exit codes
0 / 1 / 2 = PASS / PASS_WITH_WARNINGS / FAIL. Coverage is explicit; incomplete optional
checks warn, required missing layers fail. Layer 3 (Gemini) skips cleanly without
`GEMINI_API_KEY`; transcription uses whisper.cpp via `npx hyperframes transcribe`, falling
back to OpenAI whisper-1 when `OPENAI_API_KEY` is set. `npm --prefix tools/video-qa test`
runs offline fixtures, source-order/occurrence checks, cache/coverage tests and real media
regressions. Live transcription tests require explicit opt-in. Each layer is isolated so an
optional backend failure does not discard the technical report; incomplete results are not cached.

**LF frame checks (2026-10-16).** `src/layer-frames.ts` + `src/jev.ts` (fetch-based TypeSafe
client, multipart images, `TypeSafe-Danger-Zone-Images` header, model pinned by
`VIDEO_QA_JEV_MODEL`, default `jev-1.14.0`). Samples 1 fps plus caption/graphic midpoints (cap
90), asks one request per frame: overlay text in a vertical frame's top 14% / bottom 26% (two
yes/no answers plus a text box more than 2% into a zone), a pasted graphic over a visible face
(p ≥ 0.75), caption over a face (LOW), and optional likeness against `--likeness-ref`. Runs of
flagged frames become anchored MEDIUM issues with evidence frames in `_qa/<stem>/frames/`. The CLI
runs it by default; `runQa()` only when `frames` is passed. Without `TYPESAFE_API_KEY` it skips
and is not counted as missing coverage; a degraded run warns (any failed frame request makes the
layer degraded, keeps its findings and is not cached); `--require-layers frames` makes it mandatory.
Event midpoints win over nearby regular samples and survive the frame cap. The layer cache is keyed to
the output directory and ignored when its evidence frames are missing. Offline tests inject the client
(`src/__tests__/layer-frames.test.ts`).

`qa:storyboard` takes a storyboard JSON, composition HTML and optional render. It checks
stable IDs and absolute `data-start`/`data-duration`/`data-end` schedules, then samples the
actual video into per-element contact sheets. Static coverage never implies verified rendered
visibility; CSS, JavaScript, occlusion and nested composition offsets still need inspection.

## Durable state, footage and revisions

`tools/editor/editor.py` keeps `project.json` in each media project. It records source/style
fingerprints, stage receipts, versioned render hashes, approvals and review notes. Read-only
`status`/`resume` recompute stale state from files. Explicit `resume --run` executes one
configured argv command (no shell), requires output artifacts and records failures/logs.
Writers are serialized; a running stage cannot be replaced by another stage mutation.
See `tools/editor/README.md` for the CLI and lifecycle.

The catalog is separate from an individual edit so projects can share one library. Media
content hashes identify assets; metadata, contact sheets and local transcripts are cached.
Editorial intervals, restrictions and previous uses are retained across copies/renames.
Transcription uses supplied sidecars or an explicitly requested installed whisper-cli/model;
there is no automatic cloud fallback or model download in the catalog.

Canvas v2 embeds a version manifest and loads public `comments` plus append-only
`reviewEvents` from the existing here.now store. Events record replies, status and paired
frame evidence. A local demo mode uses browser storage and explicitly labels that scope.
Exported revision JSON includes raw records and replayed notes; `project import-review`
updates the project's snapshot. Publishing remains a separate existing here.now operation.

The recut renderer's `cut_timeline.py` replaces long select/aselect expressions with bounded
16-span lossless FFV1/PCM batches, reconstitutes the frame grid after concatenation, and
encodes AAC once. The same grid drives keep windows and cumulative sample counts, including
fractional FPS. Rendered frame counts, PCM samples, audio duration and full decode are verified.

## Setup and regression entry points

`bash scripts/setup.sh --demo` is the first-run path. It creates missing local config,
installs project dependencies and builds an API-free synthetic demo. `--link-skills DIR`
adds relative links without overwriting existing paths. The offline doctor requires only
the selected workflow's dependencies. Global package installation requires `--install-system`;
git configuration is never changed implicitly.

`bash scripts/test.sh --integration` runs setup safety, project/catalog, canvas, TypeScript,
technical/storyboard/seam/long-cut QA and recap assembler regressions. The offline suite also
covers the clip-style loader (validation, `extends` merge, schema doc in sync) and overlay
timing: a plan word mapped to the clip's timeline, then through pause removal to output seconds. GitHub Actions uses
the same Linux workflow. Test sources are generated locally; media and private state remain
outside version control.

## Working-folder mode and the projects directory

A user's videos usually live in their own working repo, not here. The pattern:

1. Run `bash "<pack>/scripts/setup.sh" --no-install --link-skills "<working-repo>"` to
   create relative skill links for the actual directory layout, preserving existing paths.
   A Claude Code session started there loads the skills while their files stay in this repo.
2. `MASTER_CONTEXT.md` (here, gitignored) names the **projects directory**; every skill
   creates `<projects dir>/<project-slug>/` for its working files and never moves media into
   this repo. `VIDEO_PROJECTS_DIR` in `.env` says the same for scripts.
3. The working repo aliases the QA engine (`"qa:video": "npm --prefix \"<pack>/tools/video-qa\" run qa:video --"`).
4. Personal/process split: generic lessons go into the skill; the client, the fee, the
   reviewer's name, machine paths and review URLs go into MASTER_CONTEXT.md or the working
   repo's own logs. `scripts/scrub-check.sh` enforces it at commit and push time.

## Clip styles

A clip style is a versioned JSON file (`styles/<name>/v<N>.json`, referenced as `name@N`). It
can `extends` an earlier version and list only what changes. `podcast-clip/scripts/style.py`
holds the schema (every key's type, default, and which stage reads it), validates a style, and
merges its `extends` chain:
- an unknown key or a wrong type stops the build;
- a missing key takes its default with a warning;
- a feature not built yet must stay disabled (`NOT_BUILT`; none at the moment).

Different looks are different style names, not only versions: `podcast@N` is the speaker-led
clip, `podcast-visual@N` (extends `podcast@2`) the visual-first one. The `planner` section is read
only by `plan_enhancements.py` and is left out of the vertical's cache key.

Every build writes `style.resolved.json` next to the clip, so a render can be traced to exact
values. A published version is frozen: rebuilding an old clip with its old version reproduces
it bit for bit. Styles are looked up in the project's `styles/`, then `VIDEO_STYLES_DIR`, then
this pack's `styles/`. `references/style-schema.md` is generated from the schema (`style.py
doc`), and a test fails when it falls behind.

## External dependencies (documented, not vendored)

- **HyperFrames** — composition + render engine: `npx hyperframes`, plus
  `npx hyperframes skills update talking-head-recut` for fonts/gsap; `npx hyperframes
  transcribe` is the default whisper.cpp route. podcast-clip's graphic cards use it through
  `setup.sh --lane hyperframes` (the first render downloads its own Chrome, ~190 MB).
- **matplotlib + fontTools** — podcast-clip's sourced charts (`render_chart.py`) and static
  instances of the style's variable font.
- **Pexels / Pixabay APIs** (free keys, optional) — podcast-clip's stock B-roll search
  (`fetch_broll.py stock`); the web exception uses yt-dlp.
- **ffmpeg / ffprobe** — all probing, extraction, cropping, muxing. Python project tools
  accept `FFMPEG` / `FFPROBE` or `FFMPEG_PATH` / `FFPROBE_PATH`, then search PATH and
  Homebrew locations. The QA
  engine uses `FFMPEG_PATH` / `FFPROBE_PATH`, then Homebrew locations, then PATH.
  No libass/drawtext needed anywhere — text goes through PIL PNGs or HTML.
- **whisper-cli + ggml models** — word-level transcription and VAD for the cut planners
  (`WHISPER_CLI`, `WHISPER_MODEL`, `VAD_BIN`, `VAD_MODEL`).
- **node >= 20**, **python3** (+ PIL; numpy/scipy for `ai-audio-sound-design`).
- **ElevenLabs API** — `ELEVENLABS_API_KEY`; **OpenAI** (optional) — `OPENAI_API_KEY`;
  **Gemini** (optional) — `GEMINI_API_KEY`; **Arcads** (optional) — `ARCADS_BASIC_AUTH` /
  `ARCADS_API_KEY` + workspace ids; **OpenArt MCP** (optional).
- **here-now skill** — canvas publishing; docs at https://here.now/docs (fetch with
  `User-Agent: claude`), credentials in `~/.herenow/credentials`.
- **pyJianYingDraft** in a venv — CapCut export only. **Swift toolchain** — builds
  `hook-variations`' `avtest` probe on first use.

## Provenance

Distilled from a production editing stack and real shipped edits: a 4-round paid brand ad,
a style-clone reel, a product-news explainer built from a generated likeness, an eight-version
multi-take product demo, a 21-hook composite split and re-joined into 42 variants, and a
10-scene AI-actor audio pass. The hard-won lessons (two crop candidates shown as images, one
batched snapshot, per-note evidence tables, new file per version, verify-in-pixels, verify with
a different decoder than you built with) are baked into the skills rather than left as tribal
knowledge.
