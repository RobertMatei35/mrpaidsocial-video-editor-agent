"""perf.py: posted-clip results. Offline."""
import contextlib
import io
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import perf  # noqa: E402


class PerfTest(unittest.TestCase):
    def test_add_rereads_and_keeps_growth(self):
        with tempfile.TemporaryDirectory() as d:
            f = str(Path(d) / "r.json")
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(perf.main(["add", f, "--id", "1", "--views", "100", "--style", "a", "--date", "2026-01-01"]), 0)
                self.assertEqual(perf.main(["add", f, "--id", "1", "--views", "250", "--date", "2026-01-03"]), 0)
            clip = perf.load(f)["clips"]["1"]
        self.assertEqual([r["views"] for r in clip["readings"]], [100, 250])
        self.assertEqual((perf.latest(clip, "views"), clip["style"]), (250, "a"))
        self.assertIsNone(perf.latest(clip, "shares"))

    def test_report_needs_two_groups_of_five(self):
        doc = {"version": 1, "clips": {}}
        for i in range(5):
            perf.add(doc, f"a{i}", {"style": "a"}, {"views": 100})
        for i in range(4):
            perf.add(doc, f"b{i}", {"style": "b"}, {"views": 900})
        self.assertIn("No comparison yet", perf.report(doc))
        perf.add(doc, "b4", {"style": "b"}, {"views": 900})
        self.assertIn("Best so far: b", perf.report(doc))

    def test_bad_tag_is_refused(self):
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(perf.main(["add", "missing.json", "--id", "1", "--views", "1", "--tag", "x"]), 2)


if __name__ == "__main__":
    unittest.main()
