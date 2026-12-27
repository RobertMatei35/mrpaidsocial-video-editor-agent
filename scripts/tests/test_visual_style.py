"""The visual-first podcast style: stock / web / scene B-roll gates, diagram card inputs, scene contract,
stock search results, and the planner's diagram detection. Offline: no media decoded, no network."""
import importlib
import json
import shutil
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
PODCAST = ROOT / ".claude/skills/podcast-clip/scripts"
sys.path.insert(0, str(PODCAST))
import style as stylelib  # noqa: E402
import render_graphic as rg  # noqa: E402
import render_scene as rs  # noqa: E402
import fetch_broll as fb  # noqa: E402

try:
    import numpy  # noqa: F401  (build_clip and plan_enhancements import it)
    HAVE_NUMPY = True
except ImportError:
    HAVE_NUMPY = False

EXAMPLE = json.loads((ROOT / ".claude/skills/podcast-clip/assets/style.example.json").read_text(encoding="utf-8"))
VISUAL = {"broll": {"enabled": True, "sources": ["episode", "capture", "stock", "web", "scene", "generated"],
                    "generated": True, "max_len_s": 4.5, "min_gap_s": 1.5, "web_max_len_s": 3.0, "web_max_per_clip": 1},
          "graphics": {"enabled": True, "kinds": ["number_card", "quote_card", "headline_card", "compare_card",
                                                  "timeline_card", "steps_card", "flow_card"], "max_takeovers": 6},
          "planner": {"gap_s": 3.5, "target_cover": 0.45, "prefer": ["broll", "timeline_card"]}}


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


class VisualStyleSchemaTests(unittest.TestCase):
    def test_visual_style_validates(self):
        st, warnings = stylelib.validate(stylelib.deep_merge(EXAMPLE, VISUAL))
        self.assertEqual(warnings, [])
        self.assertIn("scene", st["broll"]["sources"])
        self.assertEqual(st["planner"]["takeover_gap_s"], 8.0)  # the default stays

    def test_unknown_source_kind_and_prefer_are_errors(self):
        for bad in ({"broll": {"sources": ["tiktok"]}}, {"graphics": {"kinds": ["pie_card"]}},
                    {"planner": {"prefer": ["confetti"]}}):
            with self.assertRaises(stylelib.StyleError):
                stylelib.validate(stylelib.deep_merge(EXAMPLE, bad))


