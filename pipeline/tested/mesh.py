"""MeSH tree numbers, fetched once from NLM's SPARQL endpoint and cached.

ClinicalTrials.gov gives each study its MeSH descriptors plus their ancestors,
but no tree numbers, so it can't tell us how deep a term sits. This module
supplies descriptor -> tree numbers, which lets P2 cut every term at a fixed
level (for example "C10.228" = 2 levels under the C tree).

Usage: python -m tested.mesh   (writes data/mesh/trees.json)
"""

from __future__ import annotations

import json
from pathlib import Path

from .http import get_json

SPARQL = "https://id.nlm.nih.gov/mesh/sparql"
PATH = Path(__file__).resolve().parent.parent / "data" / "mesh" / "trees.json"

QUERY = """PREFIX meshv: <http://id.nlm.nih.gov/mesh/vocab#>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
SELECT ?d ?label ?tn FROM <http://id.nlm.nih.gov/mesh>
WHERE { ?d a meshv:TopicalDescriptor ; rdfs:label ?label ; meshv:treeNumber ?t .
        ?t rdfs:label ?tn . FILTER(STRSTARTS(?tn, "%s")) }
ORDER BY ?tn"""

# The endpoint refuses offsets past 10,000, so the query is split by top-level
# branch (A01, C10, D02, ...); each branch is well under that.
TOPS = """PREFIX meshv: <http://id.nlm.nih.gov/mesh/vocab#>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
SELECT DISTINCT ?tn FROM <http://id.nlm.nih.gov/mesh>
WHERE { ?d a meshv:TopicalDescriptor ; meshv:treeNumber ?t . ?t rdfs:label ?tn .
        FILTER(!CONTAINS(?tn, ".")) }"""


def fetch() -> dict:
    """Return {"descriptors": {Dxxxx: {"label", "trees": [...]}}, "by_tree": {tn: Dxxxx}}."""
    desc: dict[str, dict] = {}
    by_tree: dict[str, str] = {}
    tops = get_json(SPARQL, {"query": TOPS, "format": "JSON", "limit": 1000},
                    min_interval=0.5)["results"]["bindings"]
    for top in sorted(t["tn"]["value"] for t in tops):
        offset, size = 0, 1000
        while True:
            page = get_json(SPARQL, {"query": QUERY % top, "format": "JSON",
                                     "limit": size, "offset": offset}, min_interval=0.5)
            rows = page["results"]["bindings"]
            for r in rows:
                did = r["d"]["value"].rsplit("/", 1)[-1]
                tn = r["tn"]["value"]
                d = desc.setdefault(did, {"label": r["label"]["value"], "trees": []})
                if tn not in d["trees"]:
                    d["trees"].append(tn)
                by_tree[tn] = did
            if len(rows) < size:
                break
            offset += size
            if offset >= 10000:
                raise RuntimeError(f"branch {top} exceeds 10,000 rows; split it further")
        print(f"mesh: {top} done, {len(by_tree)} tree numbers so far", flush=True)
    return {"descriptors": desc, "by_tree": by_tree}


PA_PATH = PATH.with_name("pharm_actions.json")
PA_QUERY = """PREFIX meshv: <http://id.nlm.nih.gov/mesh/vocab#>
SELECT ?d ?pa FROM <http://id.nlm.nih.gov/mesh>
WHERE { ?d meshv:pharmacologicalAction ?pa .
        FILTER(STRSTARTS(STR(?d), "http://id.nlm.nih.gov/mesh/%s")) }
ORDER BY ?d ?pa"""
# Descriptor IDs start D0..., supplementary concepts C0.../C1.../C2...; each
# prefix stays under the endpoint's 10,000-row offset limit.
PA_PREFIXES = ("D", "C0", "C1", "C2", "C3", "C4", "C5", "C6", "C7", "C8", "C9")


def fetch_pharm_actions() -> dict:
    """Drug (descriptor or supplementary concept) -> its pharmacological actions,
    e.g. Carboplatin -> [Antineoplastic Agents]. Used so drugs are grouped by
    what they do, not by chemical structure."""
    out: dict[str, list[str]] = {}
    for prefix in PA_PREFIXES:
        offset = 0
        while True:
            rows = get_json(SPARQL, {"query": PA_QUERY % prefix, "format": "JSON",
                                     "limit": 1000, "offset": offset},
                            min_interval=0.5)["results"]["bindings"]
            for r in rows:
                d = r["d"]["value"].rsplit("/", 1)[-1]
                out.setdefault(d, []).append(r["pa"]["value"].rsplit("/", 1)[-1])
            if len(rows) < 1000:
                break
            offset += 1000
            if offset >= 10000:
                raise RuntimeError(f"prefix {prefix} exceeds 10,000 rows; split it further")
        print(f"pharm actions: {prefix} done, {sum(map(len, out.values()))} links", flush=True)
    return out


def load() -> dict:
    """{"descriptors", "by_tree", "pharm_actions"}, fetching and caching as needed."""
    PATH.parent.mkdir(parents=True, exist_ok=True)
    if not PATH.exists():
        PATH.write_text(json.dumps(fetch()))
    if not PA_PATH.exists():
        PA_PATH.write_text(json.dumps(fetch_pharm_actions()))
    m = json.loads(PATH.read_text())
    m["pharm_actions"] = json.loads(PA_PATH.read_text())
    return m


if __name__ == "__main__":
    m = load()
    print(f"{len(m['descriptors'])} descriptors, {len(m['by_tree'])} tree numbers")
