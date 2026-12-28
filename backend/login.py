"""Email credentials, Supabase password sign-in and validation of token responses."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from email_validator import EmailNotValidError, validate_email
from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator

from auth_state import Session

DENIED = {
    "code": "invalid_credentials",
    "message": "לא ניתן להתחבר עם הפרטים שהוזנו.",
}
CREDENTIAL_ERRORS = {
    "invalid_credentials", "invalid_grant", "email_not_confirmed",
    "user_not_found", "user_banned", "user_sso_only", "bad_password",
}


class Credentials(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    email: str = Field(json_schema_extra={"format": "email"})
    # The creation policy is enforced by Register. Do not alter an existing password.
    password: SecretStr = Field(min_length=1)

    @field_validator("email")
    @classmethod
    def valid_email(cls, value: str) -> str:
        try:
            return validate_email(
                value.strip(), check_deliverability=False
            ).normalized.lower()
        except EmailNotValidError:
            raise ValueError("Invalid email") from None


def valid_id(value) -> bool:
    try:
        return isinstance(value, str) and bool(UUID(value).int)
    except ValueError:
        return False


@dataclass(frozen=True)
class Grant:
    #time of conection
    session: Session
    ttl: int


def read_grant(data: dict, expected_email: str) -> Grant | None:
    """Shared by password and confirmation. None means no verified identity.

    Invalid provider payloads are service failures, never successful sessions.
    """
    user = data.get("user")
    token, ttl = data.get("access_token"), data.get("expires_in")
    if (
        not isinstance(user, dict)
        or not valid_id(user.get("id"))
        or not isinstance(user.get("email"), str)
        or not isinstance(token, str)
        or not token.strip()
        or type(ttl) is not int
        or ttl <= 0
        or data.get("error") or data.get("error_code")
    ):
        raise ValueError("Invalid authentication response")
    stamp = user.get("email_confirmed_at")
    if not stamp or user["email"].lower() != expected_email:
        return None
    if not isinstance(stamp, str) or datetime.fromisoformat(stamp).tzinfo is None:
        raise ValueError("Invalid confirmation timestamp")
    return Grant(Session(user["id"], token), ttl)


def password_login(
        #send of the informations to supabase
    form: Credentials, auth_post: Callable[[str, dict, dict], tuple[int, dict]]
) -> tuple[int, Grant | None]:
    status, data = auth_post(
        "token",
        {"grant_type": "password"},
        {"email": form.email, "password": form.password.get_secret_value()},
    )
    if status == 200:
        try:
            grant = read_grant(data, form.email)
        except ValueError:
            return 503, None
        return (200, grant) if grant else (401, None)

    code = data.get("error_code") or data.get("code") or data.get("error")
    if status == 429 or code == "over_request_rate_limit":
        return 429, None
    if status in (400, 401, 403, 404, 422):
        # Some older Auth responses use a description without an error_code.
        detail = data.get("error_description") or data.get("msg")
        if (isinstance(code, str) and code in CREDENTIAL_ERRORS) or detail in (
            "Invalid login credentials", "Email not confirmed", "User not found",
        ):
            return 401, None
    # A bad API key, a gateway error or unknown provider response is not a bad password.
    return 503, None
