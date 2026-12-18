"""Milestone 1: the data spike.

Answers the BRD's open questions with real numbers from a snapshot:
eligible count, count after the seriousness floor, MeSH coverage by
intervention type, posted-analysis coverage (how many labels can be
computed), paper-only share, and a prototype rarity (smoothed PMI) score with
its top 50 at two MeSH levels.

Usage: python -m tested.spike [--snapshot DATE]
Writes data/spike/<DATE>/spike.json and prints a summary.
"""

from __future__ import annotations

import argparse
import collections
import json
import math
import re
from pathlib import Path

from . import mesh as meshmod
from .ingest import DATA, iter_studies, latest_snapshot

FLOOR_N = 30            # actual enrolment needed (BRD: "around 30")
MIN_CAT = 20            # trials a category needs before its pairs are scored
K = 1.0                 # add-k smoothing on the joint count
LEVELS = (2, 3)         # MeSH tree depths to compare

COMPARATOR_ARMS = {"PLACEBO_COMPARATOR", "SHAM_COMPARATOR", "ACTIVE_COMPARATOR",
                   "NO_INTERVENTION"}
# Intervention MeSH terms that describe the control, not the thing tested.
COMPARATOR_MESH = {"Placebos", "Standard of Care", "Pharmaceutical Vehicles"}
SENSITIVE = {"Suicide", "Suicide, Attempted", "Suicidal Ideation", "Self-Injurious Behavior",
             "Feeding and Eating Disorders", "Anorexia Nervosa", "Bulimia Nervosa",
             "Pregnancy Complications", "Pregnancy", "Obstetric Labor Complications",
             "Puerperal Disorders"}
# Trees a category may come from.
COND_TREES = ("C", "F03")
INTV_TREES = ("D", "E", "F04", "G", "J", "N02")


def parse_p(s: str | None) -> float | None:
    """'<0.001' -> 0.001, '0.03' -> 0.03, '=0.04' -> 0.04; None if unreadable."""
    if not s:
        return None
    m = re.search(r"(\d*\.?\d+(?:[eE]-?\d+)?)", s.replace(",", "."))
    if not m:
        return None
    try:
        v = float(m.group(1))
    except ValueError:
        return None
    return v if 0 <= v <= 1 else None


def _not_tested_names(arms: dict) -> list[str]:
    """Intervention names (and other names) that are NOT what the trial tests:
    given in every arm (background therapy) or only in control arms."""
    groups = arms.get("armGroups", [])
    if len(groups) < 2:
        return []
    def arm_names(g):
        return {n.split(":", 1)[-1].strip().lower() for n in g.get("interventionNames", [])}
    per_arm = [arm_names(g) for g in groups]
    background = set.intersection(*per_arm) if per_arm else set()
    tested_arms = [n for g, n in zip(groups, per_arm) if g.get("type") not in COMPARATOR_ARMS]
    in_tested = set().union(*tested_arms) if tested_arms else set()
    control_only = set().union(*per_arm) - in_tested
    excluded = background | control_only
    out = []
    for i in arms.get("interventions", []):
        if i.get("name", "").strip().lower() in excluded:
            out.append(i["name"].lower())
            out.extend(o.lower() for o in i.get("otherNames", []))
    return out


def _names_mention(term: str, names: list[str]) -> bool:
    t = term.lower()
    return any(t in n for n in names)


def compact(s: dict) -> dict:
    """Keep only what the spike needs from one registry record."""
    ps, ds = s.get("protocolSection", {}), s.get("derivedSection", {})
    design = ps.get("designModule", {})
    arms = ps.get("armsInterventionsModule", {})
    refs = ps.get("referencesModule", {}).get("references", [])
    enr = design.get("enrollmentInfo", {})
    cb, ib = ds.get("conditionBrowseModule", {}), ds.get("interventionBrowseModule", {})
    return {
        "id": ps["identificationModule"]["nctId"],
        "title": ps["identificationModule"].get("briefTitle", ""),
        "status": ps.get("statusModule", {}).get("overallStatus"),
        "has_results": bool(s.get("hasResults")),
        "result_pmids": [r["pmid"] for r in refs if r.get("type") == "RESULT" and r.get("pmid")],
        "randomized": design.get("designInfo", {}).get("allocation") == "RANDOMIZED",
        "comparator_arm": any(a.get("type") in COMPARATOR_ARMS for a in arms.get("armGroups", [])),
        "enrol": enr.get("count") or 0,
        "enrol_actual": enr.get("type") == "ACTUAL",
        "child": "CHILD" in ps.get("eligibilityModule", {}).get("stdAges", []),
        "sponsor": ps.get("sponsorCollaboratorsModule", {}).get("leadSponsor", {}).get("name"),
        "itypes": sorted({i.get("type", "?") for i in arms.get("interventions", [])}),
        "cond": [(m["id"], m["term"]) for m in cb.get("meshes", [])],
        "cond_anc": [a["term"] for a in cb.get("ancestors", [])],
        "intv": [(m["id"], m["term"]) for m in ib.get("meshes", [])
                 if m["term"] not in COMPARATOR_MESH
                 and not _names_mention(m["term"], _not_tested_names(arms))],
        "intv_anc": [a["id"] for a in ib.get("ancestors", [])],
    }


