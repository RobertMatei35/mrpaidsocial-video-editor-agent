#!/usr/bin/env python3
"""Clip styles: a named, versioned JSON file holding every look decision of a clip.

A plan names its style as "name@version" ("podcast@1"); a bare "name" means its latest version.
Lookup order: <project>/styles/, $VIDEO_STYLES_DIR, then <pack>/styles/ (gitignored, personal,
except styles/_example/). Layout: <dir>/<name>/v<N>.json, or <dir>/<name>/style.json for an
unversioned style. A path to a .json file also works (a scratch style).

`extends: "name@version"` deep-merges this style over its parent. The merged result is validated
against SCHEMA below: an unknown key is an error, a missing key gets the default with a warning.
Colors anywhere may be a brand name ("accent", "dark", ...) or a hex "#RRGGBB".

usage: style.py resolve <ref> [--project DIR]     print the resolved style
       style.py example                         print a complete example style (the defaults)
       style.py doc                             print the schema table (references/style-schema.md)
"""
import copy, json, os, re, sys
from pathlib import Path

PACK = Path(__file__).resolve().parents[4]  # scripts < podcast-clip < skills < .claude < pack
REF_RE = re.compile(r"^([A-Za-z0-9_][A-Za-z0-9_.-]*)(?:@(\d+))?$")


class StyleError(ValueError):
    pass


class F:
    """One schema leaf: type, default, the build stages that read it, a note, allowed values."""
    def __init__(self, typ, default, stage, doc, choices=None):
        self.typ, self.default, self.stage, self.doc, self.choices = typ, default, stage, doc, choices


R = "reframe"; T = "finish"       # the two passes of build_clip.py: the 9:16 reframe, reel-recut finish
RES = "reserved"                  # carried by the schema, not built yet: must stay disabled / null
FONT_URL = "https://github.com/google/fonts/raw/main/ofl/montserrat/Montserrat%5Bwght%5D.ttf"

