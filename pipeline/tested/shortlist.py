"""P3a: shortlist the most surprising trials and write a fact sheet for each.

Takes ranked trials (tested.rank) best first, skips any already carded, and
applies caps so one pairing can't fill the list. Fetches the full registry
record for each shortlisted trial (100 per request) and writes:

  data/shortlist/<DATE>/records/<NCT>.json     full registry record
  data/shortlist/<DATE>/shortlist.jsonl        one fact sheet per line
  data/shortlist/<DATE>/batches/batch-NNN.md   25 fact sheets per file, for
                                               the card-writing session

Usage: python -m tested.shortlist [--snapshot DATE] [--size 600] [--extend N] [--include NCT,...]

--include appends named ranked trials (for a topic the caps would otherwise
starve) after the current list, keeping its order. They must already be in the
ranking, so they passed the same eligibility rules as every other card.
"""

from __future__ import annotations

import argparse
import collections
import gzip
import json
from pathlib import Path

from .http import get_json
from .ingest import API, DATA, latest_snapshot
from .text import clip, strip_doses

SIZE = 600
BATCH = 25
CAP_PAIR = 2         # trials per (intervention category, condition category)
CAP_TERM = 2         # trials per scored intervention term (e.g. Minocycline)
CAP_COND = 12        # trials per condition category
WRITTEN = Path(__file__).resolve().parent.parent / "cards" / "written"


def carded_ids() -> set[str]:
    """Trials already handled by a writing session (carded or skipped)."""
    out = set()
    for p in WRITTEN.glob("batch-*.jsonl"):
        out |= {json.loads(l)["nct"] for l in p.read_text().splitlines() if l.strip()}
    return out


def pick(ranked: list[dict], size: int, skip: set[str],
         seed: list[dict] = (), scale: int = 1) -> list[dict]:
    """Best-first picks under the caps. `seed` trials count toward the caps
    (they are already on the list); `scale` multiplies every cap."""
    per_pair, per_term, per_cond = collections.Counter(), collections.Counter(), collections.Counter()
    for r in seed:
        per_pair[(r["intv_cat"], r["cond_cat"])] += 1
        per_term[r["intv_term"].lower()] += 1
        per_cond[r["cond_cat"]] += 1
    out = []
    for r in ranked:
        if r["id"] in skip:
            continue
        pair, term, cond = (r["intv_cat"], r["cond_cat"]), r["intv_term"].lower(), r["cond_cat"]
        if (per_pair[pair] >= CAP_PAIR * scale or per_term[term] >= CAP_TERM * scale
                or per_cond[cond] >= CAP_COND * scale):
            continue
        per_pair[pair] += 1
        per_term[term] += 1
        per_cond[cond] += 1
        out.append(r)
        if len(out) == size:
            break
    return out


def fetch_records(ids: list[str], dest: Path) -> dict[str, dict]:
    dest.mkdir(parents=True, exist_ok=True)
    have = {p.stem: json.loads(p.read_text()) for p in dest.glob("NCT*.json")}
    todo = [i for i in ids if i not in have]
    for k in range(0, len(todo), 100):
        chunk = todo[k:k + 100]
        token = None
        while True:
            params = {"filter.ids": ",".join(chunk), "pageSize": 100}
            if token:
                params["pageToken"] = token
            page = get_json(API, params)
            for s in page.get("studies", []):
                nct = s["protocolSection"]["identificationModule"]["nctId"]
                (dest / f"{nct}.json").write_text(json.dumps(s))
                have[nct] = s
            token = page.get("nextPageToken")
            if not token:
                break
        print(f"  fetched {min(k + 100, len(todo))}/{len(todo)} records")
    return have


def primary_result(s: dict) -> dict:
    """First primary outcome: its title, time frame, and first analysis."""
    oms = s.get("resultsSection", {}).get("outcomeMeasuresModule", {}).get("outcomeMeasures", [])
    prim = [o for o in oms if o.get("type") == "PRIMARY"]
    if prim:
        o = prim[0]
        a = (o.get("analyses") or [{}])[0]
        return {"measure": o.get("title", ""), "time_frame": o.get("timeFrame", ""),
                "p_value": a.get("pValue"), "method": a.get("statisticalMethod"),
                "estimate": a.get("paramValue"), "estimate_type": a.get("paramType"),
                "posted": True}
    po = s.get("protocolSection", {}).get("outcomesModule", {}).get("primaryOutcomes", [])
    if po:
        return {"measure": po[0].get("measure", ""), "time_frame": po[0].get("timeFrame", ""),
                "posted": False}
    return {"measure": "", "posted": False}


