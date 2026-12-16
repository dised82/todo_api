import secrets
from datetime import UTC, datetime, timedelta
from hashlib import sha256

from ..config import config
from .conn_inst import conn


def _hash_token(token: str) -> str:
    return sha256(token.encode()).hexdigest()


def create_session(user_id: int) -> str:
    token = secrets.token_urlsafe(32)
    token_hash = _hash_token(token)

    # values of the new session row (created_at / last_seen use the DB default now())
    session_data = {
        "token_hash": token_hash,
        "user_id": user_id,
        "expire_at": datetime.now(UTC) + config.SESSION_LIFETIME,
    }
    conn.post("session", list(session_data.keys()), list(session_data.values()))

    return token


def get_session_user_id(token: str | None) -> int | None:
    if not token:
        return None
    token_hash = _hash_token(token)
    row = conn.get_x("session", token_hash=token_hash)
    if row is None:
        return None
    now = datetime.now(UTC)

    if now >= row["expire_at"]:
        conn.delete("session", "token_hash", token_hash)
        return None

    if now - row["last_seen"] > config.SESSION_IDLE_TIMEOUT:
        conn.delete("session", "token_hash", token_hash)
        return None
    if now - row["last_seen"] > timedelta(minutes=5):
        conn.patch("session", {"last_seen": now}, "token_hash", token_hash)

    return row["user_id"]


def delete_session(token: str | None):
    if not token:
        return
    token_hash = _hash_token(token)
    conn.delete("session", "token_hash", token_hash)