THERAPEUTIC = "D27.505.954"      # Pharmacologic Actions > Therapeutic Uses
SYMPTOMS = "C23"                  # Pathological Conditions, Signs and Symptoms


def _cut(tn: str, level: int) -> str:
    return ".".join(tn.split(".")[:level])


def _drug_uses(did: str, trees: dict) -> list[str]:
    """Tree numbers of a drug's pharmacological actions, therapeutic uses first."""
    desc = trees["descriptors"]
    pas = [tn for pa in trees.get("pharm_actions", {}).get(did, [])
           for tn in desc.get(pa, {}).get("trees", [])]
    ther = [tn for tn in pas if tn.startswith(THERAPEUTIC)]
    return ther or pas


def condition_categories(ids, trees, level):
    """Conditions cut at `level`; symptom-tree placements (C23) are used only
    when a term has no disease-tree placement, so Pain groups with nervous
    system disorders rather than a catch-all "Signs and Symptoms"."""
    out = set()
    desc = trees["descriptors"]
    for did in ids:
        tns = [tn for tn in desc.get(did, {}).get("trees", []) if tn.startswith(COND_TREES)]
        main = [tn for tn in tns if not tn.startswith(SYMPTOMS)]
        out.update(_cut(tn, level) for tn in (main or tns))
    return out


def intervention_categories(ids, trees, level, anc_fallback=()):
    """Drugs (anything with a pharmacological action) group by what they do,
    cut two levels deeper because D27 starts two levels down. Everything else
    uses its own tree placement. Supplementary concepts with no action fall
    back to their deepest tree-numbered ancestors."""
    out = set()
    desc = trees["descriptors"]
    for did in ids:
        uses = _drug_uses(did, trees)
        if uses:
            out.update(_cut(tn, level + 2) for tn in uses)
            continue
        for tn in desc.get(did, {}).get("trees", []):
            if tn.startswith(INTV_TREES):
                out.add(_cut(tn, level))
    if not out and anc_fallback:
        cands = [(tn.count("."), tn) for a in anc_fallback
                 for tn in desc.get(a, {}).get("trees", []) if tn.startswith(INTV_TREES)]
        if cands:
            deepest = max(c[0] for c in cands)
            out = {_cut(tn, level) for d, tn in cands if d == deepest}
    return out


def is_noninferiority(t: str | None) -> bool:
    """NON_INFERIORITY, EQUIVALENCE and their _OR_ / _LEGACY variants. Superiority,
    SUPERIORITY_OR_OTHER(_LEGACY), OTHER and missing are not."""
    t = (t or "").upper()
    return "INFERIORITY" in t or "EQUIVALENCE" in t


def outcome_summary(date: str) -> dict:
    """NCT ID -> what the first primary outcome's posted analysis says."""
    out = {}
    for s in iter_studies(date, "results"):
        nct = s["protocolSection"]["identificationModule"]["nctId"]
        oms = s.get("resultsSection", {}).get("outcomeMeasuresModule", {}).get("outcomeMeasures", [])
        prim = [o for o in oms if o.get("type") == "PRIMARY"]
        r = {"n_primary": len(prim), "analysis": False, "p": None, "noninf": False,
             "estimate": False}
        if prim:
            an = prim[0].get("analyses", [])
            if an:
                a = an[0]
                r["analysis"] = True
                r["p"] = parse_p(a.get("pValue"))
                r["noninf"] = is_noninferiority(a.get("nonInferiorityType"))
                r["estimate"] = a.get("paramValue") is not None
        out[nct] = r
    return out


def label_for(o: dict | None) -> str:
    if o is None or not o["analysis"] or o["p"] is None or o["noninf"]:
        return "Unclear"
    return "Single study, effect reported" if o["p"] < 0.05 else "Single study, no effect found"


