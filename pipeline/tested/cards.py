"""P6/P8: assemble cards from written text + facts, and run the code gates.

Card text is drafted in an AI writing session into cards/written/batch-NNN.jsonl,
one JSON object per shortlisted trial:

  {"nct": "...", "skip": "not_surprising"}                      # dropped, with a reason
  {"nct": "...", "headline": "...", "why": "...", "who": "...",
   "how": "...", "measured": "...", "question": "...?"}         # a card

Trials still running (tested.upcoming) are written the same way into
cards/written/upcoming-NNN.jsonl and get the label "Still being tested": no
result sentence, just the trial's status and expected finish date.

Fields for cards written earlier can be added in cards/written/extra-NNN.jsonl,
one {"nct": ..., "<field>": ...} per line; they are merged in before the gates.
"direction" (which way the effect went) is written only for cards whose code
label is "Single study, effect reported", and is checked by its own gate (G9).

Written fields never carry the result. The "what was found" sentence, the
evidence label, the numbers, the links and the "why it's surprising" sentence
are all filled in here by code from the fact sheet.

Usage: python -m tested.cards [--snapshot DATE]
Writes data/cards/<DATE>/cards.json (cards that pass every gate) and
data/cards/<DATE>/gate-report.json.
"""

from __future__ import annotations

import argparse
import collections
import json
import re
from pathlib import Path

from .ingest import DATA, latest_snapshot
from .results import registry_facts
from .text import COUNT_DOSE, DOSE

WRITTEN = Path(__file__).resolve().parent.parent / "cards" / "written"
TEXT_FIELDS = ("headline", "why", "who", "how", "measured", "question")
MAX_LEN = {"headline": 90, "why": 260, "who": 220, "how": 260, "measured": 120, "question": 200,
           "direction": 240}
# The question may ask whether something lowers or improves a measure; it may
# not say what was found.
QUESTION_RESULT = re.compile(r"\b(found|showed|shown|significant(ly)?|failed|successful(ly)?|helped|"
                             r"no difference|no effect|outperform\w*|superior|inferior)\b", re.I)
SKIP_REASONS = {
    "not_surprising",      # a known or expected use once you read the record
    "population_only",     # the condition is who was enrolled, not what was tested for
    "routine_care",        # supportive or procedural care, not the idea being tested
    "mislinked",           # the scored drug or condition isn't what the trial is about
    "unclear_what_tested", # the record doesn't make the tested idea clear
    "mechanism_only",      # a lab or pharmacology study with no reader-facing question
    "duplicate_story",     # same idea as a card already written
    "sensitive_topic",     # touches a topic we leave out (pregnancy outcomes, children)
}
UPCOMING = "Still being tested"
STATUS_WORDS = {"RECRUITING": "recruiting", "NOT_YET_RECRUITING": "not recruiting yet",
                "ACTIVE_NOT_RECRUITING": "under way (no longer recruiting)",
                "ENROLLING_BY_INVITATION": "enrolling by invitation"}
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August",
          "September", "October", "November", "December"]


def month_year(d: str) -> str:
    """'2027-04' or '2027-04-30' -> 'April 2027'; '2027' -> '2027'."""
    parts = (d or "").split("-")
    if len(parts) >= 2 and parts[1].isdigit():
        return f"{MONTHS[int(parts[1]) - 1]} {parts[0]}"
    return parts[0]


def upcoming_found(si: dict, snapshot: str) -> str:
    """The 'what they found' sentence for a trial that is still running."""
    status = STATUS_WORDS.get(si.get("status"), "still running")
    end = si.get("expected_end") or ""
    if not end:
        return f"No results yet. The trial is {status}, and the registry gives no expected finish date."
    when = month_year(end)
    if end[:7] < snapshot[:7]:
        return (f"No results yet. The trial expected to finish collecting its main results around {when}, "
                f"but the registry still lists it as {status}.")
    return f"No results yet. The trial is {status} and expects to finish collecting its main results around {when}."