SCHEMA = {
    "name": F("str", None, "-", "style name (the folder under styles/)"),
    "version": F("int", None, "-", "version number (the vN.json file); a published version is frozen"),
    "description": F("str", "", "-", "what the style is for"),
    "extends": F("str|null", None, "-", "parent style ref; this file deep-merges over it"),
    "canvas": {
        "w": F("int", 1080, f"{R}, {T}", "output width, px"),
        "h": F("int", 1920, f"{R}, {T}", "output height, px"),
        "fps": F("num|source", "source", T, "output frame rate; \"source\" keeps the segment's rate"),
    },
    "brand": {
        "accent": F("color", "#4DA3FF", f"{R}, {T}", "title box, active/emphasis caption words, tag role line"),
        "text": F("color", "#FFFFFF", T, "caption and tag text"),
        "dark": F("color", "#14171C", f"{R}, {T}", "background: caption bed, bars, dips, fades, tag plate"),
        "muted": F("color", "#8A8F98", "graphics", "secondary text: a card's source line / attribution"),
        "stroke": F("color", "#000000", T, "caption outline"),
        "font": F("str", "Montserrat", "-", "font family name (documentation; the file comes from font_url)"),
        "font_url": F("str", FONT_URL, T, "TTF to download; a VARIABLE font so the named weights work"),
        "weights": {
            "title": F("str", "ExtraBold", T, "hook title weight (variable-font named instance)"),
            "caption": F("str", "ExtraBold", T, "caption weight"),
            "tag_name": F("str", "ExtraBold", T, "name-tag name line"),
            "tag_role": F("str", "Bold", T, "name-tag role lines"),
            "tag_org": F("str", "SemiBold", T, "name-tag organisation lines"),
        },
    },
    "safe_zone": {
        "top": F("int", 260, "graphics", "px kept free of information at the top (platform tabs); a headline image stays under it"),
        "bottom": F("int", 320, RES, "px kept free at the bottom (description, buttons)"),
        "safe_width": F("int", 760, f"{T}, graphics", "widest any text runs, centred (plan.safe_width overrides)"),
        "button_column_x": F("int", 900, "graphics", "x where the right-hand button column starts; a card stays left of it"),
    },
    "reframe": {
        "camera": F("str", "lazy", R, "lazy = face-tracked, moves only when the face leaves a dead zone; "
                    "fixed = the plan's crop only", ["lazy", "fixed"]),
        "close_ups": F("str", "full", R, "how a shot marked \"fit\" (the source's close-up camera) is framed: "
                       "full = the full-height 9:16 crop, picture to the bottom; fit = a wider window "
                       "(close_up_fit) over a dark band", ["full", "fit"]),
        "close_up_fit": F("num", 0.68, R, "window aspect for a close-up camera when close_ups is \"fit\""),
        "close_up_seam_px": F("int", 340, R, "height of the fade from a fit shot's picture into the dark band"),
        "wide_ease_s": F("num", 0.5, R, "zoom time into/out of a wide shot (shot ease_in/ease_out override)"),
        "max_punch": F("num", 1.12, R, "largest punch-in scale; also capped so the source window stays "
                       ">= the canvas width (no upscaling)"),
    },
    "hook": {
        "enabled": F("bool", True, f"{R}, {T}", "play the plan's cold-open hook; false ignores plan.hook"),
        "length_s": F("list[num]", [3, 5], R, "expected hook length [min, max]; outside it warns"),
        "join": F("str", "dip", f"{R}, {T}", "hook -> body join: dip = into the dark and back out over the tail/lead; "
                  "cut = a hard cut (keep tail/lead short: they only protect the words' edges); flash = a hard cut "
                  "under a white flash with a light leak and a whoosh-into-boom sound (hook.flash)", ["dip", "cut", "flash"]),
        "join_tail_s": F("num", 0.3, f"{R}, {T}", "silent tail after the hook's last word (dipping to dark with join dip)"),
        "join_lead_s": F("num", 0.3, R, "silent lead-in before the body's first word (rising from dark with join dip)"),
        "flash": {
            "white_s": F("num", 0.25, T, "how long the frame is solid flash colour, centred on the cut"),
            "color": F("color", "#FFFFFF", T, "the flash"),
            "glow": F("color", "accent", T, "the light leak: rises from the bottom over the hook's last frame, "
                      "burns a band at the bottom of the flash's last frame, tints the body's first frame at the top"),
            "edge": F("color|null", None, T, "a fringe at the light leak's leading edge (a film-burn look, e.g. dark); "
                      "null = a plain glow"),
            "sfx": F("bool", True, T, "a whoosh into a sub boom under the flash, synthesized (flash.py; no API)"),
            "sfx_gain_db": F("num", -4.0, T, "the sound's peak relative to the speech's peak, dB"),
        },
        "title": {
            "cy": F("int", 1170, T, "title box centre y (plan.banner_cy overrides)"),
            "size": F("int", 64, T, "title base size, px (auto-shrinks to fit)"),
            "max_lines": F("int", 3, T, "plan.banner with more lines warns"),
            "text_color": F("color", "dark", T, "title text"),
            "box_color": F("color", "accent", T, "title box fill"),
            "no_hook_end_s": F("num", 2.6, T, "title end (output s) when the clip has no hook (plan.banner_end overrides)"),
        },
    },
    "captions": {
        "mode": F("str", "karaoke", T, "one caption state per spoken word", ["karaoke"]),
        "verbatim": F("bool", True, T, "the speaker's real words; only fillers and stutters drop", [True]),
        "max_words": F("int", 3, T, "words per page"),
        "max_chars": F("int", 22, T, "characters per page"),
        "keep_together_max_chars": F("int", 26, T, "page length allowed to keep a plan.keep_together phrase whole"),
        "page_break_pause_s": F("num", 0.35, T, "a pause longer than this starts a new page"),
        "uppercase": F("bool", True, T, "uppercase every caption"),
        "size": F("int", 76, T, "caption size, px"),
        "stroke": F("int", 4, T, "outline width, px"),
        "cy": F("int", 1450, T, "caption centre y (stacked shots use the seam; shot caption_cy overrides)"),
        "text_color": F("color", "text", T, "caption fill"),
        "stroke_color": F("color", "stroke", T, "caption outline"),
        "active_color": F("color", "accent", T, "word being spoken"),
        "emphasis_color": F("color", "accent", T, "plan.emphasis words"),
        "active_scale": F("num", 1.08, T, "active word size vs the page"),
        "emphasis_scale": F("num", 1.15, T, "emphasis word size vs the page"),
        "bed": {
            "y0": F("int", 1000, R, "caption bed: transparent above this y"),
            "y1": F("int", 1700, R, "caption bed: at `peak` from this y down (smoothstep between)"),
            "peak": F("num", 0.8, R, "caption bed opacity at y1"),
            "color": F("color", "dark", R, "caption bed color"),
        },
    },
    "pacing": {
        "min_pause": F("num", 0.6, T, "pauses longer than this are shortened (plan.min_pause overrides)"),
        "edge": F("num", 0.15, T, "speech kept each side of a shortened pause: what remains is 2 x edge"),
        "noise_db": F("num", -35, T, "silence threshold, dBFS (pause removal, caption onsets)"),
    },
    "ending": {
        "hold_s": F("num", 1.2, R, "silent beat after the last word (plan.hold overrides)"),
        "fade_s": F("num", 0.6, R, "picture fade at the end; 0 = none (plan.end_fade overrides)"),
        "fade_color": F("color", "dark", R, "end fade color"),
        "last_caption_hold_s": F("num", 0.6, T, "last caption stays up this long into the hold (plan.last_caption_hold overrides)"),
    },
    "name_tags": {
        "enabled": F("bool", True, T, "name speakers from plan.people / plan.tags"),
        "cy": F("int", 1170, T, "plate centre y (a tag's cy overrides)"),
        "duration_s": F("num", 3.2, T, "on screen, OUTPUT seconds (a tag's dur overrides)"),
        "fade_s": F("num", 0.3, T, "fade in/out"),
        "plate_color": F("color", "dark", T, "plate fill"),
        "plate_alpha": F("int", 220, T, "plate opacity 0-255"),
        "name_color": F("color", "text", T, "name line"),
        "role_color": F("color", "accent", T, "role lines"),
        "org_color": F("color", "#EBEBEB", T, "organisation lines"),
        "name_size": F("int", 60, T, "px (shrinks to fit the safe width)"),
        "role_size": F("int", 34, T, "px"),
        "org_size": F("int", 30, T, "px"),
        "min_size": F("int", 28, T, "smallest a line may shrink to; longer is an error"),
    },
    "shade": {
        "fade_px": F("int", 320, R, "height of a plan.shades fade over a burned-in source graphic"),
        "color": F("color", "dark", R, "shade color"),
    },
    "grade": {
        "enabled": F("bool", False, R, "color grade on the picture (never on the brand-dark pads, bars or dips)"),
        "exposure": F("num", 0.0, R, "stops at mid-grey, as a gamma curve: black and white stay put, so it never clips"),
        "contrast": F("num", 1.0, R, "multiplier (ffmpeg eq, pivots on mid-grey)"),
        "saturation": F("num", 1.0, R, "multiplier (ffmpeg eq)"),
    },
    "punch_in": {
        "enabled": F("bool", False, R, "punch-ins (a zoom on the speaker) on plain crop shots; never on "
                     "stacked, wide/panels or fit shots, nor under a plan overlay or insert"),
        "auto": F("bool", True, R, "a plan without a \"punch\" list gets the automatic proposal "
                  "(build_clip.py --propose-punches prints it)"),
        "candidates": F("list[str]", ["emphasis", "numbers", "stressed"], R, "what the proposal picks, in "
                        "priority order: plan emphasis words, spoken numbers, loud phrase-final words"),
        "scale": F("num", 1.08, R, "punch scale (plan punch[].scale overrides; capped by reframe.max_punch)"),
        "in_s": F("num", 0.15, R, "ramp in, ending exactly on the word onset; 0 = a hard punch cut"),
        "hold_s": F("num", 1.0, R, "time held at full scale after the onset"),
        "out_s": F("num", 0.35, R, "ramp back out; 0 = cut back"),
        "ease": F("str", "smooth", R, "ramp curve", ["smooth", "linear"]),
        "anchor": F("str", "face", R, "zoom centre: the tracked face (it stays put on screen) or the "
                    "frame centre", ["face", "center"]),
        "max_per_10s": F("int", 2, R, "density cap: punches in any 10 s of the source"),
        "min_gap_s": F("num", 2.5, R, "minimum time from the end of one punch to the start of the next"),
        "hold_until": F("str", "fixed", R, "how long a punch holds: hold_s, or until the speaker's next "
                        "pause (at least hold_s, at most max_hold_s), so a hard cut back lands between "
                        "words", ["fixed", "pause"]),
        "max_hold_s": F("num", 3.5, R, "longest hold with hold_until \"pause\""),
        "pause_s": F("num", 0.25, R, "shortest silence that counts as a pause for hold_until"),
    },
    "broll": {
        "enabled": F("bool", False, R, "B-roll inserts (plan.inserts): media over the picture on a spoken "
                     "word, captions and the speaker's audio unchanged"),
        "sources": F("list[str]", ["episode", "capture"], R, "allowed insert sources: episode footage, "
                     "broll-capture stills/recordings, stock library footage (fetch_broll.py stock: a licence "
                     "receipt), a specific web clip (fetch_broll.py web: needs a reason, see web_max_*), a local "
                     "animated scene (render_scene.py), AI-generated clips",
                     ["episode", "capture", "stock", "web", "scene", "generated"]),
        "generated": F("bool", False, R, "allow generated clips; each also needs an approved cost quote "
                       "in its plan entry (approved_quote)"),
        "max_len_s": F("num", 4.0, R, "longest insert, seconds"),
        "web_max_len_s": F("num", 3.0, R, "longest web insert (a clip of the exact event/product the speaker names; "
                           "borrowed footage, so kept short), seconds"),
        "web_max_per_clip": F("int", 2, R, "most web inserts in one clip; stock and scenes come first"),
        "min_gap_s": F("num", 3.0, R, "shortest gap between two inserts, seconds"),
        "layouts": F("list[str]", ["full"], R, "allowed layouts: full = the whole picture, caption bed kept "
                     "(an upper band was tried and dropped: on a full-height crop the eyes sit ~520 px down, "
                     "half of that under the app's top UI)", ["full"]),
        "fit": F("str", "cover", R, "default media fit (plan insert fit overrides)", ["cover", "contain"]),
        "contain_w": F("int", 1080, R, "box width for a contained full insert, px; the build refuses a contained "
                       "insert narrower than the canvas, so below the canvas width every contained insert is refused"),
        "contain_min_h": F("int", 810, R, "shortest a contained insert may be, px: crop the media to at most "
                           "canvas width / this (810 = 4:3); a 16:9 wide shot in a box read as small (reviewer, "
                           "2026-12-09)"),
        "contain_cy": F("int", 760, R, "box centre y for a contained full insert, px (above the captions)"),
        "still_push": F("num", 0.04, R, "slow push-in over a still's time on screen (0.04 = 4 %), so it "
                        "never sits frozen"),
        "keep_speaker_audio": F("bool", True, R, "the speaker's audio continues under inserts (B-roll audio "
                                "is never used); false is not built", [True]),
        "listener_check": F("bool", True, R, "a borrowed listening shot (an episode insert, a panel's from) must "
                            "show the listener silent: listener_check.py measures the lips opening and closing "
                            "in the window and the build refuses a talking or unjudged one (a moving mouth over "
                            "the other person's voice reads as broken lip sync); applies with broll off too"),
        "listener_mouth_max": F("num", 11.0, R, "listener_check.py score above which the listener counts as "
                                "talking (listening 4-7, pursed lips up to ~10, the listener talking 15-22)"),
    },
    "graphics": {
        "enabled": F("bool", False, "graphics", "HyperFrames graphic cards (render_graphic.py), placed "
                     "with plan.overlays; render_graphic.py refuses a style with this off"),
        "engine": F("str", "hyperframes", "graphics", "renderer", ["hyperframes"]),
        "kinds": F("list[str]", ["number_card", "quote_card", "headline_card"], "graphics",
                   "templates this style may use: the figure / quote / headline cards, and the diagrams drawn "
                   "for a clip: compare (A vs B), timeline, steps, flow (cause -> effect)",
                   ["number_card", "quote_card", "headline_card", "compare_card", "timeline_card", "steps_card",
                    "flow_card"]),
        "templates": F("str", "", "graphics", "template folder (<dir>/<kind>/index.html), project- or "
                       "pack-relative; a kind missing there comes from the skill's assets/graphics/; empty = "
                       "the skill's assets/graphics/"),
        "max_on_screen_s": F("num", 3.5, "graphics", "longest a graphic stays up"),
        "max_takeovers": F("int", 2, f"graphics, {T}", "most takeover graphics (cards + charts) in one clip; the build "
                           "refuses more"),
        "layout": F("str", "takeover", "graphics", "takeover = the card replaces the picture on the brand "
                    "dark for its time on screen (captions stay on top, the speaker's audio continues)",
                    ["takeover"]),
        "cy": F("int", 800, "graphics", "content centre y, px (between the top UI zone and the captions)"),
        "fade_s": F("num", 0.15, "graphics", "takeover fade in from / out to the picture, seconds"),
        "radius": F("int", 28, "graphics", "corner radius of a headline image, px"),
    },
    "charts": {
        "enabled": F("bool", False, "charts", "data charts (render_chart.py), placed with plan.overlays; "
                     "render_chart.py refuses a style with this off"),
        "engine": F("str", "matplotlib", "charts", "renderer", ["matplotlib"]),
        "kinds": F("list[str]", ["line", "bar"], "charts", "chart types this style may use", ["line", "bar"]),
        "draw_s": F("num", 1.2, "charts", "the draw-on (line reveal / bars growing), seconds"),
        "max_on_screen_s": F("num", 4.0, "charts", "longest a chart stays up"),
        "layout": F("str", "takeover", "charts", "takeover = full frame on the brand dark, like the graphic cards",
                    ["takeover"]),
        "cy": F("int", 820, "charts", "chart block centre y, px"),
        "fade_s": F("num", 0.15, "charts", "takeover fade in from / out to the picture, seconds"),
    },
    "planner": {
        "gap_s": F("num", 5.0, "planner", "longest stretch without a visual change the enhancement planner "
                   "leaves (plan_enhancements.py --gap overrides)"),
        "target_cover": F("num", 0.0, "planner", "share of the clip (0-1) the recommended B-roll and graphics "
                          "should cover; after the gaps are closed the planner keeps adding until it is reached; "
                          "0 = only close the gaps"),
        "prefer": F("list[str]", [], "planner", "kinds the planner picks first when several fit, in order; "
                    "empty = by score only", ["broll", "punch", "number_card", "quote_card", "compare_card",
                                              "timeline_card", "steps_card", "flow_card", "chart"]),
        "broll_s": F("num", 2.5, "planner", "planned length of a B-roll insert, seconds (at most broll.max_len_s)"),
        "takeover_gap_s": F("num", 8.0, "planner", "shortest time between two takeover graphics the planner "
                            "recommends, seconds"),
    },
    "audio": {
        "loudness_lufs": F("num|null", None, T, "integrated loudness target of the final render (two-pass loudnorm, video "
                             "copied); null = no extra loudness pass"),
        "true_peak_db": F("num|null", None, T, "true-peak ceiling, dBFS (with loudness_lufs; null = -1)"),
        "music": {
            "enabled": F("bool", False, T, "a quiet synthesized drone under the voice (audio_layer.py; plan.audio.bed false = none)"),
            "prompt": F("str|null", None, RES, "music prompt"),
            "bed_db_under_voice": F("num", 19, T, "bed level under the voice, dB (both as integrated loudness)"),
        },
        "sfx": {
            "enabled": F("bool", False, T, "the sounds of the scenes and the plan's own cues, each on a visible event (audio_layer.py, plan.audio)"),
            "kit": F("str|null", None, RES, "SFX kit"),
        },
    },
}

