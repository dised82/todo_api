"""Tests of the auth ROUTES (app/routes/auth.py), through the real app.

The test client acts like a browser: client.set_cookie() stores a cookie
that is then sent with every request, exactly like after a real login.
"""

import secrets

from app import create_app
from app.tools.conn_inst import conn
from app.tools.funcs import post_user
from app.tools.session import _hash_token, create_session

from .base import DBTestCase


class AuthRoutesCase(DBTestCase):
    """Base: a temporary user (self.user_id) + the real app + a test client."""

    def setUp(self):
        super().setUp()
        self.app = create_app()
        self.cookie_name = self.app.config["AUTH_COOKIE_NAME"]
        self.client = self.app.test_client()

    def log_in_directly(self):
        """Fake a login: create a session and give its cookie to the client."""
        token = create_session(self.user_id)
        self.client.set_cookie(self.cookie_name, token)
        return token


class TestMe(AuthRoutesCase):
    def test_route_exists(self):
        # the blueprint is registered with the /auth prefix
        rules = {rule.rule for rule in self.app.url_map.iter_rules()}
        self.assertIn("/auth/me", rules)

    def test_not_logged_in_is_401(self):
        # no cookie -> login_required stops the request before the route runs
        r = self.client.get("/auth/me")
        self.assertEqual(r.status_code, 401)
        self.assertEqual(r.get_json(), {"error": "not logged in"})

    def test_logged_in_returns_the_user(self):
        # valid session cookie -> 200 with g.user as JSON
        self.log_in_directly()
        r = self.client.get("/auth/me")
        self.assertEqual(r.status_code, 200)
        body = r.get_json()
        self.assertEqual(body["id"], self.user_id)
        self.assertTrue(body["username"].startswith("test_"))

    def test_password_hash_is_never_sent(self):
        # the user dataclass has no password_hash -> it cannot leak in JSON
        self.log_in_directly()
        r = self.client.get("/auth/me")
        self.assertNotIn("password", r.get_data(as_text=True))

    def test_only_get_is_allowed(self):
        # /me only reads: POST is refused with 405 Method Not Allowed
        self.log_in_directly()
        r = self.client.post("/auth/me")
        self.assertEqual(r.status_code, 405)


class TestLogin(AuthRoutesCase):
    """POST /auth/login with a REAL password (hashed with argon2)."""

    PASSWORD = "correct-horse-battery"

    def setUp(self):
        super().setUp()
        # a second user with a real argon2 hash (the base user has a fake one)
        self.username = "test_" + secrets.token_hex(8)
        self.real_user = post_user(self.username, self.PASSWORD)

    def tearDown(self):
        conn.delete("users", "id", self.real_user.id)  # cascade: its sessions too
        super().tearDown()

    def login(self, body=None, **kwargs):
        return self.client.post("/auth/login", json=body, **kwargs)

    def test_good_credentials_return_the_user(self):
        r = self.login({"username": self.username, "password": self.PASSWORD})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json()["id"], self.real_user.id)
        self.assertNotIn("password", r.get_data(as_text=True))

    def test_good_credentials_set_the_cookie(self):
        # Set-Cookie with the session token, HttpOnly + SameSite=Lax
        r = self.login({"username": self.username, "password": self.PASSWORD})
        header = r.headers.get("Set-Cookie", "")
        self.assertTrue(header.startswith(self.cookie_name + "="))
        self.assertIn("HttpOnly", header)
        self.assertIn("SameSite=Lax", header)

    def test_cookie_matches_a_session_row(self):
        # the cookie holds the clear token, the DB holds its hash
        self.login({"username": self.username, "password": self.PASSWORD})
        token = self.client.get_cookie(self.cookie_name).value
        row = conn.get_x("session", token_hash=_hash_token(token))
        self.assertIsNotNone(row)
        self.assertEqual(row["user_id"], self.real_user.id)

    def test_token_is_not_in_the_body(self):
        # the token travels ONLY in the HttpOnly cookie (JS cannot read it)
        r = self.login({"username": self.username, "password": self.PASSWORD})
        token = self.client.get_cookie(self.cookie_name).value
        self.assertNotIn(token, r.get_data(as_text=True))

    def test_login_then_me(self):
        # full flow: the browser keeps the cookie and /me recognises the user
        self.login({"username": self.username, "password": self.PASSWORD})
        r = self.client.get("/auth/me")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json()["username"], self.username)

    def test_wrong_password_is_401_without_cookie(self):
        r = self.login({"username": self.username, "password": "wrong-password"})
        self.assertEqual(r.status_code, 401)
        self.assertIsNone(r.headers.get("Set-Cookie"))

    def test_unknown_user_is_401_same_message(self):
        # same message as a wrong password: no way to guess which usernames exist
        bad_user = self.login({"username": "nobody_here", "password": "whatever1"})
        bad_pass = self.login({"username": self.username, "password": "wrong-pass"})
        self.assertEqual(bad_user.status_code, 401)
        self.assertEqual(bad_user.get_json(), bad_pass.get_json())

    def test_missing_fields_is_401_not_500(self):
        # a client that forgets a field must get a clean error, never a crash
        for body in ({}, {"username": self.username}, {"password": self.PASSWORD}):
            with self.subTest(body=body):
                r = self.login(body)
                self.assertEqual(r.status_code, 401)

    def test_no_json_body_is_401_not_500(self):
        # not JSON at all -> get_json(silent=True) gives None -> {} -> 401
        r = self.client.post("/auth/login", data="not json")
        self.assertEqual(r.status_code, 401)

    def test_non_string_fields_are_400_not_500(self):
        # 123 sent as username used to reach PostgreSQL (varchar = integer)
        # and crash with a 500: authenticate now refuses non-strings first
        for body in (
            {"username": 123, "password": self.PASSWORD},
            {"username": self.username, "password": 123},
            {"username": ["a"], "password": self.PASSWORD},
            {"username": None, "password": None},
        ):
            with self.subTest(body=body):
                r = self.login(body)
                self.assertEqual(r.status_code, 400)
                self.assertIsNone(r.headers.get("Set-Cookie"))

    def test_get_is_not_allowed(self):
        # a password must never travel in a URL: only POST
        r = self.client.get("/auth/login")
        self.assertEqual(r.status_code, 405)


