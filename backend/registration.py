"""LostLink auth routes. Registration and login share one server-side session store."""

from base64 import urlsafe_b64encode
from hashlib import sha256
from urllib.parse import urlsplit

import httpx
from fastapi import APIRouter, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.routing import APIRoute
from pydantic import Field, SecretStr
from starlette.exceptions import HTTPException

from auth_state import Signup, TemporaryStore
from login import Credentials, DENIED, Grant, password_login, read_grant, valid_id
from session_access import (
    MAX_AGE, SITE, SessionAccess, cookie_options, current_user_id, error, no_store, trusted_source,
)

CALLBACK = SITE + "/api/auth/callback"

PENDING = {
    "status": "check_email_or_sign_in",
    "authenticated": False,
    "message": "בדקו את תיבת הדוא״ל לאישור ההרשמה. אם כבר יש לכם חשבון, עברו לכניסה.",
}
FIELD_ERRORS = {
    "email": "יש להזין כתובת דוא״ל תקינה.",
    "password": "יש להזין לפחות 8 תווים.",
    "display_name": "יש להזין שם לתצוגה כטקסט.",
}


class Register(Credentials):
    password: SecretStr = Field(min_length=8)
    display_name: str = ""


def invalid(fields: dict[str, str]) -> JSONResponse:
    return JSONResponse({"code": "invalid_fields", "fields": fields}, status_code=422)


class AuthRoute(APIRoute):
    """Keep validation failures local to auth. Default 422 details can echo passwords."""

    def get_route_handler(self):
        handler = super().get_route_handler()
        field_errors = FIELD_ERRORS
        if self.operation_id == "login":
            field_errors = {"email": FIELD_ERRORS["email"], "password": "יש להזין סיסמה."}

        async def protected(request: Request):
            media_type = request.headers.get("content-type", "").partition(";")[0]
            try:
                # The PKCE callback is an email navigation, never an authenticated write.
                if request.method not in ("GET", "HEAD") and not trusted_source(request):
                    response = error(403)
                elif (
                    request.method == "POST"
                    and media_type.strip().lower() != "application/json"
                ):
                    response = invalid({"email": "יש לשלוח את הטופס בפורמט JSON."})
                else:
                    response = await handler(request)
            except HTTPException as exc:
                # An undecodable byte sequence fails before JSON field validation.
                if exc.status_code != 400:
                    raise
                response = invalid({"email": "יש לבדוק את שדות הבקשה."})
            except RequestValidationError as exc:
                fields = {}
                for item in exc.errors():
                    name = item["loc"][-1]
                    if name in field_errors:
                        fields[name] = field_errors[name]
                response = invalid(fields or {"email": "יש לבדוק את שדות הבקשה."})
            return no_store(response)

        return protected


def registration_error(status: int, data: dict) -> JSONResponse | None:
    """Returning None means that the caller should show the generic pending message."""
    code = data.get("error_code") or data.get("code")
    if status == 429 or code in (
        "over_email_send_rate_limit",
        "over_request_rate_limit",
    ):
        return error(429)
    if status in (400, 409, 422):
        if (
            code in ("user_already_exists", "email_exists")
            or data.get("msg") == "User already registered"
        ):
            return None
        if code == "email_address_invalid":
            return invalid({"email": FIELD_ERRORS["email"]})
        if code == "weak_password":
            return invalid(
                {"password": "יש לבחור סיסמה חזקה יותר באורך 8 תווים לפחות."}
            )
    if status not in (200, 201) or not valid_id(data.get("id")):
        return error(503)
    # The project's "Confirm email" setting must be on. Never forward a token.
    if data.get("access_token") or data.get("refresh_token") or data.get("session"):
        return error(503)
    return None


