import unittest

from tested.cards import FOUND, _sig, assemble, gates, surprise_sentence

FS = {
    "nct": "NCT02063698",
    "title": "Auranofin in Decreasing Pain in Patients With Paclitaxel-Induced Pain Syndrome",
    "surprise": 100,
    "pair": {"intervention": "Auranofin", "condition": "Pain",
             "intervention_category": "Antirheumatic Agents",
             "condition_category": "Neurologic Manifestations",
             "pair_trials": 3, "condition_category_trials": 3676, "intervention_category_trials": 900},
    "conditions": ["Pain"],
    "tested": [{"type": "DRUG", "name": "auranofin", "description": "Given PO"}],
    "comparators": [{"type": "PLACEBO_COMPARATOR", "label": "Arm II (placebo)"}],
    "design": {"randomized": True, "masking": "DOUBLE", "phases": ["PHASE2"],
               "participants": 30, "completed": "2016-11-11"},
    "label": "Single study, no effect found",
    "links": {"registry": "https://clinicaltrials.gov/study/NCT02063698", "pubmed": []},
}
RECORD = ("randomized pilot clinical trial ... auranofin ... placebo ... paclitaxel-induced pain "
          "syndrome ... one week after paclitaxel ... 28 days")
GOOD = {
    "nct": "NCT02063698",
    "headline": "A rheumatoid arthritis pill tested for chemo-related aches",
    "why": "Researchers wanted to know if auranofin, an old arthritis drug, could ease the "
           "aches some people get after the chemotherapy drug paclitaxel.",
    "who": "People with cancer who had pain after earlier paclitaxel doses.",
    "how": "Participants were randomized to auranofin pills or a placebo, given around their "
           "next paclitaxel infusions.",
    "measured": "how many people reported the paclitaxel pain syndrome in the week after chemo",
    "question": "Can auranofin stop the aching pain that some people get after paclitaxel chemotherapy?",
}


def planted(**changes):
    return {**GOOD, **changes}


class Gates(unittest.TestCase):
    def test_good_card_passes(self):
        self.assertEqual(gates(GOOD, FS, RECORD), [])

    def assertFails(self, card, prefix):
        fails = gates(card, FS, RECORD)
        self.assertTrue(any(f.startswith(prefix) for f in fails), f"{prefix} not in {fails}")

    # One test per planted error type (BRD: launch bar is every type caught).
    def test_missing_field(self):
        self.assertFails(planted(how=""), "G1")

    def test_too_long(self):
        self.assertFails(planted(headline="x " * 60), "G1")

    def test_changed_number(self):
        self.assertFails(planted(who="People with cancer; 45 took part."), "G2")

    def test_number_in_record_ok(self):
        self.assertEqual(gates(planted(who="People with cancer, followed for 28 days."), FS, RECORD), [])

    def test_wrong_intervention(self):
        self.assertFails(planted(headline="A heart pill tested for aches",
                                 why="Researchers tested a new pill for chemo aches.",
                                 how="Pills or placebo were given around chemotherapy.",
                                 question="Can a new pill stop chemo aches?"), "G3 tested")

    def test_wrong_condition(self):
        self.assertFails(planted(headline="An arthritis drug tested for hair loss",
                                 why="Researchers tested auranofin for chemo hair loss.",
                                 who="People having chemotherapy.",
                                 measured="how much hair people lost",
                                 question="Can auranofin stop chemo hair loss?"), "G3 condition")

    def test_unsupported_design_word(self):
        fs = {**FS, "design": {**FS["design"], "masking": "NONE"}}
        fails = gates(planted(how="A double-blind comparison of auranofin and placebo."), fs, RECORD)
        self.assertTrue(any("blind" in f for f in fails), fails)

    def test_sham_not_in_record(self):
        self.assertFails(planted(how="Auranofin was compared with a sham pill."), "G3 design")

    def test_banned_word(self):
        self.assertFails(planted(headline="An arthritis drug that works for chemo pain"), "G4")

    def test_dose(self):
        self.assertFails(planted(how="People took auranofin 6 mg a day or a placebo."), "G4 dose")

    def test_result_in_written_text(self):
        self.assertFails(planted(why="Auranofin reduced pain after paclitaxel."), "G5")

    def test_flipped_direction_phrase(self):
        self.assertFails(planted(measured="pain, which was no different between groups"), "G5")

    def test_floor(self):
        fs = {**FS, "design": {**FS["design"], "participants": 12}}
        self.assertFails(GOOD, "G1") if False else self.assertTrue(
            any(f.startswith("G6") for f in gates(GOOD, fs, RECORD)))

    def test_sensitive(self):
        self.assertFails(planted(who="Children with cancer who had pain after paclitaxel."), "G7")


