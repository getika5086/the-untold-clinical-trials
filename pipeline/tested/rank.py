"""P2/P3: rank trials by surprise, with the four noise filters from the BRD.

Differences from the spike (tested.spike):

1. Not-a-treatment list: diluents, saline, vehicles, research-design terms and
   pharmaceutic aids never count as the tested intervention.
2. Main condition only: a condition MeSH term counts only if it matches the
   trial's first listed condition.
3. Devices stay devices: a drug MeSH term that matches only a DEVICE
   intervention (a drug-coated stent) is dropped.
4. Tag must match the name: an intervention MeSH term counts only if it is
   named in a tested intervention's name, other names or description, because
   the registry attaches its tags to the whole trial.

The same filters apply when counting pairs across the registry and when
scoring, so the counts and the scores agree.

Usage: python -m tested.rank [--snapshot DATE]
Writes data/rank/<DATE>/ranked.json.gz (every scored trial, best first).
"""

from __future__ import annotations

import argparse
import collections
import gzip
import json
import math
import re

from . import mesh as meshmod
from .ingest import DATA, iter_studies, latest_snapshot
from .spike import (COMPARATOR_ARMS, COMPARATOR_MESH, FLOOR_N, K, MIN_CAT, SENSITIVE,
                    THERAPEUTIC, _not_tested_names, condition_categories,
                    intervention_categories, label_for, outcome_summary)

LEVEL = 3

# --- 1. Not a treatment -------------------------------------------------------
NOT_TREATMENT_MESH = {
    "Sodium Chloride", "Isotonic Solutions", "Saline Solution", "Saline Solution, Hypertonic",
    "Water", "Solvents", "Excipients", "Pharmaceutical Vehicles", "Placebos",
    "Research Design", "Flavoring Agents", "Pharmaceutical Solutions", "Glucose",
    "Dextrose", "Ringer's Lactate", "Ringer's Solution", "Rehydration Solutions",
    "Dimethyl Sulfoxide", "Polysorbates", "Mannitol", "Starch", "Lactose",
    "Cellulose", "Sucrose", "Ethanol", "Benzyl Alcohol",
    # Schedules and study-design terms filed as interventions.
    "Duration of Therapy", "Drug Administration Schedule", "Premedication",
    "Dose-Response Relationship, Drug", "Time Factors", "Drug Therapy, Combination",
    "Prescriptions", "Drug Prescriptions",
}
# Routine care around surgery or chemo: tested often, but never a surprise for
# the reader. A drug is dropped if ANY of its actions is in ROUTINE_ANY, or ALL
# of them are in ROUTINE_ALL (so melatonin, a sedative and antioxidant, stays).
ROUTINE_ANY = {"Anesthetics", "Adjuvants, Anesthesia", "Neuromuscular Blocking Agents",
               "Analgesics, Opioid", "Antiemetics"}
ROUTINE_ALL = {"Hypnotics and Sedatives"}
# Whole categories that are about how a drug is made or measured, not what it does.
NOT_TREATMENT_TREES = (
    "D27.720",          # Pharmaceutic Aids (vehicles, excipients, flavourings)
    "D27.505.259",      # Diagnostic Uses of Chemicals (contrast media, tracers)
    "E03",              # Anesthesia and Analgesia (procedures)
    "E05",              # Investigative Techniques (research design, methods)
    "N05",              # Health Care Quality, Access, and Evaluation
    "N04",              # Health Services Administration
)
NOT_TREATMENT_NAME = re.compile(
    r"\b(placebo|sham|saline|normal saline|sodium chloride|vehicle|diluent|"
    r"standard of care|usual care|no intervention|control)\b", re.I)

