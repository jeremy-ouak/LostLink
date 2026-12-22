"""Only called through SessionAccess.private_router. Supabase acts as this user."""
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
    return {key: result[key] for key in keys}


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
    if not all(result.get(k) == v for k, v in expected.items()):
        return unavailable()
    return expected
