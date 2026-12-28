#!/usr/bin/env python3
"""The sound layer under a clip's voice: a quiet bed and effects on things that visibly happen, made here,
locally (no API, no licence question; the same input always gives the same sound).

plan.json, read when the style has audio.music / audio.sfx enabled:

  "audio": {"bed": true, "scenes": true, "mute": ["<scene id>:<variable>"],
            "cues": [{"word": "company", "near": 48.2, "kind": "thud", "role": "accent"}],
            "bed_out": [{"before_word": "was", "near": 49.3}],
            "hit": {"on": "<scene id>", "kind": "thud|tick|alarm|coin", "cue": "<variable>"}}

  bed      a drone without melody, beat or voice, from the first frame to the last,
           audio.music.bed_db_under_voice dB (loudness, LUFS) under the voice
  scenes   (default true) plays the "sounds" of every scene in the clip, from scenes/<id>/scene.json:
             "sounds": [{"cue": "hit_at", "kind": "crash", "role": "peak", "plus": 0.0, "softer": 0}]
           cue = the scene variable holding the event's second; plus = seconds from it to the strike;
           softer = dB off this one sound; s, n, gap, f, f0, f1, seed go to the sound's function (sfx_kit.py).
           plan "sounds": {"<scene id>": [...]} replaces a scene's own list for this clip
  mute     sounds of a scene left out, by scene and cue
  cues     moments outside scenes, placed by word like a punch (near = segment seconds). Something must
           still change on that word: a punch-in, a label, a B-roll cut
  bed_out  once: the bed drops out in the pause (0.3-0.6 s, already there) before a word
  hit, payoff   the older form: one sound starting with its scene, landing on the cue

A role is a level: the effect's peak under the speech's peak (ROLE_DB, plus the kind's TRIM). Refused: a
second peak, a second riser, an eighth kind, a third use of one kind, events under 0.8 s apart.
A recording assets/sfx/<kind>.wav (+ <kind>.json {"strike": s}) replaces a kind's function.
A sensitive topic (death, abuse, illness, war victims) takes none of it: "bed": false, "scenes": false.

  audio_layer.py <project> <clipNN> --audio FILE.json --tag NAME [--bed-db 20]

makes a listening test from a FINISHED clip: renders/<slug>-<version>-NAME.mp4 (and ...-voice.mp4 when it
is missing), the finished render's own video stream, copied, over the finish's lossless dialogue.wav, both
through the same loudness pass. FILE.json holds the plan's "audio" object. Also writes _audio/<...>.jpg, the
frames before, at and after every strike, and compares what whisper hears near each effect with the
voice-only file. An existing file is never overwritten.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import difflib
import inspect
import json
import os
from pathlib import Path
import re
import subprocess
import sys

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sfx_kit  # noqa: E402
from flash import SR, _filt, write_wav  # noqa: E402

HIT_UNDER_DB = 9.0   # the older hit / payoff: peak below the speech's peak
HIT_MAX_S = 0.5
LEAD_MAX_S = 0.2     # longest rise before a cue
FADE_IN_S, FADE_OUT_S = 0.01, 0.2
KINDS = ("thud", "tick", "alarm", "coin")
SFX = Path(__file__).resolve().parents[1] / "assets/sfx"   # recordings that replace a function
ROLE_DB = {"accent": 11.0, "beat": 10.0, "peak": 4.0}      # peak below the speech's peak, before TRIM
MIN_GAP_S, MAX_KINDS, MAX_SAME, GLITCH_MAX_S = 0.8, 7, 2, 0.36
MAX_EVENTS, MAX_BEATS = 6, 3                               # above these: a warning, not a refusal
ONE_EVENT = ({"riser", "crash"}, {"riser", "boom"}, {"riser", "braam"}, {"whoosh", "clack"})
BED_FADE_S, PAUSE_S, PAUSE_DB = 0.06, (0.3, 0.6), 20.0     # bed_out; a pause is this far under the loud speech


def decode(path):
    """A media file's sound as float32 (n, 2) at SR."""
    pcm = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", str(path), "-map", "0:a", "-ac", "2", "-ar",
                          str(SR), "-f", "f32le", "-"], capture_output=True, check=True).stdout
    return np.frombuffer(pcm, np.float32).reshape(-1, 2)