# Sections whose feature is not built yet: they must stay off, or the build would silently ignore them.
NOT_BUILT = {}


def defaults(node=SCHEMA):
    return {k: (defaults(v) if isinstance(v, dict) else copy.deepcopy(v.default)) for k, v in node.items()}


def leaves(node=SCHEMA, prefix=""):
    for k, v in node.items():
        if isinstance(v, dict):
            yield from leaves(v, f"{prefix}{k}.")
        else:
            yield f"{prefix}{k}", v


def deep_merge(base, over):
    out = copy.deepcopy(base)
    for k, v in over.items():
        out[k] = deep_merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else copy.deepcopy(v)
    return out


def _is_color(v):
    return isinstance(v, str) and (bool(re.fullmatch(r"#[0-9A-Fa-f]{6}", v)) or v in SCHEMA["brand"])


def _check(typ, v):
    num = lambda x: isinstance(x, (int, float)) and not isinstance(x, bool)
    return {"str": lambda: isinstance(v, str), "int": lambda: isinstance(v, int) and not isinstance(v, bool),
            "num": lambda: num(v), "bool": lambda: isinstance(v, bool), "color": lambda: _is_color(v),
            "str|null": lambda: v is None or isinstance(v, str), "num|null": lambda: v is None or num(v), "color|null": lambda: v is None or _is_color(v),
            "num|source": lambda: v == "source" or num(v),
            "list[num]": lambda: isinstance(v, list) and all(num(x) for x in v),
            "list[str]": lambda: isinstance(v, list) and all(isinstance(x, str) for x in v)}[typ]()


