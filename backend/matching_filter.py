"""US08 / J03. Build one comparison from trusted public.reports rows.

This module has no database, HTTP or authentication responsibilities. The
caller provides a current report and the opposite reports in its search scope.
Only the value of .payload may be used as model input. Never send the mapping.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from secrets import token_hex
from uuid import UUID

from matching_text import object_description


ACTIVE = ("pending_match", "searching")
OPPOSITE = {"lost": "found", "found": "lost"}


@dataclass(frozen=True)
class Comparison:
    """Keep exclusions and the short-lived candidate lookup on the server."""

    status: str
    payload: dict | None = field(default=None, repr=False)
    candidate_ids: dict[str, str] = field(default_factory=dict, repr=False)
    skipped: dict[int, str] = field(default_factory=dict)


def _identity(row):
    """Both UUIDs are required. Canonicalize before comparing accounts."""
    if not isinstance(row, Mapping):
        return None
    try:
        return UUID(str(row.get("id"))), UUID(str(row.get("owner_id")))
    except ValueError:
        return None


def _skip_reason(row, identity, source, source_ids, seen):
    if identity is None:
        return "invalid_identity"
    report_id, owner_id = identity
    if report_id == source_ids[0] or report_id in seen:
        return "duplicate"
    if owner_id == source_ids[1]:
        return "same_owner"
    if row.get("report_type") != OPPOSITE[source["report_type"]]:
        return "wrong_type"
    if row.get("status") not in ACTIVE:
        return "inactive"
    return None


def prepare_comparison(source: Mapping, candidates: Iterable[Mapping]) -> Comparison:
    """Accept either arrival order. Never make an empty or one-sided request.

    skipped uses zero-based positions in candidates, never raw IDs or text.
    An unusable description does not invalidate a photo-only report.
    """
    source_ids = _identity(source)
    if source_ids is None:
        return Comparison("invalid_identity")
    if source.get("report_type") not in ("lost", "found"):
        return Comparison("wrong_type")
    if source.get("status") not in ACTIVE:
        return Comparison("inactive")
    query = object_description(source)
    if not query:
        return Comparison("no_text")

    lookup, skipped, choices, seen = {}, {}, [], set()
    # The random part expires with this call. A counter distinguishes choices.
    request_tag = token_hex(8)
    for index, row in enumerate(candidates):
        identity = _identity(row)
        reason = _skip_reason(row, identity, source, source_ids, seen)
        if reason:
            skipped[index] = reason
            continue

        description = object_description(row)
        if not description:
            skipped[index] = "no_text"
            continue

        report_id, _ = identity
        seen.add(report_id)
        token = f"{request_tag}-{len(choices) + 1}"
        lookup[token] = str(report_id)
        choices.append({"token": token, "description": description})

    if not choices:
        return Comparison("no_candidates", skipped=skipped)
    return Comparison(
        status="ready",
        payload={
            "query": {"token": f"{request_tag}-0", "description": query},
            "candidates": choices,
        },
        candidate_ids=lookup,
        skipped=skipped,
    )