# --- token matching -----------------------------------------------------------
GENERIC = {
    "therapy", "therapies", "therapeutic", "agent", "agents", "drug", "drugs", "product",
    "products", "treatment", "compound", "compounds", "acid", "acids", "preparation",
    "preparations", "solution", "solutions", "system", "systems", "care", "training",
    "program", "programs", "method", "methods", "technique", "techniques", "procedure",
    "procedures", "device", "devices", "human", "protein", "proteins", "hydrochloride",
    "chloride", "sulfate", "sodium", "potassium", "combination", "combinations",
    "disease", "diseases", "disorder", "disorders", "syndrome", "chronic", "acute",
    "type", "with", "from", "into", "other", "unspecified", "inhibitors", "inhibitor",
    "receptor", "receptors", "factor", "factors", "cell", "cells", "health",
}
SYNONYMS = {
    "cancer": "neoplasm", "cancers": "neoplasm", "tumor": "neoplasm", "tumour": "neoplasm",
    "tumors": "neoplasm", "tumours": "neoplasm", "carcinoma": "neoplasm",
    "malignancy": "neoplasm", "malignancies": "neoplasm", "neoplasms": "neoplasm",
    "hiv": "hiv", "aids": "hiv", "stroke": "stroke", "heart": "cardiac",
    "diabetic": "diabetes", "depressive": "depression", "anxious": "anxiety",
    "hypertensive": "hypertension", "asthmatic": "asthma", "obese": "obesity",
    "arthritic": "arthritis", "renal": "kidney", "hepatic": "liver", "pulmonary": "lung",
}


def tokens(text: str) -> set[str]:
    out = set()
    for w in re.findall(r"[a-z0-9]+", (text or "").lower()):
        w = SYNONYMS.get(w, w)
        if len(w) > 4 and w.endswith("s") and not w.endswith("ss"):
            w = w[:-1]
        out.add(w)
    return out


def significant(term: str) -> set[str]:
    return {t for t in tokens(term) if len(t) >= 4 and t not in GENERIC}


def term_matches(term: str, text_tokens: set[str]) -> bool:
    """A MeSH term matches text if all its significant words appear, or any
    long (6+ letter) significant word does. "Oxybutynin" matches "oxybutynin
    chloride"; "Music Therapy" matches "mindfulness-based music intervention"."""
    sig = significant(term)
    if not sig:
        return False
    if sig <= text_tokens:
        return True
    return any(len(t) >= 6 and t in text_tokens for t in sig)


# --- per-trial filters --------------------------------------------------------
def tested_interventions(arms: dict) -> list[dict]:
    """Interventions in a tested arm that aren't background, control-only or
    a not-a-treatment name."""
    excluded = set(_not_tested_names(arms))
    out = []
    for i in arms.get("interventions", []):
        name = i.get("name", "")
        if name.lower() in excluded or NOT_TREATMENT_NAME.search(name):
            continue
        out.append(i)
    return out


_routine_cache: dict[int, tuple[tuple[str, ...], tuple[str, ...]]] = {}


def _routine_prefixes(trees: dict):
    key = id(trees)
    if key not in _routine_cache:
        desc = trees["descriptors"].values()
        pre = lambda labels: tuple(tn for d in desc if d["label"] in labels for tn in d["trees"])
        _routine_cache[key] = (pre(ROUTINE_ANY), pre(ROUTINE_ALL))
    return _routine_cache[key]


def is_routine_care(did: str, trees: dict) -> bool:
    desc = trees["descriptors"]
    acts = [tn for pa in trees.get("pharm_actions", {}).get(did, [])
            for tn in desc.get(pa, {}).get("trees", [])]
    if not acts:
        return False
    any_pre, all_pre = _routine_prefixes(trees)
    if any_pre and any(tn.startswith(any_pre) for tn in acts):
        return True
    return bool(all_pre) and all(tn.startswith(all_pre + any_pre) for tn in acts)


def is_not_treatment(did: str, label: str, trees: dict) -> bool:
    if label in NOT_TREATMENT_MESH or label in COMPARATOR_MESH:
        return True
    if is_routine_care(did, trees):
        return True
    tns = trees["descriptors"].get(did, {}).get("trees", [])
    return bool(tns) and all(tn.startswith(NOT_TREATMENT_TREES) for tn in tns)