def validate(style, where="style"):
    """Unknown key -> StyleError; missing key -> default + warning. Returns (complete style, warnings)."""
    warnings, errors = [], []
    def walk(node, val, path):
        out = {}
        for k in val:
            if k not in node:
                errors.append(f"unknown key '{path}{k}'")
        for k, f in node.items():
            if isinstance(f, dict):
                sub = val.get(k, {})
                if not isinstance(sub, dict):
                    errors.append(f"'{path}{k}' must be an object"); sub = {}
                if k not in val:
                    warnings.append(f"missing section '{path}{k}': defaults used")
                out[k] = walk(f, sub, f"{path}{k}.")
            elif k in val:
                if not _check(f.typ, val[k]):
                    errors.append(f"'{path}{k}' must be {f.typ}, got {val[k]!r}")
                elif f.choices is not None and f.typ.startswith("list"):
                    bad = [x for x in val[k] if x not in f.choices]
                    if bad: errors.append(f"'{path}{k}' items must be among {f.choices}, got {bad}")
                elif f.choices is not None and val[k] not in f.choices:
                    errors.append(f"'{path}{k}' must be one of {f.choices}, got {val[k]!r}")
                out[k] = val[k]
            else:
                if f.default is None and f.typ in ("str", "int"):
                    errors.append(f"missing required key '{path}{k}'")
                elif path or k not in ("description", "extends"):
                    warnings.append(f"missing key '{path}{k}': default {f.default!r} used")
                out[k] = copy.deepcopy(f.default)
        return out
    out = walk(SCHEMA, style, "")
    for key, off in NOT_BUILT.items():
        v = out
        for part in key.split("."): v = v[part]
        if v != off:
            errors.append(f"'{key}' = {v!r}: this feature is not built yet; keep it {json.dumps(off)}")
    if errors:
        raise StyleError(f"{where}: " + "; ".join(errors))
    return out, warnings


