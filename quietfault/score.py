"""Scores finished diagnoses against evaluation/answer_key.yaml. This is the
only module that opens the key, and it gets plain finished results."""

from __future__ import annotations

import yaml

from .devices import ROOT

KEY_FILE = ROOT / "evaluation" / "answer_key.yaml"


def diagnosis(row: dict) -> str:
    """The one check a user would be told to add: the recommendation for the
    smallest silent failure that has a working fix. 'none' if there is none."""
    for f in row["findings"]:
        if f["recommended"]:
            return " + ".join(f["recommended"])
    return "none"


def score(rows: list[dict]) -> list[dict]:
    key = yaml.safe_load(KEY_FILE.read_text())
    out = []
    for r in rows:
        k = key.get(r["id"])
        if k is None:  # the published firmware is a case study without a key
            continue
        named = diagnosis(r)
        first = r["findings"][0]["recommended"] if r["findings"] else None
        any_named = {g for f in r["findings"] for g in (f["recommended"] or [])}
        out.append({
            "id": r["id"], "split": r["split"], "change": k["change"], "expected": k["check"], "named": named,
            "correct": named == k["check"],
            "in_any_finding": k["check"] in any_named if k["check"] != "none" else not any_named,
            "smallest_has_fix": bool(first),
        })
    return out