class DiagramInputTests(unittest.TestCase):
    def data(self, kind, inp, dur=4.5):
        return rg.diagram_data(kind, inp, dur, 0.15)

    def test_compare_bars_highlights_the_largest_by_default(self):
        d = self.data("compare_card", {"items": [{"label": "Renting", "value": 2100}, {"label": "Buying", "value": 3400}],
                                       "prefix": "$"})
        self.assertEqual((d["mode"], d["highlight"], d["prefix"]), ("bars", 1, "$"))
        self.assertEqual(len(d["at"]), 2)

    def test_compare_versus_and_label_highlight(self):
        d = self.data("compare_card", {"items": ["Index funds", "Stock picking"], "highlight": "stock picking"})
        self.assertEqual((d["mode"], d["highlight"]), ("versus", 1))

    def test_compare_refuses_mixed_negative_and_bad_highlight(self):
        for inp in ({"items": [{"label": "A", "value": 1}, {"label": "B"}]},
                    {"items": [{"label": "A", "value": -1}, {"label": "B", "value": 2}]},
                    {"items": [{"label": "A"}, {"label": "B"}], "highlight": "C"},
                    {"items": [{"label": "A"}]}):
            with self.assertRaises(SystemExit):
                self.data("compare_card", inp)

    def test_title_key_words(self):
        d = self.data("steps_card", {"title": "Every *crash* since 2000", "steps": ["a", "b"]})
        self.assertEqual((d["title"], d["title_key"]), ("Every crash since 2000", [1]))
        d = self.data("steps_card", {"title": "*Rent or buy*", "steps": ["a", "b"]})
        self.assertEqual(d["title_key"], [0, 1, 2])
        d = self.data("steps_card", {"title": "His three rules", "steps": ["a", "b"]})
        self.assertEqual((d["title"], d["title_key"]), ("His three rules", []))
        self.assertEqual(self.data("steps_card", {"steps": ["a", "b"]})["title_key"], [])
        with self.assertRaises(SystemExit):  # unmatched marker
            self.data("steps_card", {"title": "Every *crash since 2000", "steps": ["a", "b"]})
        with self.assertRaises(SystemExit):  # the markers do not count, the words still do
            self.data("steps_card", {"title": "*" + "x" * 49 + "*", "steps": ["a", "b"]})

    def test_text_rules(self):
        with self.assertRaises(SystemExit):  # em dash
            self.data("steps_card", {"steps": ["Save — then invest", "Wait"]})
        with self.assertRaises(SystemExit):  # too long to read in a glance
            self.data("steps_card", {"steps": ["x" * 49, "Wait"]})
        with self.assertRaises(SystemExit):  # six steps
            self.data("steps_card", {"steps": ["a", "b", "c", "d", "e", "f"]})

    def test_timing(self):
        d = self.data("timeline_card", {"events": [{"when": "2000", "label": "Dot-com"}, {"when": "2008", "label": "GFC"},
                                                   {"when": "2020", "label": "Covid"}]}, dur=5.0)
        self.assertEqual(d["at"], sorted(d["at"]))
        self.assertLessEqual(d["at"][-1], 5.0 - 0.8)
        with self.assertRaises(SystemExit):  # falling
            self.data("steps_card", {"steps": ["a", "b"], "at": [1.0, 0.5]})
        with self.assertRaises(SystemExit):  # the last item needs 0.8 s on screen
            self.data("steps_card", {"steps": ["a", "b"], "at": [0.5, 4.0]})

    def test_flow(self):
        d = self.data("flow_card", {"nodes": ["Prices rise", "Raises", "Prices rise again"], "links": ["so", ""], "loop": True})
        self.assertEqual((d["links"], d["loop"], d["highlight"]), (["so", ""], True, -1))
        with self.assertRaises(SystemExit):
            self.data("flow_card", {"nodes": ["A", "B"], "loop": True})
        with self.assertRaises(SystemExit):
            self.data("flow_card", {"nodes": ["A", "B", "C"], "links": ["so"]})

    def test_neutral_templates_exist_for_every_kind(self):
        for kind in stylelib.SCHEMA["graphics"]["kinds"].choices:
            self.assertTrue((ROOT / ".claude/skills/podcast-clip/assets/graphics" / kind / "index.html").exists(), kind)


class SceneContractTests(unittest.TestCase):
    def test_starter_passes(self):
        html = (ROOT / ".claude/skills/podcast-clip/assets/scenes/starter/index.html").read_text(encoding="utf-8")
        self.assertEqual(rs.check_html(html), [])

    def test_remote_assets_and_missing_contract_are_refused(self):
        ok = '<div data-composition-id="s"></div><script>window.__timelines = {};</script>'
        self.assertEqual(rs.check_html(ok + '<svg xmlns="http://www.w3.org/2000/svg"></svg>'), [])
        self.assertTrue(rs.check_html(ok + '<img src="https://example.com/a.png">'))
        self.assertTrue(rs.check_html(ok + "<style>div{background:url('//cdn.example.com/x.png')}</style>"))
        self.assertTrue(rs.check_html('<div></div><script>window.__timelines = {};</script>'))
        self.assertTrue(rs.check_html('<div data-composition-id="s"></div>'))

    def test_scene_vars_carry_the_zones(self):
        st = stylelib.validate(stylelib.deep_merge(EXAMPLE, VISUAL))[0]
        v = rs.scene_vars(st, 3.0, {"to": 480})
        self.assertEqual((v["safe_top"], v["caption_top"], v["to"]), (260, 1000, 480))