def search_dirs(project=None):
    dirs = []
    if project: dirs.append(Path(project) / "styles")
    if os.environ.get("VIDEO_STYLES_DIR"): dirs.append(Path(os.environ["VIDEO_STYLES_DIR"]))
    dirs.append(PACK / "styles")
    return dirs


def find(ref, project=None):
    """Path of the style file a ref names."""
    if ref.endswith(".json"):
        p = Path(ref) if Path(ref).is_absolute() or not project else Path(project) / ref
        if not p.exists(): p = Path(ref)
        if p.exists(): return p.resolve()
        raise StyleError(f"style file not found: {ref}")
    m = REF_RE.match(ref)
    if not m:
        raise StyleError(f"bad style ref '{ref}' (want name@version, e.g. podcast@1)")
    name, ver = m.group(1), m.group(2)
    for d in search_dirs(project):
        folder = d / name
        if not folder.is_dir(): continue
        if ver:
            p = folder / f"v{int(ver)}.json"
            if p.exists(): return p.resolve()
            continue
        versions = sorted((int(q.stem[1:]), q) for q in folder.glob("v*.json") if q.stem[1:].isdigit())
        if versions: return versions[-1][1].resolve()
        if (folder / "style.json").exists(): return (folder / "style.json").resolve()
    raise StyleError(f"style '{ref}' not found in " + ", ".join(str(d) for d in search_dirs(project)))


