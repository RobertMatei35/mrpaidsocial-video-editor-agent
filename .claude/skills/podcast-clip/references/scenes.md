# Scenes: custom B-roll animated for one beat

A scene is a short animation (1.5-4.5 s) written for the one thing the speaker is saying, rendered
locally with HyperFrames by `scripts/render_scene.py` and placed as a full-screen B-roll insert
(`source: "scene"`). It is the default for what no camera could film: an idea, a number changing,
a process, a comparison of sizes, money moving. It is the clip's own material, so it adds the most
originality per second. Free and local; ~30 s to render.

## Make one

```
cp -r <skill>/assets/scenes/starter <project>/scenes/<id>       # the contract + motion examples
# rewrite index.html for the beat; edit scene.json
python scripts/render_scene.py scenes/<id> podcast-visual@1 --project <project>
```

`scene.json`: `brief` (one line: what it shows; it goes to the posting kit and the review),
`words` (the spoken words it illustrates), `duration` (at most `broll.max_len_s`), `variables`
(values the scene's script reads). Output: `scenes/<id>.mp4` (opaque, canvas size, no audio) and its
receipt `scenes/<id>.mp4.json`; the build refuses a scene insert without the receipt. Place it:

```json
{"source": "scene", "media": "scenes/<id>.mp4", "word": "doubled", "lead": 0.2, "duration": 3.0}
```

## The contract (render_scene.py checks the first three)

- One root element with `data-composition-id` and `data-duration` (the script sets the duration).
- One paused GSAP timeline registered on `window.__timelines`, LAST: build inside
  `document.fonts.load(...).then(build, build)` so text is measured in the style font, then register.
- Only local assets. `gsap.min.js` and `font.ttf` are copied in; put any svg or png in the scene
  folder. A remote `src`, `href`, `url()` or `@import` is refused (the render must not depend on the
  network, and the same input must give the same frames).
- Values from `window.__hyperframes.getVariables()`: `accent`, `text`, `muted`, `dark`, `stroke`,
  `w_title` / `w_label` / `w_body` (font weights), `w`, `h`, `safe_top`, `caption_top`, `safe_width`,
  `uppercase`, `duration`, plus the scene's own `variables`.
- Opaque: paint the whole frame (the root gets the brand dark). It is a cutaway.

## Layout

- The caption bed and captions draw over the bottom of every insert. Keep the subject between
  `safe_top` (the platform's top UI) and `caption_top` (where the bed starts): centre it on
  `(safe_top + caption_top) / 2`.
- Keep text inside `safe_width` and left of the right-hand button column (x ~900 below y ~680).
- Text is for a word or a figure, not a sentence: the captions already carry the words. A scene with
  a paragraph in it is a card, and a card has a template.
- **1-2 short labels name the real thing the scene shows** (company, amount, place), on or right beside
  its drawing. Skip the label when the picture is already clear without it.
- A label is true to what the speaker says or to a checked source; text only, never a logo. When it draws
  a claim, it names who or what, and does not state the claim as fact.
- Readable on a phone (about 50 px or more on the 1080 canvas), and clear of the title, captions and name tag for
  the whole scene. No hidden, tiny or repeated keywords.

## Motion vocabulary (all in the starter)

- **Never a frozen frame**: a slow push on the whole scene (`scale 1 -> 1.06` over the duration),
  with `transform-origin` on the subject, so the push grows around it and not into the UI zone.
- **Strokes that draw on**: an SVG path with `stroke-dasharray` / `stroke-dashoffset` = its length.
  Hide it (`opacity: 0`) and show it with `tl.set(path, {opacity: 1}, t)` when the draw starts: a
  round line cap draws a dot at the start of an undrawn stroke (seen on the first render).
- **Pops**: `fromTo({opacity: 0, scale: 0.6}, {opacity: 1, scale: 1, ease: "back.out(2)"})`.
- **Count-ups**: tween a plain object and write the number in `onUpdate`.
- **Particles**: seeded (mulberry32), so every render gives the same frames.
- Place tweens at absolute seconds; time the main beat to land with the spoken word (the insert
  starts on its `word`, minus `lead`). Read the times off `print_words.py` for the insert's span and
  keep every action out of the speaker's long pauses: pause removal shortens a pause under an
  insert too (style `pacing.min_pause`), so a car that stops or a light that dims inside a 1.2 s pause is cut
  out of the render with it. Land each action on a word.
- Rotating or scaling an SVG `<g>` (or any SVG shape): `gsap.set(el, {transformOrigin: "50% 50%"})`
  first (`"50% 100%"` for a thing standing on a surface). An SVG element's default origin is its
  bounding box's top-left corner, so a car meant to turn in place swung around its bumper.
- Several tweens of one property on one element: give the later ones `immediateRender: false`, or
  the last one created sets the first frame (a timeline line drawn half-way on frame 0, seen once).

## Sounds

Heard only with a style that has `audio.sfx` on. Plan `audio`: `"scenes": false` turns them all off for a clip, `mute` one.

- When you write a scene, name the 1 or 2 events in it that make a sound and give each its own variable. Let the
  biggest one fall in a pause of the voice, or just before its key word, when the timing allows it.
- The sounds stand next to the variables in `scene.json`:

  ```json
  "variables": {"go_at": 0.1, "hit_at": 1.3},
  "sounds": [{"cue": "hit_at", "kind": "riser", "role": "accent", "s": 1.15},
             {"cue": "hit_at", "kind": "crash", "role": "peak"}]
  ```

  `plus` moves the strike from the variable, in seconds: put it where the frame really changes, which is often later than
  the tween's start (a `whoosh` on the middle of the move, a `clack` where it stops). `softer` takes dB off one sound.
- Choose by what the viewer sees: moves `whoosh`; cut into a scene `reverse`; tension towards a hit `riser`; pops up
  `pop`; a choice `click`; locks into place `clack`; one by one `ticks`; a number runs `count`; an alert `notify`; right
  `ding`; solved `success`; wrong `error`; warning `alarm`; switches off `powerdown`; hacked `glitch`; a deadline `clock`;
  fear `heartbeat`; stamp, door, burst `thud`; hit and breaks `crash`; the main claim `boom`; huge and dark `braam`; money
  `cash`; typed text `typing`; a photo or document `shutter`; chance `coin`.
- Roles: `accent` for most, `beat` for up to 3, `peak` for the clip's one big sound. 3 to 6 events per clip, at least
  0.8 s apart. The build refuses a second peak or riser, an eighth kind and a third use of one kind.
- `error`, `alarm` and `braam` cover the voice most: in a pause, or right after the word. `cash`, `success` and `coin`
  sound light: never under a loss or someone's suffering. A scene where nothing happens stays quiet.
- Death, abuse, illness, war victims: no sounds, on the scene or the word (`"scenes": false`, `"bed": false` for a whole clip).
- **Taste rules** (a reviewer's ears on a phone, 2026-12-28, one clip; kept as they were): `thud` on a burst, `glitch` on
  servers lighting up, `whoosh` then `clack` on two rows changing places, `ding` on a goal lighting up, `riser` into `crash`
  on a smash, and the bed dropping out before the last line. The levels in `audio_layer.py` are the ones heard. The other
  kinds have not been judged by ear: ask after the first clip that uses one, and write the answer here.
- Look at the cue sheet the build writes (`_audio/`): the middle frame of each three is the one the strike lands on.

## What a scene must never be

- A real person's likeness, a real company's logo or product shot, or a recreation of a real event
  presented as footage. Draw the idea (a house, a chart line, coins, a crowd of icons), not the brand.
- A claim the speaker did not make, or a figure they did not say (a number in a scene is theirs or
  sourced, like a card's).
- Decoration: each scene shows the thing being said at that moment.
- A spoiler: a label that names what the speaker is about to reveal ("it was my neighbor") gives the
  story's turn away before they say it. Label only what has been said by the scene's last frame.

## Verify

Look at four frames of the render (start, the main beat, the hold, the last frame) with guides at
`safe_top`, `caption_top` and the caption line: the first frame has nothing stray on it, the subject
stays out of the top UI zone through the push, nothing important sits under the caption bed, and
things that meet sit where they belong on the hold frame (a parked car rendered inside the house it
was meant to stand before).
`render_scene.py` warns when the middle frame is one flat colour (a scene that rendered blank).
HyperFrames' lint warning `nested_structure_needs_subcomposition` only affects its Studio view.
