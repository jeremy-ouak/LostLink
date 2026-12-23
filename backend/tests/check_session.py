"""Optional interactive check against the running local backend.

Use your own confirmed test account. Two logins rotate the local cookie.
No signup, data changes, logout endpoint or administrator access is needed.
"""

import sys

import httpx

from check_login import LOGIN, SESSION, main, matches_contract


def read(client: httpx.Client, label: str, expected=None) -> bool:
    response = client.get(SESSION)
    print(f"{label} -> {response.status_code}")
    if response.headers.get("cache-control") != "no-store":
        return False
    if expected is None:
        return (
            response.status_code == 401
            and response.json().get("code") == "not_authenticated"
            and "user" not in response.json()
        )
    return response.status_code == 200 and response.json() == expected


def check_session(client: httpx.Client, email: str, password: str) -> bool:
    if not read(client, "1. Sans session"):
        return False
    form = {"email": email, "password": password}
    login = client.post(LOGIN, json=form)
    print("2. Connexion ->", login.status_code)
    if login.status_code != 200:
        return False
    previous = client.cookies.get("ll_session")
    profile = login.json()
    if not previous or not matches_contract(profile):
        return False
    if not read(client, "3. Session valide", profile):
        return False

    rotated = client.post(LOGIN, json=form)
    print("4. Reconnexion ->", rotated.status_code)
    if rotated.status_code != 200 or rotated.json() != profile:
        return False
    if not client.cookies.get("ll_session") or client.cookies.get("ll_session") == previous:
        return False
    with httpx.Client(
        base_url=client.base_url, cookies={"ll_session": previous},
        timeout=15, follow_redirects=False, trust_env=False,
    ) as old:
        if not read(old, "5. Ancienne session"):
            return False
    if not read(client, "6. Nouvelle session", profile):
        return False
    print("B2 OK - ancienne session refusee, nouvelle session valide")
    return True


if __name__ == "__main__":
    sys.exit(main(check_session, "B2"))
