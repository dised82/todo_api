"""Tests of app/tools/auth.py (session cookie + login_required).

The cookie functions read current_app.config, so each test runs inside
`app.app_context()` (during a real request Flask creates it by itself).
make_response() builds an empty response we can attach the cookie to.
No database needed here.
"""

import unittest
from datetime import UTC, datetime, timedelta

from flask import g, jsonify, make_response

from app import create_app
from app.config import prod_config
from app.tools.auth import delete_session_cookie, login_required, set_session_cookie
from app.tools.conn_inst import conn
from app.tools.session import _hash_token, create_session

from .base import DBTestCase


class TestSetSessionCookie(unittest.TestCase):
    def cookie_header(self, app):
        """Return the Set-Cookie header produced by set_session_cookie."""
        with app.app_context():
            r = make_response("ok")
            set_session_cookie(r, "abc123")
            headers = r.headers.getlist("Set-Cookie")
        self.assertEqual(len(headers), 1)  # exactly one cookie is set
        return headers[0]

    def test_name_and_value(self):
        # cookie name from AUTH_COOKIE_NAME, value = the clear token
        header = self.cookie_header(create_app())
        self.assertTrue(header.startswith("todo_session=abc123;"))

    def test_lifetime_is_session_lifetime(self):
        # Max-Age = SESSION_LIFETIME in seconds (7 days = 604800)
        app = create_app()
        seconds = int(app.config["SESSION_LIFETIME"].total_seconds())
        self.assertIn(f"Max-Age={seconds}", self.cookie_header(app))

    def test_security_attributes_in_dev(self):
        # HttpOnly: javascript cannot read it / SameSite=Lax: basic CSRF protection
        # no Secure in dev (plain http on localhost)
        header = self.cookie_header(create_app())
        self.assertIn("HttpOnly", header)
        self.assertIn("SameSite=Lax", header)
        self.assertNotIn("Secure", header)

    def test_secure_in_prod(self):
        # prod_config -> Secure: the browser only sends it over https
        header = self.cookie_header(create_app(prod_config))
        self.assertIn("Secure", header)
        self.assertIn("HttpOnly", header)


class TestDeleteSessionCookie(unittest.TestCase):
    def cookie_header(self, app):
        """Return the Set-Cookie header produced by delete_session_cookie."""
        with app.app_context():
            r = make_response("ok")
            delete_session_cookie(r)
            headers = r.headers.getlist("Set-Cookie")
        self.assertEqual(len(headers), 1)
        return headers[0]

    def test_empty_value_and_max_age_zero(self):
        # deleting = sending the same cookie, empty, already expired
        # (Max-Age=0 and an Expires date in 1970): the browser drops it
        header = self.cookie_header(create_app())
        self.assertTrue(header.startswith("todo_session=;"))
        self.assertIn("Max-Age=0", header)
        self.assertIn("1970", header)

    def test_same_attributes_as_set(self):
        # same name / Path / SameSite as set_session_cookie,
        # otherwise the browser sees ANOTHER cookie and keeps the real one
        header = self.cookie_header(create_app())
        self.assertIn("Path=/", header)
        self.assertIn("SameSite=Lax", header)
        self.assertIn("HttpOnly", header)

    def test_secure_in_prod(self):
        header = self.cookie_header(create_app(prod_config))
        self.assertIn("Secure", header)


class TestLoginRequired(DBTestCase):
    """login_required end to end, with Flask's test client.

    A fake protected route /_private returns the id of g.user.
    The test client behaves like a browser: client.set_cookie() puts a
    cookie in its jar, and it is sent with every following request.
    """

    def setUp(self):
        super().setUp()  # creates the temporary user (self.user_id)
        self.app = create_app()
        self.cookie_name = self.app.config["AUTH_COOKIE_NAME"]

        @self.app.route("/_private")
        @login_required  # BELOW route: Flask registers the protected version
        def _private():
            return jsonify({"user_id": g.user.id})

        self.client = self.app.test_client()

    def get_private(self, token=None):
        """Call the protected route, with the cookie if a token is given."""
        if token is not None:
            self.client.set_cookie(self.cookie_name, token)
        return self.client.get("/_private")

    def test_no_cookie_is_401(self):
        # never logged in: request.cookies.get() -> None -> Unauthorized
        r = self.get_private()
        self.assertEqual(r.status_code, 401)
        self.assertEqual(r.get_json(), {"error": "not logged in"})

    def test_fake_cookie_is_401(self):
        # a made-up token: its hash matches no session row
        r = self.get_private("not-a-real-token")
        self.assertEqual(r.status_code, 401)

    def test_valid_session_reaches_the_route(self):
        # real session -> the route runs and g.user is the right user
        token = create_session(self.user_id)
        r = self.get_private(token)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json(), {"user_id": self.user_id})

    def test_expired_session_is_401(self):
        # session past expire_at -> refused like no session at all
        token = create_session(self.user_id)
        past = datetime.now(UTC) - timedelta(minutes=1)
        conn.patch("session", {"expire_at": past}, "token_hash", _hash_token(token))
        r = self.get_private(token)
        self.assertEqual(r.status_code, 401)

    def test_deleted_user_is_401(self):
        # the session is valid but the user disappeared before get_user():
        # we simulate the race by making get_session_user_id see a valid
        # session while get_user finds nothing -> must be 401, not 500
        token = create_session(self.user_id)
        import app.tools.auth as auth_module

        real_get_user = auth_module.get_user
        auth_module.get_user = lambda user_id: None  # "user was just deleted"
        try:
            r = self.get_private(token)
        finally:
            auth_module.get_user = real_get_user
        self.assertEqual(r.status_code, 401)
        # same answer as "no session": the client is simply not logged in
        self.assertEqual(r.get_json(), {"error": "not logged in"})

    def test_route_name_is_kept(self):
        # @wraps keeps the real function name (Flask uses it as endpoint)
        self.assertIn("_private", self.app.view_functions)


if __name__ == "__main__":
    unittest.main()