PEXELS = {"videos": [
    {"id": 1, "url": "https://www.pexels.com/video/1/", "duration": 12, "user": {"name": "Ana", "url": "u"},
     "video_files": [{"link": "a-sd", "width": 540, "height": 960, "file_type": "video/mp4"},
                     {"link": "a-hd", "width": 1080, "height": 1920, "file_type": "video/mp4"},
                     {"link": "a-4k", "width": 2160, "height": 3840, "file_type": "video/mp4"},
                     {"link": "a-hls", "width": None, "height": None, "file_type": "video/hls"}]},
    {"id": 2, "url": "https://www.pexels.com/video/2/", "duration": 20, "user": {"name": "Bo", "url": "u"},
     "video_files": [{"link": "b-hd", "width": 1920, "height": 1080, "file_type": "video/mp4"}]}]}
PIXABAY = {"hits": [{"id": 9, "pageURL": "https://pixabay.com/videos/x-9/", "duration": 8, "user": "cy", "user_id": 3,
                     "videos": {"large": {"url": "c-l", "width": 3840, "height": 2160},
                                "medium": {"url": "c-m", "width": 1920, "height": 1080}}}]}


class StockFetchTests(unittest.TestCase):
    def test_picks_the_smallest_sharp_file(self):
        c = fb.normalize_pexels(PEXELS)[0]
        r, sharp = fb.pick_rendition(c["renditions"])
        self.assertEqual((r["url"], sharp), ("a-hd", True))  # not the 4K, not the HLS entry

    def test_a_landscape_hd_file_is_soft_at_9x16_and_4k_is_sharp(self):
        self.assertEqual(fb.pick_rendition(fb.normalize_pexels(PEXELS)[1]["renditions"])[1], False)
        r, sharp = fb.pick_rendition(fb.normalize_pixabay(PIXABAY)[0]["renditions"])
        self.assertEqual((r["url"], sharp), ("c-l", True))

    def test_rank_and_receipt(self):
        ranked = fb.rank(fb.normalize_pexels(PEXELS) + fb.normalize_pixabay(PIXABAY), min_s=3)
        self.assertEqual([c["id"] for c in ranked], ["1", "9", "2"])  # sharp portrait, sharp landscape, soft
        rec = fb.stock_receipt(ranked[0], "city at night", "pexels-1.mp4")
        self.assertEqual((rec["source"], rec["license"], rec["credit"], rec["source_url"]),
                         ("stock", "Pexels License", "Ana / Pexels", "https://www.pexels.com/video/1/"))

    def test_env_key_skips_empty_values(self):
        with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
            (Path(a) / ".env").write_text("VEA_UNITTEST_KEY=\n", encoding="utf-8")  # empty: keep looking
            (Path(b) / ".env").write_text('export VEA_UNITTEST_KEY="k-123"\n', encoding="utf-8")
            self.assertEqual(fb.env_key("VEA_UNITTEST_KEY", [a, b]), "k-123")
            self.assertIsNone(fb.env_key("VEA_UNITTEST_MISSING", [a, b]))


