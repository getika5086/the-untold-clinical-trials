"""Trials still running: score them like finished trials and shortlist one topic.

These become "Still being tested" cards: no results yet, so the page shows the
idea, the plan and the expected finish date instead of what was found.

Scoring uses the same filters and pair counts as tested.rank, so a running
trial's surprise score sits on the same scale as the finished cards. The
floor is the same too, except that the number of people is the planned one:
randomized or with a comparison arm, at least FLOOR_N people, no children,
no sensitive topics.

  data/upcoming/<DATE>/ranked.json.gz        every scored running trial
  data/upcoming/<DATE>/records/<NCT>.json    full registry record
  data/upcoming/<DATE>/shortlist.jsonl       fact sheets for the chosen topic

Usage: python -m tested.upcoming [--snapshot DATE] --topic REGEX [--size N]
e.g.   python -m tested.upcoming --topic "endometrio|adenomyo"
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
from .rank import LEVEL, drop_not_treatment_cats, prepare
from .shortlist import fact_sheet, fetch_records
from .spike import FLOOR_N, K, MIN_CAT, SENSITIVE, condition_categories, intervention_categories

RUNNING = {"RECRUITING", "NOT_YET_RECRUITING", "ACTIVE_NOT_RECRUITING", "ENROLLING_BY_INVITATION"}
LABEL = "Still being tested"


def score(date: str) -> list[dict]:
    trees = meshmod.load()
    labels = {k: v["label"] for k, v in trees["descriptors"].items()}
    cat_label = lambda c: labels.get(trees["by_tree"].get(c, ""), c)
    n_i, n_c, n_ic = collections.Counter(), collections.Counter(), collections.Counter()
    N, pool = 0, []
    for s in iter_studies(date, "registry"):
        r = prepare(s, trees)
        cg = [g for g in (condition_categories([c], trees, LEVEL) for c, _ in r["cond"]) if g]
        ig = [g for g in (drop_not_treatment_cats(intervention_categories([i], trees, LEVEL))
                          for i, _ in r["intv"]) if g]
        if cg and ig:
            cc, ic = set().union(*cg), set().union(*ig)
            N += 1
            n_c.update(cc)
            n_i.update(ic)
            n_ic.update({(i, c) for i in ic for c in cc})
        if r["status"] not in RUNNING or r["child"] or any(t in SENSITIVE for t in r["sensitive_terms"]):
            continue
        if not ((r["randomized"] or r["comparator_arm"]) and r["enrol"] >= FLOOR_N):
            continue
        if cg and ig:
            r["groups"] = (ig, cg)
            pool.append(r)

    def rarity(i, c):
        return -math.log(((n_ic[(i, c)] + K) * N) / ((n_i[i] + K) * (n_c[c] + K)))

    with gzip.open(DATA / "rank" / date / "ranked.json.gz", "rt") as fh:
        finished = sorted(t["rarity"] for t in json.load(fh)["trials"])
    out = []
    for r in pool:
        ig, cg = r.pop("groups")
        best = None
        for idx_i, icats in enumerate(ig):
            for idx_c, ccats in enumerate(cg):
                worst = None
                for i in icats:
                    for c in ccats:
                        if n_i[i] < MIN_CAT or n_c[c] < MIN_CAT:
                            continue
                        sc = rarity(i, c)
                        if worst is None or sc < worst[0]:
                            worst = (sc, i, c)
                if worst and (best is None or worst[0] > best[0]):
                    best = (*worst, idx_i, idx_c)
        if not best:
            continue
        s_, i, c, idx_i, idx_c = best
        below = sum(1 for x in finished if x < s_)
        r.update({
            "rarity": round(s_, 4),
            "intv_cat": i, "intv_cat_label": cat_label(i),
            "cond_cat": c, "cond_cat_label": cat_label(c),
            "intv_term": r["intv"][idx_i][1], "cond_term": r["cond"][idx_c][1],
            "pair_trials": n_ic[(i, c)], "intv_cat_trials": n_i[i], "cond_cat_trials": n_c[c],
            "label": LABEL, "p": None,
            # Same scale as finished cards: share of finished trials less unusual than this one.
            "surprise": round(100 * below / max(len(finished), 1)),
        })
        r.pop("sensitive_terms", None)
        out.append(r)
    out.sort(key=lambda r: -r["rarity"])
    dest = DATA / "upcoming" / date
    dest.mkdir(parents=True, exist_ok=True)
    with gzip.open(dest / "ranked.json.gz", "wt") as f:
        json.dump({"snapshot": date, "trials": out}, f)
    return out


def status_info(s: dict) -> dict:
    st = s["protocolSection"].get("statusModule", {})
    comp = st.get("primaryCompletionDateStruct") or st.get("completionDateStruct") or {}
    return {"status": st.get("overallStatus"),
            "start": (st.get("startDateStruct") or {}).get("date", ""),
            "expected_end": comp.get("date", ""),
            "end_is_estimate": comp.get("type") != "ACTUAL",
            "enrol_planned": (s["protocolSection"].get("designModule", {}).get("enrollmentInfo", {}).get("type") != "ACTUAL")}


def run(date: str, topic: str | None, size: int, pool: float | None = None) -> list[dict]:
    dest = DATA / "upcoming" / date
    rp = dest / "ranked.json.gz"
    if rp.exists():
        with gzip.open(rp, "rt") as fh:
            ranked = json.load(fh)["trials"]
    else:
        ranked = score(date)
    path = dest / "shortlist.jsonl"
    if pool is not None:
        # Site-wide: running trials at least as rare as the top `pool` percent of
        # finished ones, picked best-first under the same caps as the shortlist.
        from tested.shortlist import pick
        with gzip.open(DATA / "rank" / date / "ranked.json.gz", "rt") as fh:
            fin = sorted((t["rarity"] for t in json.load(fh)["trials"]), reverse=True)
        cut = fin[int(len(fin) * pool / 100)]
        have = {json.loads(l)["nct"] for l in path.read_text().splitlines() if l.strip()} if path.exists() else set()
        chosen = pick([r for r in ranked if r["rarity"] >= cut], size, have)
    else:
        rx = re.compile(topic, re.I)
        chosen = [r for r in ranked if rx.search(" ".join([*r["conditions"], r["title"]]))][:size]
    recs = fetch_records([r["id"] for r in chosen], dest / "records")
    sheets = []
    for r in chosen:
        if r["id"] not in recs:
            continue
        fs = fact_sheet(r, recs[r["id"]])
        fs["status_info"] = status_info(recs[r["id"]])
        sheets.append(fs)
    kept = [json.loads(l) for l in path.read_text().splitlines() if l.strip()] if path.exists() else []
    have = {f["nct"] for f in kept}
    sheets = kept + [f for f in sheets if f["nct"] not in have]
    path.write_text("".join(json.dumps(f) + "\n" for f in sheets))
    return sheets


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--snapshot", default=None)
    ap.add_argument("--topic", default=None, help="regex matched on the trial's conditions and title")
    ap.add_argument("--pool", type=float, default=None, help="site-wide: top PCT percent by rarity, under the shortlist caps")
    ap.add_argument("--size", type=int, default=40)
    a = ap.parse_args()
    if (a.topic is None) == (a.pool is None):
        ap.error("give exactly one of --topic or --pool")
    sheets = run(a.snapshot or latest_snapshot(), a.topic, a.size, a.pool)
    print(f"{len(sheets)} running-trial fact sheets in data/upcoming/")


if __name__ == "__main__":
    main()