class TestLogout(AuthRoutesCase):
    """POST /auth/logout: delete the DB session AND the browser cookie."""

    def test_logout_deletes_the_session_row(self):
        # after logout the token is useless, even for someone who copied it
        token = self.log_in_directly()
        r = self.client.post("/auth/logout")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json(), {"message": "logged out"})
        self.assertIsNone(conn.get_x("session", token_hash=_hash_token(token)))

    def test_logout_tells_the_browser_to_drop_the_cookie(self):
        # Set-Cookie with an empty value and Max-Age=0
        self.log_in_directly()
        r = self.client.post("/auth/logout")
        header = r.headers.get("Set-Cookie", "")
        self.assertTrue(header.startswith(self.cookie_name + "=;"))
        self.assertIn("Max-Age=0", header)
        self.assertIsNone(self.client.get_cookie(self.cookie_name))

    def test_me_is_401_after_logout(self):
        # full flow: logged in -> /me 200 -> logout -> /me 401
        self.log_in_directly()
        self.assertEqual(self.client.get("/auth/me").status_code, 200)
        self.client.post("/auth/logout")
        self.assertEqual(self.client.get("/auth/me").status_code, 401)

    def test_stolen_cookie_is_useless_after_logout(self):
        # an attacker kept a copy of the cookie: the server-side delete kills it
        token = self.log_in_directly()
        self.client.post("/auth/logout")
        attacker = self.app.test_client()
        attacker.set_cookie(self.cookie_name, token)
        self.assertEqual(attacker.get("/auth/me").status_code, 401)

    def test_logout_without_cookie_is_ok(self):
        # not logged in / session already expired: logout still succeeds
        # (that is why /logout has no @login_required)
        r = self.client.post("/auth/logout")
        self.assertEqual(r.status_code, 200)

    def test_logout_only_kills_this_session(self):
        # logging out on one device keeps the other device logged in
        other_token = create_session(self.user_id)
        self.log_in_directly()
        self.client.post("/auth/logout")
        other = self.app.test_client()
        other.set_cookie(self.cookie_name, other_token)
        self.assertEqual(other.get("/auth/me").status_code, 200)

    def test_get_is_not_allowed(self):
        # POST only: a GET (an <img> or a link) cannot log the user out
        r = self.client.get("/auth/logout")
        self.assertEqual(r.status_code, 405)


class TestSignup(AuthRoutesCase):
    """POST /auth/signup: validation (400), duplicate (409), creation (201)."""

    def setUp(self):
        super().setUp()
        self.username = "test_" + secrets.token_hex(8)

    def tearDown(self):
        # remove the user created through the route (if any)
        row = conn.get_x("users", username=self.username)
        if row is not None:
            conn.delete("users", "id", row["id"])
        super().tearDown()

    def signup(self, body):
        return self.client.post("/auth/signup", json=body)

    def test_valid_signup_is_201_with_the_user(self):
        r = self.signup({"username": self.username, "password": "password1"})
        self.assertEqual(r.status_code, 201)
        body = r.get_json()
        self.assertEqual(body["username"], self.username)
        self.assertNotIn("password", r.get_data(as_text=True))

    def test_password_is_stored_hashed(self):
        self.signup({"username": self.username, "password": "password1"})
        row = conn.get_x("users", username=self.username)
        self.assertIsNotNone(row)
        self.assertTrue(row["password_hash"].startswith("$argon2"))

    def test_signup_does_not_log_in(self):
        # no cookie: the user logs in afterwards with /login
        r = self.signup({"username": self.username, "password": "password1"})
        self.assertIsNone(r.headers.get("Set-Cookie"))

    def test_signup_then_login_then_me(self):
        # full flow with the SAME password as the one sent to /signup
        self.signup({"username": self.username, "password": "password1"})
        r = self.client.post(
            "/auth/login", json={"username": self.username, "password": "password1"}
        )
        self.assertEqual(r.status_code, 200)
        me = self.client.get("/auth/me")
        self.assertEqual(me.status_code, 200)
        self.assertEqual(me.get_json()["username"], self.username)

    def test_duplicate_username_is_409(self):
        self.signup({"username": self.username, "password": "password1"})
        r = self.signup({"username": self.username, "password": "password2"})
        self.assertEqual(r.status_code, 409)
        self.assertEqual(r.get_json(), {"error": "username already taken"})

    def test_invalid_input_is_400(self):
        cases = [
            ({}, "username is required"),  # missing fields arrive as ""
            ({"password": "password1"}, "username is required"),
            ({"username": "a" * 26, "password": "password1"},
             "username must be at most 25 characters"),
            ({"username": self.username, "password": "short"},
             "password must be at least 8 characters"),
            ({"username": 123, "password": "password1"},
             "username and password must be strings"),
        ]
        for body, message in cases:
            with self.subTest(body=body):
                r = self.signup(body)
                self.assertEqual(r.status_code, 400)
                self.assertEqual(r.get_json(), {"error": message})

    def test_no_json_body_is_400(self):
        r = self.client.post("/auth/signup", data="not json")
        self.assertEqual(r.status_code, 400)

    def test_get_is_not_allowed(self):
        self.assertEqual(self.client.get("/auth/signup").status_code, 405)