@unittest.skipUnless(HAVE_NUMPY, "numpy is not installed (build_clip imports it)")
class InsertGateTests(unittest.TestCase):
    def setUp(self):
        self.bc = importlib.import_module("build_clip")
        self.tmp = tempfile.TemporaryDirectory(prefix="visual inserts ")
        self.root = Path(self.tmp.name)
        self.bc.ROOT, self.bc.FPS, self.bc.OUT_W, self.bc.OUT_H = self.root, 30, 1080, 1920
        self.bc.ST = stylelib.validate(stylelib.deep_merge(EXAMPLE, VISUAL))[0]
        self.pieces = [{"kind": "body", "p0": 10.0, "offset": 0.0}]
        self.said = [(12.0, "houses"), (20.0, "Lehman"), (28.0, "spiral"), (36.0, "money")]
        for f in ("broll/stock/a/pexels-1.mp4", "broll/web/b/web-b.mp4", "scenes/s.mp4", "broll/x.mp4"):
            (self.root / f).parent.mkdir(parents=True, exist_ok=True)
            (self.root / f).write_bytes(b"")
        write(self.root / "broll/stock/a/pexels-1.mp4.json", {"source": "stock", "source_url": "https://p/1",
                                                              "credit": "Ana / Pexels", "license": "Pexels License",
                                                              "retrieved": "2026-12-13"})
        write(self.root / "broll/web/b/web-b.mp4.json", {"source": "web", "source_url": "https://y/b", "credit": "News (Youtube)",
                                                         "why": "the bank's collapse the speaker names"})
        write(self.root / "scenes/s.mp4.json", {"scene": "s", "brief": "a spiral of prices"})

    def tearDown(self):
        self.tmp.cleanup()

    def place(self, inserts):
        return self.bc.plan_inserts(None, {"inserts": inserts}, self.said, self.pieces)

    def test_receipts_fill_stock_web_and_scene(self):
        out = self.place([{"source": "stock", "media": "broll/stock/a/pexels-1.mp4", "word": "houses", "duration": 3},
                          {"source": "web", "media": "broll/web/b/web-b.mp4", "word": "Lehman", "duration": 2.5},
                          {"source": "scene", "media": "scenes/s.mp4", "word": "spiral", "duration": 3}])
        self.assertEqual(out[0]["license"], "Pexels License")
        self.assertEqual(out[1]["why"], "the bank's collapse the speaker names")
        self.assertEqual(out[2]["brief"], "a spiral of prices")

    def test_refusals(self):
        cases = [
            {"source": "stock", "media": "broll/x.mp4", "source_url": "https://p", "word": "houses", "duration": 3},  # no licence
            {"source": "stock", "media": "broll/web/b/web-b.mp4", "word": "houses", "duration": 3},  # web footage called stock
            {"source": "web", "media": "broll/x.mp4", "source_url": "https://y", "credit": "c", "word": "Lehman",
             "duration": 2},  # no why
            {"source": "web", "media": "broll/web/b/web-b.mp4", "word": "Lehman", "duration": 3.5},  # longer than web_max_len_s
            {"source": "scene", "media": "broll/x.mp4", "word": "spiral", "duration": 3},  # not a render_scene.py render
        ]
        for c in cases:
            with self.assertRaises(SystemExit, msg=str(c)):
                self.place([c])
        with self.assertRaises(SystemExit) as e:  # one web clip per clip in this style
            self.place([{"source": "web", "media": "broll/web/b/web-b.mp4", "word": "Lehman", "duration": 2},
                        {"source": "web", "media": "broll/web/b/web-b.mp4", "word": "money", "duration": 2}])
        self.assertIn("web_max_per_clip", str(e.exception))

    def test_posting_lines(self):
        out = self.place([{"source": "stock", "media": "broll/stock/a/pexels-1.mp4", "word": "houses", "duration": 3},
                          {"source": "web", "media": "broll/web/b/web-b.mp4", "word": "Lehman", "duration": 2.5},
                          {"source": "scene", "media": "scenes/s.mp4", "word": "spiral", "duration": 3}])
        clip = self.root / "clip01"
        self.bc.record_sources(clip, {}, out)
        text = (self.root / "posting.md").read_text(encoding="utf-8")
        self.assertIn("(stock): Ana / Pexels, Pexels License https://p/1 (retrieved 2026-12-13)", text)
        self.assertIn("(web clip): News (Youtube) https://y/b (shows the bank's collapse the speaker names;", text)
        self.assertIn("(original animation, made for this clip): a spiral of prices", text)


