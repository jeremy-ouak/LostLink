"""B4 live smoke test for a dedicated test account. No cookie is printed or saved."""

import httpx

from check_login import LOGIN, SESSION, main, matches_contract

LOGOUT = "/api/auth/logout"


def denied(response: httpx.Response) -> bool:
    return (
        response.status_code == 401
        and response.headers.get("cache-control") == "no-store"
        and response.json().get("code") == "not_authenticated"
        and "user" not in response.json()
    )


def check_logout(client: httpx.Client, email: str, password: str) -> bool:
    signed_in = client.post(LOGIN, json={"email": email, "password": password})
    print("1. Connexion ->", signed_in.status_code)
    if signed_in.status_code != 200 or not matches_contract(signed_in.json()):
        return False
    previous = client.cookies.get("ll_session")
    if not previous:
        return False

    active = client.get(SESSION)
    print("2. Session valide ->", active.status_code)
    if active.status_code != 200 or active.json() != signed_in.json():
        return False

    result = client.post(LOGOUT)
    print("3. Deconnexion ->", result.status_code)
    if result.status_code != 204 or result.content or client.cookies.get("ll_session"):
        return False

    missing = client.get(SESSION)
    print("4. Apres deconnexion ->", missing.status_code)
    if not denied(missing):
        return False
    # Replay only our own test cookie against the local API, never against Supabase.
    with httpx.Client(
        base_url=client.base_url, cookies={"ll_session": previous},
        timeout=15, follow_redirects=False, trust_env=False,
    ) as old:
        reused = old.get(SESSION)
        print("5. Ancienne session ->", reused.status_code)
        if not denied(reused):
            return False

    again = client.post(LOGOUT)
    print("6. Nouvelle demande de deconnexion ->", again.status_code)
    if again.status_code != 204 or again.content:
        return False
    print("B4 OK - session LostLink fermee et ancien cookie refuse")
    return True


if __name__ == "__main__":
    raise SystemExit(main(check_logout, "B4"))
