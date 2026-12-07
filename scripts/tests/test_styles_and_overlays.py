"""Clip styles (validation, `extends` merge) and overlay time mapping. Offline: no media, no APIs."""
import importlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
PODCAST = ROOT / ".claude/skills/podcast-clip/scripts"
REEL = ROOT / ".claude/skills/reel-recut/scripts/build_reel.py"
sys.path.insert(0, str(PODCAST))
import style as stylelib  # noqa: E402

try:
    import numpy  # noqa: F401  (build_clip imports it)
    HAVE_NUMPY = True
except ImportError:
    HAVE_NUMPY = False

NAME = "unittest-style"  # unlikely to collide with a style in the pack's own styles/


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


class StyleLoaderTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="styles ")
        self.project = Path(self.tmp.name)
        self.styles = self.project / "styles" / NAME
        self.base = json.loads((ROOT / ".claude/skills/podcast-clip/assets/style.example.json").read_text(encoding="utf-8"))
        self.base.update(name=NAME, version=1)

    def tearDown(self):
        self.tmp.cleanup()

    def load(self, ref):
        return stylelib.load(ref, str(self.project))

    def test_shipped_example_is_complete_and_valid(self):
        style, warnings = stylelib.validate(dict(self.base))
        self.assertEqual(warnings, [])
        self.assertEqual(style["name"], NAME)

    def test_extends_merges_nested_values_and_records_the_chain(self):
        write(self.styles / "v1.json", self.base)
        cy = self.base["captions"]["cy"]
        write(self.styles / "v2.json", {"name": NAME, "version": 2, "extends": f"{NAME}@1",
                                        "description": "child",
                                        "captions": {"bed": {"peak": 0.5}},
                                        "punch_in": {"enabled": True}})
        style, warnings, chain = self.load(f"{NAME}@2")
        self.assertEqual(warnings, [])
        self.assertEqual([p.name for p in chain], ["v1.json", "v2.json"])
        self.assertEqual((style["version"], style["extends"], style["description"]), (2, f"{NAME}@1", "child"))
        self.assertEqual(style["captions"]["bed"]["peak"], 0.5)                       # overridden leaf
        self.assertEqual(style["captions"]["cy"], cy)                                  # sibling kept
        self.assertEqual(style["captions"]["bed"]["y0"], self.base["captions"]["bed"]["y0"])  # nested sibling kept
        self.assertTrue(style["punch_in"]["enabled"])
        # the parent still resolves to itself: a published version is frozen
        self.assertEqual(self.load(f"{NAME}@1")[0]["punch_in"]["enabled"], self.base["punch_in"]["enabled"])

    def test_ref_without_version_takes_the_latest(self):
        write(self.styles / "v1.json", self.base)
        write(self.styles / "v10.json", {"name": NAME, "version": 10, "extends": f"{NAME}@1"})
        self.assertEqual(self.load(NAME)[0]["version"], 10)

    def test_unknown_key_wrong_type_and_bad_choice_are_errors(self):
        cases = [({"captions": {"colour": "#FFFFFF"}}, "unknown key 'captions.colour'"),
                 ({"captions": {"cy": "low"}}, "'captions.cy' must be"),
                 ({"hook": {"join": "wipe"}}, "'hook.join' must be one of"),
                 ({"captions": 3}, "'captions' must be an object")]
        for over, message in cases:
            with self.subTest(over=over):
                with self.assertRaises(stylelib.StyleError) as err:
                    stylelib.validate(stylelib.deep_merge(self.base, over))
                self.assertIn(message, str(err.exception))

    def test_missing_key_takes_the_default_with_a_warning(self):
        partial = json.loads(json.dumps(self.base))
        del partial["captions"]["cy"]
        style, warnings = stylelib.validate(partial)
        default = dict(stylelib.leaves())["captions.cy"].default
        self.assertEqual(style["captions"]["cy"], default)
        self.assertTrue(any("captions.cy" in w for w in warnings), warnings)

    def test_missing_name_is_an_error(self):
        nameless = dict(self.base)
        del nameless["name"]
        with self.assertRaises(stylelib.StyleError):
            stylelib.validate(nameless)

    def test_features_not_built_must_stay_off(self):
        for key in stylelib.NOT_BUILT:
            with self.subTest(key=key):
                section, leaf = key.split(".", 1)
                over = json.loads(json.dumps(self.base))
                node = over[section]
                *parents, last = leaf.split(".")
                for p in parents: node = node[p]
                node[last] = True
                with self.assertRaises(stylelib.StyleError) as err:
                    stylelib.validate(over)
                self.assertIn("not built yet", str(err.exception))

    def test_extends_loop_and_missing_style_are_errors(self):
        write(self.styles / "v1.json", dict(self.base, extends=f"{NAME}@2"))
        write(self.styles / "v2.json", {"name": NAME, "version": 2, "extends": f"{NAME}@1"})
        with self.assertRaises(stylelib.StyleError) as err:
            self.load(f"{NAME}@2")
        self.assertIn("extends loop", str(err.exception))
        with self.assertRaises(stylelib.StyleError):
            self.load(f"{NAME}@7")
        with self.assertRaises(stylelib.StyleError):
            self.load("not a ref!")

    def test_schema_doc_is_current(self):
        doc = (ROOT / ".claude/skills/podcast-clip/references/style-schema.md").read_text(encoding="utf-8")
        self.assertIn(stylelib.doc_table().strip(), doc, "regenerate with: python style.py doc")