@unittest.skipUnless(HAVE_NUMPY, "numpy is not installed (plan_enhancements imports build_clip)")
class PlannerDetectionTests(unittest.TestCase):
    def setUp(self):
        self.pe = importlib.import_module("plan_enhancements")

    @staticmethod
    def said(text, t0=10.0, step=0.4):
        return [(round(t0 + i * step, 2), w) for i, w in enumerate(text.split())]

    def kinds(self, text):
        return {c[0]: c for c in self.pe.diagram_candidates(self.said(text))}

    def test_timeline(self):
        c = self.kinds("We had the crash in 2000. Then 2008 came and wiped people out. And in 2020 it was Covid.")
        self.assertIn("timeline_card", c)
        events = c["timeline_card"][4]["events"]
        self.assertEqual([e["when"] for e in events], ["2000", "2008", "2020"])

    def test_compare_bars_when_two_figures(self):
        c = self.kinds("Renting costs 2100 a month which is less than the 3400 you pay to buy.")
        self.assertIn("compare_card", c)
        self.assertEqual([i.get("value") for i in c["compare_card"][4]["items"]], [2100.0, 3400.0])

    def test_steps_need_two_different_ordinals(self):
        self.assertIn("steps_card", self.kinds("First you save money. Second you invest it. Finally you wait."))
        self.assertNotIn("steps_card", self.kinds("The first time I saw it. The first time ever."))

    def test_flow_and_loop(self):
        c = self.kinds("Higher prices lead to bigger raises and that drives prices up again in a vicious cycle.")
        self.assertIn("flow_card", c)
        self.assertTrue(c["flow_card"][4]["loop"])

    def test_broll_routes_follow_the_decision(self):
        sources = ["episode", "capture", "stock", "web", "scene", "generated"]
        self.assertEqual(self.pe.broll_routes("city skyline", False, sources)[0][:2], ["stock", "scene"])
        self.assertEqual(self.pe.broll_routes("Lehman Brothers", True, sources)[0][:3], ["capture", "web", "stock"])
        self.assertEqual(self.pe.broll_routes("city skyline", False, ["episode", "capture"])[0], ["capture", "episode"])

    def test_timeline_skips_the_plans_cuts(self):
        # a 7 s hook, then a body from segment 18 s with a 44 s aside cut out of it (the vertical
        # still holds the aside; the finish removes it): no 44 s "stretch", no inflated total
        pieces = [{"kind": "hook", "p0": 97.7, "offset": 0.0, "cuts": []},
                  {"kind": "body", "p0": 18.0, "offset": 7.5, "cuts": [[31.0, 75.0]]}]
        removed, squeeze, in_cut = self.pe.cut_map(pieces)
        self.assertEqual(removed, [(20.5, 64.5)])
        self.assertAlmostEqual(squeeze(10.0), 10.0)      # before the cut: unchanged
        self.assertAlmostEqual(squeeze(70.0), 26.0)      # after it: 44 s earlier
        self.assertAlmostEqual(squeeze(30.0), 20.5)      # inside it: lands on the jump
        self.assertTrue(in_cut(30.0))
        self.assertFalse(in_cut(20.5))
        _, squeeze_head, _ = self.pe.cut_map([{"kind": "body", "p0": 18.0, "offset": 0.0, "cuts": [[10.0, 20.0]]}])
        self.assertAlmostEqual(squeeze_head(5.0), 3.0)   # a cut starting before the piece counts from p0