def matched_interventions(intv_mesh, tested, trees):
    """[(mesh id, term, is_device_only)] for MeSH terms named by a tested
    intervention. Drug terms matched only by DEVICE interventions are dropped."""
    texts = [(i.get("type", ""), tokens(" ".join([i.get("name", ""), *i.get("otherNames", []),
                                                    i.get("description", "")])))
             for i in tested]
    out = []
    for did, term in intv_mesh:
        if is_not_treatment(did, term, trees):
            continue
        hit_types = {t for t, toks in texts if term_matches(term, toks)}
        if not hit_types:
            continue
        is_drug = bool(trees.get("pharm_actions", {}).get(did))
        if hit_types == {"DEVICE"} and is_drug:
            continue                    # 3. devices stay devices
        out.append((did, term))
    return out


def main_conditions(cond_mesh, conditions: list[str], title: str = ""):
    """2. The trial's main condition: MeSH condition terms named in the title
    (registries often list the population's disease first, e.g. "Breast
    Carcinoma" for a hot-flash trial), else those matching the first listed
    condition. If neither matches and the trial lists only one condition, all
    its terms are that condition. Otherwise the trial is not scored."""
    if not cond_mesh or not conditions:
        return [], "none"
    in_title = [(d, t) for d, t in cond_mesh if term_matches(t, tokens(title))]
    if in_title:
        return in_title, "title"
    first = tokens(conditions[0])
    hit = [(d, t) for d, t in cond_mesh if term_matches(t, first)]
    if hit:
        return hit, "matched"
    if len(conditions) == 1:
        return list(cond_mesh), "only_condition"
    return [], "unmatched"


def prepare(s: dict, trees: dict) -> dict:
    ps, ds = s.get("protocolSection", {}), s.get("derivedSection", {})
    design = ps.get("designModule", {})
    arms = ps.get("armsInterventionsModule", {})
    refs = ps.get("referencesModule", {}).get("references", [])
    enr = design.get("enrollmentInfo", {})
    cb, ib = ds.get("conditionBrowseModule", {}), ds.get("interventionBrowseModule", {})
    conditions = ps.get("conditionsModule", {}).get("conditions", [])
    cond_mesh = [(m["id"], m["term"]) for m in cb.get("meshes", [])]
    tested = tested_interventions(arms)
    main, how = main_conditions(cond_mesh, conditions,
                                ps["identificationModule"].get("briefTitle", ""))
    return {
        "id": ps["identificationModule"]["nctId"],
        "title": ps["identificationModule"].get("briefTitle", ""),
        "status": ps.get("statusModule", {}).get("overallStatus"),
        "completed": ps.get("statusModule", {}).get("completionDateStruct", {}).get("date", ""),
        "has_results": bool(s.get("hasResults")),
        "result_pmids": [r["pmid"] for r in refs if r.get("type") == "RESULT" and r.get("pmid")],
        "randomized": design.get("designInfo", {}).get("allocation") == "RANDOMIZED",
        "comparator_arm": any(a.get("type") in COMPARATOR_ARMS for a in arms.get("armGroups", [])),
        "enrol": enr.get("count") or 0,
        "enrol_actual": enr.get("type") == "ACTUAL",
        "phases": design.get("phases", []),
        "child": "CHILD" in ps.get("eligibilityModule", {}).get("stdAges", []),
        "sponsor": ps.get("sponsorCollaboratorsModule", {}).get("leadSponsor", {}).get("name"),
        "conditions": conditions,
        "sensitive_terms": [t for _, t in cond_mesh] + [a["term"] for a in cb.get("ancestors", [])],
        "cond": main,
        "cond_how": how,
        "intv": matched_interventions([(m["id"], m["term"]) for m in ib.get("meshes", [])],
                                      tested, trees),
        "tested": [{"type": i.get("type"), "name": i.get("name")} for i in tested],
    }


def drop_not_treatment_cats(cats: set[str]) -> set[str]:
    return {c for c in cats if not c.startswith(NOT_TREATMENT_TREES)}