class ReelOverlayMappingTests(unittest.TestCase):
    """build_reel.py maps an overlay's ORIGINAL start (seconds or a spoken word) through the pause
    removal; `duration` stays OUTPUT seconds; `end` is mapped too. Manifest-only needs no media."""

    def test_overlay_windows_through_cuts(self):
        with tempfile.TemporaryDirectory(prefix="reel overlays ") as folder:
            d = Path(folder)
            words = [{"text": t, "start": s, "end": s + 0.3} for t, s in
                     [("alpha", 1.0), ("beta", 4.5), ("gamma", 6.5), ("beta", 8.0)]]
            write(d / "words.json", words)
            spec = {"source": "src.mp4", "output": "out.mp4", "duration": 10.0, "fps": 25,
                    "words": "words.json", "manual_cuts": [[2.0, 3.0], [5.0, 6.0]],
                    "overlays": [
                        {"media": "a.png", "start": 4.0, "end": 7.0},                    # 3.0 -> 5.0
                        {"media": "b.png", "at_word": "gamma", "lead": 0.5, "duration": 1.0},  # 6.0 -> 4.0, +1 out s
                        {"media": "c.png", "at_word": {"text": "beta", "n": 2}, "duration": 0.5},  # 8.0 -> 6.0
                        {"media": "d.png", "start": 2.5, "duration": 1.0},              # inside a cut -> 2.0
                        {"media": "e.mov", "start": 7.5, "duration": 5.0, "dark_background": True}]}  # clamped to 8.0
            write(d / "spec.json", spec)
            result = subprocess.run([sys.executable, str(REEL), str(d / "spec.json"), "--qa-manifest-only"],
                                    capture_output=True, text=True, timeout=60)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            manifest = json.loads((d / "spec.qa-manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["expectedDuration"], 8.0)
            got = {e["label"]: (e["out"]["start"], e["out"]["end"]) for e in manifest["events"] if e["kind"] == "graphic"}
            self.assertEqual(got, {"a.png": (3.0, 5.0), "b.png": (4.0, 5.0), "c.png": (6.0, 6.5),
                                   "d.png": (2.0, 3.0), "e.mov": (5.5, 8.0)})
            self.assertTrue(all(e["meta"]["media"] for e in manifest["events"] if e["kind"] == "graphic"))
            # a takeover on the brand dark is declared, and only its own window
            self.assertEqual(manifest["intentional"], {"blackRegions": [{"start": 5.5, "end": 8.0}]})
            self.assertFalse((d / "out.mp4").exists())


@unittest.skipUnless(HAVE_NUMPY, "numpy is not installed (build_clip imports it)")
class ClipOverlayMappingTests(unittest.TestCase):
    """build_clip.plan_overlays: a plan word (segment seconds) -> vertical seconds of its piece, and the
    style's gates on takeover graphics."""

    def setUp(self):
        self.bc = importlib.import_module("build_clip")
        self.tmp = tempfile.TemporaryDirectory(prefix="clip overlays ")
        self.root = Path(self.tmp.name)
        self.bc.ROOT = self.root
        example = json.loads((ROOT / ".claude/skills/podcast-clip/assets/style.example.json").read_text(encoding="utf-8"))
        self.bc.ST = stylelib.validate(stylelib.deep_merge(example, {
            "graphics": {"enabled": True, "max_takeovers": 2}, "charts": {"enabled": True}}))[0]
        write(self.root / "graphics/card.mov.json", {"template": "number_card"})
        write(self.root / "charts/chart.mov.json", {"kind": "bar"})
        write(self.root / "tags/plain.png.json", {"note": "not a takeover"})
        for f in ("graphics/card.mov", "charts/chart.mov", "tags/plain.png"):
            (self.root / f).write_bytes(b"")
        # the hook plays segment 40.0.. at vertical 0; the body plays segment 10.0.. at vertical 5.0
        self.pieces = [{"kind": "hook", "p0": 40.0, "offset": 0.0}, {"kind": "body", "p0": 10.0, "offset": 5.0}]
        self.said = [(12.0, "money"), (20.0, "twenty"), (41.0, "twenty"), (30.0, "money")]

    def tearDown(self):
        self.tmp.cleanup()

    def place(self, overlays):
        vt = lambda piece, t: piece["offset"] + t - piece["p0"]
        return self.bc.plan_overlays({"overlays": overlays}, self.said, self.pieces, vt)

    def test_word_piece_lead_and_nth(self):
        out = self.place([{"media": "graphics/card.mov", "word": "twenty", "duration": 3},
                          {"media": "tags/plain.png", "word": "money", "n": 2, "lead": 0.5, "fade": 0},
                          {"media": "charts/chart.mov", "word": "twenty", "near": 41, "piece": "hook"},
                          {"media": "tags/plain.png", "t": 15.0}])
        self.assertEqual([o["start"] for o in out], [15.0, 24.5, 1.0, 10.0])
        self.assertEqual([o.get("dark_background", False) for o in out], [True, False, True, False])
        self.assertEqual((out[0]["duration"], out[1]["fade"]), (3, 0))

    def test_unknown_word_and_missing_media_stop_the_build(self):
        with self.assertRaises(SystemExit):
            self.place([{"media": "tags/plain.png", "word": "recession"}])
        with self.assertRaises(SystemExit):
            self.place([{"media": "tags/plain.png", "word": "money", "n": 3}])
        with self.assertRaises(SystemExit):
            self.place([{"media": "graphics/missing.mov", "word": "money"}])

    def test_busy_window_maps_output_seconds_through_pause_removal(self):
        # 2.0 output s from segment 10.0, with a pause cut at 10.5-11.0 and a plan cut at 11.2-12.0:
        # 0.5 s, skip, 0.2 s, skip, 1.3 s -> ends at 13.3
        removed = [(10.5, 11.0), (11.2, 12.0)]
        self.assertAlmostEqual(self.bc.source_end(10.0, 2.0, removed), 13.3)
        self.assertAlmostEqual(self.bc.source_end(10.0, 0.4, removed), 10.4)
        self.assertAlmostEqual(self.bc.source_end(10.7, 1.0, removed), 12.8)  # starts inside a removed span
        self.assertAlmostEqual(self.bc.source_end(10.0, 2.0, []), 12.0)
        # a 2.0 s overlay on "money" (segment 12.0); a 0.9 s pause at 12.5 keeps 0.15 s at each side
        # (12.65-13.25 removed), a plan cut takes 13.0-13.5, a 0.1 s pause is too short to touch:
        # 0.65 s, skip to 13.5, 1.35 s -> 14.85, plus the 0.1 s margin
        self.bc.ST["pacing"].update(min_pause=0.6, edge=0.15)
        plan = {"overlays": [{"media": "tags/plain.png", "word": "money", "duration": 2.0}], "cuts": [[13.0, 13.5]]}
        (w0, w1, piece), = self.bc.busy_windows(plan, self.said, [(12.5, 13.4), (13.6, 13.7)])
        self.assertEqual((round(w0, 3), round(w1, 3), piece), (11.7, 14.95, "body"))
        # without the silences: the old 1.4x guess
        (_, w1, _), = self.bc.busy_windows(plan, self.said)
        self.assertAlmostEqual(w1, 12.0 + 2.8 + 0.3)

    def test_takeover_gates(self):
        three = [{"media": "graphics/card.mov", "word": "money"}, {"media": "charts/chart.mov", "word": "twenty"},
                 {"media": "graphics/card.mov", "t": 25.0}]
        with self.assertRaises(SystemExit) as err:
            self.place(three)
        self.assertIn("max_takeovers", str(err.exception))
        self.assertEqual(len(self.place(three[:2] + [{"media": "tags/plain.png", "t": 25.0}])), 3)
        self.bc.ST["charts"]["enabled"] = False
        with self.assertRaises(SystemExit) as err:
            self.place([{"media": "charts/chart.mov", "word": "twenty"}])
        self.assertIn("charts off", str(err.exception))


if __name__ == "__main__":
    unittest.main()
