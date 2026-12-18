import unittest

from tested.rank import (is_not_treatment, main_conditions, matched_interventions,
                         term_matches, tested_interventions, tokens)
from tested.shortlist import pick
from tested.spike import is_noninferiority
from tested.text import strip_doses

TREES = {
    "descriptors": {
        "D_OXY": {"label": "Oxybutynin", "trees": ["D02.241.400"]},
        "D_PAC": {"label": "Paclitaxel", "trees": ["D04.615.562"]},
        "D_NACL": {"label": "Sodium Chloride", "trees": ["D01.210"]},
        "D_VEH": {"label": "Some Vehicle", "trees": ["D27.720.100"]},
        "D_MIX": {"label": "Mixed", "trees": ["D27.720.100", "D02.100"]},
        "D_MUS": {"label": "Music Therapy", "trees": ["E02.190.525"]},
        "PA_ANES": {"label": "Anesthetics", "trees": ["D27.505.696.277.100"]},
        "PA_LOCAL": {"label": "Anesthetics, Local", "trees": ["D27.505.696.277.100.050"]},
        "PA_ARRH": {"label": "Anti-Arrhythmia Agents", "trees": ["D27.505.954.411.100"]},
        "PA_HYP": {"label": "Hypnotics and Sedatives", "trees": ["D27.505.696.277.350"]},
        "PA_ANTIOX": {"label": "Antioxidants", "trees": ["D27.720.031"]},
        "D_LIDO": {"label": "Lidocaine", "trees": ["D03.1"]},
        "D_MEL": {"label": "Melatonin", "trees": ["D03.2"]},
        "D_ZOLP": {"label": "Zolpidem", "trees": ["D03.3"]},
    },
    "pharm_actions": {"D_OXY": ["PA1"], "D_PAC": ["PA2"], "D_LIDO": ["PA_LOCAL", "PA_ARRH"],
                      "D_MEL": ["PA_HYP", "PA_ANTIOX"], "D_ZOLP": ["PA_HYP"]},
}


class Tokens(unittest.TestCase):
    def test_synonyms_and_plurals(self):
        self.assertIn("neoplasm", tokens("Breast Cancer"))
        self.assertIn("neoplasm", tokens("Breast Neoplasms"))
        self.assertIn("flashe", tokens("Hot Flashes"))  # crude plural strip, both sides alike
        self.assertTrue(term_matches("Hot Flashes", tokens("hot flashes in survivors")))

    def test_term_matching(self):
        self.assertTrue(term_matches("Oxybutynin", tokens("Oxybutynin Chloride")))
        self.assertTrue(term_matches("Music Therapy", tokens("mindfulness-based music")))
        self.assertFalse(term_matches("Antineoplastic Agents", tokens("spinal manipulation")))
        self.assertFalse(term_matches("Therapy", tokens("music therapy")))  # generic only


class Filters(unittest.TestCase):
    def test_not_a_treatment(self):
        self.assertTrue(is_not_treatment("D_NACL", "Sodium Chloride", TREES))
        self.assertTrue(is_not_treatment("D_VEH", "Some Vehicle", TREES))
        self.assertFalse(is_not_treatment("D_MIX", "Mixed", TREES))   # has a real use too
        self.assertFalse(is_not_treatment("D_OXY", "Oxybutynin", TREES))

    def test_routine_care(self):
        self.assertTrue(is_not_treatment("D_LIDO", "Lidocaine", TREES))    # any anaesthetic use
        self.assertTrue(is_not_treatment("D_ZOLP", "Zolpidem", TREES))     # only a sedative
        self.assertFalse(is_not_treatment("D_MEL", "Melatonin", TREES))    # sedative + other use
        self.assertTrue(is_not_treatment("X", "Duration of Therapy", TREES))

    def test_tested_interventions_drop_placebo_names(self):
        arms = {"interventions": [{"name": "Oxybutynin", "type": "DRUG"},
                                  {"name": "Placebo", "type": "OTHER"},
                                  {"name": "Normal saline", "type": "DRUG"}]}
        self.assertEqual([i["name"] for i in tested_interventions(arms)], ["Oxybutynin"])

    def test_tag_must_match_name(self):
        tested = [{"type": "PROCEDURE", "name": "Spinal manipulation"}]
        self.assertEqual(matched_interventions([("D_PAC", "Paclitaxel")], tested, TREES), [])

    def test_devices_stay_devices(self):
        stent = [{"type": "DEVICE", "name": "Paclitaxel-coated balloon"}]
        self.assertEqual(matched_interventions([("D_PAC", "Paclitaxel")], stent, TREES), [])
        drug = [{"type": "DRUG", "name": "Paclitaxel"}]
        self.assertEqual(matched_interventions([("D_PAC", "Paclitaxel")], drug, TREES),
                         [("D_PAC", "Paclitaxel")])

    def test_matches_description_and_other_names(self):
        tested = [{"type": "DRUG", "name": "Ditropan", "otherNames": ["oxybutynin"]}]
        self.assertEqual(matched_interventions([("D_OXY", "Oxybutynin")], tested, TREES),
                         [("D_OXY", "Oxybutynin")])


