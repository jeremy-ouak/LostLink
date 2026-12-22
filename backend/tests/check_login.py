"""Optional live B1 check inside the running backend. Never used by unittest.

Run interactively with: docker compose exec backend python tests/check_login.py
Use your own confirmed test account. Sends one login, no signup and no retries.
"""

import os
import sys
import warnings
from getpass import GetPassWarning, getpass
from uuid import UUID

import httpx

LOGIN = "/api/auth/login"
SESSION = "/api/auth/session"


def matches_contract(data: dict) -> bool:
    if not isinstance(data, dict) or set(data) != {"authenticated", "user"}:
        return False
    user = data.get("user")
    return (
        data["authenticated"] is True
        and isinstance(user, dict) and set(user) == {"id"}
        and isinstance(user["id"], str) and UUID(user["id"]).int != 0
    )


def check(client: httpx.Client, email: str, password: str) -> bool:
    result = client.post(LOGIN, json={"email": email, "password": password})
    print("POST", LOGIN, "->", result.status_code)
    if result.status_code != 200:
        return False
    profile = result.json()
    if not matches_contract(profile) or not client.cookies.get("ll_session"):
        return False
    current = client.get(SESSION)
    print("GET ", SESSION, "->", current.status_code)
    if current.status_code != 200 or current.json() != profile:
        return False
    print("B1 OK - meme identite confirmee sur les deux requetes")
    return True


def main(verify=check, label="B1") -> int:
    if not sys.stdin.isatty():
        print("Ouvre un terminal interactif et relance la commande sans -T.")
        return 2
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", GetPassWarning)
            email = getpass("E-mail du compte test confirme (masque) : ").strip()
            password = getpass("Mot de passe (masque) : ")
        if not email or not password:
            print("Saisie incomplete. Aucune requete envoyee.")
            return 2
        with httpx.Client(
            base_url="http://127.0.0.1:8000", timeout=15,
            headers={"Origin": os.getenv("LOSTLINK_SITE_URL", "http://localhost:5173").rstrip("/")},
            follow_redirects=False, trust_env=False,
        ) as client:
            if verify(client, email, password):
                return 0
    except (EOFError, KeyboardInterrupt, GetPassWarning):
        print("Saisie interrompue.")
        return 2
    except (httpx.HTTPError, ValueError):
        pass  # Never print a raw response, exception, email or session cookie.
    print(f"{label} non valide. Verifie le code HTTP et le service backend.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
