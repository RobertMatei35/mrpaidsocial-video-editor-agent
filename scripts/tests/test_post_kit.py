"""podcast-clip post_kit.py: post text validation and the posting-kit block. Offline: no media, no APIs."""
import contextlib
import copy
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / ".claude/skills/podcast-clip/scripts"))
import post_kit  # noqa: E402

SPOKEN = ("there has not been a real recession since 2008. Default rates never doubled in 2020, "
          "so a whole generation of investors got sloppy. A recession is the great reset.")

GOOD = {
    "clip_id": "clip01",
    "niche": "business",
    "hook_type": "contrarian",
    "core_claim": "Without a real recession since 2008, investors got sloppy; a reset is due.",
    "keywords": {"primary": "recession since 2008", "secondary": ["jane doe", "investing"], "variants": []},
    "tiktok": {"caption": "No real recession since 2008? Jane Doe says investors got sloppy.\n"
                          "Her test: default rates never doubled in 2020.\n"
                          "Do you think a reset is coming?\n#recession #investing #janedoe"},
    "youtube": {"title": "NO RECESSION SINCE 2008?", "title_case": "upper",
                "description": "Strategist Jane Doe explains why the great reset never came after 2020.\n"
                               "From Example Show with Sam Host.\n\n#recession #investing #janedoe"},
    "verified_outside_clip": {},
}


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")


class PostKitTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="post kit ")
        self.root = Path(self.tmp.name)
        clip = self.root / "clip01"
        words, t = [], 0.0
        for w in SPOKEN.split():
            words.append({"text": w, "start": t, "end": t + 0.3}); t += 0.35
        words.insert(3, {"text": "UNHEARD", "start": 1.0, "end": 1.1})  # inside a plan cut
        write(clip / "words-vertical.json", words)
        write(clip / "spec.json", {"words": "words-vertical.json", "manual_cuts": [[0.99, 1.2]],
                                   "banner_until": 3.0, "output": str(self.root / "renders/none.mp4")})
        write(clip / "plan.json", {"style": "podcast@1", "slug": "clip01-x", "version": "v1",
                                   "banner": ["A REAL RECESSION", "IS COMING"],
                                   "people": {"guest": {"name": "Jane Doe", "role": ["Strategist"], "org": ["Example Bank"]},
                                              "host": {"name": "Sam Host", "role": ["Host"], "org": ["Example Show"]}}})
        self.inp = post_kit.gather(self.root, clip)

    def tearDown(self):
        self.tmp.cleanup()

    def check(self, **changes):
        kit = copy.deepcopy(GOOD)
        for path, value in changes.items():
            node = kit
            *parents, leaf = path.split("__")
            for p in parents:
                node = node[p]
            node[leaf] = value
        return post_kit.validate(kit, self.inp)

    def assertFails(self, needle, **changes):
        hard, _ = self.check(**changes)
        self.assertTrue(any(needle in h for h in hard), f"no hard fail containing {needle!r}: {hard}")

    def test_inputs_use_heard_words_and_metadata(self):
        self.assertNotIn("UNHEARD", self.inp["transcript"])
        self.assertEqual(self.inp["show"], "Example Show")
        self.assertEqual(self.inp["speaker"]["name"], "Jane Doe")
        self.assertEqual(self.inp["hook_text"], "A REAL RECESSION IS COMING")
        self.assertIn(2008, self.inp["numbers_said"])

    def test_good_kit_passes(self):
        hard, warn = self.check()
        self.assertEqual(hard, [])

    def test_keyword_must_be_in_visible_windows(self):
        self.assertFails("caption's first 80", tiktok__caption="x" * 90 + " recession since 2008 #a #b #c")
        self.assertFails("title's first 40", youtube__title="WHY INVESTORS GOT SLOPPY")

    def test_a_listed_variant_counts(self):
        hard, _ = self.check(youtube__title="WHY INVESTORS GOT SLOPPY", keywords__variants=["sloppy investors"])
        self.assertFalse(any("title's first" in h for h in hard), hard)

    def test_a_single_word_keyword_warns(self):
        hard, warn = self.check(keywords__primary="recession")
        self.assertEqual(hard, [])
        self.assertTrue(any("single word" in w for w in warn), warn)
        self.assertFalse(any("single word" in w for w in self.check()[1]))

    def test_a_topic_named_only_in_the_caption_warns(self):
        needle = "only the caption names the topic"
        hard, warn = self.check(keywords__primary="housing crash", keywords__variants=["recession since 2008"])
        self.assertEqual(hard, [])
        self.assertTrue(any(needle in w for w in warn), warn)
        # one main word is enough, spoken or in the on-screen title ("COMING" is only in the title)
        for keyword in ("recession forecast", "coming crash"):
            _, warn = self.check(keywords__primary=keyword, keywords__variants=["recession since 2008"])
            self.assertFalse(any(needle in w for w in warn), (keyword, warn))

    def test_numbers_and_quotes_must_be_said(self):
        self.assertFails("number 1987", youtube__description=GOOD["youtube"]["description"] + "\nLike 1987.")
        self.assertFails("quote not in the transcript", tiktok__caption=GOOD["tiktok"]["caption"].replace(
            "Her test", '"Markets always win." Her test'))
        hard, _ = self.check(youtube__description=GOOD["youtube"]["description"] + "\nLike 1987.",
                             verified_outside_clip={"1987": "said earlier in the episode, 41:10"})
        self.assertFalse(any("1987" in h for h in hard), hard)

    def test_digits_in_a_source_link_are_not_facts(self):
        hard, _ = self.check(youtube__description=GOOD["youtube"]["description"] + "\nhttps://www.youtube.com/watch?v=pokJ5_55U")
        self.assertFalse(any("is not said" in h for h in hard), hard)

    def test_number_words_match_digits(self):
        self.assertEqual(post_kit.numbers_in("twenty five years, $650 and three hundred"), {25, 650, 300})
        self.assertEqual(post_kit.numbers_in("Who would you write one to? One hundred did."), {100})

    def test_limits_bait_and_banned_tags(self):
        cap = GOOD["tiktok"]["caption"]
        self.assertFails("hashtags; TikTok renders 5", tiktok__caption=cap + " #d #e #f")
        self.assertFails("banned tag #fyp", tiktok__caption=cap + " #fyp")
        self.assertFails("engagement bait", tiktok__caption=cap.replace("Do you think", "Comment YES to get the list. Do you think"))
        self.assertFails("words; 6 at most", youtube__title="NO REAL RECESSION SINCE 2008 SAYS STRATEGIST")
        self.assertFails("hashtag in the title", youtube__title="NO RECESSION SINCE 2008 #money")
        self.assertFails("not ALL CAPS", youtube__title="No recession since 2008?")
        self.assertFails("UTF-16", tiktok__caption=cap + " " + "é" * 2200)

    def test_no_repeat_of_the_hook_or_across_platforms(self):
        self.assertFails("repeats the on-screen hook", youtube__title="A REAL RECESSION IS COMING",
                         keywords__variants=["recession"])
        self.assertFails("nearly) the same", youtube__description=GOOD["tiktok"]["caption"])

    def test_emoji_rules(self):
        cap = GOOD["tiktok"]["caption"]
        self.assertFails("emoji comes before", tiktok__caption="\U0001F92F " + cap)
        self.assertFails("at most 1", tiktok__caption=cap.replace("?", "? \U0001F92F\U0001F4B8", 1))
        self.assertEqual(self.check(tiktok__caption=cap.replace("?", "? \U0001F92F", 1))[0], [])
        self.assertFails("strict_copy: emoji", tiktok__caption=cap.replace("?", "? \U0001F92F", 1), strict_copy=True)
        self.assertFails("strict_copy: em dash", youtube__description="A reset — soon. " + GOOD["youtube"]["description"],
                         strict_copy=True)

    def test_check_writes_block_before_sources_and_replaces_it(self):
        posting = self.root / "posting.md"
        posting.write_text("## 01\n\n<!-- broll-sources:clip01 x -->\n- a\n<!-- /broll-sources:clip01 -->\n", encoding="utf-8")
        write(self.root / "clip01/post_kit.json", GOOD)
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(post_kit.main(["check", str(self.root), "clip01"]), 0)
            self.assertEqual(post_kit.main(["check", str(self.root), "clip01"]), 0)
        text = posting.read_text(encoding="utf-8")
        self.assertEqual(text.count("<!-- post-text:clip01 "), 1)
        self.assertLess(text.index("post-text:clip01"), text.index("broll-sources:clip01"))
        kit = json.loads((self.root / "clip01/post_kit.json").read_text(encoding="utf-8"))
        self.assertTrue(kit["checks"]["passed"])
        self.assertEqual(kit["tiktok"]["hashtags"], ["#recession", "#investing", "#janedoe"])

    def test_hard_fail_leaves_posting_kit_alone(self):
        bad = copy.deepcopy(GOOD); bad["tiktok"]["caption"] += " #fyp"
        write(self.root / "clip01/post_kit.json", bad)
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(post_kit.main(["check", str(self.root), "clip01"]), 1)
        self.assertFalse((self.root / "posting.md").exists())


if __name__ == "__main__":
    unittest.main()
