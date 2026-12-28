"""Manual J05 smoke test. One request with synthetic J02 DEV examples only."""

from datetime import datetime, timezone
import getpass
import sys
import time
import warnings

from matching_engine import rank_text
from matching_gemini import MODEL

# DEV-007 and a distractor from DEV-009. No database, user input or evaluation set.
QUERY = "איבדתי תיק גב שחור עם רוכסן צהוב וכיס רשת בצד שמאל."
CHOICES = {
    "c0": "מזוודה כסופה על גלגלים וידית כתומה. הגוף מבד רך ויש שני כיסי בד בחזית.",
    "c1": "נמצא תרמיל כהה. הריצ׳רץ׳ בצבע לימון ומשמאל יש תא מבד רשת.",
}


def _failure(exc):
    # Only output known categories. Never print credentials, free text or exceptions.
    if isinstance(exc, TimeoutError):
        return "DELAI DEPASSE | temporaire"
    code = str(exc)
    if code.startswith("gemini_http_") and len(code) == 15 and code[-3:].isdigit():
        category = "temporaire" if isinstance(exc, ConnectionError) else "refus"
        return f"HTTP {code[-3:]} | {category}"
    if isinstance(exc, ConnectionError):
        return "Connexion indisponible | temporaire"
    if code == "invalid_gemini_key":
        return "Cle absente ou invalide | aucun appel"
    if code == "gemini_certificate":
        return "Certificat TLS non valide"
    if code in ("invalid_candidate", "invalid_evidence", "invalid_match",
                "invalid_gemini_response", "response_too_large"):
        return "HTTP 200 | Reponse rejetee | " + code
    return "Echec local | details masques"


def main():
    if not sys.stdin.isatty() or not sys.stderr.isatty():
        print("J05 | Terminal interactif requis | aucun appel")
        return 1
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            key = getpass.getpass("Cle Gemini (saisie masquee, 1 appel reel, donnees fictives) > ").strip()
    except (getpass.GetPassWarning, EOFError, KeyboardInterrupt, OSError):
        print("J05 | Saisie masquee indisponible ou annulee | aucun appel")
        return 1
    stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    start = time.monotonic()
    try:
        hits = rank_text(QUERY, CHOICES, api_key=key)
    except (ValueError, ConnectionError, TimeoutError) as exc:
        detail, code = _failure(exc), 1
    else:
        correct = [match.label for match in hits] == ["c1"]
        verdict = "conforme" if correct else "a verifier"
        detail = f"HTTP 200 | JSON OK | {len(hits)}/2 retenu(s) | DEV {verdict}"
        code = 0 if correct else 2
    elapsed = round((time.monotonic() - start) * 1000)
    print(f"J05 | {stamp} | {MODEL} | {elapsed} ms | {detail}")
    return code


if __name__ == "__main__":
    sys.exit(main())