FOUND = {
    "Single study, effect reported":
        "One study reported a difference between groups in {m}. It has not been repeated yet.",
    "Single study, no effect found":
        "One study found no clear difference between groups in {m}.",
    "Unclear":
        "The posted record doesn't show clearly whether {m} differed between groups.",
}
UNCLEAR = {
    "no_results": "No results for {m} have been posted to the registry.",
    "no_test": "Numbers for {m} are posted, but no test comparing the groups was reported, "
               "so we can't say whether they differed.",
    "noninferiority": "The trial was set up to check whether the treatment was no worse than another "
                      "option on {m}, which our labels don't cover.",
    "no_p": "A comparison of {m} was posted, but without a usable p-value.",
}

BANNED = re.compile(
    r"\b(works|worked|cures?|cured|treats|proven|proves?|recommended|effective|"
    r"miracle|breakthrough|safe)\b", re.I)
# The result belongs to code; written text must stay neutral about it.
RESULT_WORDS = re.compile(
    r"\b(improved?|improves|improvement|reduced?|reduces|reduction|lowered|lowers|"
    r"increased?|increases|better|worse|helped|helps|benefit(ed|s)?|failed|"
    r"significant(ly)?|no difference|no effect|successful(ly)?|differ\w*|unchanged|"
    r"similar|lower|higher|showed|shown|outperform\w*|superior|inferior|equivalent)\b", re.I)
# Design words a card may use only if the record supports them.
DESIGN_WORDS = {
    "placebo": lambda rec, fs: "placebo" in rec,
    "sham": lambda rec, fs: "sham" in rec,
    "randomi": lambda rec, fs: fs["design"]["randomized"],
    "blind": lambda rec, fs: (fs["design"]["masking"] or "NONE") != "NONE",
    "crossover": lambda rec, fs: "crossover" in rec or "cross-over" in rec,
}
SENSITIVE_TEXT = re.compile(
    r"\b(pregnan\w*|suicid\w*|self-harm|anorexia nervosa|bulimia|children|child|infants?|"
    r"teen\w*|adolescen\w*)\b", re.I)
NUM = re.compile(r"\d+(?:[.,]\d+)*")
STOP = {"with", "from", "that", "this", "drug", "therapy", "agents", "disease", "type",
        "chronic", "acute", "syndrome", "disorder", "patients", "people"}


def _sig(s: str, short: bool = False) -> set[str]:
    """Significant words, stemmed to six letters. Three-letter words count only
    as uppercase acronyms (HIV, IBS, CML), or as any word when `short` is set
    (for names like "Dry Eye" that have nothing longer)."""
    out = set()
    for w in re.findall(r"[A-Za-z0-9]+", s or ""):
        lw = w.lower()
        if lw in STOP or lw.rstrip("s") in STOP:
            continue
        if len(w) >= 4 or (len(w) == 3 and (short or w.isupper())):
            out.add(lw[:6])
    return out


