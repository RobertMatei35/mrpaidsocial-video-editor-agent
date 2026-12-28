"""verify opening_check.py and already_clipped.py search terms. Offline: no media, no network."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / ".claude/skills/verify/scripts"))
sys.path.insert(0, str(ROOT / ".claude/skills/clip-selection/scripts"))
import already_clipped  # noqa: E402
import opening_check as oc  # noqa: E402

GREY = [(i / 24, 90.0) for i in range(192)]


class OpeningTest(unittest.TestCase):
    def levels(self, *args):
        return [level for level, _ in oc.judge(*args)]

    def test_clean_clip_passes(self):
        self.assertEqual(self.levels(32.0, [(2.9, 3.19), (12.0, 12.6), (31.8, 32.0)], GREY), [])

    def test_gap_and_flash_in_the_opening_fail(self):
        luma = [(t, 250.0 if 3.4 <= t <= 3.65 else y) for t, y in GREY]
        self.assertEqual(self.levels(32.0, [(2.9, 3.28)], luma), ["FAIL", "FAIL"])

    def test_late_start_and_long_tail_fail(self):
        self.assertEqual(self.levels(32.0, [(0.0, 0.5), (31.0, 32.0)], GREY), ["FAIL", "FAIL"])

    def test_silence_open_at_the_end_is_closed(self):
        self.assertEqual(oc.parse_silences("silence_start: 1.0\nsilence_end: 1.5 |\nsilence_start: 9.0", 10.0),
                         [(1.0, 1.5), (9.0, 10.0)])


class SoundTest(unittest.TestCase):
    VOICE = {"loudness": -16.0, "typical": -17.0, "peak": -2.0}

    def found(self, dead=0.0, **layer):
        return [level for level, _ in oc.judge_sound(dead, self.VOICE, dict({"loudness": -30, "typical": -36.0, "peak": -6.0}, **layer))]

    def test_a_quiet_bed_and_one_peak_pass(self):
        self.assertEqual(self.found(), [])

    def test_a_loud_bed_or_a_loud_sound_fails(self):
        self.assertEqual(self.found(typical=-30.0), ["FAIL"])
        self.assertEqual(self.found(peak=-4.0), ["FAIL"])

    def test_dead_silence_is_a_warning_with_or_without_a_layer(self):
        self.assertEqual(self.found(dead=0.09), ["WARN"])
        self.assertEqual(oc.judge_sound(0.01), [])

    @unittest.skipUnless(shutil.which("ffmpeg"), "ffmpeg not installed")
    def test_the_silence_a_bed_hides_is_found_on_the_voice(self):
        with tempfile.TemporaryDirectory() as tmp:
            clip, voice, layer = (str(Path(tmp) / n) for n in ("clip.mp4", "voice.wav", "layer.wav"))
            def ff(*args): subprocess.run(["ffmpeg", "-v", "error", "-y", *args], check=True)
            ff("-f", "lavfi", "-i", "sine=300:d=10", "-af", "volume='if(between(t,3,3.6),0,1)':eval=frame", voice)
            ff("-f", "lavfi", "-i", "sine=220:d=10", "-af", "volume=-9dB", layer)
            ff("-f", "lavfi", "-i", "color=gray:s=108x192:r=24:d=10", "-i", voice, "-i", layer, "-filter_complex",
               "[1:a][2:a]amix=normalize=0[a]", "-map", "0:v", "-map", "[a]", clip)
            self.assertEqual(oc.main([clip, "--json"]), 0)
            self.assertEqual(oc.main([clip, "--json", "--voice", voice]), 1)
            quiet = oc.levels(layer)
            self.assertAlmostEqual(oc.levels(voice)["peak"] - quiet["peak"], 9.0, delta=0.3)
            self.assertLess(abs(quiet["typical"] - quiet["loudness"]), 0.5)


class SearchTermsTest(unittest.TestCase):
    def test_text_and_list_are_both_accepted(self):
        self.assertEqual(already_clipped.term_list("New Year's resolution"), ["New Year's resolution"])
        self.assertEqual(already_clipped.term_list(["thank you note", " "]), ["thank you note"])
        self.assertEqual(already_clipped.term_list(None), [])


if __name__ == "__main__":
    unittest.main()