def lufs(x):
    """Integrated loudness (EBU R128) of float (n, 2) at SR."""
    err = subprocess.run(["ffmpeg", "-nostdin", "-hide_banner", "-nostats", "-f", "f32le", "-ar", str(SR), "-ac", "2",
                          "-i", "-", "-af", "ebur128", "-f", "null", "-"],
                         input=np.ascontiguousarray(x, np.float32).tobytes(), capture_output=True,
                         check=True).stderr.decode("utf-8", "replace")
    return float(re.findall(r"I:\s+(-?[\d.]+|-inf) LUFS", err)[-1])


def bed(n, seed=7):
    """n samples of the drone, (n, 2), peak 1.0. Fixed tones on one root and its fifth (neither major nor
    minor, never a tune), each breathing on its own 7-13 s cycle, with a little air. Most of it sits at
    220-660 Hz, where a phone speaker still plays."""
    rng = np.random.default_rng(seed)
    t = np.arange(n) / SR
    out = np.zeros((n, 2))
    for f, amp in ((110, 0.4), (165, 0.4), (220, 0.8), (330, 0.8), (440, 0.7), (660, 0.4)):
        tone = np.sin(2 * np.pi * (f * t + rng.random()))  # in phase left and right: safe in mono
        period, ph = rng.uniform(7, 13), rng.random()
        for ch in range(2):
            out[:, ch] += amp * tone * (0.8 + 0.2 * np.sin(2 * np.pi * (t / period + ph + 0.15 * ch)))
    air = _filt(rng.standard_normal(n), lo=250, hi=1200)
    out += (0.35 * air / max(air.std(), 1e-9))[:, None]
    env = np.minimum(np.clip(t / FADE_IN_S, 0, 1), np.clip((n - 1 - np.arange(n)) / (FADE_OUT_S * SR), 0, 1))
    out *= env[:, None]
    return (out / np.abs(out).max()).astype(np.float32)


def hit(kind, lead_s=0.0, seed=7):
    """One effect, (n, 2), peak 1.0, at most HIT_MAX_S long. Its strike is lead_s after its first sample; a
    soft rise fills the lead. The body sits between 200 Hz and 2 kHz; deep bass is an extra."""
    if kind not in KINDS:
        raise SystemExit(f"audio: unknown effect kind {kind!r} (one of {', '.join(KINDS)})")
    if not 0 <= lead_s <= LEAD_MAX_S:
        raise SystemExit(f"audio: the cue is {lead_s:.2f} s after its scene starts; the rise may last {LEAD_MAX_S} s")
    rng = np.random.default_rng(seed)
    n = int(round(HIT_MAX_S * SR))
    t = np.arange(n) / SR - lead_s
    on, tp = t >= 0, np.clip(t, 0, None)
    def noise(lo, hi):
        x = _filt(rng.standard_normal(n), lo=lo, hi=hi)
        return x / x.std()
    if kind == "thud":
        f = 210 + 170 * np.exp(-tp / 0.03)                       # the body's pitch drops 380 -> 210 Hz
        x = (1.0 * np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-tp / 0.07)
             + 0.60 * np.sin(2 * np.pi * 2.3 * np.cumsum(f) / SR) * np.exp(-tp / 0.05)   # what a phone plays
             + 0.40 * noise(400, 1800) * np.exp(-tp / 0.045)
             + 0.45 * np.sin(2 * np.pi * 62 * tp) * np.exp(-tp / 0.11)
             + 0.10 * noise(1800, 5000) * np.exp(-tp / 0.012))
    elif kind == "tick":
        x = np.sin(2 * np.pi * 1300 * tp) * np.exp(-tp / 0.012) + 0.25 * noise(800, 5000) * np.exp(-tp / 0.006)
    elif kind == "alarm":                                         # two short beeps, high then low
        x = sum((np.sin(2 * np.pi * f0 * tp) + 0.3 * np.sin(6 * np.pi * f0 * tp))
                * np.clip((tp - a) / 0.005, 0, 1) * np.clip((a + 0.12 - tp) / 0.02, 0, 1)
                for f0, a in ((880, 0.0), (660, 0.14)))
    else:                                                         # coin: a struck, inharmonic ring
        x = sum(g * np.sin(2 * np.pi * f0 * tp) * np.exp(-tp / d)
                for f0, g, d in ((1480, 1.0, 0.12), (2390, 0.7, 0.09), (3870, 0.4, 0.05)))
    x = x * np.clip(tp / 0.002, 0, 1) * on
    x = x / np.abs(x).max()
    if lead_s:
        x = x + np.where(on, 0, 0.12 * noise(300, 2500) / 3 * np.exp(4 * np.minimum(t, 0) / lead_s))
    x = x * np.clip((HIT_MAX_S - lead_s - 1 / SR - t) / 0.06, 0, 1)
    x = (x / np.abs(x).max()).astype(np.float32)
    return np.stack([x, x], 1)


