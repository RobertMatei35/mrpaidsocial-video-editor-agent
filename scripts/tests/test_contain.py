"""podcast-clip contained inserts: the box fills the canvas width and at least broll.contain_min_h of its
height, or the build refuses it. Offline: the media size is mocked; no media, no models."""
import importlib
import json
from pathlib import Path
import sys
import unittest
from unittest import mock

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
class ContainTests(unittest.TestCase):
    def setUp(self):
        self.bc = importlib.import_module("build_clip")
        example = json.loads((ROOT / ".claude/skills/podcast-clip/assets/style.example.json").read_text(encoding="utf-8"))
        self.bc.ST = stylelib.validate(example)[0]
        self.bc.OUT_W, self.bc.OUT_H = 1080, 1920
        self.uhd = mock.patch.object(self.bc, "probe_video", return_value=(3840, 2160, 24))
        self.uhd.start()

    def tearDown(self):
        self.uhd.stop()

    def check(self, src):
        self.bc.check_contain("insert", {"src": src}, Path("x.mkv"))

    def test_a_whole_wide_shot_is_too_short(self):
        self.assertEqual(self.bc.contain_size({}, Path("x.mkv")), (1080, 607))
        with self.assertRaises(SystemExit) as e:
            self.check([0, 0, 1, 1])
        self.assertIn("split screen", str(e.exception))

    def test_a_four_by_three_crop_passes(self):
        self.check([0.125, 0, 0.875, 1])  # 2880 x 2160 = 4:3 -> 1080 x 810

    def test_too_tall_leaves_side_bars(self):
        with self.assertRaises(SystemExit) as e:
            self.check([0.3, 0, 0.6, 1])  # 1152 x 2160: fits the box by height, narrower than the canvas
        self.assertIn("fill the width", str(e.exception))

    def test_a_box_narrower_than_the_canvas_is_refused(self):
        self.bc.ST["broll"]["contain_w"] = 960
        with self.assertRaises(SystemExit):
            self.check([0.125, 0, 0.875, 1])


if __name__ == "__main__":
    unittest.main()