@unittest.skipUnless(HAVE_NUMPY, "numpy is not installed (build_clip imports it)")
class EdgeCaptionTests(unittest.TestCase):
    def setUp(self):
        self.bc = importlib.import_module("build_clip")

    @staticmethod
    def ws(*pairs):
        return [{"text": t, "start": s} for t, s in pairs]

    def test_next_sentence_at_the_edge_is_left_off(self):
        kept = self.bc.edge_words_dropped(self.ws(("comfort", 41.6), ("zone.", 41.92), ("No", 42.56)), 35.0, 42.56)
        self.assertEqual([w["text"] for w in kept], ["comfort", "zone."])
        kept = self.bc.edge_words_dropped(self.ws(("move", 89.36), ('forward."', 89.52), ("And", 89.84), ("I", 90.0)), 80.0, 89.87)
        self.assertEqual([w["text"] for w in kept], ["move", 'forward."'])
        kept = self.bc.edge_words_dropped(self.ws(("the", 70.91), ("two.", 71.07), ("Yeah.", 71.23)), 60.0, 71.26)
        self.assertEqual([w["text"] for w in kept], ["the", "two."])

    def test_previous_sentence_at_the_start_is_left_off(self):
        kept = self.bc.edge_words_dropped(self.ws(("true.", 18.24), ("And", 18.48), ("I", 18.56), ("hope", 18.72)), 18.39, 30.0)
        self.assertEqual([w["text"] for w in kept], ["And", "I", "hope"])

    def test_early_first_and_late_last_words_stay(self):
        # stamped outside the edges but part of the piece's own sentence: the tolerances are there for them
        kept = self.bc.edge_words_dropped(self.ws(("It's", 45.95), ("necessary.", 47.05)), 46.05, 47.0)
        self.assertEqual([w["text"] for w in kept], ["It's", "necessary."])
        # a new sentence well before the edge is spoken and stays
        kept = self.bc.edge_words_dropped(self.ws(("zone.", 41.92), ("No", 42.2), ("failure", 42.4)), 41.0, 42.9)
        self.assertEqual(len(kept), 3)


@unittest.skipUnless(HAVE_NUMPY, "build_clip needs numpy")
class ShotCoverTests(unittest.TestCase):
    """A shot list with a hole makes the picture shorter than the audio; the build refuses it."""
    def setUp(self):
        self.bc = importlib.import_module("build_clip")

    @staticmethod
    def plan(*shots, **extra):
        return {"range": [10.0, 30.0], "shots": [{"start": a, "end": b, "crop": [0, 0, 1]} for a, b in shots], **extra}

    def test_full_cover_passes(self):
        self.bc.check_shot_cover(self.plan((9.0, 20.0), (20.0, 31.0)))
        self.bc.check_shot_cover(self.plan((20.0, 31.0), (9.0, 20.0)))  # order does not matter

    def test_hole_inside_a_cut_is_refused(self):
        with self.assertRaisesRegex(SystemExit, "15.00s uncovered inside the range"):
            self.bc.check_shot_cover(self.plan((9.0, 15.0), (25.0, 31.0), cuts=[[15.0, 25.0]]))

    def test_short_end_and_late_start_are_refused(self):
        for shots in (((9.0, 29.0),), ((10.5, 31.0),)):
            with self.assertRaises(SystemExit):
                self.bc.check_shot_cover(self.plan(*shots))

    def test_hook_uses_its_own_shots_when_given(self):
        hook = {"hook": [40.0, 44.0]}
        with self.assertRaisesRegex(SystemExit, "inside the hook"):
            self.bc.check_shot_cover(self.plan((9.0, 31.0), **hook))
        self.bc.check_shot_cover(self.plan((9.0, 31.0), hook_shots=[{"start": 39.0, "end": 45.0}], **hook))


@unittest.skipUnless(HAVE_NUMPY, "build_clip needs numpy")
class PunchOverlapTests(unittest.TestCase):
    """Two hand-placed punch-ins on screen at once would add their zooms; the later one is dropped."""
    def setUp(self):
        self.bc = importlib.import_module("build_clip")
        self.bc.ST = stylelib.validate(stylelib.deep_merge(EXAMPLE, {"punch_in": {
            "enabled": True, "in_s": 0.0, "out_s": 0.0, "hold_s": 2.0, "hold_until": "fixed"}}))[0]

    def punches(self, *items):
        plan = {"range": [0.0, 30.0], "hook": [20.0, 26.0], "punch": list(items),
                "shots": [{"start": -1.0, "end": 31.0, "crop": [0, 0, 1]}]}
        with tempfile.TemporaryDirectory() as tmp:  # no audio16.wav: a punch holds for hold_s
            return [(c["t"], c["piece"]) for c in self.bc.punch_plan(Path(tmp), plan, [])]

    def test_overlap_drops_the_later_one(self):
        self.assertEqual(self.punches({"t": 6.0}, {"t": 5.0}, {"t": 7.5}), [(5.0, None), (7.5, None)])

    def test_hook_and_body_copies_do_not_collide(self):
        self.assertEqual(self.punches({"t": 21.0, "piece": "hook"}, {"t": 22.0, "piece": "body"}),
                         [(21.0, "hook"), (22.0, "body")])
        self.assertEqual(self.punches({"t": 21.0, "piece": "hook"}, {"t": 22.0}), [(21.0, "hook")])