def gates(card: dict, fs: dict, record_text: str) -> list[str]:
    """Return the list of failed gate reasons ([] means the card passes)."""
    fails = []
    rec = record_text.lower()
    # G1 schema
    for f in TEXT_FIELDS:
        v = card.get(f)
        if not isinstance(v, str) or not v.strip():
            fails.append(f"G1 missing {f}")
        elif len(v) > MAX_LEN[f]:
            fails.append(f"G1 {f} too long ({len(v)}>{MAX_LEN[f]})")
    if fails:
        return fails
    if not card["question"].rstrip().endswith("?"):
        fails.append("G1 question must end with '?'")
    text = " ".join(card[f] for f in TEXT_FIELDS)
    low = text.lower()
    # G2 grounding: every number in the text must appear in the record.
    allowed = {str(fs["design"]["participants"]), (fs["design"]["completed"] or "")[:4]}
    for n in NUM.findall(text):
        if n not in allowed and not re.search(rf"(?<![\d.]){re.escape(n)}(?![\d])", rec):
            fails.append(f"G2 number {n} not in record")
    # G3 faithfulness: names the tested intervention and the condition; design words supported.
    intv_sig = set().union(_sig(fs["pair"]["intervention"]), *[_sig(t["name"]) for t in fs["tested"]])
    if not (intv_sig & _sig(text)):
        fails.append("G3 tested intervention not named")
    cond_names = [fs["pair"]["condition"], *fs["conditions"]]
    cond_sig = set().union(*[_sig(c) for c in cond_names])
    text_sig = _sig(text)
    if not cond_sig:
        cond_sig, text_sig = set().union(*[_sig(c, short=True) for c in cond_names]), _sig(text, short=True)
    if not (cond_sig & text_sig):
        fails.append("G3 condition not named")
    for w, ok in DESIGN_WORDS.items():
        if w in low and not ok(rec, fs):
            fails.append(f"G3 design word '{w}' not supported by record")
    # G4 banned language and doses
    for m in BANNED.finditer(text):
        fails.append(f"G4 banned word '{m.group(0)}'")
    if DOSE.search(text) or COUNT_DOSE.search(text):
        fails.append("G4 dose in text")
    # G5 label consistency: written text carries no result
    for m in RESULT_WORDS.finditer(" ".join(card[f] for f in TEXT_FIELDS if f != "question")):
        fails.append(f"G5 result word '{m.group(0)}' in written text")
    for m in QUESTION_RESULT.finditer(card["question"]):
        fails.append(f"G5 result word '{m.group(0)}' in question")
    # G9 direction: only on "effect reported" cards; grounded, no banned words or doses
    if "direction" in card:
        dtext = card["direction"] or ""
        if fs["label"] != "Single study, effect reported":
            fails.append("G9 direction given for a card without a reported effect")
        if not dtext.strip() or len(dtext) > MAX_LEN["direction"]:
            fails.append("G9 direction missing or too long")
        for n in NUM.findall(dtext):
            if n not in allowed and not re.search(rf"(?<![\d.]){re.escape(n)}(?![\d])", rec):
                fails.append(f"G9 number {n} not in record")
        for m in BANNED.finditer(dtext):
            fails.append(f"G9 banned word '{m.group(0)}'")
        if DOSE.search(dtext) or COUNT_DOSE.search(dtext):
            fails.append("G9 dose in text")
    # G6 seriousness floor (re-checked from facts)
    d = fs["design"]
    if d["participants"] < 30 or not (d["randomized"] or fs["comparators"]):
        fails.append("G6 below seriousness floor")
    # G7 sensitive topics (text check on top of the data exclusion)
    for m in SENSITIVE_TEXT.finditer(text):
        fails.append(f"G7 sensitive term '{m.group(0)}'")
    return fails


def surprise_sentence(fs: dict) -> str:
    p = fs["pair"]
    k, n = p["pair_trials"], p["condition_category_trials"]
    few = "only one" if k == 1 else f"only {k}"
    return (f"Of {n:,} trials in the registry on {_lower(p['condition_category'])}, "
            f"{few} tested {_lower(p['intervention_category'])}.")


def _lower(name: str) -> str:
    """Lowercase a MeSH name but keep acronyms: 'HIV Infections' -> 'HIV infections'."""
    return re.sub(r"[A-Za-z][A-Za-z0-9-]*", lambda m: m.group(0) if not re.search(r"[a-z]", m.group(0)) else m.group(0).lower(), name)


def assemble(card: dict, fs: dict, snapshot: str, rec: dict | None = None) -> dict:
    d = fs["design"]
    reg = registry_facts(rec or {})
    si = fs.get("status_info") or {}
    if fs["label"] == UPCOMING:
        found = upcoming_found(si, snapshot)
    elif fs["label"] == "Unclear":
        found = UNCLEAR[reg["unclear_reason"]].format(m=card["measured"])
    else:
        found = FOUND[fs["label"]].format(m=card["measured"])
    return {
        "nct": fs["nct"],
        "headline": card["headline"], "why": card["why"], "who": card["who"],
        "how": card["how"], "measured": card["measured"], "question": card["question"],
        "found": found, "direction": card.get("direction", ""),
        "label": fs["label"],
        "surprise": fs["surprise"],
        "why_surprising": surprise_sentence(fs),
        "intervention": fs["pair"]["intervention"], "condition": fs["pair"]["condition"],
        "condition_category": fs["pair"]["condition_category"],
        "intervention_category": fs["pair"]["intervention_category"],
        "tested": [t["name"] for t in fs["tested"]],
        "facts": {"participants": d["participants"], "randomized": d["randomized"],
                  "masking": d["masking"], "phase": "/".join(d["phases"]) or "n/a",
                  "year": (d["completed"] or "")[:4] if fs["label"] != UPCOMING else "",
                  "status": si.get("status", "COMPLETED"), "start": si.get("start", ""),
                  "expected_end": si.get("expected_end", ""),
                  "planned": bool(si.get("enrol_planned")) if fs["label"] == UPCOMING else False},
        "title": fs["title"],
        "links": fs["links"],
        "registry": reg,
        "snapshot": snapshot,
        "written": card.get("_drafted", ""),
    }


