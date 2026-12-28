"""podcast-clip sound layer: the bed, the effects' level, length and timing, both time conversions of a scene,
the limits, and silence when nothing is asked for. Offline: a synthetic voice, no media."""
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / ".claude/skills/podcast-clip/scripts"))

try:
    import numpy as np
    import audio_layer as al
    import build_clip as bc
    import sfx_kit
    HAVE_DEPS = shutil.which("ffmpeg") is not None
except ImportError:
    HAVE_DEPS = False


def db(x):
    return 20 * np.log10(max(float(x), 1e-12))


@unittest.skipUnless(HAVE_DEPS, "numpy / ffmpeg not installed")
class AudioLayerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        rng = np.random.default_rng(1)
        t = np.arange(12 * al.SR) / al.SR
        talk = 0.2 * rng.standard_normal(len(t)) * ~((t > 9.0) & (t < 9.4))  # one 0.4 s pause
        cls.voice = np.stack([talk, talk], 1).astype(np.float32)
        cls.peak = db(np.abs(cls.voice).max())
        cls.tmp = tempfile.TemporaryDirectory()
        cls.project = Path(cls.tmp.name)
        for sid, meta in {
            "door": {"variables": {"slam_at": 0.12, "late": 0.9, "gone": 3.5},
                     "sounds": [{"cue": "slam_at", "kind": "clack", "role": "beat"}]},
            "drawn": {"variables": {"cuts": "[[0.5,1.0]]", "go": 1.5}},
        }.items():
            (cls.project / "scenes" / sid).mkdir(parents=True)
            (cls.project / "scenes" / sid / "scene.json").write_text(json.dumps(meta))
        # door 2.0-5.0 s, drawn 6.0-9.0 s of the vertical; the finish cuts 2.5-3.0 and 6.5-7.0
        cls.out = staticmethod(bc.out_time([(2.5, 3.0), (6.5, 7.0)]))
        cls.clock = al.Clock(cls.project, {"door": (2.0, 3.0), "drawn": (6.0, 3.0)}, cls.out,
                             word=lambda ref: {"company": 8.0, "was": 9.45, "none": 4.0}[ref["word"]])

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def layer(self, audio, **kw):
        return al.layer(self.voice, dict({"scenes": False}, **audio), self.clock, **kw)[0]

    def cues(self, *cs):
        """Cues at given seconds, checked against the limits."""
        cs = [dict({"scene": None, "role": "accent"}, **c) for c in cs]
        return al.check(sorted(cs, key=lambda c: c["at"]))

    # --- the bed
    def test_bed_sits_under_the_voice_from_the_first_frame_to_the_last(self):
        track = self.layer({"bed": True}, bed_db=20)
        self.assertEqual(track.shape, self.voice.shape)
        self.assertAlmostEqual(al.lufs(self.voice) - al.lufs(track), 20, delta=0.3)
        win = al.SR // 24
        body = track[win:-int(al.FADE_OUT_S * al.SR)]
        levels = [db(np.sqrt((body[i:i + win] ** 2).mean())) for i in range(0, len(body) - win, win)]
        self.assertGreater(min(levels), -60)               # no pause falls to digital silence
        self.assertLess(max(levels) - min(levels), 6)      # slow movement, no beat
        self.assertLess(np.abs(track[-1]).max(), 1e-6)

    def test_bed_survives_a_mono_phone_speaker(self):
        b = al.bed(4 * al.SR)
        self.assertLess(abs(db(b.mean(1).std()) - db(b[:, 0].std())), 1.0)

    def test_bed_out_only_in_a_pause_that_is_there(self):
        track = self.layer({"bed": True, "bed_out": [{"before_word": "was"}]})
        s = lambda a, b: np.abs(track[int(a * al.SR):int(b * al.SR)]).max()
        self.assertEqual(s(9.08, 9.38), 0)
        self.assertGreater(s(8.8, 9.0), 0)
        self.assertGreater(s(9.5, 9.7), 0)
        with self.assertRaises(SystemExit):                # no pause before that word
            self.layer({"bed": True, "bed_out": [{"before_word": "none"}]})
        with self.assertRaises(SystemExit):
            self.layer({"bed": True, "bed_out": [{"before_word": "was"}] * 2})

    # --- the sounds
    def test_same_input_same_sound(self):
        np.testing.assert_array_equal(al.bed(al.SR), al.bed(al.SR))
        for kind in (*al.KINDS, *sfx_kit.KIT):
            with self.subTest(kind=kind):
                (x, s), (y, _) = al.sound(kind), al.sound(kind)
                np.testing.assert_array_equal(x, y)
                self.assertAlmostEqual(np.abs(x).max(), 1.0, places=5)
                self.assertTrue(0 <= s <= len(x) / al.SR)

    def test_level_per_role_and_the_strike_on_its_event(self):
        for kind, role, want in (("clack", "beat", 10), ("crash", "peak", 4), ("whoosh", "accent", 11),
                                 ("glitch", "accent", 15), ("click", "accent", 6)):
            with self.subTest(kind=kind):
                track = self.layer({"bed": False, "cues": [{"word": "company", "kind": kind, "role": role}]})[:, 0]
                self.assertAlmostEqual(self.peak - db(np.abs(track).max()), want, delta=0.05)
                x, strike = al.sound(kind)
                first = np.flatnonzero(np.abs(track) > 0)[0] - np.flatnonzero(np.abs(x) > 0)[0]
                self.assertLess(abs(first / al.SR + strike - 8.0), 1 / 24)
        whoosh = self.layer({"bed": False, "cues": [{"word": "company", "kind": "whoosh"}]})[:, 0]
        self.assertLess(abs(np.abs(whoosh).argmax() / al.SR - 8.0), 1 / 24)
        soft = self.layer({"bed": False, "cues": [{"word": "company", "kind": "clack", "role": "beat", "softer": 3}]})
        self.assertAlmostEqual(self.peak - db(np.abs(soft).max()), 13, delta=0.05)

    def test_a_scenes_second_goes_through_the_cuts_unless_it_is_drawn_in_output_time(self):
        self.assertAlmostEqual(self.clock.scene("door", 0.12), 2.12)
        self.assertAlmostEqual(self.clock.scene("door", 1.5), 3.0)       # 0.5 s of it was cut away
        self.assertAlmostEqual(self.clock.start("drawn"), 5.5)
        self.assertAlmostEqual(self.clock.scene("drawn", 1.5), 7.0)      # start + second, no second cut

    def test_scene_sounds_mute_and_the_plans_own_list(self):
        at = lambda audio: [(c["kind"], round(c["at"], 3)) for c in al.collect(audio, self.clock)]
        self.assertEqual(at({}), [("clack", 2.12)])               # a scene's own sounds play by default
        self.assertEqual(at({"scenes": False}), [])
        self.assertEqual(at({"scenes": True, "mute": ["door:slam_at"]}), [])
        self.assertEqual(at({"scenes": True, "sounds": {"door": [{"cue": "late", "kind": "ding", "plus": 0.1}]}}),
                         [("ding", 2.5)])

    def test_the_older_hit_rises_with_its_scene_and_lands_on_the_cue(self):
        track = self.layer({"bed": False, "hit": {"on": "door", "kind": "thud", "cue": "slam_at"}})[:, 0]
        strike, loud = int(2.12 * al.SR), np.flatnonzero(np.abs(track) > 0)
        self.assertTrue(2 * al.SR <= loud[0] < strike)
        self.assertLessEqual(loud[-1] - loud[0], al.HIT_MAX_S * al.SR)
        self.assertLess(db(np.abs(track[:strike]).max() / np.abs(track).max()), -9)
        self.assertLess(abs(int(np.abs(track).argmax()) - strike), 0.03 * al.SR)
        self.assertAlmostEqual(self.peak - db(np.abs(track).max()), al.HIT_UNDER_DB, delta=0.05)

    # --- refusals
    def test_a_cue_must_name_something_real(self):
        def scene(**c): return {"bed": False, "scenes": True, "sounds": {"door": [dict({"kind": "clack"}, **c)]}}
        for bad in (scene(cue="nope"), scene(cue="gone"), scene(cue="slam_at", kind="bonk"),
                    scene(cue="slam_at", role="huge"), scene(cue="slam_at", s=2), scene(cue="slam_at", kind="glitch", s=0.6),
                    {"scenes": True, "sounds": {"window": []}}, {"scenes": True, "mute": ["door:nope"]},
                    {"hit": {"on": "window", "kind": "thud"}}, {"hit": {"on": "door", "kind": "thud", "cue": "late"}}):
            with self.subTest(bad=bad), self.assertRaises(SystemExit):
                self.layer(dict({"bed": False}, **bad))

    def test_the_limits(self):
        k = lambda kind, at, **kw: dict({"kind": kind, "at": at}, **kw)
        seven = [k(x, i) for i, x in enumerate(("pop", "click", "clack", "ding", "ticks", "whoosh", "thud"))]
        refused = {
            "peak": [k("crash", 0, role="peak"), k("boom", 3, role="peak")],
            "riser": [k("riser", 0), k("riser", 3)],
            "kinds": seven + [k("cash", 9)],
            "at most 2": [k("pop", 0), k("pop", 2), k("pop", 4)],
            "apart": [k("pop", 0), k("ding", 0.7)],
        }
        for why, cs in refused.items():
            with self.subTest(why=why), self.assertRaisesRegex(SystemExit, why):
                self.cues(*cs)
        self.assertEqual(self.cues(k("pop", 0), k("ding", 0.8)), [])
        self.assertEqual(self.cues(k("whoosh", 0, scene="a"), k("clack", 0.2, scene="a"), k("riser", 3, scene="b"),
                                   k("crash", 3, scene="b", role="peak")), [])   # two events, not four
        with self.assertRaises(SystemExit):                                       # not in one scene: two events
            self.cues(k("whoosh", 0, scene="a"), k("clack", 0.2, scene="b"))
        self.assertEqual(len(self.cues(*seven)), 1)                               # seven events: a warning

    def test_nothing_asked_for_is_silence(self):
        self.assertEqual(float(np.abs(self.layer({"bed": False, "hit": None, "payoff": None})).max()), 0)
        off = self.layer({"bed": True, "scenes": True, "hit": {"on": "door", "kind": "thud"}}, music=False, sfx=False)
        self.assertEqual(float(np.abs(off).max()), 0)

    # --- the word check
    def test_a_word_lost_near_an_effect_is_reported(self):
        plain = [(1.0, "it"), (1.2, "was"), (1.4, "just"), (5.0, "in"), (5.2, "the"), (5.4, "way")]
        mixed = [(1.0, "it"), (1.4, "just"), (5.0, "in"), (5.2, "a"), (5.4, "way")]
        cue = {"kind": "thud", "at": 1.3, "span": (1.3, 1.6)}
        self.assertEqual([(a, b) for _, a, b in al.misheard(plain, mixed, [cue])], [("was", "")])
        self.assertEqual(al.misheard(plain, plain, [cue]), [])


if __name__ == "__main__":
    unittest.main()
