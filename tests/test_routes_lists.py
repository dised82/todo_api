"""Tests of the lists ROUTES (app/routes/lists.py), through the real app.

Two users (A = self, B = other) to check that nobody ever sees or touches
the lists of someone else (IDOR protection: every query filters by user_id).
"""

import secrets

from app import create_app
from app.tools.conn_inst import conn
from app.tools.session import create_session

from .base import DBTestCase


class ListsRoutesCase(DBTestCase):
    """Base: user A (self.user_id) logged in on self.client,
    user B (self.other_id) logged in on self.other_client."""

    def setUp(self):
        super().setUp()  # user A
        row = conn.post(
            "users", ["username", "password_hash"], ["test_" + secrets.token_hex(8), "x"]
        )
        self.other_id = row["id"]  # user B

        self.app = create_app()
        name = self.app.config["AUTH_COOKIE_NAME"]
        self.client = self.app.test_client()
        self.client.set_cookie(name, create_session(self.user_id))
        self.other_client = self.app.test_client()
        self.other_client.set_cookie(name, create_session(self.other_id))
        self.anonymous = self.app.test_client()  # no cookie at all

    def tearDown(self):
        conn.delete("users", id=self.other_id)  # cascade: lists, elements, sessions
        super().tearDown()


class TestGetLists(ListsRoutesCase):
    def test_not_logged_in_is_401(self):
        self.assertEqual(self.anonymous.get("/lists").status_code, 401)

    def test_new_user_has_no_lists(self):
        r = self.client.get("/lists")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json(), [])

    def test_created_lists_are_returned(self):
        self.client.post("/lists", json={"name": "courses"})
        self.client.post("/lists", json={"name": "travail"})
        r = self.client.get("/lists")
        names = sorted(item["name"] for item in r.get_json())
        self.assertEqual(names, ["courses", "travail"])

    def test_user_never_sees_the_lists_of_another(self):
        # B creates a list: A's GET /lists must stay empty
        self.other_client.post("/lists", json={"name": "secret de B"})
        r = self.client.get("/lists")
        self.assertEqual(r.get_json(), [])


class TestCreateList(ListsRoutesCase):
    def test_not_logged_in_is_401(self):
        r = self.anonymous.post("/lists", json={"name": "courses"})
        self.assertEqual(r.status_code, 401)

    def test_valid_name_is_201(self):
        r = self.client.post("/lists", json={"name": "courses"})
        self.assertEqual(r.status_code, 201)
        body = r.get_json()
        self.assertEqual(body["name"], "courses")
        self.assertEqual(body["user_id"], self.user_id)

    def test_owner_comes_from_the_session_not_the_body(self):
        # a client sending user_id must NOT create a list for someone else
        r = self.client.post(
            "/lists", json={"name": "piege", "user_id": self.other_id}
        )
        self.assertEqual(r.get_json()["user_id"], self.user_id)
        self.assertEqual(self.other_client.get("/lists").get_json(), [])

    def test_duplicate_names_are_allowed(self):
        # design choice: two lists may share a name (no unique constraint)
        first = self.client.post("/lists", json={"name": "courses"})
        second = self.client.post("/lists", json={"name": "courses"})
        self.assertEqual(second.status_code, 201)
        self.assertNotEqual(first.get_json()["id"], second.get_json()["id"])

    def test_name_limit_is_inclusive(self):
        # varchar(255): exactly 255 characters is accepted
        r = self.client.post("/lists", json={"name": "x" * 255})
        self.assertEqual(r.status_code, 201)

    def test_invalid_names_are_400(self):
        # validated BEFORE the database: no 500, no silent conversion
        cases = [
            ({}, "name is required"),  # missing field arrives as ""
            ({"name": ""}, "name is required"),
            ({"name": "x" * 256}, "name must be at most 255 characters"),
            ({"name": 123}, "name must be a string"),
            ({"name": ["a"]}, "name must be a string"),
        ]
        for body, message in cases:
            with self.subTest(body=body):
                r = self.client.post("/lists", json=body)
                self.assertEqual(r.status_code, 400)
                self.assertEqual(r.get_json(), {"error": message})
        # and nothing was created
        self.assertEqual(self.client.get("/lists").get_json(), [])


