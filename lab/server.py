"""Local lab only. Not copied into the application or enabled by any production setting."""
from pathlib import Path
from types import SimpleNamespace
import json
import os

import httpx
import psycopg
from psycopg import sql
from fastapi import FastAPI
from fastapi.responses import FileResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.staticfiles import StaticFiles
import uvicorn

import logout
import match_reasons_api
import registration
import report_gateway
import reports
import session_access

if os.environ.get("LL_LAB") != "isolated-demo" or os.getenv("SUPABASE_URL"):
    raise SystemExit("Run only in the dedicated lab without any Supabase credentials.")

ROOT = Path(__file__).parent
USERS = {"a@example.org": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
         "b@example.org": "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"}
ORIGIN = "http://127.0.0.1:5180"
FAKE = "https://local.invalid"
ALLOWED = {"ll_my_reports", "ll_create_report", "ll_create_with_photo", "ll_report_details",
           "ll_add_clues", "ll_found_summaries", "ll_match_reasons"}


def run_rpc(name, params, user_id):
    assert name in ALLOWED and user_id in USERS.values()
    host = "127.0.0.1" if os.getenv("LL_LAB_NATIVE") == "yes" else "database"
    port = 55438 if host == "127.0.0.1" else 5432
    with psycopg.connect(dbname="lostlink_e1_sandbox", user="postgres",
                         host=host, port=port, connect_timeout=3) as db:
        db.execute("set local role authenticated")
        db.execute("select set_config('request.jwt.claims', %s, true)",
                   (json.dumps({"sub": user_id, "is_anonymous": False}),))
        args = sql.SQL(",").join(sql.SQL("{} => %s").format(sql.Identifier(k)) for k in params)
        query = sql.SQL("select public.{}({})").format(sql.Identifier(name), args)
        return db.execute(query, list(params.values())).fetchone()[0]


def user(email):
    return {"id": USERS[email], "email": email, "email_confirmed_at": "2026-12-16T09:00:00+02:00"}


def provider(url, **kwargs):
    if url == FAKE + "/auth/v1/token":
        email = kwargs["json"].get("email")
        if email not in USERS or kwargs["json"].get("password") != "lab-only":
            return httpx.Response(401, json={"code": "invalid_credentials"})
        return httpx.Response(200, json={"access_token": "lab-" + email, "expires_in": 1800,
                                         "user": user(email)})
    email = kwargs["headers"].get("Authorization", "").removeprefix("Bearer lab-")
    if email not in USERS:
        return httpx.Response(401, json={"code": "bad_jwt"})
    if url == FAKE + "/auth/v1/user":
        return httpx.Response(200, json=user(email))
    if url == FAKE + "/auth/v1/logout":
        return httpx.Response(204)
    if url.startswith(FAKE + "/rest/v1/rpc/"):
        try:
            value = run_rpc(url.rsplit("/", 1)[-1], kwargs["json"], USERS[email])
            return httpx.Response(200, text=json.dumps(value))
        except psycopg.Error as exc:
            status = 409 if exc.sqlstate in ("23503", "23505") else 400
            return httpx.Response(status, json={"code": exc.sqlstate})
    return httpx.Response(404, json={})


# These aliases exist only in this separate lab process. The real modules stay unchanged.
adapter = SimpleNamespace(get=provider, post=provider, HTTPError=httpx.HTTPError, InvalidURL=httpx.InvalidURL)
for module in (logout, registration, session_access, report_gateway):
    module.httpx = adapter
session_access.SITE = ORIGIN
access = session_access.SessionAccess(FAKE, "local-lab")
app = FastAPI(title="LostLink · test local")
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1"])
app.include_router(registration.create_registration_router(access))
app.include_router(logout.create_logout_router(access))
app.include_router(reports.create_reports_router(access))
app.include_router(match_reasons_api.create_match_reasons_router(access))


@app.get("/")
def index():
    return FileResponse(ROOT / "demo.html", headers={"Cache-Control": "no-store"})


@app.get("/reportsApi.js")
def client_module():
    path = ROOT / "reportsApi.js"
    if os.getenv("LL_LAB_NATIVE") == "yes":
        path = ROOT.parent / "frontend/src/reportsApi.js"
    return FileResponse(path, media_type="text/javascript")


app.mount("/sprint2", StaticFiles(directory=ROOT / "sprint2", html=True), name="sprint2")


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1" if os.getenv("LL_LAB_NATIVE") == "yes" else "0.0.0.0",
                port=5180, access_log=False)