@unittest.skipUnless(HAVE_NUMPY, "build_clip needs numpy")
class TagShotTests(unittest.TestCase):
    """A name tag still up after a camera change names whoever the next shot shows. Cuts and pause
    removal inside the shot shorten it, so the check works in output seconds."""
    def setUp(self):
        self.bc = importlib.import_module("build_clip")
        self.bc.FPS = 24

    def test_out_time_removes_the_cut_spans_before_a_time(self):
        o = self.bc.out_time([(10.0, 12.0), (4.0, 5.0)])
        self.assertEqual([o(3.0), o(4.5), o(8.0), o(11.0), o(20.0)], [3.0, 4.0, 7.0, 9.0, 17.0])

    def test_camera_changes_are_the_shot_starts_inside_each_piece(self):
        plan = {"shots": [{"start": 0.0, "end": 15.0}, {"start": 15.0, "end": 40.0}],
                "hook_shots": [{"start": 30.0, "end": 33.0}, {"start": 33.0, "end": 40.0}]}
        pieces = [{"kind": "hook", "p0": 31.0, "frames": 72, "offset": 0.0},   # 31-34 s
                  {"kind": "body", "p0": 10.0, "frames": 240, "offset": 3.0}]  # 10-20 s
        vt = lambda p, t: p["offset"] + t - p["p0"]  # noqa: E731
        self.assertEqual(self.bc.camera_changes(plan, pieces, vt), [2.0, 8.0])

    def test_a_tag_past_a_camera_change_is_reported(self):
        tags = [{"start": 9.5, "duration": 2.2}, {"start": 11.7, "duration": 2.8}]
        bad = self.bc.tag_overruns(tags, [9.54, 11.54, 16.2])
        self.assertEqual([(t["start"], c) for t, c in bad], [(9.5, 11.54)])

    def test_a_tag_that_ends_with_its_shot_passes(self):
        self.assertEqual(self.bc.tag_overruns([{"start": 9.54, "duration": 1.98}], [9.54, 11.54]), [])


@unittest.skipUnless(HAVE_NUMPY, "numpy not installed")
class GainTest(unittest.TestCase):
    """plan.gain lifts one stretch of the sound (an interviewer off the microphone)."""

    @classmethod
    def setUpClass(cls):
        cls.bc = importlib.import_module("build_clip")

    def test_no_gain_leaves_the_sound_chain_as_it_was(self):
        self.assertEqual(self.bc.gain_filter({}, 5.0), "")

    def test_times_are_moved_to_the_stream(self):
        f = self.bc.gain_filter({"gain": [{"from": 34.5, "to": 36.5, "db": 8}]}, 27.0)
        self.assertIn("pow(10,0.40000*clip(min(t-(7.5000),9.5000-t)/0.04,0,1))", f)

    def test_a_wild_or_empty_gain_is_refused(self):
        for g in ({"from": 1, "to": 2, "db": 40}, {"from": 2, "to": 2, "db": 6}):
            with self.assertRaises(SystemExit):
                self.bc.gain_filter({"gain": [g]}, 0)


