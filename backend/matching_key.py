"""US10 / J04. Identify one versioned loss/find pair on the server."""

from collections.abc import Mapping
from typing import NamedTuple
from uuid import UUID


class PairKey(NamedTuple):
    """Column order of lostlink_private.comparisons in migration 006."""

    loss_id: str
    loss_version: int
    found_id: str
    found_version: int

    def __repr__(self) -> str:
        # Do not include report IDs in an accidental repr of a job or result.
        return "PairKey(<internal>)"


def _report_id(value: object) -> str:
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, str):
        try:
            parsed = UUID(value)
        except ValueError:
            pass
        else:
            if value.lower() in (str(parsed), parsed.hex):
                return str(parsed)
    raise ValueError("invalid_report_id")


def _version(value: object) -> int:
    # match_version is a positive PostgreSQL bigint. True must not mean 1.
    if type(value) is not int or not 1 <= value <= 2**63 - 1:
        raise ValueError("invalid_report_version")
    return value


def pair_key(loss_id: str | UUID, lv: int, found_id: str | UUID, fv: int) -> PairKey:
    """Worker entry point. The caller orders the reports by role before calling.

    claim_job supplies canonical UUID strings in 'id' and match_version in 'v'.
    Never send this tuple to the text provider.
    """
    loss, found = _report_id(loss_id), _report_id(found_id)
    if loss == found:
        raise ValueError("same_report")
    return PairKey(loss, _version(lv), found, _version(fv))


def build_pair_key(first: Mapping, second: Mapping) -> PairKey:
    """For two eligible public.reports rows in either arrival order."""
    if not isinstance(first, Mapping) or not isinstance(second, Mapping):
        raise ValueError("invalid_report")
    kinds = first.get("report_type"), second.get("report_type")
    if kinds == ("lost", "found"):
        loss, found = first, second
    elif kinds == ("found", "lost"):
        loss, found = second, first
    else:
        raise ValueError("expected_lost_and_found")

    return pair_key(loss.get("id"), loss.get("match_version"),
                    found.get("id"), found.get("match_version"))