class Clock:
    """Where a scene's or a word's moment falls in the output.

    scenes  {scene id: (vertical second it starts, seconds it lasts)}
    out     vertical seconds -> output seconds (build_clip.out_time on the finish's cuts)
    word    plan word reference -> output second"""
    def __init__(self, project, scenes, out=lambda v: v, word=None):
        self.project, self.scenes, self.out, self._word = Path(project), scenes, out, word

    def meta(self, sid):
        if sid not in self.scenes:
            raise SystemExit(f"audio: no scene '{sid}' in this clip (it has: {', '.join(self.scenes) or 'none'}); "
                             "an effect must belong to something visible")
        p = self.project / "scenes" / sid / "scene.json"
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}

    def start(self, sid):
        self.meta(sid)
        return max(0.0, float(self.out(self.scenes[sid][0])))

    def variable(self, sid, name):
        v = self.meta(sid).get("variables", {})
        if name not in v:
            raise SystemExit(f"audio: scene '{sid}' has no variable '{name}' (it has: {', '.join(v) or 'none'})")
        return float(v[name])

    def scene(self, sid, second):
        """Output second of a scene's own second. An insert can lie over cuts, so the second goes through the
        cut list; a scene with a `cuts` variable is already drawn in output time and does not."""
        v0, lasts = self.scenes[sid]
        drawn_out = "cuts" in self.meta(sid).get("variables", {})
        if not 0 <= second <= lasts + 1e-6:
            raise SystemExit(f"audio: second {second:.2f} of scene '{sid}' is not on screen (it shows {lasts:.2f} s)")
        return float(self.out(v0)) + second if drawn_out else float(self.out(v0 + second))

    def word(self, ref):
        if self._word is None:
            raise SystemExit("audio: no word times here to place a cue on a word")
        return float(self._word(ref))


def sound(kind, **opts):
    """(mono float at SR with peak 1.0, seconds from its first sample to its strike) for any kind."""
    rec = SFX / f"{kind}.wav"
    if rec.exists():
        x = decode(rec).mean(1).astype(float)
        meta = rec.with_suffix(".json")
        return x / np.abs(x).max(), float(json.loads(meta.read_text(encoding="utf-8"))["strike"]) if meta.exists() else 0.0
    if kind in KINDS:
        if opts:
            raise SystemExit(f"audio: '{kind}' takes no {', '.join(opts)}")
        return hit(kind)[:, 0].astype(float), 0.0
    if kind not in sfx_kit.KIT:
        raise SystemExit(f"audio: unknown effect kind {kind!r} (one of {', '.join((*KINDS, *sfx_kit.KIT))})")
    f = sfx_kit.KIT[kind]
    bad = set(opts) - set(inspect.signature(f).parameters)
    if bad:
        raise SystemExit(f"audio: '{kind}' takes no {', '.join(sorted(bad))}")
    if kind == "glitch" and opts.get("s", 0) > GLITCH_MAX_S:
        raise SystemExit(f"audio: a glitch lasts at most {GLITCH_MAX_S} s (it covers the voice)")
    return f(**opts)


