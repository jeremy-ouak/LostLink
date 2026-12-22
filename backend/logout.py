"""US02 / B4. Close this browser session even if Supabase cannot be reached."""

from time import sleep
from urllib.parse import urlsplit

import httpx
from fastapi import APIRouter, Request, Response
from starlette.background import BackgroundTask

from auth_state import Session
from session_access import SessionAccess, cookie_options, error, no_store, trusted_source


def notify_provider(access: SessionAccess, session: Session) -> None:
    """Best effort, after local revocation. No persistent queue or token logging."""
    try:
        url = urlsplit(access.supabase_url)
    except ValueError:
        return
    if (
        url.scheme != "https" or not url.hostname or url.username is not None
        or url.query or url.fragment or not access.publishable_key
    ):
        return
    for attempt in range(2):
        try:
            response = httpx.post(
                access.supabase_url + "/auth/v1/logout",
                params={"scope": "local"},
                headers={
                    "apikey": access.publishable_key,
                    "Authorization": "Bearer " + session.access_token,
                },
                follow_redirects=False,
                timeout=4,
            )
            # Do not repeat a successful request, a denial or a rate-limited request.
            if response.status_code < 500:
                return
        except (httpx.InvalidURL, ValueError):
            return
        except httpx.HTTPError:
            pass
        if attempt == 0:
            sleep(0.5)


def create_logout_router(access: SessionAccess) -> APIRouter:
    # No private_router here. A missing session is a successful, idempotent logout.
    router = APIRouter(prefix="/api/auth", tags=["US02"])

    @router.post(
        "/logout",
        operation_id="logout",
        status_code=204,
        response_class=Response,
        responses={
            204: {"description": "No active LostLink session for this cookie."},
            403: {"description": "Origin refused."},
            503: {"description": "Local revocation could not be confirmed. Retry."},
        },
    )
    def logout(request: Request):
        if not trusted_source(request):
            return no_store(error(403))
        handle = request.cookies.get("ll_session")
        try:
            session = access.revoke(handle)
            if handle and access.store.get(handle) is not None:
                return no_store(error(503))
        except (OSError, RuntimeError, ValueError):
            # Keep the cookie for another attempt. Do not claim that logout succeeded.
            return no_store(error(503))

        result = Response(status_code=204)
        result.delete_cookie("ll_session", **cookie_options())
        if session is not None:
            result.background = BackgroundTask(notify_provider, access, session)
        return no_store(result)

    return router
