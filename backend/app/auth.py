import hashlib
import json
import secrets
from datetime import timedelta

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError

from app.clock import iso, now, parse
from app.db import execute, fetch_one
from app.settings import settings

MAX_FAILED_LOGINS = 5
LOCK_MINUTES = 15

_hasher = PasswordHasher()
_unused_hash = _hasher.hash("unused-password")

_USERS = {
    "customer": "SELECT id, name, email, membership_tier, permissions, password_hash, failed_logins, locked_until "
                "FROM customers WHERE {where}",
    "staff": "SELECT id, name, email, role, password_hash FROM staff_users WHERE {where}",
}


class LoginError(Exception):
    pass


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def _password_matches(password_hash: str, password: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except VerificationError:
        return False


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _public(user: dict) -> dict:
    public = {key: value for key, value in user.items()
              if key not in ("password_hash", "failed_logins", "locked_until")}
    if "permissions" in public:
        public["permissions"] = json.loads(public["permissions"])
    return public


def login(user_type: str, email: str, password: str) -> tuple[str, dict]:
    """Check the credentials and start a session. Returns (cookie token, user)."""
    user = fetch_one(_USERS[user_type].format(where="email = :email"), email=email.strip().lower())
    if user is None:
        _password_matches(_unused_hash, password)  # same work as a real check, so timing reveals nothing
        raise LoginError("Invalid email or password.")

    if user.get("locked_until") and parse(user["locked_until"]) > now():
        raise LoginError("This account is locked after too many attempts. Please contact support.")

    if not _password_matches(user["password_hash"], password):
        if user_type == "customer":
            _record_failed_login(user)
        raise LoginError("Invalid email or password.")

    if user_type == "customer":
        execute("UPDATE customers SET failed_logins = 0, locked_until = NULL WHERE id = :id", id=user["id"])

    token = secrets.token_urlsafe(32)
    execute(
        "INSERT INTO auth_sessions (token_hash, user_type, user_id, created_at, expires_at) "
        "VALUES (:token_hash, :user_type, :user_id, :created_at, :expires_at)",
        token_hash=_token_hash(token), user_type=user_type, user_id=user["id"],
        created_at=iso(), expires_at=iso(now() + timedelta(hours=settings.session_hours)),
    )
    return token, _public(user)


def _record_failed_login(user: dict) -> None:
    failed = user["failed_logins"] + 1
    locked_until = iso(now() + timedelta(minutes=LOCK_MINUTES)) if failed >= MAX_FAILED_LOGINS else None
    execute("UPDATE customers SET failed_logins = :failed, locked_until = :locked_until WHERE id = :id",
            failed=failed, locked_until=locked_until, id=user["id"])


def logout(token: str | None) -> None:
    if token:
        execute("DELETE FROM auth_sessions WHERE token_hash = :h", h=_token_hash(token))


def user_for_token(user_type: str, token: str | None) -> dict | None:
    if not token:
        return None
    session = fetch_one(
        "SELECT user_id, expires_at FROM auth_sessions WHERE token_hash = :h AND user_type = :t",
        h=_token_hash(token), t=user_type,
    )
    if session is None or parse(session["expires_at"]) <= now():
        return None
    user = fetch_one(_USERS[user_type].format(where="id = :id"), id=session["user_id"])
    return _public(user) if user else None