def collect(audio, clock):
    """Every effect the plan and its scenes ask for: [{name, kind, role, db, at (output second of the strike),
    scene, opts}], in time order."""
    out = []
    def add(name, c, at, scene=None):
        if c.get("role", "accent") not in ROLE_DB:
            raise SystemExit(f"audio: {name}: unknown role {c['role']!r} (one of {', '.join(ROLE_DB)})")
        role = c.get("role", "accent")
        out.append({"name": name, "kind": c["kind"], "role": role, "at": at + float(c.get("plus", 0)), "scene": scene,
                    "db": ROLE_DB[role] + sfx_kit.TRIM.get(c["kind"], 0) + float(c.get("softer", 0)),
                    "opts": {k: v for k, v in c.items()
                             if k not in ("cue", "kind", "role", "plus", "softer", "word", "near", "n", "t")}})
    for name in ("hit", "payoff"):
        ref = audio.get(name)
        if ref:
            lead = clock.variable(ref["on"], ref["cue"]) if ref.get("cue") else 0.0
            out.append({"name": name, "kind": ref["kind"], "role": name, "at": clock.start(ref["on"]) + lead,
                        "scene": ref["on"], "db": HIT_UNDER_DB, "lead": lead, "opts": {}})
    mute, known = set(audio.get("mute", [])), set()
    own = audio.get("sounds", {})
    for sid in own:
        clock.meta(sid)  # refuses a scene that is not in the clip
    if audio.get("scenes", True):
        for sid in clock.scenes:
            for c in own.get(sid, clock.meta(sid).get("sounds", [])):
                known.add(f"{sid}:{c['cue']}")
                if f"{sid}:{c['cue']}" not in mute:
                    sec = clock.variable(sid, c["cue"]) + float(c.get("plus", 0))
                    add(f"{sid}:{c['cue']}", {k: v for k, v in c.items() if k != "plus"}, clock.scene(sid, sec), sid)
    if mute - known:
        raise SystemExit(f"audio: nothing to mute at {', '.join(sorted(mute - known))}")
    for c in audio.get("cues", []):
        add(f"word '{c.get('word', c.get('t'))}'", c, clock.word(c))
    return sorted(out, key=lambda c: c["at"])


def check(cues):
    """Refuses a set of effects that breaks the limits; returns warnings."""
    kinds = [c["kind"] for c in cues]
    if sum(c["role"] == "peak" for c in cues) > 1:
        raise SystemExit("audio: a second peak sound; a clip has one")
    if kinds.count("riser") > 1:
        raise SystemExit("audio: a second riser; a clip has one")
    if len(set(kinds)) > MAX_KINDS:
        raise SystemExit(f"audio: {len(set(kinds))} kinds of sound; at most {MAX_KINDS}")
    for k in set(kinds):
        if kinds.count(k) > MAX_SAME:
            raise SystemExit(f"audio: '{k}' is used {kinds.count(k)} times; at most {MAX_SAME}")
    events = len(cues) and 1
    for a, b in zip(cues, cues[1:]):
        if a["scene"] and a["scene"] == b["scene"] and {a["kind"], b["kind"]} in ONE_EVENT:
            continue
        events += 1
        if b["at"] - a["at"] < MIN_GAP_S - 1e-6:
            raise SystemExit(f"audio: {a['kind']} at {a['at']:.2f} s and {b['kind']} at {b['at']:.2f} s are "
                             f"{b['at'] - a['at']:.2f} s apart; events need {MIN_GAP_S} s")
    warn = []
    if events > MAX_EVENTS:
        warn.append(f"{events} sound events; {MAX_EVENTS} is the most that suits a 25-35 s clip")
    if sum(c["role"] == "beat" for c in cues) > MAX_BEATS:
        warn.append(f"more than {MAX_BEATS} beat sounds")
    return warn