def fact_sheet(r: dict, s: dict) -> dict:
    ps = s["protocolSection"]
    arms = ps.get("armsInterventionsModule", {})
    design = ps.get("designModule", {})
    tested_names = {t["name"] for t in r["tested"]}
    tested = [{"type": i.get("type"), "name": strip_doses(i.get("name", "")),
               "description": clip(strip_doses(i.get("description", "")), 240)}
              for i in arms.get("interventions", []) if i.get("name") in tested_names]
    comparators = [{"type": g.get("type"), "label": strip_doses(g.get("label", ""))}
                   for g in arms.get("armGroups", [])
                   if g.get("type") not in ("EXPERIMENTAL", "OTHER", None)]
    refs = ps.get("referencesModule", {}).get("references", [])
    return {
        "nct": r["id"],
        "title": ps["identificationModule"].get("briefTitle", ""),
        "official_title": ps["identificationModule"].get("officialTitle", ""),
        "surprise": r["surprise"], "rarity": r["rarity"],
        "pair": {"intervention": r["intv_term"], "condition": r["cond_term"],
                 "intervention_category": r["intv_cat_label"],
                 "condition_category": r["cond_cat_label"],
                 "pair_trials": r["pair_trials"], "condition_category_trials": r["cond_cat_trials"],
                 "intervention_category_trials": r["intv_cat_trials"]},
        "conditions": ps.get("conditionsModule", {}).get("conditions", []),
        "tested": tested,
        "comparators": comparators,
        "design": {
            "randomized": r["randomized"],
            "masking": design.get("designInfo", {}).get("maskingInfo", {}).get("masking"),
            "phases": design.get("phases", []),
            "participants": r["enrol"],
            "completed": r["completed"],
        },
        "sponsor": r["sponsor"],
        "summary": clip(ps.get("descriptionModule", {}).get("briefSummary", ""), 700),
        "primary_outcome": primary_result(s),
        "label": r["label"],
        "links": {"registry": f"https://clinicaltrials.gov/study/{r['id']}",
                  "pubmed": [f"https://pubmed.ncbi.nlm.nih.gov/{x['pmid']}/" for x in refs
                             if x.get("type") == "RESULT" and x.get("pmid")]},
        "record_updated": ps.get("statusModule", {}).get("lastUpdatePostDateStruct", {}).get("date"),
    }


def as_markdown(i: int, f: dict) -> str:
    d, p, po = f["design"], f["pair"], f["primary_outcome"]
    tested = "; ".join(f"{t['type'].title()}: {t['name']}" + (f" — {t['description']}" if t["description"] else "")
                       for t in f["tested"])
    comps = ", ".join(f"{c['label']} ({c['type'].replace('_', ' ').lower()})" for c in f["comparators"]) or "none listed"
    res = (f"p = {po.get('p_value')} ({po.get('method') or 'method not stated'})" if po.get("p_value")
           else ("results posted, no statistical test" if po.get("posted") else "no posted results"))
    return "\n".join([
        f"### {i}. {f['nct']} — {f['title']}",
        f"- Scored pair: **{p['intervention']}** → **{p['condition']}** "
        f"({p['pair_trials']} of {p['condition_category_trials']} trials in \"{p['condition_category']}\" "
        f"tested \"{p['intervention_category']}\"); surprise {f['surprise']}",
        f"- Conditions listed: {', '.join(f['conditions'][:5])}",
        f"- Tested: {tested}",
        f"- Compared with: {comps}",
        f"- Design: {d['participants']} people, {'randomized' if d['randomized'] else 'not randomized'}, "
        f"masking {d['masking'] or 'none'}, phase {'/'.join(d['phases']) or 'n/a'}, completed {d['completed']}",
        f"- Primary outcome: {clip(po.get('measure', ''), 200)} [{po.get('time_frame', '')}]; {res}",
        f"- Label (computed): **{f['label']}**",
        f"- Summary: {f['summary']}",
        "",
    ])


def run(date: str, size: int, extend: int = 0, include: list[str] = ()) -> list[dict]:
    """Build the shortlist. With `extend`, keep the current list in order
    (so batches already written still line up) and append `extend` more
    picks, with caps doubled since the top pairs are already full."""
    with gzip.open(DATA / "rank" / date / "ranked.json.gz", "rt") as fh:
        ranked = json.load(fh)["trials"]
    out = DATA / "shortlist" / date
    if include:
        kept = [json.loads(l) for l in (out / "shortlist.jsonl").read_text().splitlines() if l.strip()]
        kept_ids = {f["nct"] for f in kept}
        by_id = {r["id"]: r for r in ranked}
        missing = [i for i in include if i not in by_id]
        if missing:
            raise SystemExit(f"Not in the ranking (failed eligibility or unscored): {', '.join(missing)}")
        chosen = [by_id[i] for i in include if i not in kept_ids]
    elif extend:
        kept = [json.loads(l) for l in (out / "shortlist.jsonl").read_text().splitlines() if l.strip()]
        kept_ids = {f["nct"] for f in kept}
        seed = [r for r in ranked if r["id"] in kept_ids]
        chosen = pick(ranked, extend, kept_ids | carded_ids(), seed=seed, scale=2)
    else:
        kept = []
        chosen = pick(ranked, size, carded_ids())
    recs = fetch_records([r["id"] for r in chosen], out / "records")
    sheets = kept + [fact_sheet(r, recs[r["id"]]) for r in chosen if r["id"] in recs]
    (out / "shortlist.jsonl").write_text("".join(json.dumps(f) + "\n" for f in sheets))
    bdir = out / "batches"
    bdir.mkdir(exist_ok=True)
    for old in bdir.glob("batch-*.md"):
        old.unlink()
    for b in range(0, len(sheets), BATCH):
        chunk = sheets[b:b + BATCH]
        body = "".join(as_markdown(b + j + 1, f) for j, f in enumerate(chunk))
        (bdir / f"batch-{b // BATCH + 1:03d}.md").write_text(
            f"# Shortlist batch {b // BATCH + 1} (snapshot {date})\n\n{body}")
    return sheets


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--snapshot", default=None)
    ap.add_argument("--size", type=int, default=SIZE)
    ap.add_argument("--include", default="", help="comma-separated NCT IDs to append")
    ap.add_argument("--extend", type=int, default=0,
                    help="append this many picks to the current list instead of rebuilding it")
    a = ap.parse_args()
    date = a.snapshot or latest_snapshot()
    sheets = run(date, a.size, a.extend, [x.strip() for x in a.include.split(",") if x.strip()])
    labels = collections.Counter(f["label"] for f in sheets)
    conds = collections.Counter(f["pair"]["condition_category"] for f in sheets)
    print(f"{len(sheets)} fact sheets; labels {dict(labels)}")
    print(f"{len(conds)} condition categories; top: {conds.most_common(8)}")


if __name__ == "__main__":
    main()