def create_registration_router(access: SessionAccess) -> APIRouter:
    router = APIRouter(prefix="/api/auth", route_class=AuthRoute)
    signups = TemporaryStore[Signup]()
    supabase_url, publishable_key = access.supabase_url, access.publishable_key

    def auth_post(action: str, params: dict, payload: dict) -> tuple[int, dict]:
        # The destination is configured by the backend, never by the form or Host header.
        try:
            url = urlsplit(supabase_url)
            if url.scheme != "https" or not url.hostname or not publishable_key:
                return 503, {}
            res = httpx.post(
                f"{supabase_url}/auth/v1/{action}",
                headers={"apikey": publishable_key},
                params=params,
                json=payload,
                timeout=10,
                follow_redirects=False,
            )
            if res.status_code == 429:
                return 429, {}
            data = res.json()
            if isinstance(data, dict):
                return res.status_code, data
        except (httpx.HTTPError, httpx.InvalidURL, ValueError):
            pass
        return 503, {}

    def identity(user_id: str) -> dict:
        return {"authenticated": True, "user": {"id": user_id}}

    def issue_session(request: Request, grant: Grant, response):
        if not access.issue(request, grant.session, grant.ttl, response):
            return error(503)
        if pending := request.cookies.get("ll_signup"):
            signups.get(pending, consume=True)
            response.delete_cookie("ll_signup", **cookie_options())
        return response

    @router.post(
        "/login",
        tags=["US02"],
        operation_id="login",
        responses={
            200: {
                "description": "Signed in. The session cookie is HttpOnly.",
                "content": {"application/json": {"example": {
                    "authenticated": True,
                    "user": {"id": "00000000-0000-4000-8000-000000000001"},
                }}},
            },
            401: {
                "description": "Sign-in refused",
                "content": {"application/json": {"example": DENIED}},
            },
            403: {"description": "Origin refused"},
            422: {"description": "Invalid fields"},
            429: {"description": "Wait before trying again"},
            503: {"description": "Authentication service unavailable"},
        },
    )
    def login(form: Credentials, request: Request):
        """Sign in with a confirmed email address and password."""
        status, grant = password_login(form, auth_post)
        if status == 401:
            return JSONResponse(DENIED, status_code=401)
        if grant is None:
            return error(status)
        return issue_session(request, grant, JSONResponse(identity(grant.session.user_id)))

    @router.post(
        "/register",
        tags=["US01"],
        status_code=202,
        operation_id="register",
        responses={
            202: {
                "description": "Check your email or sign in.",
                "content": {"application/json": {"example": PENDING}},
            },
            403: {"description": "Origin refused"},
            422: {
                "description": "Invalid fields",
                "content": {
                    "application/json": {
                        "example": {
                            "code": "invalid_fields",
                            "fields": {
                                "email": FIELD_ERRORS["email"],
                                "password": FIELD_ERRORS["password"],
                            },
                        }
                    }
                },
            },
            429: {"description": "Wait before trying again"},
            503: {"description": "Authentication service unavailable"},
        },
    )
    def register(form: Register, request: Request):
        """Register by email. No authenticated session is issued at this step."""
        handle = request.cookies.get("ll_signup")
        pending = signups.get(handle)
        if not pending or pending.email != form.email:
            pending = Signup(form.email)
            handle = None

        digest = sha256(pending.verifier.encode()).digest()
        payload = {
            "email": form.email,
            "password": form.password.get_secret_value(),
            "code_challenge_method": "s256",
            "code_challenge": urlsafe_b64encode(digest).decode().rstrip("="),
        }
        if name := form.display_name.strip():
            payload["data"] = {"display_name": name}

        # Supabase Auth enforces uniqueness, including concurrent requests. No upsert.
        status, data = auth_post("signup", {"redirect_to": CALLBACK}, payload)
        failure = registration_error(status, data)
        if failure is not None:
            return failure

        response = JSONResponse(PENDING, status_code=202)
        if handle is None:
            handle = signups.put(pending, MAX_AGE)
            if handle is None:
                return error(503)
            response.set_cookie("ll_signup", handle, max_age=MAX_AGE, **cookie_options())
        return response

    @router.get(
        "/callback",
        tags=["US01"],
        operation_id="confirmEmail",
        status_code=303,
        response_class=RedirectResponse,
        responses={503: {"description": "Service unavailable"}},
    )
    def confirm_email(request: Request, code: str | None = None):
        """Exchange the one-time code only in the browser that requested registration."""
        back = RedirectResponse("/", status_code=303)
        handle = request.cookies.get("ll_signup")
        if not handle or not code or len(code) > 1024:
            return back
        with signups.claim(handle) as pending:
            if not pending:
                return back
            status, data = auth_post(
                "token",
                {"grant_type": "pkce"},
                {"auth_code": code, "code_verifier": pending.verifier},
            )
            if status in (400, 401, 403, 404, 422):
                return back
            if status != 200:
                return error(503)
            try:
                grant = read_grant(data, pending.email)
            except ValueError:
                return error(503)

            # Only one callback can consume this pending confirmation.
            if not grant or not signups.get(handle, consume=True):
                return back
            return issue_session(request, grant, back)

    private = access.private_router()

    @private.get(
        "/session",
        tags=["US01", "US02"],
        operation_id="getSession",
        responses={
            401: {"description": "No active session"},
            403: {"description": "Origin refused"},
            503: {"description": "Session verification unavailable"},
        },
    )
    def get_session(request: Request):
        """Return the identity confirmed by the server for this request."""
        return identity(current_user_id(request))

    router.include_router(private)
    return router
