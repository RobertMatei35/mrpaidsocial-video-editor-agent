"""podcast-clip flash join: the overlay frames (white over the cut, the light leak before and after) and
the synthesized sound (rises before the flash, hits on it, stops after it). Offline: no media."""
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / ".claude/skills/podcast-clip/scripts"))
import style as stylelib  # noqa: E402

try:
    import numpy as np
    import cv2  # noqa: F401
    import flash as flashlib
    HAVE_DEPS = True
except ImportError:
    HAVE_DEPS = False


def example_style(**flash):
    ex = json.loads((ROOT / ".claude/skills/podcast-clip/assets/style.example.json").read_text(encoding="utf-8"))
    ex["hook"]["join"] = "flash"
    ex["hook"]["flash"].update(flash)
    return stylelib.validate(ex)[0]


@unittest.skipUnless(HAVE_DEPS, "numpy / opencv not installed")
class FlashTests(unittest.TestCase):
    W, H, FPS = 108, 192, 24

    def test_frames_white_over_the_cut(self):
        st = example_style()
        fr = flashlib.frames(st, self.W, self.H, self.FPS)
        nw = flashlib.white_frames(st, self.FPS)
        self.assertEqual(nw, 6)
        self.assertEqual(len(fr), nw + 3)
        self.assertEqual(flashlib.cut_index(st, self.FPS), 4)  # three solid frames each side of the cut
        for f in fr[1:nw + 1]:
            self.assertTrue((f[..., 3] == 255).all() and (f[..., :3] == 255).all())
        lead, burn, tint = fr[0][..., 3], fr[nw + 1][..., 3], fr[nw + 2][..., 3]
        self.assertEqual(int(lead[0].max()), 0)          # the leak rises from the bottom: none at the top
        self.assertGreater(int(lead[-1].min()), 200)
        self.assertEqual(int(burn[0].min()), 255)        # still flash at the top of the burn frame
        self.assertLess(int(burn[-1].max()), 255)        # the picture shows through the band
        self.assertEqual(int(tint[-1].max()), 0)         # the last tint only at the top edge

    def test_edge_adds_a_dark_fringe(self):
        plain = flashlib.frames(example_style(edge=None), self.W, self.H, self.FPS)[0]
        edged = flashlib.frames(example_style(edge="#000000"), self.W, self.H, self.FPS)[0]
        self.assertLess(int(edged[..., :3].astype(int).sum(-1).min()), int(plain[..., :3].astype(int).sum(-1).min()))

    def test_sound_rises_hits_and_stops(self):
        st = example_style()
        s = flashlib.sfx(st, self.FPS)
        sr = flashlib.SR
        white = flashlib.white_frames(st, self.FPS) / self.FPS
        self.assertEqual(len(s), int(round((flashlib.LEAD_S + white + flashlib.TAIL_S) * sr)))
        self.assertAlmostEqual(float(np.abs(s).max()), 1.0, places=4)
        lead = int(flashlib.LEAD_S * sr)
        env = lambda a, b: float(np.sqrt((s[int(a * sr):int(b * sr)] ** 2).mean()))
        self.assertLess(env(0, 0.05), env(lead / sr - 0.05, lead / sr))      # rising into the flash
        self.assertGreater(env(lead / sr, lead / sr + 0.08), env(lead / sr - 0.05, lead / sr))  # the hit
        self.assertLess(float(np.abs(s[-int(0.005 * sr):]).max()), 1e-3)     # no click at the end

    def test_style_values(self):
        with self.assertRaises(stylelib.StyleError):
            example_style(edge="black")  # a brand name or #RRGGBB only
        self.assertEqual(example_style(edge="dark")["hook"]["flash"]["edge"], "dark")


if __name__ == "__main__":
    unittest.main()
