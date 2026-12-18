# The Untold Clinical Trials — Data spike report

Dec 10, 2026 · Milestone 1 · Snapshot of ClinicalTrials.gov taken 2026-12-10

Code: `pipeline/` (`tested/ingest.py`, `tested/mesh.py`, `tested/spike.py`). Full numbers: `pipeline/data/spike/2026-12-10/spike.json`.

## Summary

The data is big enough. The surprise score works in principle, but **not yet in practice**: about half of today's top 50 pairings are noise, because the registry's MeSH terms are attached to the whole trial rather than to the thing being tested. Fixing that needs a step the BRD doesn't have yet: map each tested intervention to MeSH ourselves. Separately, **73% of trials would be labelled "Unclear"** under the BRD's rules, so the evidence labels need a second source before launch.

## The numbers

| | Trials |
| --- | --- |
| Interventional trials in the registry (used for counting) | 469,825 |
| Eligible: completed, with posted results or a `RESULT` paper | 79,863 |
| … of which have posted results | 63,455 |
| … of which have a linked paper only | 16,408 |
| Removed by the sensitive-topic exclusion (children, pregnancy, self-harm, eating disorders) | 14,969 |
| **Clear the seriousness floor** (randomized or controlled, actual enrolment ≥ 30) | **37,883** |
| Get a surprise score with registry MeSH as it is today | 17,023 (45%) |

**Size target:** roughly 35,000 cards is realistic once interventions are mapped properly. Today's MeSH coverage limits it to about 17,000.

## MeSH coverage (BRD open question 2)

Condition MeSH is good: 84% of the 37,883 trials have it. Intervention MeSH is weak, and weakest exactly where the BRD expects the best stories:

| Intervention type | Trials | Have a usable intervention MeSH term |
| --- | --- | --- |
| Drug | 21,857 | 66% |
| Other | 6,392 | 45% |
| Behavioural | 5,329 | **32%** |
| Device | 4,893 | **22%** |
| Procedure | 2,248 | 42% |
| Dietary supplement | 867 | 56% |

"Usable" means the term remains after dropping placebos, standard of care, and anything given in every arm or only in control arms.

**Answer:** no, it doesn't hold up for behavioural and "other" interventions. A fallback is required, not optional.

## Evidence labels (BRD open question 3)

*Corrected Dec 13, 2026: the first run counted the registry's legacy value "superiority or other" as non-inferiority, which wrongly made 1,095 trials Unclear.*

| Label, single-study rules only | Trials | Share |
| --- | --- | --- |
| Single study, effect reported | 5,371 | 14% |
| Single study, no effect found | 5,462 | 14% |
| Unclear | 27,050 | **71%** |

- Only 13,875 trials (37%) posted a statistical analysis for their first primary outcome. The rest posted numbers without a p-value, or no results at all (7,472 are paper-only).
- 9,449 trials have at least one independent trial (different sponsor) of the exact same intervention–condition pair. So "Repeated" and "Mixed" labels are possible for about a quarter of cards.

**Answer:** the structured results alone can't carry the labels. This is the BRD's own risk row ("Most trials end up Unclear") being triggered.

## The surprise score: what the top 50 look like

Rarity is computed over all 469,825 trials, at MeSH level 3, with add-k smoothing (k = 1) and a minimum of 20 trials per category. Three fixes were needed during the spike just to get this far:

1. **Background and control treatments removed.** Without this, the top was all chemotherapy drugs, because supportive-care trials list the chemo that every arm receives.
2. **Drugs grouped by what they do** (MeSH pharmacological action), not by chemical family. Before this, categories like "Alkaloids" and "Hydrocarbons" topped the list.
3. **Drugs judged on their least surprising use.** Curcumin is both an anti-inflammatory and an "antineoplastic"; it shouldn't count as a cancer drug tested for heart disease.

What's left is mixed. **Real finds** from the current top 50:

- Oxybutynin, a bladder drug, tested for hot flashes in people with breast cancer
- Minocycline, an antibiotic, tested for chemo-related depression and anxiety
- Clarithromycin, an antibiotic, tested for hypersomnia
- Metformin, a diabetes drug, tested in people with tuberculosis
- A typhoid vaccine used to test the response to immune stress in breast cancer patients
- Citalopram, an antidepressant, tested for irritable bowel syndrome
- Intravenous immunoglobulin tested for mild cognitive impairment
- Mindfulness-based music therapy for patients with leukaemia

**Noise,** with the cause of each:

| Example | Cause |
| --- | --- |
| "Isotonic Solutions × Leukaemia", "Sodium Chloride × Lymphoma" | Saline used as a diluent or placebo, but not named as such |
| A spinal-manipulation trial scored as "Antineoplastic Agents" | Trial-level MeSH: the drug term belongs to another part of the trial |
| A schizophrenia trial scored on "metabolic syndrome" | Comorbid conditions are listed alongside the main one |
| Paclitaxel-coated balloons and stents for artery disease | A device carrying a drug is scored as the drug |
| "Research Design", "Flavoring Agents" categories | MeSH terms that aren't interventions at all |

The automated sanity checks from the BRD pass: 24 condition categories in the top 50 (the bar is 10), and no pair below the minimum counts. **That shows the checks are too weak:** they pass a list that is half noise. Two more automated checks are needed:

- **Title check:** the scored intervention must be named in the trial's title or the tested arm's description.
- **Non-intervention terms:** a list of MeSH terms that never count as interventions.

## Recommendations (changes to the BRD)

1. **Add a per-intervention mapping step to P2.** For each intervention in a tested arm, map its name, type and description to MeSH descriptors ourselves, instead of using the trial-level list. Fully automated:
   - an embedding model finds the 10 nearest MeSH descriptors
   - an LLM picks from those 10 only, so it can't invent an ID
   - code checks that the picked ID exists

   This fixes the mislinked terms, the background drugs and the 32% behavioural coverage in one go.
2. **Score on the primary condition only:** the first-listed condition, or the one named in the primary outcome. Comorbidities don't count.
3. **Devices stay devices.** When an intervention's type is DEVICE, use device categories even if MeSH links a drug.
4. **Add a "not an intervention" list** (saline, vehicles, research design, flavourings and similar), and the title-match check, to the automated top-50 checks.
5. **Use MeSH level 3** for conditions and non-drug interventions, and therapeutic use for drugs. Level 3 gives more varied conditions (24 vs 20 in the top 50).
6. **Labels: add abstract extraction for trials without a posted analysis.** An LLM pulls the primary-outcome p-value or confidence interval from the linked abstract, and it is accepted only if the number appears word for word in the abstract (same rule as G2). This can reach the 7,472 paper-only trials and some of the rest. Even so, expect "Unclear" to stay common; the site design should treat it as normal, not as a failure.

## Not done in this spike, and why

| Item | Blocked on |
| --- | --- |
| Semantic distance (the second part of the score) | Choosing an embedding model (local, or an API key) |
| Cost per card from 100 sample cards (P6, G3) | Choosing the writer and judge models, plus API keys |
| Search index size and file count | Needs cards first; cheap to do after milestone 3 |

## Reproduce

```bash
cd pipeline
python3 -m tested.ingest registry --snapshot 2026-12-10
python3 -m tested.ingest results  --snapshot 2026-12-10
python3 -m tested.mesh
python3 -m tested.spike --snapshot 2026-12-10
```
