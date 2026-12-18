import unittest

from tested.spike import (_not_tested_names, condition_categories,
                          intervention_categories, label_for, parse_p)


class ParseP(unittest.TestCase):
    def test_forms(self):
        self.assertEqual(parse_p("<0.001"), 0.001)
        self.assertEqual(parse_p("0.03"), 0.03)
        self.assertEqual(parse_p("=0.04"), 0.04)
        self.assertEqual(parse_p("0,05"), 0.05)
        self.assertEqual(parse_p(".2"), 0.2)

    def test_unreadable(self):
        self.assertIsNone(parse_p(None))
        self.assertIsNone(parse_p(""))
        self.assertIsNone(parse_p("NA"))
        self.assertIsNone(parse_p("12"))  # not a probability


class Labels(unittest.TestCase):
    base = {"analysis": True, "p": 0.01, "noninf": False, "estimate": True, "n_primary": 1}

    def test_significant(self):
        self.assertEqual(label_for(self.base), "Single study, effect reported")

    def test_not_significant(self):
        self.assertEqual(label_for({**self.base, "p": 0.2}), "Single study, no effect found")

    def test_no_analysis_is_unclear_not_no_effect(self):
        self.assertEqual(label_for({**self.base, "analysis": False, "p": None}), "Unclear")

    def test_noninferiority_is_unclear(self):
        self.assertEqual(label_for({**self.base, "noninf": True}), "Unclear")

    def test_missing_is_unclear(self):
        self.assertEqual(label_for(None), "Unclear")


class Categories(unittest.TestCase):
    trees = {"descriptors": {
        "D1": {"label": "Pain", "trees": ["C10.597.617", "C23.888.592.612"]},
        "D2": {"label": "Resistance Training", "trees": ["E02.779.483.500", "G11.427.410.698"]},
        "A1": {"label": "Exercise Therapy", "trees": ["E02.779.483"]},
        "D3": {"label": "Carboplatin", "trees": ["D01.210.375"]},
        "PA": {"label": "Antineoplastic Agents", "trees": ["D27.505.954.248"]},
        "PX": {"label": "Cross-Linking Reagents", "trees": ["D27.720.470.410.210"]},
        "S1": {"label": "Nausea", "trees": ["C23.888.821.712"]},
    }, "by_tree": {}, "pharm_actions": {"D3": ["PA", "PX"]}}

    def test_condition_prefers_disease_tree(self):
        self.assertEqual(condition_categories(["D1"], self.trees, 2), {"C10.597"})

    def test_condition_symptom_only_kept(self):
        self.assertEqual(condition_categories(["S1"], self.trees, 2), {"C23.888"})

    def test_drug_grouped_by_therapeutic_use(self):
        self.assertEqual(intervention_categories(["D3"], self.trees, 2), {"D27.505.954.248"})

    def test_non_drug_uses_own_tree(self):
        self.assertEqual(intervention_categories(["D2"], self.trees, 2), {"E02.779", "G11.427"})

    def test_supplementary_falls_back_to_deepest_ancestor(self):
        self.assertEqual(intervention_categories(["C000123"], self.trees, 3, ["A1", "D2"]),
                         {"E02.779.483", "G11.427.410"})


class NotTested(unittest.TestCase):
    def test_background_and_control_only(self):
        arms = {
            "armGroups": [
                {"type": "EXPERIMENTAL", "interventionNames": ["Drug: Carboplatin", "Dietary Supplement: Vitamin B6"]},
                {"type": "PLACEBO_COMPARATOR", "interventionNames": ["Drug: Carboplatin", "Other: Placebo pill"]},
            ],
            "interventions": [
                {"name": "Carboplatin", "otherNames": ["Paraplatin"]},
                {"name": "Vitamin B6"},
                {"name": "Placebo pill"},
            ],
        }
        self.assertEqual(sorted(_not_tested_names(arms)), ["carboplatin", "paraplatin", "placebo pill"])

    def test_single_arm_keeps_everything(self):
        self.assertEqual(_not_tested_names({"armGroups": [{"interventionNames": ["Drug: X"]}],
                                            "interventions": [{"name": "X"}]}), [])


if __name__ == "__main__":
    unittest.main()
