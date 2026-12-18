"""Facts taken by code from a trial's registry record for its card page.

Nothing here is written by a model: the researchers' own summary (cut short,
doses removed), the main measure's posted numbers per group, the posted
p-value in plain words, why a card is Unclear, and dropouts and serious
side effects per group.
"""

from __future__ import annotations

import re

from .text import clip, strip_doses

MAX_SUMMARY = 520


def _clean(s: str) -> str:
    s = re.sub(r"\\([\\>_<*^~\[\]()#+-])", r"\1", s or "")   # registry markdown escapes
    s = re.sub(r"\s+", " ", s).strip()
    # A percentage is not a dose: keep it, in words, so stripping doses doesn't garble the sentence.
    s = re.sub(r"(?<![\w.])(\d+(?:[.,]\d+)?)\s*%", r"\1 percent", s)
    return strip_doses(s)


LABEL_RX = re.compile(r"\b(?:background|rationale|purpose|abstract|objectives?|summary|introduction)\s*:\s*", re.I)


def summary_excerpt(rec: dict) -> str:
    """First sentences of the registry's brief summary, up to MAX_SUMMARY chars."""
    raw = _clean(rec.get("protocolSection", {}).get("descriptionModule", {}).get("briefSummary", ""))
    # Drop section labels ("Background:", "RATIONALE:") and list bullets left by the registry's markdown.
    raw = LABEL_RX.sub("", raw)
    raw = re.sub(r"(?:^|(?<=\s))[-*\u2022]+\s+", "", raw).strip()
    if not raw:
        return ""
    sents = re.split(r"(?<=[.!?])\s+(?=[A-Z(])", raw)
    out = ""
    for s in sents[:3]:
        if out and len(out) + len(s) + 1 > MAX_SUMMARY:
            break
        out = f"{out} {s}".strip()
    return clip(out, MAX_SUMMARY)


def parse_p(v) -> float | None:
    if v is None:
        return None
    m = re.search(r"\d*\.?\d+(?:[eE]-?\d+)?", str(v))
    if not m:
        return None
    try:
        return float(m.group(0))
    except ValueError:
        return None


def p_words(v) -> str:
    """The posted p-value in plain words, or "" if there is none."""
    p = parse_p(v)
    if p is None:
        return ""
    shown = str(v).strip().replace(" ", "")
    if not shown.startswith(("<", ">", "≤", "≥", "=")):
        shown = f"= {shown}"
    if p < 0.05:
        return (f"The posted test gave p {shown}. A gap this size would be unlikely if the treatment "
                "made no difference, though one trial can still be a fluke.")
    return (f"The posted test gave p {shown}. A gap this size could easily happen by chance, "
            "so the trial can't tell the groups apart.")


def _num(v):
    try:
        return float(str(v).replace(",", ""))
    except (TypeError, ValueError):
        return None


GENERIC = re.compile(r"^(arm|group|cohort|part|treatment|study arm)\s*[\w.]{0,4}:?$", re.I)


def _labelled(title: str, desc: str) -> str:
    """A group's name, with its description added when the name alone says nothing ("Arm I")."""
    t = _clean(title)
    if GENERIC.match(t) and desc:
        return f"{t}: {clip(_clean(desc), 60)}"
    return t


def _group_name(t: str) -> str:
    t = _clean(t)
    return clip(t, 70) or "Group"


TIME_WORDS = re.compile(r"\b(baseline|day|days|week|weeks|month|months|year|years|visit|hour|hours|"
                        r"follow-?up|end of)\b", re.I)


def _pick_class(classes: list[dict], analysed: str) -> dict:
    """The part of a split outcome to show: the one the posted test names,
    else the last time point (the end of the trial), else the first part."""
    usable = [c for c in classes if c.get("categories")]
    a = (analysed or "").strip().lower()
    if a:
        for c in usable:
            t = (c.get("title") or "").strip().lower()
            if t and (t == a or t in a):
                return c
    if len(usable) > 1 and all(TIME_WORDS.search(c.get("title") or "") for c in usable):
        return usable[-1]
    return usable[0]