def pct_share(a, b):
    return round(100 * a / b, 1) if b else 0.0


def run(date: str) -> dict:
    trees = meshmod.load()
    labels = {k: v["label"] for k, v in trees["descriptors"].items()}
    cat_label = lambda c: labels.get(trees["by_tree"].get(c, ""), c)

    recs = [compact(s) for s in iter_studies(date, "registry")]
    total = len(recs)
    outcomes = outcome_summary(date)

    for r in recs:
        r["eligible"] = r["status"] == "COMPLETED" and (r["has_results"] or bool(r["result_pmids"]))
        r["sensitive"] = r["child"] or any(t in SENSITIVE for t in
                                           [t for _, t in r["cond"]] + r["cond_anc"])
        r["floor"] = (r["randomized"] or r["comparator_arm"]) and r["enrol_actual"] and r["enrol"] >= FLOOR_N
        r["has_cond_mesh"] = bool(r["cond"])
        r["has_intv_mesh"] = bool(r["intv"])

    elig = [r for r in recs if r["eligible"]]
    elig_ok = [r for r in elig if not r["sensitive"]]
    scored_pool = [r for r in elig_ok if r["floor"]]

    # Coverage by intervention type (eligible, non-sensitive, above floor).
    by_type = collections.defaultdict(lambda: [0, 0, 0])
    for r in scored_pool:
        for t in r["itypes"] or ["?"]:
            by_type[t][0] += 1
            by_type[t][1] += r["has_intv_mesh"]
            by_type[t][2] += r["has_cond_mesh"]

    # Labels for the scored pool.
    label_counts = collections.Counter()
    for r in scored_pool:
        r["label"] = label_for(outcomes.get(r["id"])) if r["has_results"] else "Unclear"
        label_counts[r["label"]] += 1
    paper_only = sum(1 for r in scored_pool if not r["has_results"])
    with_analysis = sum(1 for r in scored_pool if outcomes.get(r["id"], {}).get("analysis"))

    # Repetition potential at the finest descriptor level.
    fine = collections.defaultdict(list)
    for r in scored_pool:
        for i, _ in r["intv"]:
            for c, _ in r["cond"]:
                fine[(i, c)].append(r)
    repeat_candidates = 0
    for r in scored_pool:
        partners = {p["id"] for i, _ in r["intv"] for c, _ in r["cond"] for p in fine[(i, c)]
                    if p["id"] != r["id"] and p["sponsor"] != r["sponsor"]}
        repeat_candidates += bool(partners)

    # Rarity (smoothed PMI) at each level, counted over the whole registry.
    levels = {}
    for L in LEVELS:
        n_i, n_c, n_ic = collections.Counter(), collections.Counter(), collections.Counter()
        groups_of = {}
        N = 0
        fallback_used = 0
        for r in recs:
            # Categories per descriptor, so a drug with several uses can be
            # scored on its least surprising one (see below).
            cg = [g for g in (condition_categories([c], trees, L) for c, _ in r["cond"]) if g]
            ig = [g for g in (intervention_categories([i], trees, L) for i, _ in r["intv"]) if g]
            if not ig:
                fb = intervention_categories([], trees, L, r["intv_anc"])
                if fb:
                    ig = [fb]
                    fallback_used += 1
            if not cg or not ig:
                continue
            cc, ic = set().union(*cg), set().union(*ig)
            N += 1
            n_c.update(cc)
            n_i.update(ic)
            n_ic.update({(i, c) for i in ic for c in cc})
            groups_of[r["id"]] = (ig, cg)

        def rarity(i, c):
            pmi = math.log(((n_ic[(i, c)] + K) * N) / ((n_i[i] + K) * (n_c[c] + K)))
            return -pmi

        def descriptor_pair_score(icats, ccats):
            """A pair is only as surprising as its least surprising reading: a drug
            that is both an anti-inflammatory and an antineoplastic is judged on
            whichever of those is more usual for the condition."""
            worst = None
            for i in icats:
                for c in ccats:
                    if n_i[i] < MIN_CAT or n_c[c] < MIN_CAT:
                        continue
                    s_ = rarity(i, c)
                    if worst is None or s_ < worst[0]:
                        worst = (s_, i, c)
            return worst

        trial_scores = []
        for r in scored_pool:
            if r["id"] not in groups_of:
                continue
            ig, cg = groups_of[r["id"]]
            best = None
            for icats in ig:
                for ccats in cg:
                    sc = descriptor_pair_score(icats, ccats)
                    if sc and (best is None or sc[0] > best[0]):
                        best = sc
            if best:
                trial_scores.append((best[0], r, best[1], best[2]))
        trial_scores.sort(key=lambda t: -t[0])
        # Percentile -> 0-100 surprise (rarity only; semantic distance not in the spike).
        n = len(trial_scores)
        for rank, t in enumerate(trial_scores):
            t[1].setdefault("surprise", {})[L] = round(100 * (1 - rank / max(n - 1, 1)))

        top_trials = [{
            "nct": r["id"], "title": r["title"], "rarity": round(s, 2),
            "intervention_cat": cat_label(i), "condition_cat": cat_label(c),
            "pair_trials": n_ic[(i, c)], "intv_cat_trials": n_i[i], "cond_cat_trials": n_c[c],
            "label": r["label"], "itypes": r["itypes"], "enrol": r["enrol"],
        } for s, r, i, c in trial_scores[:50]]

        seen, top_pairs = set(), []
        for s, r, i, c in trial_scores:
            if (i, c) in seen:
                continue
            seen.add((i, c))
            top_pairs.append({"intervention_cat": cat_label(i), "condition_cat": cat_label(c),
                              "rarity": round(s, 2), "pair_trials": n_ic[(i, c)],
                              "example": r["id"], "example_title": r["title"]})
            if len(top_pairs) == 50:
                break

        cond_cats_top = {t["condition_cat"] for t in top_trials}
        levels[L] = {
            "trials_with_pairs": N, "intv_categories": len(n_i), "cond_categories": len(n_c),
            "scored_trials": n, "ancestor_fallback_trials": fallback_used,
            "checks": {
                "condition_categories_in_top50": len(cond_cats_top),
                "passes_min_10_condition_categories": len(cond_cats_top) >= 10,
            },
            "top_trials": top_trials, "top_pairs": top_pairs,
        }

    report = {
        "snapshot": date,
        "params": {"floor_n": FLOOR_N, "min_category_trials": MIN_CAT, "k": K},
        "registry_interventional": total,
        "eligible": len(elig),
        "eligible_with_posted_results": sum(r["has_results"] for r in elig),
        "eligible_paper_only": sum(not r["has_results"] for r in elig),
        "excluded_sensitive": len(elig) - len(elig_ok),
        "after_floor": len(scored_pool),
        "floor_breakdown": {
            "randomized_or_controlled": sum(r["randomized"] or r["comparator_arm"] for r in elig_ok),
            "actual_enrolment_ge_floor": sum(r["enrol_actual"] and r["enrol"] >= FLOOR_N for r in elig_ok),
        },
        "mesh_coverage_pct": {
            "condition": pct_share(sum(r["has_cond_mesh"] for r in scored_pool), len(scored_pool)),
            "intervention": pct_share(sum(r["has_intv_mesh"] for r in scored_pool), len(scored_pool)),
            "by_intervention_type": {t: {"trials": v[0], "intv_mesh_pct": pct_share(v[1], v[0]),
                                         "cond_mesh_pct": pct_share(v[2], v[0])}
                                     for t, v in sorted(by_type.items(), key=lambda x: -x[1][0])},
        },
        "labels": {
            "pool": len(scored_pool),
            "paper_only": paper_only,
            "with_posted_primary_analysis": with_analysis,
            "counts": dict(label_counts),
            "unclear_pct": pct_share(label_counts["Unclear"], len(scored_pool)),
            "trials_with_independent_same_pair_partner": repeat_candidates,
        },
        "levels": {str(k): v for k, v in levels.items()},
    }
    out = DATA / "spike" / date
    out.mkdir(parents=True, exist_ok=True)
    (out / "spike.json").write_text(json.dumps(report, indent=2))
    return report


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--snapshot", default=None)
    a = ap.parse_args()
    rep = run(a.snapshot or latest_snapshot())
    slim = {k: v for k, v in rep.items() if k != "levels"}
    print(json.dumps(slim, indent=2))
    for L, v in rep["levels"].items():
        print(f"\n== level {L}: {v['scored_trials']} scored; checks {v['checks']}")
        for t in v["top_pairs"][:15]:
            print(f"  {t['rarity']:5.2f}  {t['intervention_cat']}  x  {t['condition_cat']}  "
                  f"({t['pair_trials']} trials) e.g. {t['example_title'][:70]}")


if __name__ == "__main__":
    main()