class MainCondition(unittest.TestCase):
    mesh = [("C1", "Breast Neoplasms"), ("C2", "Hot Flashes")]

    def test_title_wins(self):
        got, how = main_conditions(self.mesh, ["Breast Carcinoma", "Hot Flashes"],
                                   "Oxybutynin Chloride in Managing Hot Flashes")
        self.assertEqual((got, how), ([("C2", "Hot Flashes")], "title"))

    def test_first_listed_when_title_silent(self):
        got, how = main_conditions(self.mesh, ["Breast Cancer", "Hot Flashes"], "The ABC study")
        self.assertEqual((got, how), ([("C1", "Breast Neoplasms")], "matched"))

    def test_side_conditions_unplaceable(self):
        got, how = main_conditions([("C3", "Metabolic Syndrome")],
                                   ["Schizophrenia", "Metabolic Syndrome"], "The XYZ trial")
        self.assertEqual((got, how), ([], "unmatched"))

    def test_single_condition_takes_all(self):
        got, how = main_conditions([("C9", "Pain")], ["Paclitaxel-induced aches"], "Study 1")
        self.assertEqual(how, "only_condition")


class NonInferiority(unittest.TestCase):
    def test_legacy_superiority_is_not_noninferiority(self):
        self.assertFalse(is_noninferiority("SUPERIORITY_OR_OTHER_LEGACY"))
        self.assertFalse(is_noninferiority(None))
        self.assertTrue(is_noninferiority("NON_INFERIORITY_OR_EQUIVALENCE_LEGACY"))
        self.assertTrue(is_noninferiority("EQUIVALENCE"))


class Doses(unittest.TestCase):
    def test_strips(self):
        for raw, want in [("Melatonin 5 mg", "Melatonin"), ("Testosterone 1.62% gel", "Testosterone gel"),
                          ("one 125-mg capsule", "one capsule"), ("Vitamin D3 50,000 units weekly",
                                                                    "Vitamin D3 weekly"),
                          ("MSC 2 x 10^6 cells/kg", "MSC"), ("0.5mg/kg IV", "IV")]:
            self.assertEqual(strip_doses(raw), want)

    def test_keeps_non_doses(self):
        for s in ["COVID-19 vaccine", "Phase 2 trial", "omega-3 fatty acids", "Group I"]:
            self.assertEqual(strip_doses(s), s)


class Shortlist(unittest.TestCase):
    def r(self, i, term, icat, ccat):
        return {"id": f"NCT{i}", "intv_term": term, "intv_cat": icat, "cond_cat": ccat}

    def test_caps_and_skip(self):
        ranked = [self.r(1, "Minocycline", "I1", "C1"), self.r(2, "Minocycline", "I1", "C2"),
                  self.r(3, "minocycline", "I1", "C3"),          # 3rd minocycline: capped
                  self.r(4, "Doxycycline", "I1", "C1"),          # 2nd of pair I1xC1: allowed
                  self.r(5, "Tetracycline", "I1", "C1"),         # 3rd of pair: capped
                  self.r(6, "Metformin", "I2", "C4")]
        got = [x["id"] for x in pick(ranked, 10, skip={"NCT6"})]
        self.assertEqual(got, ["NCT1", "NCT2", "NCT4"])

    def test_extend_counts_seed_and_scales_caps(self):
        seed = [self.r(1, "Minocycline", "I1", "C1"), self.r(2, "Minocycline", "I1", "C2")]
        ranked = seed + [self.r(3, "minocycline", "I1", "C3"),   # 3rd minocycline: ok at scale 2
                         self.r(4, "Minocycline", "I1", "C4"),   # 4th: ok at scale 2
                         self.r(5, "Minocycline", "I1", "C5")]   # 5th: capped even at scale 2
        skip = {"NCT1", "NCT2"}
        self.assertEqual([x["id"] for x in pick(ranked, 10, skip, seed=seed)], [])
        self.assertEqual([x["id"] for x in pick(ranked, 10, skip, seed=seed, scale=2)], ["NCT3", "NCT4"])


if __name__ == "__main__":
    unittest.main()
