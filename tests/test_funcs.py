"""Tests of app/tools/funcs.py (uses the real DB, see base.DBTestCase)."""

import secrets
import unittest

from app.data.models import user
from app.tools.conn_inst import conn
from app.tools.errors import AlreadyExists, InvalidData, NotFound
from app.tools.funcs import (
    delete_list,
    get_user,
    patch_list,
    post_element,
    post_list,
    post_user,
    validate_credentials,
)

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


class TestValidateCredentials(unittest.TestCase):
    """validate_credentials: raise InvalidData (-> 400) for any bad input.

    The client sends JSON, so ANY type can arrive: the type check must come
    first, otherwise len(123) would crash with TypeError (-> 500).
    """

    def assertInvalid(self, username, password, message):
        with self.assertRaises(InvalidData) as ctx:
            validate_credentials(username, password)
        self.assertEqual(str(ctx.exception), message)

    def test_valid_credentials_pass(self):
        validate_credentials("dox", "password1")  # no exception = valid

    def test_limits_are_inclusive(self):
        # exactly 25 chars for the username / exactly 8 for the password are OK
        validate_credentials("a" * 25, "12345678")

    def test_non_strings_are_refused(self):
        # one bad value is enough (or, not and)
        msg = "username and password must be strings"
        for username, password in [
            (None, "password1"),
            ("dox", None),
            (123, "password1"),
            ("dox", 12345678),
            (["a"], "password1"),
        ]:
            with self.subTest(username=username, password=password):
                self.assertInvalid(username, password, msg)

    def test_empty_username_is_refused(self):
        # .get("username", "") gives "" when the field is missing
        self.assertInvalid("", "password1", "username is required")

    def test_too_long_username_is_refused(self):
        self.assertInvalid("a" * 26, "password1", "username must be at most 25 characters")

    def test_too_short_password_is_refused(self):
        self.assertInvalid("dox", "1234567", "password must be at least 8 characters")


class TestPostUser(unittest.TestCase):
    def setUp(self):
        self.username = "test_" + secrets.token_hex(8)
        self.created = []

    def tearDown(self):
        for u in self.created:
            conn.delete("users", id=u.id)

    def test_creates_the_user(self):
        u = post_user(self.username, "password1")
        self.created.append(u)
        self.assertIsInstance(u, user)
        self.assertEqual(u.username, self.username)

    def test_password_is_hashed_in_db(self):
        # the DB stores an argon2 hash, never the clear password
        u = post_user(self.username, "password1")
        self.created.append(u)
        row = conn.get_x("users", id=u.id)
        self.assertNotEqual(row["password_hash"], "password1")
        self.assertTrue(row["password_hash"].startswith("$argon2"))

    def test_duplicate_username_is_already_exists(self):
        # UniqueViolation from PostgreSQL is translated to AlreadyExists (409)
        self.created.append(post_user(self.username, "password1"))
        with self.assertRaises(AlreadyExists) as ctx:
            post_user(self.username, "otherpassword")
        self.assertEqual(ctx.exception.status, 409)
        # "from None": the DB error is not chained to the new one
        self.assertIsNone(ctx.exception.__cause__)
        self.assertTrue(ctx.exception.__suppress_context__)


class TwoUsersCase(unittest.TestCase):
    """Alice and Bob, two temporary users; Bob owns a list named "courses"."""

    def setUp(self):
        def new_user():
            name = "test_" + secrets.token_hex(8)
            return conn.post("users", ["username", "password_hash"], [name, "x"])["id"]

        self.alice = new_user()
        self.bob = new_user()
        self.bob_list = post_list(self.bob, "courses")

    def tearDown(self):
        # cascade: their lists and elements go too
        conn.delete("users", id=self.alice)
        conn.delete("users", id=self.bob)


class TestPatchList(TwoUsersCase):
    def test_owner_can_rename(self):
        renamed = patch_list(self.bob, self.bob_list.id, "marché")
        self.assertEqual(renamed.name, "marché")
        self.assertEqual(renamed.id, self.bob_list.id)
        self.assertEqual(renamed.user_id, self.bob)

    def test_other_user_cannot_rename(self):
        # Alice targets Bob's list id: 404 and Bob's list is untouched
        with self.assertRaises(NotFound):
            patch_list(self.alice, self.bob_list.id, "pirate")
        row = conn.get_x("list", id=self.bob_list.id)
        self.assertEqual(row["name"], "courses")
        self.assertEqual(row["user_id"], self.bob)

    def test_set_where_inversion_attack(self):
        # replay of the bug found in review: Alice "renames" a list that does
        # not exist to the name of Bob's list. With set/where inverted this
        # moved Bob's list to id 999999 and gave it to Alice.
        with self.assertRaises(NotFound):
            patch_list(self.alice, 999999, "courses")
        row = conn.get_x("list", id=self.bob_list.id)
        self.assertIsNotNone(row)  # Bob's list still has its id
        self.assertEqual(row["user_id"], self.bob)  # and still belongs to Bob
        self.assertIsNone(conn.get_x("list", id=999999))

    def test_only_the_target_list_changes(self):
        # Bob has two lists with the same name: renaming one leaves the other
        other = post_list(self.bob, "courses")
        patch_list(self.bob, self.bob_list.id, "marché")
        self.assertEqual(conn.get_x("list", id=other.id)["name"], "courses")

    def test_name_is_validated(self):
        with self.assertRaises(InvalidData):
            patch_list(self.bob, self.bob_list.id, "")


class TestDeleteList(TwoUsersCase):
    def test_owner_can_delete(self):
        deleted = delete_list(self.bob, self.bob_list.id)
        self.assertEqual(deleted.id, self.bob_list.id)
        self.assertIsNone(conn.get_x("list", id=self.bob_list.id))

    def test_other_user_cannot_delete(self):
        # Alice targets Bob's list id: 404 and the list still exists
        with self.assertRaises(NotFound):
            delete_list(self.alice, self.bob_list.id)
        self.assertIsNotNone(conn.get_x("list", id=self.bob_list.id))

    def test_unknown_list_is_not_found(self):
        with self.assertRaises(NotFound):
            delete_list(self.bob, 999999)

    def test_elements_go_with_the_list(self):
        # on delete cascade: the elements of a deleted list are deleted too
        el = post_element(self.bob, self.bob_list.id, "lait")
        delete_list(self.bob, self.bob_list.id)
        self.assertIsNone(conn.get_x("element", id=el.id))