def pause_before(voice, t):
    """(start, end) of the voice's own pause that ends on the word near second t."""
    w = SR // 100
    m = voice.mean(1)[:len(voice) // w * w].reshape(-1, w).astype(float)
    lev = 10 * np.log10((m ** 2).mean(1) + 1e-12)
    quiet = np.concatenate([[False], lev < np.percentile(lev, 90) - PAUSE_DB, [False]])
    edge = np.flatnonzero(np.diff(quiet.astype(int)))
    runs = [(a / 100, b / 100) for a, b in zip(edge[::2], edge[1::2]) if b - a >= 10]
    near = min(runs, key=lambda r: abs(r[1] - t), default=None)
    if near is None or abs(near[1] - t) > 0.25:
        raise SystemExit(f"audio: bed_out: no pause in the voice before {t:.2f} s")
    if not PAUSE_S[0] - 0.005 <= near[1] - near[0] <= PAUSE_S[1] + 0.005:
        raise SystemExit(f"audio: bed_out: the pause before {t:.2f} s lasts {near[1] - near[0]:.2f} s; it must be "
                         f"{PAUSE_S[0]}-{PAUSE_S[1]} s and is never made longer for this")
    return near


def layer(voice, audio, clock, bed_db=20.0, music=True, sfx=True):
    """(track the length of `voice`, report lines, cues)."""
    track = np.zeros((len(voice), 2), np.float32)
    said = []
    peak = float(np.abs(voice).max())
    if music and audio.get("bed", True):
        b = bed(len(voice))
        lv, lb = lufs(voice), lufs(b)
        b *= 10 ** ((lv - bed_db - lb) / 20)
        said.append(f"bed {lv - bed_db:.1f} LUFS, {bed_db:g} dB under the voice ({lv:.1f})")
        outs = audio.get("bed_out", [])
        if len(outs) > 1:
            raise SystemExit("audio: bed_out works once per clip")
        for o in outs:
            p0, p1 = pause_before(voice, clock.word(dict(o, word=o["before_word"])))
            t = np.arange(len(b)) / SR
            b *= np.maximum(np.clip(1 - (t - p0) / BED_FADE_S, 0, 1), np.clip((t - p1) / BED_FADE_S, 0, 1))[:, None].astype(np.float32)
            said.append(f"bed out {p0:.2f}-{p1:.2f} s, before '{o['before_word']}'")
        track += b
    cues = collect(audio, clock) if sfx else []
    for w in check(cues):
        said.append(f"WARNING: {w}")
    for c in cues:
        x, strike = (hit(c["kind"], c["lead"])[:, 0], c["lead"]) if "lead" in c else sound(c["kind"], **c["opts"])
        i0 = int(round((c["at"] - strike) * SR))
        x = x[max(0, -i0):]; i0 = max(0, i0)                 # a rise that would start before the clip
        x = x[:max(0, len(track) - i0)]
        track[i0:i0 + len(x)] += (x * peak * 10 ** (-c["db"] / 20)).astype(np.float32)[:, None]
        c["span"] = (i0 / SR, (i0 + len(x)) / SR)
        said.append(f"{c['at']:6.2f} s  {c['kind']:9} {c['role']:6} {c['db']:4g} dB under the speech peak  ({c['name']})")
    return track, said, cues


def cue_sheet(video, cues, fps, out):
    """One row per strike: the frame before it, the frame on screen at it, the frame after it."""
    from PIL import Image, ImageDraw
    w, h, pad = 270, 480, 34
    im = Image.new("RGB", (3 * w * 2, (len(cues) + 1) // 2 * (h + pad)), "white")
    d = ImageDraw.Draw(im)
    for i, c in enumerate(cues):
        x0, y0 = (i % 2) * 3 * w, i // 2 * (h + pad)
        n = int(np.floor(c["at"] * float(fps) + 1e-6))
        raw = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", str(video), "-vf",
                              f"select=between(n\\,{max(0, n - 1)}\\,{n + 1}),scale={w}:{h}", "-fps_mode", "passthrough",
                              "-frames:v", "3", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True, check=True).stdout
        for k in range(len(raw) // (w * h * 3)):
            im.paste(Image.frombytes("RGB", (w, h), raw[k * w * h * 3:(k + 1) * w * h * 3]), (x0 + k * w, y0 + pad))
        d.text((x0 + 8, y0 + 10), f"{c['at']:.2f} s  {c['kind']}  {c['name']}   (frame {max(0, n - 1)}, {n}, {n + 1})", fill="black")
    im.save(out, quality=90)


def heard(path):
    """[(second, word)] whisper hears in a file, or None without WHISPER_CLI / WHISPER_MODEL."""
    import tempfile
    cli, model = os.environ.get("WHISPER_CLI"), os.environ.get("WHISPER_MODEL")
    if not (cli and model and Path(cli).exists() and Path(model).exists()):
        return None
    with tempfile.TemporaryDirectory() as tmp:
        wav = Path(tmp) / "a.wav"
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", str(path), "-ac", "1", "-ar", "16000", str(wav)], check=True)
        subprocess.run([cli, "-m", model, "-f", str(wav), "-ml", "1", "-sow", "-ojf", "-np", "-of", str(Path(tmp) / "a")],
                       check=True, capture_output=True)
        segs = json.loads((Path(tmp) / "a.json").read_text(encoding="utf-8", errors="replace"))["transcription"]
    return [(s["offsets"]["from"] / 1000, w) for s in segs if (w := re.sub(r"[^a-z0-9]", "", s["text"].lower()))]


def misheard(plain, mixed, cues, reach=0.5):
    """[(cue, words in the voice-only file, words in the mix)] where the two differ within `reach` of an effect."""
    out = []
    ops = difflib.SequenceMatcher(None, [w for _, w in plain], [w for _, w in mixed], autojunk=False).get_opcodes()
    for op, a0, a1, b0, b1 in ops:
        if op == "equal":
            continue
        ts = [t for t, _ in plain[a0:a1]] + [t for t, _ in mixed[b0:b1]]
        for c in cues:
            if min(ts) <= c["span"][1] + reach and max(ts) >= c["span"][0] - reach:
                out.append((c, " ".join(w for _, w in plain[a0:a1]), " ".join(w for _, w in mixed[b0:b1])))
    return out


def listening_test(project, clip_name, audio, bed_db, tag):
    import build_clip as bc
    clip, plan = bc.load_clip(project, clip_name)
    stem = f"{plan['slug']}-{plan.get('version', 'v1')}"
    src = bc.ROOT / "renders" / f"{stem}.mp4"
    voice_mp4, out = (bc.ROOT / "renders" / f"{stem}-{k}.mp4" for k in ("voice", tag))
    wav = clip / "_audio" / f"{stem}-{tag}.wav"
    for p in (out, wav, wav.with_suffix(".jpg")):
        if p.exists():
            raise SystemExit(f"{p} exists: a delivered file is never overwritten; use another --tag")
    dialogue = clip / "_reel_work" / f"cuts-{stem}" / "dialogue.wav"
    voice = decode(dialogue)
    pieces, _ = bc.pieces_of(plan)
    said = bc.spoken(plan, bc.clip_words(clip, plan))
    clock = bc.sound_clock(clip, said, pieces, bc.plan_inserts(clip, plan, said, pieces))
    track, lines, cues = layer(voice, audio, clock, bed_db)
    print("\n".join(lines))
    wav.parent.mkdir(exist_ok=True)
    write_wav(wav, track)
    for p, mix in ((voice_mp4, None), (out, wav)):
        if p.exists():
            print(f"kept: {p}")
            continue
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-n", "-i", str(src), "-i", str(dialogue), "-map", "0:v",
                        "-map", "1:a", "-c", "copy", str(p)], check=True)
        bc.loudness_pass(p, mix)
        print(f"made: {p}")
    if cues:
        cue_sheet(out, cues, bc.FPS, wav.with_suffix(".jpg"))
        print(f"look at: {wav.with_suffix('.jpg')}")
        with ThreadPoolExecutor(2) as pool:
            plain, mixed = pool.map(heard, (voice_mp4, out))
        if plain is None:
            print("note: WHISPER_CLI / WHISPER_MODEL not set: the words near each effect were not checked")
        else:
            bad = misheard(plain, mixed, cues)
            for c, a, b in bad:
                print(f"HEARD DIFFERENTLY near {c['kind']} at {c['at']:.2f} s: voice only \"{a}\", with sounds \"{b}\"")
            print("words near the effects: " + ("see above" if bad else "the same as in the voice-only file"))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("project"); ap.add_argument("clip")
    ap.add_argument("--audio", required=True, help='JSON file with the plan\'s "audio" object')
    ap.add_argument("--tag", required=True, help="name of this version: renders/<slug>-<version>-TAG.mp4")
    ap.add_argument("--bed-db", type=float, default=20.0)
    a = ap.parse_args()
    listening_test(a.project, a.clip, json.loads(Path(a.audio).read_text(encoding="utf-8")), a.bed_db, a.tag)


if __name__ == "__main__":
    main()
