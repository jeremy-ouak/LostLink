"""B5. Check two dedicated test accounts against this container's LostLink API.

Default mode requires the real E4 GET described in docs/B2-session.md.
--status checks only the local schema. --sessions checks authentication only.
No registration, admin access, form submission or report modification.
"""
import argparse
import asyncio
from getpass import GetPassWarning, getpass
from http.cookies import SimpleCookie
import os
import re
import sys
import warnings

import httpx

from check_login import LOGIN, SESSION, matches_contract
from check_logout import LOGOUT

BASE = "http://127.0.0.1:8000"
SITE = os.getenv("LOSTLINK_SITE_URL", "http://localhost:5173").rstrip("/")
REPORTS = "/api/reports/"
COOKIE = "ll_session"


class CheckFailed(Exception):
    """Only fixed, non-sensitive messages may leave the checker."""


def require(condition, message):
    if not condition:
        raise CheckFailed(message)


async def available(client):
    schema = await client.get("/openapi.json")
    require(schema.status_code == 200, "Schema local inaccessible.")
    paths = schema.json().get("paths", {})
    for path, method in ((LOGIN, "post"), (SESSION, "get"), (LOGOUT, "post")):
        require(method in paths.get(path, {}), "Verifier les routes US02 et reconstruire le backend.")
    return any(re.fullmatch(re.escape(REPORTS) + r"\{\w+\}", path) and "get" in methods
               for path, methods in paths.items())


def check_status(reply, label, expected):
    print(f"{label} -> {reply.status_code}")
    require(reply.status_code == expected, "Statut inattendu. Verifier la derniere etape.")
    require(reply.headers.get("cache-control") == "no-store", "Reponse privee sans no-store.")


def denied(reply, status):
    # B2 maps a missing or inaccessible report to the same generic 404.
    # Compare the whole response. A denial with a private field is still a failure.
    expected = {
        401: {"code": "not_authenticated", "message": "יש להיכנס לחשבון כדי להמשיך."},
        404: {"code": "request_failed"},
    }
    require(reply.json() == expected[status], "Reponse de refus inattendue.")


def has_marker(data, marker):
    """Match only a value from the known test record, never an object key."""
    if isinstance(data, str):
        return marker in data
    if isinstance(data, dict):
        return any(has_marker(v, marker) for v in data.values())
    if isinstance(data, list):
        return any(has_marker(v, marker) for v in data)
    return False


async def confirm(client, identity, label):
    reply = await client.get(SESSION)
    check_status(reply, label, 200)
    require(reply.json() == identity, "Identite de session incoherente.")


async def sign_in(client, pair, label):
    email, password = pair
    reply = await client.post(LOGIN, json={"email": email, "password": password})
    check_status(reply, "Connexion " + label, 200)
    data = reply.json()
    require(matches_contract(data) and client.cookies.get(COOKIE), "Connexion incomplete.")
    await confirm(client, data, "Session " + label)
    return data


async def sign_out(client, label):
    reply = await client.post(LOGOUT)
    check_status(reply, "Sortie " + label, 204)
    require(not reply.content and COOKIE not in client.cookies, "Sortie non confirmee.")


def same_cookie(reply, original):
    sent = SimpleCookie(reply.request.headers.get("cookie", ""))
    require(COOKIE in sent and sent[COOKIE].value == original, "Cookie attendu non transmis.")


async def run(a, b, old, first, second, report=None):
    """Only test sessions created here are closed. The old client never signs in."""
    require(first[0].casefold() != second[0].casefold(), "Utiliser deux comptes distincts.")
    if report is not None:
        reference, marker = report
        require(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,127}", reference)
                and len(marker.strip()) >= 6 and marker not in reference, "Donnees de test a verifier.")
        path = REPORTS + reference
    try:
        owner = await sign_in(a, first, "A")
        other = await sign_in(b, second, "B")
        require(owner != other and a.cookies[COOKIE] != b.cookies[COOKIE], "Identites non distinctes.")
        if report is not None:
            own = await a.get(path)
            same_cookie(own, a.cookies[COOKIE])
            check_status(own, "1. A proprietaire", 200)
            data = own.json()
            require(isinstance(data, dict) and has_marker(data, marker)
                    and str(data.get("report_id", data.get("id", reference))) == reference,
                    "Le contenu ne correspond pas au signalement test de A.")
            foreign = await b.get(path)
            same_cookie(foreign, b.cookies[COOKIE])
            check_status(foreign, "2. B sur le meme signalement", 404)
            denied(foreign, 404)

        # Copy this test account's cookie in memory only, before the server expires it.
        original = a.cookies[COOKIE]
        old.cookies.update(a.cookies)
        await sign_out(a, "A")
        if report is not None:
            stale = await old.get(path)
            same_cookie(stale, original)
            check_status(stale, "3. Ancienne session A sur le meme signalement", 401)
            denied(stale, 401)
        stale = await old.get(SESSION)
        same_cookie(stale, original)
        check_status(stale, "Ancienne session A", 401)
        denied(stale, 401)
        await confirm(b, other, "Session B apres la sortie de A")
    finally:
        # Try both cleanups, including when an earlier check failed.
        failed = False
        for client, name in ((a, "A"), (b, "B")):
            if COOKIE in client.cookies:
                try:
                    await sign_out(client, name)
                except (CheckFailed, httpx.HTTPError):
                    failed = True
        require(not failed, "Verifier la fermeture des sessions de test.")


def read_inputs(sessions_only):
    if not sys.stdin.isatty():
        raise CheckFailed("Terminal interactif requis. Relancer sans -T.")
    with warnings.catch_warnings():
        warnings.simplefilter("error", GetPassWarning)
        def masked(label, trim=True):
            value = getpass(label + " (masque) : ")
            value = value.strip() if trim else value
            require(value, "Saisie incomplete.")
            return value

        report = None if sessions_only else (
            masked("Reference du signalement test de A"), masked("Repere unique de sa description"),
        )
        pairs = [(masked("E-mail test " + who), masked("Mot de passe " + who, False)) for who in "AB"]
        return pairs[0], pairs[1], report


async def check(status=False, sessions=False):
    def browser():
        return httpx.AsyncClient(base_url=BASE, headers={"Origin": SITE}, timeout=15,
                                 follow_redirects=False, trust_env=False)

    async with browser() as a, browser() as b, browser() as old:
        if not sessions:
            if not await available(a):
                print("B5 EN ATTENTE - GET /api/reports/{report_id} absent du schema local.")
                print("Verifier E4 avec Daniel. Aucun identifiant demande.")
                return 3
            if status:
                print("GET prive detecte. Lecture E4 encore a tester.")
                return 0
        await run(a, b, old, *read_inputs(sessions))
        if sessions:
            print("Sessions A/B OK - lecture E4 non testee. B5 reste ouverte.")
        else:
            print("B5 - trois lectures conformes. Verifier aussi les journaux et la PR.")
        return 0


def main():
    parser = argparse.ArgumentParser(description="US02 / B5 - deux comptes de test locaux")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--status", action="store_true")
    modes.add_argument("--sessions", action="store_true")
    opts = parser.parse_args()
    try:
        return asyncio.run(check(opts.status, opts.sessions))
    except CheckFailed as err:
        print("B5 non validee -", err)
    except (EOFError, KeyboardInterrupt, GetPassWarning):
        print("Saisie interrompue.")
    except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
        # Never print payloads, URLs, error traces or test account data.
        print("B5 non validee - verifier le service et le format de reponse.")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
