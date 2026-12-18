"""P0/P1: snapshot ClinicalTrials.gov to local gzipped pages.

Two passes, both resumable (state is saved after every page):

  registry  every interventional study, any status, light fields. Used for
            counting pairings (the surprise score) and for eligibility.
  results   completed interventional studies with posted results, outcome
            measures only (with statistical analyses). Used for labels.

Usage:
  python -m tested.ingest registry [--snapshot DATE]
  python -m tested.ingest results  [--snapshot DATE]
"""

from __future__ import annotations

import argparse
import datetime as dt
import gzip
import json
import sys
from pathlib import Path

from .http import get_json

API = "https://clinicaltrials.gov/api/v2/studies"
DATA = Path(__file__).resolve().parent.parent / "data"

PASSES = {
    "registry": {
        "query": "AREA[StudyType]INTERVENTIONAL",
        "fields": ",".join([
            "NCTId", "BriefTitle", "OverallStatus", "HasResults", "StudyType",
            "Condition", "ConditionBrowseModule", "InterventionBrowseModule",
            "ArmsInterventionsModule", "DesignInfo", "EnrollmentInfo", "Phase",
            "StdAge", "ReferencesModule", "LeadSponsorName", "CompletionDate",
            "LastUpdatePostDate",
        ]),
        "page_size": 1000,
    },
    "results": {
        "query": ("AREA[StudyType]INTERVENTIONAL AND AREA[OverallStatus]COMPLETED "
                  "AND AREA[HasResults]true"),
        "fields": "NCTId,OutcomeMeasuresModule,LastUpdatePostDate",
        "page_size": 200,
    },
}


def snapshot_dir(date: str) -> Path:
    return DATA / "snapshots" / date


def run(pass_name: str, date: str) -> Path:
    cfg = PASSES[pass_name]
    out = snapshot_dir(date) / pass_name
    out.mkdir(parents=True, exist_ok=True)
    state_path = out / "_state.json"
    state = json.loads(state_path.read_text()) if state_path.exists() else {
        "pages": 0, "studies": 0, "next": None, "done": False, "total": None}
    if state["done"]:
        print(f"{pass_name}: already complete ({state['studies']} studies)")
        return out

    while True:
        params = {"query.term": cfg["query"], "fields": cfg["fields"],
                  "pageSize": cfg["page_size"], "countTotal": "true", "format": "json"}
        if state["next"]:
            params["pageToken"] = state["next"]
        page = get_json(API, params)
        studies = page.get("studies", [])
        if state["total"] is None:
            state["total"] = page.get("totalCount")
        n = state["pages"] + 1
        with gzip.open(out / f"page-{n:05d}.json.gz", "wt", encoding="utf-8") as f:
            json.dump(studies, f)
        state.update(pages=n, studies=state["studies"] + len(studies),
                     next=page.get("nextPageToken"))
        state["done"] = not state["next"]
        state_path.write_text(json.dumps(state))
        print(f"{pass_name}: page {n}, {state['studies']}/{state['total']}", flush=True)
        if state["done"]:
            break

    manifest = snapshot_dir(date) / "manifest.json"
    m = json.loads(manifest.read_text()) if manifest.exists() else {"snapshot": date}
    m[pass_name] = {"studies": state["studies"], "total_reported": state["total"],
                    "pages": state["pages"], "query": cfg["query"], "fields": cfg["fields"],
                    "finished_at": dt.datetime.now(dt.timezone.utc).isoformat()}
    manifest.write_text(json.dumps(m, indent=2))
    return out


def iter_studies(date: str, pass_name: str):
    """Yield every study dict from a finished (or partial) pass."""
    for p in sorted((snapshot_dir(date) / pass_name).glob("page-*.json.gz")):
        with gzip.open(p, "rt", encoding="utf-8") as f:
            yield from json.load(f)


def latest_snapshot() -> str:
    snaps = sorted(p.name for p in (DATA / "snapshots").iterdir() if p.is_dir())
    if not snaps:
        sys.exit("no snapshot found; run tested.ingest first")
    return snaps[-1]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("pass_name", choices=sorted(PASSES))
    ap.add_argument("--snapshot", default=dt.date.today().isoformat())
    a = ap.parse_args()
    run(a.pass_name, a.snapshot)


if __name__ == "__main__":
    main()