def run(date: str) -> dict:
    trees = meshmod.load()
    labels = {k: v["label"] for k, v in trees["descriptors"].items()}
    cat_label = lambda c: labels.get(trees["by_tree"].get(c, ""), c)
    outcomes = outcome_summary(date)

    n_i, n_c, n_ic = collections.Counter(), collections.Counter(), collections.Counter()
    N = 0
    pool, stats = [], collections.Counter()
    for s in iter_studies(date, "registry"):
        r = prepare(s, trees)
        stats["registry"] += 1
        stats["cond_" + r["cond_how"]] += 1
        cg = [g for g in (condition_categories([c], trees, LEVEL) for c, _ in r["cond"]) if g]
        ig = [g for g in (drop_not_treatment_cats(intervention_categories([i], trees, LEVEL))
                          for i, _ in r["intv"]) if g]
        if cg and ig:
            cc, ic = set().union(*cg), set().union(*ig)
            N += 1
            n_c.update(cc)
            n_i.update(ic)
            n_ic.update({(i, c) for i in ic for c in cc})
        eligible = r["status"] == "COMPLETED" and (r["has_results"] or bool(r["result_pmids"]))
        if not eligible:
            continue
        stats["eligible"] += 1
        if r["child"] or any(t in SENSITIVE for t in r["sensitive_terms"]):
            continue
        stats["eligible_not_sensitive"] += 1
        if not ((r["randomized"] or r["comparator_arm"]) and r["enrol_actual"]
                and r["enrol"] >= FLOOR_N):
            continue
        stats["after_floor"] += 1
        if cg and ig:
            r["groups"] = (ig, cg)
            pool.append(r)

    def rarity(i, c):
        return -math.log(((n_ic[(i, c)] + K) * N) / ((n_i[i] + K) * (n_c[c] + K)))

    def descriptor_pair_score(icats, ccats):
        worst = None
        for i in icats:
            for c in ccats:
                if n_i[i] < MIN_CAT or n_c[c] < MIN_CAT:
                    continue
                sc = rarity(i, c)
                if worst is None or sc < worst[0]:
                    worst = (sc, i, c)
        return worst

    scored = []
    for r in pool:
        ig, cg = r.pop("groups")
        best = None
        for (idx_i, icats) in enumerate(ig):
            for (idx_c, ccats) in enumerate(cg):
                sc = descriptor_pair_score(icats, ccats)
                if sc and (best is None or sc[0] > best[0]):
                    best = (*sc, idx_i, idx_c)
        if not best:
            continue
        s_, i, c, idx_i, idx_c = best
        o = outcomes.get(r["id"])
        r.update({
            "rarity": round(s_, 4),
            "intv_cat": i, "intv_cat_label": cat_label(i),
            "cond_cat": c, "cond_cat_label": cat_label(c),
            "intv_term": r["intv"][idx_i][1], "cond_term": r["cond"][idx_c][1],
            "pair_trials": n_ic[(i, c)], "intv_cat_trials": n_i[i], "cond_cat_trials": n_c[c],
            "label": label_for(o) if r["has_results"] else "Unclear",
            "p": (o or {}).get("p"),
        })
        r.pop("sensitive_terms", None)
        scored.append(r)
    scored.sort(key=lambda r: -r["rarity"])
    n = len(scored)
    for rank, r in enumerate(scored):
        r["surprise"] = round(100 * (1 - rank / max(n - 1, 1)))
    stats["scored"] = n
    stats["pairs_counted_over"] = N

    out = DATA / "rank" / date
    out.mkdir(parents=True, exist_ok=True)
    with gzip.open(out / "ranked.json.gz", "wt") as f:
        json.dump({"snapshot": date, "level": LEVEL, "stats": dict(stats), "trials": scored}, f)
    return {"stats": dict(stats), "trials": scored}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--snapshot", default=None)
    ap.add_argument("--show", type=int, default=50)
    a = ap.parse_args()
    rep = run(a.snapshot or latest_snapshot())
    print(json.dumps(rep["stats"], indent=2))
    for r in rep["trials"][:a.show]:
        print(f"{r['rarity']:5.2f} {r['id']} {r['intv_term'][:28]:28} -> {r['cond_term'][:28]:28} "
              f"| {r['title'][:60]}")


if __name__ == "__main__":
    main()