def load_raw(ref, project=None, _seen=()):
    """The style merged over its extends chain, not yet validated, plus the chain of files."""
    path = find(ref, project)
    if path in _seen:
        raise StyleError(f"extends loop at {path}")
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise StyleError(f"{path}: a style is a JSON object")
    parent = data.get("extends")
    if parent:
        base, chain = load_raw(parent, project, _seen + (path,))
        own = {k: v for k, v in data.items() if k not in ("name", "version", "description", "extends")}
        merged = deep_merge(base, own)
        for k in ("name", "version", "description"):
            if k in data: merged[k] = data[k]
        merged["extends"] = parent
        return merged, chain + [path]
    return data, [path]


def load(ref, project=None):
    """(resolved style, warnings, files). Raises StyleError on an unknown key, bad type or missing name."""
    raw, chain = load_raw(ref, project)
    style, warnings = validate(raw, where=str(chain[-1]))
    return style, warnings, chain


def color(style, v):
    """A color value -> '#RRGGBB' (brand names resolved)."""
    return style["brand"][v] if v in style["brand"] else v


def rgb(style, v):
    h = color(style, v).lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def ff(style, v):
    """A color as ffmpeg writes it: 0xRRGGBB."""
    return "0x" + color(style, v).lstrip("#").upper()


