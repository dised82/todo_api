"""Tests of app/tools/session.py (server-side sessions).

Reminder of the design:
- the cookie holds a random token, the DB holds only sha256(token)
- expire_at  : absolute end of the session (config.SESSION_LIFETIME)
- last_seen  : idle timeout (config.SESSION_IDLE_TIMEOUT),
               refreshed at most every 5 minutes
"""

import unittest
from datetime import UTC, datetime, timedelta

from psycopg.errors import ForeignKeyViolation

from app.config import config
from app.tools.conn_inst import conn
from app.tools.session import (
    _hash_token,
    create_session,
    delete_session,
    get_session_user_id,
)

from .base import DBTestCase


def get_row(token):
    """Read the session row of a token straight from the DB (or None)."""
    return conn.get_x("session", token_hash=_hash_token(token))


def set_cols(token, **cols):
    """Change columns of a session row directly, to fake the passing of time."""
    conn.patch("session", cols, "token_hash", _hash_token(token))


class TestHashToken(unittest.TestCase):
    def test_same_token_same_hash(self):
        # deterministic: this is what lets us find the row from the cookie
        self.assertEqual(_hash_token("abc"), _hash_token("abc"))

    def test_different_tokens_different_hashes(self):
        self.assertNotEqual(_hash_token("abc"), _hash_token("abd"))

    def test_hash_format(self):
        # sha256 hexdigest = 64 hexadecimal characters, never the token itself
        h = _hash_token("abc")
        self.assertEqual(len(h), 64)
        self.assertTrue(all(c in "0123456789abcdef" for c in h))
        self.assertNotEqual(h, "abc")


class TestCreateSession(DBTestCase):
    def test_returns_a_random_token(self):
        # two sessions -> two different tokens (secrets.token_urlsafe)
        t1 = create_session(self.user_id)
        t2 = create_session(self.user_id)
        self.assertIsInstance(t1, str)
        self.assertNotEqual(t1, t2)

    def test_db_stores_the_hash_not_the_token(self):
        # if the DB leaks, the attacker gets hashes, not usable cookies
        token = create_session(self.user_id)
        row = get_row(token)
        self.assertIsNotNone(row)
        self.assertEqual(row["token_hash"], _hash_token(token))
        self.assertNotEqual(row["token_hash"], token)
        self.assertEqual(row["user_id"], self.user_id)

    def test_expire_at_is_now_plus_lifetime(self):
        # expire_at ~ now + SESSION_LIFETIME (a few seconds of margin)
        token = create_session(self.user_id)
        row = get_row(token)
        expected = datetime.now(UTC) + config.SESSION_LIFETIME
        self.assertLess(abs(row["expire_at"] - expected), timedelta(seconds=10))

    def test_unknown_user_is_refused(self):
        # the foreign key refuses a session for a user that does not exist
        with self.assertRaises(ForeignKeyViolation):
            create_session(-1)


class TestGetSessionUserId(DBTestCase):
    def test_valid_token_gives_the_user_id(self):
        token = create_session(self.user_id)
        self.assertEqual(get_session_user_id(token), self.user_id)

    def test_wrong_token_gives_none(self):
        # random string: no row has this hash
        self.assertIsNone(get_session_user_id("not-a-real-token"))

    def test_empty_token_gives_none(self):
        # no cookie -> request.cookies.get() returns None (or "")
        # the guard must return BEFORE hashing (None.encode() would crash)
        self.assertIsNone(get_session_user_id(None))
        self.assertIsNone(get_session_user_id(""))

    def test_expired_session_is_refused_and_deleted(self):
        # absolute expiry passed -> None, and the dead row is removed
        token = create_session(self.user_id)
        set_cols(token, expire_at=datetime.now(UTC) - timedelta(minutes=1))
        self.assertIsNone(get_session_user_id(token))
        self.assertIsNone(get_row(token))

    def test_idle_session_is_refused_and_deleted(self):
        # inactive for longer than SESSION_IDLE_TIMEOUT -> None, row removed
        token = create_session(self.user_id)
        old = datetime.now(UTC) - config.SESSION_IDLE_TIMEOUT - timedelta(minutes=1)
        set_cols(token, last_seen=old)
        self.assertIsNone(get_session_user_id(token))
        self.assertIsNone(get_row(token))

    def test_recent_last_seen_is_not_rewritten(self):
        # last_seen younger than 5 minutes -> no UPDATE (throttling)
        token = create_session(self.user_id)
        recent = datetime.now(UTC) - timedelta(minutes=1)
        set_cols(token, last_seen=recent)
        get_session_user_id(token)
        self.assertEqual(get_row(token)["last_seen"], recent)

    def test_old_last_seen_is_refreshed(self):
        # last_seen older than 5 minutes (but not idle) -> updated to ~now
        token = create_session(self.user_id)
        old = datetime.now(UTC) - timedelta(minutes=10)
        set_cols(token, last_seen=old)
        self.assertEqual(get_session_user_id(token), self.user_id)
        new = get_row(token)["last_seen"]
        self.assertGreater(new, old)
        self.assertLess(datetime.now(UTC) - new, timedelta(seconds=10))


class TestDeleteSession(DBTestCase):
    def test_logout_removes_the_session(self):
        # after delete_session the same token is no longer accepted
        token = create_session(self.user_id)
        delete_session(token)
        self.assertIsNone(get_row(token))
        self.assertIsNone(get_session_user_id(token))

    def test_only_that_session_is_removed(self):
        # logging out on one device keeps the other sessions alive
        t1 = create_session(self.user_id)
        t2 = create_session(self.user_id)
        delete_session(t1)
        self.assertIsNone(get_session_user_id(t1))
        self.assertEqual(get_session_user_id(t2), self.user_id)

    def test_empty_or_unknown_token_does_not_crash(self):
        # logout without cookie, or twice in a row: nothing happens, no error
        delete_session(None)
        delete_session("")
        delete_session("not-a-real-token")


if __name__ == "__main__":
    unittest.main()
