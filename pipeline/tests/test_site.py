import json
import tempfile
import unittest
from pathlib import Path

from tested.cards import _lower
from tested.ingest import DATA
from tested.site import DISCLAIMER, assign_topics, build, check_pages, layout, load_suppress

SNAP = "2026-12-10"
HAVE_DATA = (DATA / "cards" / SNAP / "cards.json").exists()


def fake(cond, cat, headline="A drug tested", who="Adults."):
    return {"condition": cond, "condition_category": cat, "headline": headline, "who": who}


class Checks(unittest.TestCase):
    def test_disclaimer_required_on_every_page(self):
        good = layout("t", "<p>hello</p>", 0)
        self.assertEqual(check_pages({"a.html": good}), [])
        self.assertTrue(check_pages({"b.html": "<html><body>no notice</body></html>"})[0].endswith("disclaimer missing"))

    def test_doses_blocked_in_page_text_not_in_css(self):
        bad = layout("t", "<p>Take 5 mg daily</p>", 0)
        self.assertIn("dose-like", check_pages({"c.html": bad})[0])
        self.assertIn(DISCLAIMER, layout("t", "", 0))

    def test_topics_use_whole_word_prefixes(self):
        cards = [fake("Colitis, Ulcerative", "Intestinal Diseases"), fake("Leg Ulcer", "Skin Ulcer"),
                 fake("Ovarian Neoplasms", "Neoplasms")]
        t = assign_topics(cards)
        self.assertEqual([c["condition"] for c in t["skin"]], ["Leg Ulcer"])
        self.assertNotIn(cards[2], t["hormones"])
        self.assertIn(cards[2], t["cancer"])

    def test_suppress_file_parsing(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "suppress.txt"
            p.write_text("# comment\nnct01 wrong drug named\n\nNCT02\n")
            self.assertEqual(load_suppress(p), {"NCT01": "wrong drug named", "NCT02": "reported problem"})

    def test_lower_keeps_acronyms(self):
        self.assertEqual(_lower("HIV Infections"), "HIV infections")
        self.assertEqual(_lower("Demyelinating Autoimmune Diseases, CNS"), "demyelinating autoimmune diseases, CNS")


@unittest.skipUnless(HAVE_DATA, "needs the published cards")
class Build(unittest.TestCase):
    def test_every_card_has_a_page_and_removed_cards_leave_a_notice(self):
        cards = json.loads((DATA / "cards" / SNAP / "cards.json").read_text())
        gone = cards[0]["nct"]
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "site"
            rep = build(SNAP, out, suppress={gone: "test removal"})
            self.assertEqual(rep["cards"], len(cards) - 1)
            for c in cards[1:]:
                self.assertTrue((out / "trial" / f"{c['nct']}.html").exists())
            self.assertIn("Trial removed", (out / "trial" / f"{gone}.html").read_text())
            idx = json.loads((out / "assets" / "index.json").read_text())
            self.assertNotIn(gone, {c["n"] for c in idx["cards"]})
            for slug, n in rep["questions"].items():
                self.assertGreaterEqual(n, 8)
                self.assertTrue((out / "q" / f"{slug}.html").exists())
            self.assertIn(gone, (DATA / "cards" / SNAP / "cards.json").read_text())


if __name__ == "__main__":
    unittest.main()
