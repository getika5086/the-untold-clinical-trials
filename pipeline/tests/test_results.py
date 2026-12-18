import unittest

from tested.results import _pick_class, p_words, primary_numbers, safety, summary_excerpt, unclear_reason


def rec(classes, analyses=None, ptype="MEAN", unit="score"):
    return {"hasResults": True, "resultsSection": {"outcomeMeasuresModule": {"outcomeMeasures": [{
        "type": "PRIMARY", "title": "Pain", "paramType": ptype, "unitOfMeasure": unit,
        "groups": [{"id": "A", "title": "Drug 50 mg"}, {"id": "B", "title": "Placebo"}],
        "denoms": [{"counts": [{"groupId": "A", "value": "14"}, {"groupId": "B", "value": "13"}]}],
        "classes": classes, "analyses": analyses or []}]}}}


def cls(title, a, b, cat=""):
    return {"title": title, "categories": [{"title": cat, "measurements": [
        {"groupId": "A", "value": a}, {"groupId": "B", "value": b}]}]}


class Results(unittest.TestCase):
    def test_numbers_per_group_with_doses_stripped(self):
        pr = primary_numbers(rec([cls("", "10", "9")], ptype="COUNT_OF_PARTICIPANTS", unit="Participants"))
        self.assertTrue(pr["count"])
        self.assertEqual([(r["group"], r["value"], r["n"]) for r in pr["rows"]], [("Drug", 10, 14), ("Placebo", 9, 13)])

    def test_time_series_shows_last_point_not_baseline(self):
        pr = primary_numbers(rec([cls("Baseline", "8.6", "8.9"), cls("Week 4", "5.1", "4.8"), cls("Week 10", "4.6", "4.7")]))
        self.assertEqual(pr["part"], "Week 10")
        self.assertEqual(pr["parts"], 3)

    def test_part_named_by_the_test_wins(self):
        c = [cls("Day 2", "1", "2"), cls("Day 8", "3", "4")]
        self.assertEqual(_pick_class(c, "Day 2")["title"], "Day 2")

    def test_p_words(self):
        self.assertIn("unlikely", p_words("0.03"))
        self.assertIn("chance", p_words("0.41"))
        self.assertIn("p <0.001", p_words("<0.001"))
        self.assertEqual(p_words(None), "")

    def test_unclear_reasons(self):
        self.assertEqual(unclear_reason({"hasResults": False}), "no_results")
        self.assertEqual(unclear_reason(rec([cls("", "1", "2")])), "no_test")
        self.assertEqual(unclear_reason(rec([cls("", "1", "2")], [{"nonInferiorityType": "NON_INFERIORITY"}])), "noninferiority")
        self.assertEqual(unclear_reason(rec([cls("", "1", "2")], [{"pValue": "NA"}])), "no_p")

    def test_summary_is_short_and_dose_free(self):
        long = "Patients take drug X 50 mg daily. " * 40
        out = summary_excerpt({"protocolSection": {"descriptionModule": {"briefSummary": long}}})
        self.assertLessEqual(len(out), 520)
        self.assertNotIn("mg", out)

    def test_percentages_kept_as_words(self):
        out = summary_excerpt({"protocolSection": {"descriptionModule": {"briefSummary": "More than 60% of veterans drink."}}})
        self.assertEqual(out, "More than 60 percent of veterans drink.")

    def test_safety_joins_flow_and_events(self):
        r = {"resultsSection": {
            "participantFlowModule": {"groups": [{"id": "F1", "title": "Placebo"}], "periods": [{"milestones": [
                {"type": "STARTED", "achievements": [{"groupId": "F1", "numSubjects": "15"}]},
                {"type": "COMPLETED", "achievements": [{"groupId": "F1", "numSubjects": "13"}]}]}]},
            "adverseEventsModule": {"eventGroups": [{"title": "Placebo", "seriousNumAffected": 5, "seriousNumAtRisk": 15}]}}}
        self.assertEqual(safety(r), [{"group": "Placebo", "serious": 5, "at_risk": 15, "started": 15, "finished": 13}])


if __name__ == "__main__":
    unittest.main()


class SummaryLabels(unittest.TestCase):
    def test_labels_and_bullets_removed(self):
        from tested.results import summary_excerpt
        rec = {"protocolSection": {"descriptionModule": {"briefSummary":
               "Background: \\- Some women have pain. RATIONALE: Drugs may help. * Point one."}}}
        self.assertEqual(summary_excerpt(rec), "Some women have pain. Drugs may help. Point one.")

