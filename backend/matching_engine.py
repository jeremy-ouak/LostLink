"""US08 / J05. Server-only entry points for the US10 worker."""

from dataclasses import dataclass

import matching_gemini
from matching_key import pair_key
from matching_text import object_description

__all__ = ["pair_key", "compare_text", "rank_text"]


@dataclass(frozen=True, repr=False)
class Match:
    """Two short extracts for internal review, never a public explanation."""

    label: str
    evidence: tuple[str, str]


def _excerpt(value, description):
    # Complete words only. A fragment of a longer Hebrew word is not evidence.
    return (isinstance(value, str) and 0 < len(value) <= 160 and value == value.strip()
            and f" {value} " in f" {description} ")


def _ranked(rows, query, candidates, labels):
    seen = set()
    ranked = []
    for row in rows:
        if not isinstance(row, dict) or set(row) != {"label", "evidence"}:
            raise ValueError("invalid_match")
        alias = row["label"]
        if not isinstance(alias, str) or alias not in candidates or alias in seen:
            raise ValueError("invalid_candidate")
        evidence = row["evidence"]
        if (not isinstance(evidence, list) or len(evidence) != 2
                or not _excerpt(evidence[0], query)
                or not _excerpt(evidence[1], candidates[alias])):
            raise ValueError("invalid_evidence")
        seen.add(alias)
        ranked.append(Match(labels[alias], tuple(evidence)))
    return ranked


def rank_text(text: str, choices: dict[str, str], *, api_key=None) -> list[Match]:
    """Read eligible descriptions. Retain ranking and evidence only on the server.

    Eligibility (opposite report types, owners and active states) is checked
    by the caller. The worker sends strings, so apply J03's text filter here.
    """
    if not isinstance(choices, dict) or not isinstance(text, str):
        raise ValueError("invalid_batch")
    if not choices:
        return []
    query = object_description({"description": text})
    if not query:
        raise ValueError("no_query_text")
    candidates, labels = {}, {}
    for label, raw in choices.items():
        if not isinstance(label, str) or not label or not isinstance(raw, str):
            raise ValueError("invalid_choice")
        cleaned = object_description({"description": raw})
        if not cleaned:
            # The worker records each omitted label as a negative. Require the
            # caller to exclude non-comparable reports before forming the batch.
            raise ValueError("no_candidate_text")
        # Re-label locally even when the caller used stable IDs as keys.
        alias = f"c{len(candidates)}"
        candidates[alias] = cleaned
        labels[alias] = label
    rows = matching_gemini.generate(query, candidates, api_key=api_key)
    return _ranked(rows, query, candidates, labels)


def compare_text(text: str, choices: dict[str, str]) -> list[str]:
    """Daniel's worker expects distinct labels only. Let failures propagate."""
    return [match.label for match in rank_text(text, choices)]