class OneListCase(ListsRoutesCase):
    """B (other_client) owns a list; A (client) will try to reach it."""

    def setUp(self):
        super().setUp()
        r = self.other_client.post("/lists", json={"name": "courses de B"})
        self.b_list_id = r.get_json()["id"]

    def b_list_row(self):
        return conn.get_x("list", id=self.b_list_id)


class TestGetOneList(OneListCase):
    def test_owner_gets_the_list_with_its_elements(self):
        r = self.other_client.get(f"/lists/{self.b_list_id}")
        self.assertEqual(r.status_code, 200)
        body = r.get_json()
        self.assertEqual(body["name"], "courses de B")
        self.assertEqual(body["elements"], [])

    def test_other_user_gets_404(self):
        # same answer as a list that does not exist: ids cannot be probed
        r = self.client.get(f"/lists/{self.b_list_id}")
        self.assertEqual(r.status_code, 404)
        self.assertEqual(r.get_json(), {"error": "list not found"})
        unknown = self.client.get("/lists/999999")
        self.assertEqual(unknown.get_json(), r.get_json())

    def test_not_logged_in_is_401(self):
        self.assertEqual(self.anonymous.get(f"/lists/{self.b_list_id}").status_code, 401)

    def test_non_integer_id_is_404(self):
        # <int:list_id>: /lists/abc does not even match the route
        self.assertEqual(self.client.get("/lists/abc").status_code, 404)


class TestPatchOneList(OneListCase):
    def test_owner_can_rename(self):
        r = self.other_client.patch(f"/lists/{self.b_list_id}", json={"name": "marché"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json()["name"], "marché")
        self.assertEqual(self.b_list_row()["name"], "marché")

    def test_other_user_gets_404_and_nothing_changes(self):
        r = self.client.patch(f"/lists/{self.b_list_id}", json={"name": "pirate"})
        self.assertEqual(r.status_code, 404)
        self.assertEqual(self.b_list_row()["name"], "courses de B")

    def test_inversion_attack_over_http(self):
        # A "renames" a missing list to the name of B's list (see test_funcs):
        # B's list must keep its id and its owner
        r = self.client.patch("/lists/999999", json={"name": "courses de B"})
        self.assertEqual(r.status_code, 404)
        row = self.b_list_row()
        self.assertIsNotNone(row)
        self.assertEqual(row["user_id"], self.other_id)

    def test_owner_cannot_be_changed(self):
        # extra fields like user_id / id are ignored: only the name is used
        r = self.other_client.patch(
            f"/lists/{self.b_list_id}",
            json={"name": "ok", "user_id": self.user_id, "id": 1},
        )
        self.assertEqual(r.status_code, 200)
        row = self.b_list_row()
        self.assertEqual(row["user_id"], self.other_id)
        self.assertEqual(row["name"], "ok")

    def test_invalid_name_is_400(self):
        for body in ({}, {"name": ""}, {"name": 5}, {"name": "x" * 256}):
            with self.subTest(body=body):
                r = self.other_client.patch(f"/lists/{self.b_list_id}", json=body)
                self.assertEqual(r.status_code, 400)
        self.assertEqual(self.b_list_row()["name"], "courses de B")


class TestDeleteOneList(OneListCase):
    def test_owner_can_delete(self):
        r = self.other_client.delete(f"/lists/{self.b_list_id}")
        self.assertEqual(r.status_code, 200)
        self.assertIsNone(self.b_list_row())
        again = self.other_client.get(f"/lists/{self.b_list_id}")
        self.assertEqual(again.status_code, 404)

    def test_other_user_gets_404_and_list_survives(self):
        r = self.client.delete(f"/lists/{self.b_list_id}")
        self.assertEqual(r.status_code, 404)
        self.assertIsNotNone(self.b_list_row())

    def test_delete_twice_is_404(self):
        self.other_client.delete(f"/lists/{self.b_list_id}")
        r = self.other_client.delete(f"/lists/{self.b_list_id}")
        self.assertEqual(r.status_code, 404)
