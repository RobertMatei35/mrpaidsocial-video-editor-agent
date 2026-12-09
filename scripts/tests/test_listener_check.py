"""podcast-clip listening-shot gate: which windows are checked, and what the build refuses. Offline: the
mouth measurement (YuNet on real footage) is replaced by fixed results; no media, no models."""
import importlib
import json
from pathlib import Path
import sys
import tempfile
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

PLAN = {
    "inserts": [
        {"word": "spent", "duration": 3.0, "source": "episode", "from": {"seg": "s3.mkv", "t": 88.8, "rate": 0.75},
         "src": [0.42, 0, 0.74, 1]},
        {"word": "wide", "duration": 2.0, "source": "episode", "from": {"seg": "s4.mkv", "t": 0.3}},
        {"word": "page", "duration": 2.0, "source": "capture", "media": "broll/x.png", "source_url": "https://x"},
    ],
    "shots": [{"start": 10.0, "end": 12.0, "panels": [{"src": [0, 0, 0.5, 1], "dst": [0, 0, 1080, 960]},
                                                      {"src": [0.5, 0, 1, 1], "dst": [0, 960, 1080],
                                                       "from": {"seg": "s2.mkv", "t": 40.0, "rate": 0.5}}]}],
}


@unittest.skipUnless(HAVE_DEPS, "numpy / opencv not installed")
class ListenerGateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="listener ")
        self.clip = Path(self.tmp.name)
        self.bc = importlib.import_module("build_clip")
        self.lc = importlib.import_module("listener_check")
        self.bc.ROOT = self.clip  # the project dir; footage paths are only handed to the (mocked) measure
        example = json.loads((ROOT / ".claude/skills/podcast-clip/assets/style.example.json").read_text(encoding="utf-8"))
        self.bc.ST = stylelib.validate(example)[0]

    def tearDown(self):
        self.tmp.cleanup()

    def run_gate(self, plan, results):
        """results: seg -> measure() result."""
        with mock.patch.object(self.lc, "measure", side_effect=lambda path, *a, **k: results[Path(path).name]):
            self.bc.check_listeners(self.clip, plan)

    def test_windows_cover_episode_inserts_and_panel_footage_in_source_seconds(self):
        w = {seg: (round(t0, 3), round(t1, 3)) for _, seg, t0, t1, *_ in self.bc.listener_windows(PLAN)}
        self.assertEqual(w, {"s3.mkv": (88.8, 91.05), "s4.mkv": (0.3, 2.3), "s2.mkv": (40.0, 41.0)})

    def test_a_talking_listener_is_refused(self):
        silent = {"score": 5.0, "frames": 30}
        res = {"s3.mkv": {"score": 22.0, "frames": 57}, "s4.mkv": silent, "s2.mkv": silent}
        with self.assertRaises(SystemExit) as e:
            self.run_gate(PLAN, res)
        self.assertIn("listener is talking", str(e.exception))
        self.assertIn("s3.mkv", str(e.exception))

    def test_an_unjudged_window_needs_an_eye_check(self):
        unclear = {"score": None, "frames": 40, "why": "face 174 px wide"}
        res = {"s3.mkv": {"score": 5.0}, "s4.mkv": unclear, "s2.mkv": {"score": 4.0}}
        with self.assertRaises(SystemExit) as e:
            self.run_gate(PLAN, res)
        self.assertIn("listener_checked", str(e.exception))
        plan = json.loads(json.dumps(PLAN))
        plan["inserts"][1]["listener_checked"] = "host in profile, mouth closed"
        self.run_gate(plan, res)  # passes
        self.assertTrue((self.clip / "listeners.json").exists())

    def test_switch_off_skips_the_check(self):
        self.bc.ST["broll"]["listener_check"] = False
        self.run_gate(PLAN, {})  # measure would KeyError if it ran

    def test_verdict_thresholds(self):
        self.assertEqual(self.lc.verdict({"score": 10.1}, 11.0), "silent")
        self.assertEqual(self.lc.verdict({"score": 15.5}, 11.0), "talking")
        self.assertEqual(self.lc.verdict({"score": None}, 11.0), "unclear")


if __name__ == "__main__":
    unittest.main()