@unittest.skipUnless(HAVE_NUMPY, "numpy not installed")
class PunchUntilTest(unittest.TestCase):
    """A punch with `until` ends exactly on an insert's start; one that runs under the insert is dropped."""

    def plan_punches(self, until):
        bc = importlib.import_module("build_clip")
        bc.ST = json.loads(json.dumps(EXAMPLE))
        bc.ST["punch_in"].update(enabled=True, in_s=0.0, out_s=0.0, hold_s=1.0, scale=1.12)
        plan = {"range": [0.0, 20.0], "shots": [{"start": 0.0, "end": 20.0, "crop": [0.5, 0, 1.0]}],
                "inserts": [{"t": 6.0, "duration": 2.0, "source": "scene", "media": "x.mp4"}],
                "punch": [{"t": 5.2, "until": until}]}
        with tempfile.TemporaryDirectory() as d:
            return bc.punch_plan(Path(d), plan, [])

    def test_it_may_end_on_the_inserts_first_frame(self):
        self.assertEqual([p["hold"] for p in self.plan_punches(6.0)], [0.8])

    def test_it_may_not_run_under_the_insert(self):
        self.assertEqual(self.plan_punches(6.4), [])

    def test_an_insert_covers_source_seconds_even_across_a_cut(self):
        bc = importlib.import_module("build_clip")
        bc.ST = json.loads(json.dumps(EXAMPLE))
        plan = {"range": [0.0, 20.0], "cuts": [[7.0, 12.0]], "inserts": [{"t": 6.0, "duration": 2.0}]}
        self.assertAlmostEqual(bc.busy_windows(plan, [], [])[0][1], 8.1)

    def test_a_blink_is_refused(self):
        with self.assertRaises(SystemExit):
            self.plan_punches(5.3)


@unittest.skipUnless(HAVE_NUMPY and shutil.which("ffmpeg"), "needs numpy and ffmpeg")
class PunchPixelsTest(unittest.TestCase):
    """The zoom must show in rendered pixels, at a fractional frame rate too: `(in-1)/24000/1001`
    divided twice, and every punch on a 23.976 / 29.97 fps source silently did nothing."""

    def widths(self, rate):
        """Width of a centred white box per frame, with a 1.5x punch from 0.5 s to 1.0 s."""
        import subprocess
        import numpy as np
        from fractions import Fraction
        bc = importlib.import_module("build_clip")
        bc.ST = json.loads(json.dumps(EXAMPLE))
        bc.ST["punch_in"].update(in_s=0.0, out_s=0.0)
        old = bc.FPS
        bc.FPS = Fraction(rate)
        try:
            vf = bc.punch_filter([(0.5, 1.5, bc.OUT_W / 2, bc.OUT_H / 2, 0.5)], 270, 480)
        finally:
            bc.FPS = old
        raw = subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"color=black:s=270x480:r={rate}:d=1.5",
                              "-vf", f"drawbox=x=95:y=200:w=80:h=80:color=white:t=fill,{vf},scale=270:480,format=gray",
                              "-f", "rawvideo", "-"], capture_output=True, check=True).stdout
        f = np.frombuffer(raw, np.uint8).reshape(-1, 480, 270)
        return [(int((x[240] > 128).sum())) for x in f], float(Fraction(rate))

    def test_the_punch_shows_at_whole_and_fractional_rates(self):
        for rate in ("25", "24000/1001", "30000/1001"):
            with self.subTest(rate=rate):
                w, fps = self.widths(rate)
                self.assertAlmostEqual(w[int(0.25 * fps)], 80, delta=3)
                self.assertAlmostEqual(w[int(0.75 * fps)], 120, delta=4)
                self.assertAlmostEqual(w[int(1.25 * fps)], 80, delta=3)


class OutOfOrderJoinTest(unittest.TestCase):
    def test_reordering_needs_a_reason(self):
        import subprocess
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "source").mkdir()
            (Path(d) / "source/auto-words.json").write_text("[]", encoding="utf-8")
            run = lambda *x: subprocess.run([sys.executable, str(PODCAST / "join_segs.py"), d, "j", "a.mkv:20-30",  # noqa: E731
                                             "b.mkv:5-10", *x], capture_output=True, text=True).stderr
            self.assertIn("speaker's order", run())
            self.assertIn("segment not found", run("--out-of-order", "approved"))  # past the order check


if __name__ == "__main__":
    unittest.main()