def yuv_limited(style, v):
    """BT.709 limited-range YUV of a color, as ffmpeg's pad/fade write it (8-bit)."""
    r, g, b = (c / 255 for c in rgb(style, v))
    yp = 0.2126 * r + 0.7152 * g + 0.0722 * b          # BT.709 luma
    y = 16 + 219 * yp
    u = 128 + 224 * (b - yp) / 1.8556                   # Cb
    w = 128 + 224 * (r - yp) / 1.5748                   # Cr
    return [int(round(min(max(x, 0), 255))) for x in (y, u, w)]


WEIGHTS = {"Thin": 100, "ExtraLight": 200, "Light": 300, "Regular": 400, "Medium": 500,
           "SemiBold": 600, "Bold": 700, "ExtraBold": 800, "Black": 900}


def weight_num(name):
    """CSS weight of a variable-font named instance ("ExtraBold" -> 800)."""
    if name not in WEIGHTS:
        raise StyleError(f"unknown weight {name!r} (use one of {list(WEIGHTS)})")
    return WEIGHTS[name]


def font_path(style, root):
    """The style's font file (brand.font_url), cached per URL in <root>/_work/fonts/ so a style with
    another font never picks up a stale file."""
    import hashlib, urllib.request
    url = style["brand"]["font_url"]
    p = Path(root) / "_work" / "fonts" / f"font-{hashlib.md5(url.encode()).hexdigest()[:10]}.ttf"
    if not p.exists():
        p.parent.mkdir(parents=True, exist_ok=True)
        print(f"fetching font {url} -> {p}")
        urllib.request.urlretrieve(url, p)
    return p


def font_static(style, root, weight):
    """A static instance of the style's font at a CSS weight (700, "ExtraBold"...), for renderers that
    cannot pick a variable-font axis (matplotlib draws a variable font's default instance, which for
    Montserrat is Thin). Cached next to the font file; a non-variable font is returned as is."""
    from fontTools.ttLib import TTFont
    w = weight_num(weight) if isinstance(weight, str) else int(weight)
    src = font_path(style, root)
    out = src.with_name(f"{src.stem}-w{w}.ttf")
    if out.exists():
        return out
    f = TTFont(src)
    if "fvar" not in f:
        return src
    from fontTools.varLib import instancer
    instancer.instantiateVariableFont(f, {"wght": w}, inplace=True, updateFontNames=False)
    f.save(out)
    return out


def doc_table():
    rows = ["| key | type | default | read by | notes |", "|---|---|---|---|---|"]
    for key, f in leaves():
        d = "required" if f.default is None and f.typ in ("str", "int") else json.dumps(f.default)
        note = f.doc + ((f" (items from " if f.typ.startswith("list") else f" (one of ") + ", ".join(json.dumps(c) for c in f.choices) + ")" if f.choices else "")
        rows.append(f"| `{key}` | {f.typ.replace('|', ' or ')} | `{d}` | {f.stage} | {note} |")
    return "\n".join(rows)


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[:1] == ["resolve"] and len(a) >= 2:
        proj = a[a.index("--project") + 1] if "--project" in a else None
        try:
            s, w, chain = load(a[1], proj)
        except StyleError as e:
            raise SystemExit(f"style error: {e}")
        for x in w: print(f"warning: {x}", file=sys.stderr)
        print(json.dumps(s, indent=2))
    elif a[:1] == ["example"]:
        ex = defaults(); ex.update(name="example", version=1,
                                   description="neutral example style: copy it to styles/<name>/v1.json and edit")
        print(json.dumps(ex, indent=2))
    elif a[:1] == ["doc"]:
        print(doc_table())
    else:
        raise SystemExit(__doc__)
