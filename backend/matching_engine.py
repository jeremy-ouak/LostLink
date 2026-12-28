"""US08 / J05 and J06. Server-only entry points for the US10 worker."""

import matching_gemini
from matching_key import pair_key
from matching_text import object_description
from matching_validation import Match, validate_matches

__all__ = ["pair_key", "compare_text", "rank_text"]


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
    return validate_matches(rows, query, candidates, labels)


def compare_text(text: str, choices: dict[str, str]) -> list[str]:
    """Daniel's worker expects distinct labels only. Let failures propagate."""
    return [match.label for match in rank_text(text, choices)]
