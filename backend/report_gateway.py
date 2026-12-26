"""Only called through SessionAccess.private_router. Supabase acts as this user."""
import re
from datetime import datetime
from uuid import UUID

import httpx
from fastapi import HTTPException
from fastapi.responses import JSONResponse

from session_access import current_user_id, error


def invalid(fields):
    return JSONResponse({"code": "invalid_fields", "fields": fields}, 422)


def unavailable():
    return JSONResponse({"code": "save_unconfirmed"}, 502)


def rpc(access, request, name, payload):
    user_id = current_user_id(request)
    session = access.store.get(request.cookies.get("ll_session"))
    if not session or session.user_id != user_id:
        return error(401)
    try:
        response = httpx.post(
            access.supabase_url + "/rest/v1/rpc/" + name,
            headers={"apikey": access.publishable_key, "Authorization": "Bearer " + session.access_token},
            json=payload, follow_redirects=False, timeout=7,
        )
        if response.status_code == 401:
            return error(401)
        if response.status_code == 429:
            return error(429)
        if response.status_code == 200 and not response.content:
            return None
        result = response.json()
    except (httpx.HTTPError, httpx.InvalidURL, ValueError):
        return unavailable()
    if response.status_code == 200:
        return result if result is None or isinstance(result, dict) else unavailable()
    code = result.get("code") if isinstance(result, dict) else None
    if response.status_code in (400, 409):
        if code == "23503" and name.startswith("ll_create"):
            return invalid({"category_code": "invalid"})
        if code == "23505" and name == "ll_add_clues":
            return JSONResponse({"code": "already_completed"}, 409)
        if code in ("23514", "22023", "22P02"):
            return invalid({"data": "invalid"})
    # Never forward database error details or assume a timed-out write failed.
    return unavailable()


ACTIVE = ("pending_match", "searching")
STATES = (*ACTIVE, "awaiting_return", "cancelled", "returned")
JOBS = ("pending", "processing", "completed", "failed")
CARD = ("report_id", "report_type", "category_code", "event_start", "status", "match_status")


def valid_card(row):
    if not isinstance(row, dict) or not all(isinstance(row.get(k), str) for k in CARD):
        return False
    try:
        return (str(UUID(row["report_id"])) == row["report_id"]
                and datetime.fromisoformat(row["event_start"]).tzinfo is not None
                and row["report_type"] in ("lost", "found")
                and row["status"] in STATES and row["match_status"] in JOBS
                and bool(re.fullmatch(r"[a-z0-9_-]{1,40}", row["category_code"])))
    except ValueError:
        return False


def my_reports(result):
    if isinstance(result, JSONResponse):
        return result
    rows = result.get("reports") if isinstance(result, dict) else None
    if not isinstance(rows, list) or not all(map(valid_card, rows)):
        return unavailable()
    return {"reports": [{k: row[k] for k in CARD} for row in rows]}


def details(result, report_id):
    if isinstance(result, JSONResponse):
        return result
    if result is None:
        raise HTTPException(404)
    keys = ("report_id", "report_type", "status", "match_status", "needs_more_clues",
            "category_code", "event_start", "event_end", "description",
            "location_kind", "location_label", "has_photo")
    if result.get("report_id") != str(report_id) or not all(k in result for k in keys):
        return unavailable()
    if any(v is not None and not isinstance(v, (str, bool)) for k, v in result.items() if k in keys):
        return unavailable()
    data = {key: result[key] for key in keys}
    if not valid_card(data) or not isinstance(data["needs_more_clues"], bool):
        return unavailable()
    data["allowed_actions"] = []
    if data["status"] in ACTIVE:
        if data["report_type"] == "lost":
            data["allowed_actions"].append("read_summaries")
        elif data["needs_more_clues"]:
            data["allowed_actions"].append("complete_clues")
    if data["report_type"] == "found":
        summary = found_summary(data)
        if summary is None:
            return unavailable()
        data["summary"] = summary
    return data


def receipt(result, data):
    if isinstance(result, JSONResponse):
        return result
    try:
        report_id = str(UUID(result["report_id"]))
    except (KeyError, TypeError, ValueError, AttributeError):
        return unavailable()
    expected = {"report_id": report_id, "report_type": data.report_type,
                "status": "pending_match", "match_status": "pending",
                "needs_more_clues": data.report_type == "found" and not data.private_clues}
    if not isinstance(result.get("needs_more_clues"), bool) or any(
        result.get(key) != value for key, value in expected.items()
    ):
        return unavailable()
    if data.report_type == "found":
        # Use the server-validated category only after a confirmed create.
        expected["summary"] = {"report_type": "found", "category_code": data.category_code}
    return expected


def found_summary(item):
    """Only two fields may cross the account boundary, including in future RPC versions."""
    if not isinstance(item, dict) or item.get("report_type") != "found":
        return None
    code = item.get("category_code")
    if not isinstance(code, str) or not re.fullmatch(r"[a-z0-9_-]{1,40}", code):
        return None
    return {"report_type": "found", "category_code": code}


def summaries(result, loss_id):
    if isinstance(result, JSONResponse):
        return result
    if result is None:
        raise HTTPException(404)
    if result.get("loss_id") != str(loss_id) or not isinstance(result.get("summaries"), list):
        return unavailable()
    items = [found_summary(item) for item in result["summaries"]]
    if None in items:
        return unavailable()
    return {"summaries": items}
