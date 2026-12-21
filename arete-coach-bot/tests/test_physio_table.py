"""The physio table is a separate circle: not in the default cabinet, asked with table='physio' or 'all'."""
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from coachbot import cabinet as C  # noqa: E402
from coachbot.db import connect, upsert_item  # noqa: E402


class PhysioTable(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.con = connect(str(Path(self.tmp.name) / "p.sqlite"))

    def tearDown(self):
        self.con.close(); self.tmp.cleanup()

    def test_groups_map_to_tables(self):
        self.assertEqual(C.table_of("reinold"), "physio")
        self.assertEqual(C.table_of("nuckols"), "coaches")
        self.assertTrue(C.in_table("meakins", "all"))
        self.assertFalse(C.in_table("meakins", "coaches"))

    def test_default_cabinet_has_no_physio_and_physio_table_has_only_physio(self):
        default = C.ask_cabinet(self.con, "כאב בירך בדדליפט", use_llm=False)
        phys = C.ask_cabinet(self.con, "כאב בירך בדדליפט", use_llm=False, table="physio")
        both = C.ask_cabinet(self.con, "כאב בירך בדדליפט", use_llm=False, table="all")
        ids = lambda a: {m["id"] for m in a["members"]}
        self.assertFalse(ids(default) & {"horschig", "reinold", "starrett", "rusin", "meakins", "kemp", "physio_evidence"})
        self.assertTrue(ids(phys) <= {"horschig", "reinold", "starrett", "rusin", "meakins", "kemp", "physio_evidence"})
        self.assertEqual(ids(both), ids(default) | ids(phys))
        self.assertIn("פיזיו", default["hint"])  # a pain question at the coaches table points to the physio table
        self.assertEqual(phys["hint"], "")

    def test_unknown_table_rejected(self):
        with self.assertRaises(ValueError):
            C.ask_cabinet(self.con, "x", table="nope")

    def test_physio_table_quotes_only_vald_books(self):
        for key in ("library:vald_hip_groin", "library:zatsiorsky_sps"):
            upsert_item(self.con, item_key=key, coach="library", title=key, canonical_url="https://drive.google.com/x",
                        platform="library", source_type="book", attribution="library_book")
        self.con.commit()
        ex = {r[0] for r in self.con.execute("SELECT id FROM items WHERE item_key LIKE '%library:zatsiorsky_sps'")}
        self.assertEqual(set(C.library_exclusions(self.con, "physio")), ex)
        self.assertEqual(C.library_exclusions(self.con, "coaches"), [])
        self.assertEqual(C.library_exclusions(self.con, "all"), [])


if __name__ == "__main__":
    unittest.main()
