"""verify opening_check.py and already_clipped.py search terms. Offline: no media, no network."""
from pathlib import Path
import sys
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


class SearchTermsTest(unittest.TestCase):
    def test_text_and_list_are_both_accepted(self):
        self.assertEqual(already_clipped.term_list("New Year's resolution"), ["New Year's resolution"])
        self.assertEqual(already_clipped.term_list(["thank you note", " "]), ["thank you note"])
        self.assertEqual(already_clipped.term_list(None), [])


if __name__ == "__main__":
    unittest.main()
