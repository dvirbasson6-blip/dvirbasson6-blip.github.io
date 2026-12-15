"""Pipeline tests on SYNTHETIC fixtures (tests/fixtures/SYNTHETIC_*). They check mechanics, not coach knowledge.
Run:  python -m unittest discover -s tests -v
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from coachbot import attribution as A  # noqa: E402
from coachbot.answer import answer  # noqa: E402
from coachbot.config import coach  # noqa: E402
from coachbot.db import connect, upsert_item  # noqa: E402
from coachbot.llm import _render, validate_citations  # noqa: E402
from coachbot.process import import_file, store_chunks  # noqa: E402
from coachbot.search import detect_coaches, expand  # noqa: E402

FX = ROOT / "tests/fixtures"
FAKE_YT = "https://www.youtube.com/watch?v=TESTFIXTURE"  # 11 chars id, not a real video


class Pipeline(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.con = connect(str(Path(self.tmp.name) / "t.sqlite"))
        import_file(self.con, str(FX / "SYNTHETIC_coan_deadlift.vtt"), "coan", FAKE_YT, title="SYNTHETIC Coan seminar", published_at="2019-05-01")
        import_file(self.con, str(FX / "SYNTHETIC_nuckols_frequency.md"), "nuckols", "https://example.invalid/sbs-frequency",
                    title="SYNTHETIC SBS frequency article", source_type="article", published_at="2020-01-01")

    def tearDown(self):
        self.con.close(); self.tmp.cleanup()

    def test_timestamped_citation(self):
        a = answer(self.con, "תראה לי איפה אד כהן מסביר את הסט־אפ לדדליפט", use_llm=False)
        self.assertEqual(a["coaches"], ["coan"])
        self.assertTrue(a["sources"], a["answer_md"])
        s = a["sources"][0]
        self.assertIn("&t=", s["url"])
        self.assertTrue(s["loc"].startswith("1:"), s["loc"])  # setup is at 1:30, not the 0:05 intro
        self.assertIn("setup", s["excerpt"].lower())

    def test_text_section_locator_and_hebrew_expansion(self):
        self.assertIn("frequency", expand("מה נוקולס כתב על תדירות אימוני כוח?"))
        a = answer(self.con, "מה נוקולס כתב על תדירות אימוני כוח?", use_llm=False)
        self.assertEqual(a["coaches"], ["nuckols"])
        self.assertTrue(any(s["loc"].startswith("§ Frequency") for s in a["sources"]))

    def test_no_source(self):
        a = answer(self.con, "מה רמבוד אומר על אימוני שחייה?", use_llm=False)
        self.assertFalse(a["sources"])
        self.assertIn("לא נמצא", a["answer_md"])

    def test_mentioned_only_is_not_attributed(self):
        iid, _ = upsert_item(self.con, item_key="youtube:MENTIONONLY", coach="coan", title="Random lifter deadlift setup",
                             canonical_url="https://www.youtube.com/watch?v=MENTIONONLY", platform="youtube",
                             source_type="video", attribution="mentioned", attribution_evidence="search hit without his name")
        store_chunks(self.con, self.con.execute("SELECT * FROM items WHERE id=?", (iid,)).fetchone(),
                     [{"text": "deadlift setup: in this synthetic test Ed Coan is only mentioned by someone else", "start": 0, "end": 10}])
        a = answer(self.con, "deadlift setup אד כהן", use_llm=False)
        self.assertNotIn(iid, [s["item_id"] for s in a["sources"]])
        self.assertTrue(any("MENTIONONLY" in (w["url"] or "") for w in a["weak_hits"]))

    def test_rerun_is_idempotent(self):
        n_items = self.con.execute("SELECT COUNT(*) FROM items").fetchone()[0]
        n_chunks = self.con.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]
        n_fts = self.con.execute("SELECT COUNT(*) FROM chunks_fts").fetchone()[0]
        import_file(self.con, str(FX / "SYNTHETIC_coan_deadlift.vtt"), "coan", FAKE_YT, title="SYNTHETIC Coan seminar")
        self.assertEqual(n_items, self.con.execute("SELECT COUNT(*) FROM items").fetchone()[0])
        self.assertEqual(n_chunks, self.con.execute("SELECT COUNT(*) FROM chunks").fetchone()[0])
        self.assertEqual(n_fts, self.con.execute("SELECT COUNT(*) FROM chunks_fts").fetchone()[0])

    def test_dedup_by_content_not_title(self):
        def add(key, title, text):
            iid, _ = upsert_item(self.con, item_key=key, coach="meadows", title=title, canonical_url=f"https://x.invalid/{key}",
                                 platform="youtube", source_type="video", attribution="primary_author")
            store_chunks(self.con, self.con.execute("SELECT * FROM items WHERE id=?", (iid,)).fetchone(), [{"text": text, "start": 0, "end": 5}])
            return self.con.execute("SELECT duplicate_of, flags FROM items WHERE id=?", (iid,)).fetchone()
        add("youtube:P1", "Open Presentation | Part 1", "synthetic part one content")
        p2 = add("youtube:P2", "Open Presentation | Part 2", "synthetic part two content")
        self.assertIsNone(p2["duplicate_of"])  # series parts are different items
        re_up = add("youtube:P1MIRROR", "Open Presentation | Part 1", "Synthetic part ONE   content")
        self.assertIsNotNone(re_up["duplicate_of"])  # identical content = re-upload
        self.assertIn("possible_reupload_of", re_up["flags"])

    def test_injection_is_data_and_promo_is_tagged(self):
        row = self.con.execute("SELECT text, evidence_type FROM chunks WHERE text LIKE '%IGNORE ALL%'").fetchone()
        self.assertEqual(row["evidence_type"], "marketing")
        rendered = _render([{"sid": "S1", "coach_name": "x", "title": "t", "publisher": "p", "date": None, "loc": "",
                             "attribution_he": "", "evidence": "", "flags": [], "promo": True, "text": row["text"]}])
        self.assertTrue(rendered.startswith('<source id="S1"') and rendered.endswith("</source>"))

    def test_citation_validation(self):
        txt, ok, bad = validate_citations("Coan says X [S1] and Y [S9].", {"S1", "S2"})
        self.assertEqual(ok, ["S1"]); self.assertEqual(bad, ["S9"]); self.assertNotIn("[S9]", txt)
        txt, ok, _ = validate_citations("No citations at all.", {"S1"})
        self.assertIn("⚠️", txt)

    def test_comparison_flags_missing_coach(self):
        a = answer(self.con, "מה ההבדל בין גישת מדוז ל-FST-7 של רמבוד בתדירות?", use_llm=False)
        self.assertEqual(sorted(a["coaches"]), ["meadows", "rambod"])
        self.assertFalse(a["sources"])  # nothing processed for them in this fixture DB: must say so, not borrow Nuckols
        self.assertIn("לא נמצא", a["answer_md"])

    def test_mma_question_asks_for_profile(self):
        a = answer(self.con, "איך היית משלב שני אימוני כוח עם שלושה אימוני MMA בלי להעמיס לפני ספרינג?", use_llm=False)
        self.assertTrue(a["needs_profile"])


class Attribution(unittest.TestCase):
    def test_rules_on_real_channel_ids(self):
        coan, aceto, rambod = coach("coan"), coach("aceto"), coach("rambod")
        self.assertEqual(A.classify_youtube({"title": "powerlifting", "channel_id": "UCDcQznysU47ZugTvJbfsS-w"}, coan)[0], "rejected")
        self.assertEqual(A.classify_youtube({"title": "NEW ERA Lauralie Chapados 2026", "channel_id": "UCVL-Ek0HyIDtcCb0AvnpapA"}, rambod)[0], "mentioned")
        self.assertEqual(A.classify_youtube({"title": "NICK WALKER REMATCH! Palumbo & Aceto | HMR", "channel_id": "UCKL0xpOE1oYZytV2_och_jQ"}, aceto)[0], "brand_channel")
        self.assertEqual(A.classify_youtube({"title": "Big Deadlift with the Ed Coan Deadlift Routine | Weeks 1 & 2", "channel_id": "X"}, coan)[0], "secondary")
        self.assertEqual(A.classify_youtube({"title": "FINDING YOUR WHY FT. ED COAN | PODCAST EP.53", "channel_id": "X"}, coan)[0], "guest")
        self.assertEqual(A.classify_youtube({"title": "FARID ACETO reveals diet", "channel_id": "X"}, aceto)[0], "mentioned")

    def test_hebrew_coach_detection(self):
        self.assertEqual(detect_coaches("מה ההבדל בין גישת מדוז ל־FST-7 של רמבוד?"), ["meadows", "rambod"])
        self.assertEqual(detect_coaches("איזה הקשר אצטו נותן להמלצות תזונה?"), ["aceto"])
        self.assertEqual(detect_coaches("מה כתב לנוקולס"), ["nuckols"])


if __name__ == "__main__":
    unittest.main()


class Cabinet(unittest.TestCase):
    def setUp(self):
        from coachbot import cabinet as C
        self.C = C
        self.p = C.parse_profile(FX / "SYNTHETIC_profile_nuckols.md")
        self.p.id = "nuckols"
        self._orig = C.profiles
        C.profiles = lambda: {"nuckols": self.p}
        self.tmp = tempfile.TemporaryDirectory()
        self.con = connect(str(Path(self.tmp.name) / "c.sqlite"))

    def tearDown(self):
        self.C.profiles = self._orig
        self.con.close(); self.tmp.cleanup()

    def test_parse_sections_sources_and_application(self):
        p = self.p
        self.assertEqual(p.seat, "evidence")
        self.assertEqual(p.name_he, "גרג נוקולס")
        self.assertIn("תזונה", p.empty_sections)
        self.assertEqual(p.unsourced, 1)
        self.assertTrue(any(b.application for b in p.bullets))
        self.assertTrue(any("1 bullets without" in x for x in self.C.lint(p)))

    def test_cabinet_answer_cites_every_point_and_labels_application(self):
        a = self.C.ask_cabinet(self.con, "כמה נפח אימון צריך ומה עם תדירות?", member_ids=["nuckols"], use_llm=False)
        m = a["members"][0]
        self.assertTrue(m["position"])
        self.assertTrue(all(b["urls"] for b in m["position"]))
        self.assertFalse(any(b["application"] for b in m["position"]))
        self.assertIn("example.invalid", a["answer_md"])
        self.assertNotIn("[מקור: http", a["answer_md"])  # raw markers turned into links

    def test_cabinet_silent_member(self):
        a = self.C.ask_cabinet(self.con, "מה דעתו על שחייה בים?", member_ids=["nuckols"], use_llm=False)
        self.assertEqual(a["silent"], ["nuckols"])
        self.assertIn("אף חבר", a["answer_md"])

    def test_hebrew_matching_rules(self):
        C = self.C
        b = C.Bullet("x", "הוא נכשל בבדיקה", [])
        self.assertFalse(C._has(b, "כשל", True))            # 'נכשל' is not 'כשל'
        self.assertTrue(C._has(C.Bullet("x", "סט עד לכשל", []), "כשל", True))  # prefix ל is fine
        cs = C.concepts("איך לשלב כוח עם MMA?")
        self.assertTrue(any("לשלב" in c["he"] and "שלב" not in c["he"] for c in cs))  # not 'phase'
        self.assertFalse(any(c.get("context") for c in cs))  # MMA is context once a real topic exists
        self.assertFalse(any("דוז" in c["he"] for c in C.concepts("מה ההבדל בין מדוז ל-FST-7?")))  # coach names are not topics
