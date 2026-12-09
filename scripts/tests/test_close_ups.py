"""podcast-clip close-up framing: reframe.close_ups decides how a shot marked "fit" is drawn, and a
close-up never takes a punch-in whichever way it is framed. Offline: no media."""
import importlib
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / ".claude/skills/podcast-clip/scripts"))
import style as stylelib  # noqa: E402

try:
    import numpy  # noqa: F401
    import cv2  # noqa: F401
    HAVE_DEPS = True
except ImportError:
    HAVE_DEPS = False


@unittest.skipUnless(HAVE_DEPS, "numpy / opencv not installed")
class CloseUpTests(unittest.TestCase):
    def setUp(self):
        self.bc = importlib.import_module("build_clip")
        example = json.loads((ROOT / ".claude/skills/podcast-clip/assets/style.example.json").read_text(encoding="utf-8"))
        self.st = stylelib.validate(example)[0]
        self.bc.ST = self.st

    def mode(self, m):
        self.st["reframe"]["close_ups"] = m

    def test_default_is_full_height(self):
        self.assertEqual(stylelib.defaults()["reframe"]["close_ups"], "full")

    def test_full_draws_close_ups_as_plain_crops(self):
        self.mode("full")
        for fit in (True, 0.6):
            self.assertIsNone(self.bc.fit_of({"start": 0, "end": 1, "crop": [0.5, 0, 1.0], "fit": fit}))

    def test_fit_keeps_the_wider_window(self):
        self.mode("fit")
        self.assertEqual(self.bc.fit_of({"crop": [0.5, 0, 1.0], "fit": True}), self.st["reframe"]["close_up_fit"])
        self.assertEqual(self.bc.fit_of({"crop": [0.5, 0, 1.0], "fit": 0.6}), 0.6)
        self.assertIsNone(self.bc.fit_of({"crop": [0.5, 0, 1.0]}))

    def test_no_punch_on_a_close_up_either_way(self):
        for m in ("full", "fit"):
            self.mode(m)
            self.assertFalse(self.bc.plain_crop({"crop": [0.5, 0, 1.0], "fit": True}))
            self.assertTrue(self.bc.plain_crop({"crop": [0.5, 0, 1.0]}))

    def test_bad_value_is_refused(self):
        ex = json.loads((ROOT / ".claude/skills/podcast-clip/assets/style.example.json").read_text(encoding="utf-8"))
        ex["reframe"]["close_ups"] = "band"
        with self.assertRaises(stylelib.StyleError):
            stylelib.validate(ex)


if __name__ == "__main__":
    unittest.main()
