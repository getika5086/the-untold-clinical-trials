"""Text helpers shared by the shortlist and the gates."""

from __future__ import annotations

import re

# Doses: "5 mg", "0.5mg/kg", "100 IU", "2 x 10^6 cells", "10 mL", "0.1%".
DOSE = re.compile(
    r"(?<![\w.])\d+(?:[.,]\d+)?(?:\s*(?:-|to)\s*\d+(?:[.,]\d+)?)?[\s-]*"
    r"(?:mg|mcg|µg|ug|ng|g|kg|iu|units?|u|ml|l|mmol|meq|%|cells?)"
    r"(?:\s*/\s*(?:kg|m2|m²|day|d|dose|ml|h|hr|hour|week|wk))?(?![a-z0-9])",
    re.I)


# Cell and viral-particle counts: "2 x 10^6 cells/kg", "1×10^9 vp".
COUNT_DOSE = re.compile(
    r"(?<![\w.])\d+(?:[.,]\d+)?\s*[x×]\s*10\s*\^?\s*\d+\s*(?:cells?|vp|pfu|cfu)?(?:\s*/\s*kg)?",
    re.I)


def strip_doses(s: str) -> str:
    out = DOSE.sub("", COUNT_DOSE.sub("", s or ""))
    out = re.sub(r"\(\s*\)", "", out)
    return re.sub(r"\s{2,}", " ", out).strip(" ,;-")


def clip(s: str, n: int) -> str:
    s = re.sub(r"\s+", " ", s or "").strip()
    return s if len(s) <= n else s[: n - 1].rsplit(" ", 1)[0] + "…"