def primary_numbers(rec: dict) -> dict | None:
    """The first primary outcome's posted values, one row per group.

    Returns None when nothing usable is posted. When the outcome is split into
    several time points or categories, only the first is shown and `parts`
    says how many there are."""
    oms = rec.get("resultsSection", {}).get("outcomeMeasuresModule", {}).get("outcomeMeasures", [])
    prim = [o for o in oms if o.get("type") == "PRIMARY"]
    if not prim:
        return None
    o = prim[0]
    groups = {g["id"]: _labelled(g.get("title", ""), g.get("description", "")) for g in o.get("groups", [])}
    n_by = {}
    for d in o.get("denoms", []):
        for c in d.get("counts", []):
            n_by[c.get("groupId")] = _num(c.get("value"))
    classes = o.get("classes", [])
    if not any(c.get("categories") for c in classes):
        return None
    an = (o.get("analyses") or [{}])[0]
    cls = _pick_class(classes, an.get("groupDescription", ""))
    cat = cls["categories"][0]
    parts = sum(max(1, len(c.get("categories", []))) for c in classes)
    part_name = " · ".join(x for x in (_clean(cls.get("title", "")), _clean(cat.get("title", ""))) if x)
    rows = []
    for m in cat.get("measurements", []):
        v = _num(m.get("value"))
        if v is None:
            continue
        gid = m.get("groupId")
        rows.append({"group": _group_name(groups.get(gid, "")), "value": v,
                     "n": n_by.get(gid)})
    if not rows:
        return None
    ptype = o.get("paramType", "")
    unit = _clean(o.get("unitOfMeasure", ""))
    count = ptype == "COUNT_OF_PARTICIPANTS" or (
        unit.lower().startswith("participant") and ptype in ("NUMBER", "COUNT_OF_UNITS"))
    return {
        "measure": clip(_clean(o.get("title", "")), 200),
        "time_frame": clip(_clean(o.get("timeFrame", "")), 120),
        "unit": clip(unit, 80),
        "param": {"MEAN": "average", "MEDIAN": "median", "LEAST_SQUARES_MEAN": "adjusted average",
                  "GEOMETRIC_MEAN": "average", "NUMBER": "", "COUNT_OF_PARTICIPANTS": ""}.get(ptype, ""),
        "count": count,
        "part": clip(part_name, 120),
        "parts": parts,
        "rows": rows,
        "p": p_words(an.get("pValue")),
    }


def unclear_reason(rec: dict) -> str:
    """Why a card is labelled Unclear, as a key the site turns into a sentence."""
    if not rec.get("hasResults"):
        return "no_results"
    oms = rec.get("resultsSection", {}).get("outcomeMeasuresModule", {}).get("outcomeMeasures", [])
    prim = [o for o in oms if o.get("type") == "PRIMARY"]
    if not prim:
        return "no_results"
    an = prim[0].get("analyses") or []
    if not an:
        return "no_test"
    t = (an[0].get("nonInferiorityType") or "").upper()
    if "INFERIORITY" in t or "EQUIVALENCE" in t:
        return "noninferiority"
    return "no_p"


def safety(rec: dict) -> list[dict]:
    """Per group: how many started and finished, and serious side effects."""
    rs = rec.get("resultsSection", {})
    flow = {}
    periods = rs.get("participantFlowModule", {}).get("periods", [])
    fgroups = {g["id"]: g.get("title", "") for g in rs.get("participantFlowModule", {}).get("groups", [])}
    if periods:
        for ms in periods[0].get("milestones", []):
            if ms.get("type") in ("STARTED", "COMPLETED"):
                for a in ms.get("achievements", []):
                    key = _group_name(fgroups.get(a.get("groupId"), "")).lower()
                    flow.setdefault(key, {})[ms["type"]] = _num(a.get("numSubjects"))
    out = []
    for g in rs.get("adverseEventsModule", {}).get("eventGroups", []):
        name = _group_name(_labelled(g.get("title", ""), g.get("description", "")))
        f = flow.get(_group_name(g.get("title", "")).lower(), {})
        out.append({"group": name,
                    "serious": g.get("seriousNumAffected"), "at_risk": g.get("seriousNumAtRisk"),
                    "started": f.get("STARTED"), "finished": f.get("COMPLETED")})
    if not out:
        for key, f in flow.items():
            out.append({"group": next((_group_name(t) for t in fgroups.values() if _group_name(t).lower() == key), key),
                        "serious": None, "at_risk": None,
                        "started": f.get("STARTED"), "finished": f.get("COMPLETED")})
    return out


def registry_facts(rec: dict) -> dict:
    return {"summary": summary_excerpt(rec), "primary": primary_numbers(rec),
            "unclear_reason": unclear_reason(rec), "safety": safety(rec)}