def _jsonl(pattern: str) -> list[dict]:
    out = []
    for p in sorted(WRITTEN.glob(pattern)):
        for line in p.read_text().splitlines():
            if line.strip():
                out.append(json.loads(line))
    return out


def load_written() -> list[dict]:
    """Written batches, with fields from extra-*.jsonl merged into their cards."""
    extra: dict[str, dict] = {}
    for x in _jsonl("extra-*.jsonl"):
        extra.setdefault(x["nct"], {}).update({k: v for k, v in x.items() if k != "nct"})
    out = []
    for w in _jsonl("batch-*.jsonl") + _jsonl("upcoming-*.jsonl"):
        if "skip" not in w and w["nct"] in extra:
            w = {**w, **extra[w["nct"]]}
        out.append(w)
    return out


def run(date: str) -> dict:
    sheets, recdir = {}, {}
    for d in (DATA / "shortlist" / date, DATA / "upcoming" / date):
        if (d / "shortlist.jsonl").exists():
            for line in (d / "shortlist.jsonl").read_text().splitlines():
                if line.strip():
                    f = json.loads(line)
                    sheets[f["nct"]], recdir[f["nct"]] = f, d / "records"
    cards, report = [], {"written": 0, "skipped": collections.Counter(), "failed": {},
                         "gate_fail_counts": collections.Counter(), "unknown_nct": []}
    seen = set()
    for w in load_written():
        nct = w["nct"]
        if nct in seen:
            report["failed"][nct] = ["duplicate entry"]
            continue
        seen.add(nct)
        if nct not in sheets:
            report["unknown_nct"].append(nct)
            continue
        if "skip" in w:
            report["skipped"][w["skip"] if w["skip"] in SKIP_REASONS else "invalid_reason"] += 1
            continue
        report["written"] += 1
        fs = sheets[nct]
        rec = (recdir[nct] / f"{nct}.json").read_text()
        fails = gates(w, fs, rec)
        if not fails and fs["label"] == "Single study, effect reported" and not w.get("direction"):
            fails = ["G9 direction missing for an effect-reported card"]
        if fails:
            report["failed"][nct] = fails
            for f in fails:
                report["gate_fail_counts"][f.split(" ")[0]] += 1
            continue
        cards.append(assemble(w, fs, date, json.loads(rec)))
    cards.sort(key=lambda c: -c["surprise"])
    report["published"] = len(cards)
    report["labels"] = dict(collections.Counter(c["label"] for c in cards))
    report["skipped"] = dict(report["skipped"])
    report["gate_fail_counts"] = dict(report["gate_fail_counts"])
    out = DATA / "cards" / date
    out.mkdir(parents=True, exist_ok=True)
    (out / "cards.json").write_text(json.dumps(cards, indent=1))
    (out / "gate-report.json").write_text(json.dumps(report, indent=1))
    return report


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--snapshot", default=None)
    a = ap.parse_args()
    rep = run(a.snapshot or latest_snapshot())
    print(json.dumps({k: v for k, v in rep.items() if k != "failed"}, indent=1))
    for nct, f in rep["failed"].items():
        print(f"FAIL {nct}: {'; '.join(f)}")


if __name__ == "__main__":
    main()