class NewFields(unittest.TestCase):
    def test_question_must_be_a_question(self):
        self.assertTrue(any(f.startswith("G1 question") for f in
                            gates(planted(question="Auranofin for paclitaxel aches."), FS, RECORD)))

    def test_question_may_ask_about_lowering_but_not_report(self):
        self.assertEqual(gates(planted(question="Does auranofin lower paclitaxel pain?"), FS, RECORD), [])
        fails = gates(planted(question="Auranofin was found to ease pain?"), FS, RECORD)
        self.assertTrue(any(f.startswith("G5") and "question" in f for f in fails), fails)

    def test_direction_only_on_effect_cards(self):
        fails = gates(planted(direction="Pain fell more with auranofin."), FS, RECORD)
        self.assertTrue(any(f.startswith("G9") for f in fails), fails)
        fs = {**FS, "label": "Single study, effect reported"}
        self.assertEqual(gates(planted(direction="Pain fell more with auranofin."), fs, RECORD), [])
        fails = gates(planted(direction="Pain fell more with auranofin (99 against 12)."), fs, RECORD)
        self.assertTrue(any(f.startswith("G9 number") for f in fails), fails)
        fails = gates(planted(direction="Auranofin is effective."), fs, RECORD)
        self.assertTrue(any(f.startswith("G9 banned") for f in fails), fails)


class Words(unittest.TestCase):
    def test_plural_stop_words_and_short_names(self):
        self.assertEqual(_sig("Dry Eye Syndromes"), set())        # plural of a stop word is dropped
        self.assertEqual(_sig("Dry Eye Syndromes", short=True), {"dry", "eye"})
        self.assertEqual(_sig("HIV and the eye"), {"hiv"})       # 3-letter words only as acronyms


class Assemble(unittest.TestCase):
    def test_found_comes_from_label(self):
        c = assemble(GOOD, FS, "2026-12-10")
        self.assertEqual(c["found"], FOUND["Single study, no effect found"].format(m=GOOD["measured"]))
        self.assertEqual(c["facts"]["participants"], 30)
        self.assertEqual(c["facts"]["year"], "2016")

    def test_surprise_sentence(self):
        self.assertEqual(surprise_sentence(FS), "Of 3,676 trials in the registry on neurologic "
                         "manifestations, only 3 tested antirheumatic agents.")


if __name__ == "__main__":
    unittest.main()


class Upcoming(unittest.TestCase):
    def test_found_sentence(self):
        from tested.cards import month_year, upcoming_found
        self.assertEqual(month_year("2027-04-30"), "April 2027")
        self.assertEqual(month_year("2027"), "2027")
        s = upcoming_found({"status": "RECRUITING", "expected_end": "2027-04"}, "2026-12-10")
        self.assertIn("recruiting and expects to finish collecting its main results around April 2027", s)
        late = upcoming_found({"status": "RECRUITING", "expected_end": "2026-10"}, "2026-12-10")
        self.assertIn("but the registry still lists it as recruiting", late)
        self.assertIn("no expected finish date", upcoming_found({"status": "RECRUITING"}, "2026-12-10"))
