"""Tests of app/tools/funcs.py (uses the real DB, see base.DBTestCase)."""

from app.data.models import user
from app.tools.funcs import get_user

from .base import DBTestCase


class TestGetUser(DBTestCase):
    def test_existing_user_is_a_user_object(self):
        # one row -> ONE user dataclass (not a list, not a dict)
        u = get_user(self.user_id)
        self.assertIsInstance(u, user)
        self.assertEqual(u.id, self.user_id)

    def test_password_hash_is_not_exposed(self):
        # the user dataclass has no password_hash field:
        # safe to put in g.user or to send back as JSON
        u = get_user(self.user_id)
        self.assertFalse(hasattr(u, "password_hash"))

    def test_unknown_user_gives_none(self):
        self.assertIsNone(get_user(-1))
