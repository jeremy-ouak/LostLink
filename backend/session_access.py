"""B2. One server-side session registry for login, confirmation and private routes."""

import os
from datetime import datetime
from urllib.parse import urlsplit

import httpx
from fastapi import APIRouter, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException

from auth_state import Session, TemporaryStore

LOCAL_SITE = "http://localhost:5173"
MAX_AGE = 3600
ERRORS = {
    401: ("not_authenticated", "יש להיכנס לחשבון כדי להמשיך."),
    403: ("forbidden", "הבקשה אינה מורשית."),
    429: ("too_many_requests", "בוצעו יותר מדי ניסיונות. נסו שוב מאוחר יותר."),
    503: ("temporarily_unavailable", "שירות האימות אינו זמין כרגע. נסו שוב מאוחר יותר."),
}


def site_origin(value: str) -> str:
    """Use a configured origin, independent of untrusted request headers."""
    value = value.rstrip("/")
    if value == LOCAL_SITE:
        return value
    parsed = urlsplit(value)
    if (
        parsed.scheme != "https" or not parsed.hostname or parsed.username is not None
        or parsed.password is not None or value != "https://" + parsed.netloc
        or "\\" in value or any(c.isspace() for c in value)
        or parsed.port == 0
    ):
        raise ValueError("LOSTLINK_SITE_URL must be the local site or one HTTPS origin")
    return value


SITE = site_origin(os.environ.get("LOSTLINK_SITE_URL", LOCAL_SITE))


def cookie_options() -> dict:
    return {
        "httponly": True, "samesite": "lax", "path": "/api",
        "secure": SITE.startswith("https://"),
    }


def trusted_source(request: Request) -> bool:
    """Apply the same origin policy before every write, including login."""
    allowed = {SITE}
    if SITE == LOCAL_SITE:
        allowed.add("http://localhost:8000")  # local Swagger
    origins = request.headers.getlist("origin")
    if "cross-site" in request.headers.getlist("sec-fetch-site"):
        return False
    if not origins:
        return request.method in ("GET", "HEAD", "OPTIONS")
    return len(origins) == 1 and origins[0] in allowed


def error(status: int) -> JSONResponse:
    code, message = ERRORS[status]
    return JSONResponse({"code": code, "message": message}, status_code=status)


def no_store(response):
    response.headers["Cache-Control"] = "no-store"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


def current_user_id(request: Request) -> str:
    """Only use the identity installed by private_router. Never read it from input."""
    user_id = getattr(request.state, "lostlink_user_id", None)
    if not user_id:
        raise HTTPException(401, "Authentication required", headers={"Cache-Control": "no-store"})
    return user_id


class SessionAccess:
    def __init__(self, supabase_url: str, publishable_key: str):
        self.supabase_url = supabase_url.rstrip("/")
        self.publishable_key = publishable_key
        self.store = TemporaryStore[Session]()

    def issue(self, request: Request, session: Session, ttl: int, response) -> bool:
        ttl = min(ttl, MAX_AGE)
        handle = self.store.put(session, ttl, replace=request.cookies.get("ll_session"))
        if not handle:
            return False
        response.set_cookie("ll_session", handle, max_age=ttl, **cookie_options())
        return True

    def revoke(self, handle: str | None) -> Session | None:
        """Invalidate only this local handle. B4 can then sign out at the provider."""
        return self.store.get(handle, consume=True)

    def _verify_provider(self, session: Session) -> int:
        # A gateway failure must neither unlock private data nor log the user out.
        try:
            url = urlsplit(self.supabase_url)
            if url.scheme != "https" or not url.hostname or not self.publishable_key:
                return 503
            result = httpx.get(
                self.supabase_url + "/auth/v1/user",
                headers={
                    "apikey": self.publishable_key,
                    "Authorization": "Bearer " + session.access_token,
                },
                timeout=5,
                follow_redirects=False,
            )
            if result.status_code >= 500 or result.status_code == 429:
                return 503
            data = result.json()
        except (httpx.HTTPError, httpx.InvalidURL, ValueError):
            return 503
        if not isinstance(data, dict):
            return 503
        if result.status_code != 200:
            code = data.get("error_code") or data.get("code")
            if result.status_code in (400, 401, 403, 404, 422) and code in (
                "bad_jwt", "session_not_found", "session_expired",
                "user_not_found", "user_banned", "email_not_confirmed",
            ):
                return 401
            if result.status_code == 401 and data.get("msg") in ("Invalid JWT", "JWT expired"):
                return 401
            return 503
        if data.get("error") or data.get("error_code") or not isinstance(data.get("id"), str):
            return 503
        if not data["id"] or "email_confirmed_at" not in data:
            return 503
        if data["id"] != session.user_id or data["email_confirmed_at"] is None:
            return 401
        try:
            stamp = datetime.fromisoformat(data["email_confirmed_at"])
        except (ValueError, TypeError):
            return 503
        return 200 if stamp.tzinfo is not None else 503

    def verify(self, handle: str | None) -> tuple[int, str | None]:
        session = self.store.get(handle)
        if session is None:
            return 401, None
        result = self._verify_provider(session)
        if result == 401:
            self.revoke(handle)
        # A logout, rotation or expiry may have happened during the network call.
        if self.store.get(handle) is not session:
            return 401, None
        if result != 200:
            return 503, None
        return 200, session.user_id

    def private_router(self, **options) -> APIRouter:
        """Authenticate every route in this router before parsing the request body."""
        access = self

        class PrivateRoute(APIRoute):
            def get_route_handler(self):
                endpoint = super().get_route_handler()

                async def guarded(request: Request):
                    if not trusted_source(request):
                        return no_store(error(403))
                    try:
                        status, uid = await run_in_threadpool(
                            access.verify, request.cookies.get("ll_session")
                        )
                    except OSError:
                        return no_store(error(503))
                    if status != 200:
                        return no_store(error(status))
                    request.state.lostlink_user_id = uid
                    try:
                        response = await endpoint(request)
                    except RequestValidationError:
                        # Default FastAPI errors can include the original input.
                        response = JSONResponse({"code": "invalid_fields"}, status_code=422)
                    except HTTPException as exc:
                        if exc.status_code in ERRORS:
                            response = error(exc.status_code)
                        else:
                            response = JSONResponse(
                                {"code": "request_failed"}, status_code=exc.status_code
                            )
                    return no_store(response)

                return guarded

        return APIRouter(route_class=PrivateRoute, **options)
