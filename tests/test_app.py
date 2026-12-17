"""Tests of the Flask application setup (app/__init__.py, config.py).

TestFromObject checks how from_object works (independent of your code).
TestCreateApp checks YOUR create_app(): it fails until create_app()
loads the config with app.config.from_object(...).
"""

import unittest

from flask import Flask
from psycopg import errors as pg_errors

from app import create_app
from app.config import config, prod_config
from app.tools.errors import AlreadyExists, InvalidData, NotFound, Unauthorized


class TestFromObject(unittest.TestCase):
    def test_flask_defaults_before_loading(self):
        # without from_object, Flask ignores config.py and uses its own defaults
        app = Flask(__name__)
        self.assertIsNone(app.config["SESSION_COOKIE_SAMESITE"])
        self.assertNotIn("SESSION_LIFETIME", app.config)

    def test_from_object_copies_uppercase_attributes(self):
        # from_object copies every UPPERCASE attribute of the class
        app = Flask(__name__)
        app.config.from_object(config)
        self.assertEqual(app.config["SESSION_COOKIE_SAMESITE"], "Lax")
        self.assertTrue(app.config["SESSION_COOKIE_HTTPONLY"])
        self.assertEqual(app.config["SESSION_LIFETIME"], config.SESSION_LIFETIME)

    def test_prod_config_overrides_secure(self):
        # prod_config inherits from config and only changes SECURE (https only)
        app = Flask(__name__)
        app.config.from_object(prod_config)
        self.assertTrue(app.config["SESSION_COOKIE_SECURE"])
        self.assertEqual(app.config["SESSION_COOKIE_SAMESITE"], "Lax")


class TestCreateApp(unittest.TestCase):
    def test_create_app_loads_the_config(self):
        # create_app() must call app.config.from_object(...)
        app = create_app()
        self.assertEqual(app.config["SESSION_COOKIE_SAMESITE"], "Lax")
        self.assertEqual(app.config["SESSION_LIFETIME"], config.SESSION_LIFETIME)

    def test_create_app_uses_the_given_config(self):
        # create_app(prod_config) must load THAT class (the parameter),
        # not always the dev config -> SECURE is True only in prod
        self.assertFalse(create_app().config["SESSION_COOKIE_SECURE"])
        self.assertTrue(create_app(prod_config).config["SESSION_COOKIE_SECURE"])

    def test_index_route_is_registered(self):
        # the "routes" blueprint is registered: "/" and "/index" exist
        app = create_app()
        rules = {rule.rule for rule in app.url_map.iter_rules()}
        self.assertIn("/", rules)
        self.assertIn("/index", rules)


class TestErrorHandlers(unittest.TestCase):
    """register_errors(app): every error becomes a JSON response.

    We add fake routes that only raise an error, then call them with
    Flask's test client (no real server, no network).
    """

    def setUp(self):
        self.app = create_app()

        @self.app.route("/_raise/<name>")
        def _raise(name):
            if name == "notfound":
                raise NotFound("list not found")
            if name == "exists":
                raise AlreadyExists("username already taken")
            if name == "invalid":
                raise InvalidData("username too long")
            if name == "unauthorized":
                raise Unauthorized("wrong username or password")
            if name == "db":
                # a fake PostgreSQL error whose text leaks a table name
                raise pg_errors.UndefinedTable('relation "secret_table" does not exist')
            return "no error"

        self.client = self.app.test_client()

    def test_app_errors_become_json_with_their_status(self):
        # one handler for AppError covers ALL its subclasses
        cases = {
            "notfound": (404, "list not found"),
            "exists": (409, "username already taken"),
            "invalid": (400, "username too long"),
            "unauthorized": (401, "wrong username or password"),
        }
        for name, (status, message) in cases.items():
            with self.subTest(name=name):
                r = self.client.get(f"/_raise/{name}")
                self.assertEqual(r.status_code, status)
                self.assertTrue(r.is_json)  # JSON, not Flask's HTML page
                self.assertEqual(r.get_json(), {"error": message})

    def test_db_error_is_500_with_a_generic_message(self):
        # database error -> 500, and the client never sees the SQL details
        self.app.logger.disabled = True  # hide the expected traceback in the output
        r = self.client.get("/_raise/db")
        self.assertEqual(r.status_code, 500)
        self.assertTrue(r.is_json)
        self.assertNotIn("secret_table", r.get_data(as_text=True))
        self.assertEqual(
            r.get_json(), {"error": "internal server error, please try again later"}
        )



class TestFlaskErrorsAreJson(unittest.TestCase):
    """Errors raised by Flask itself (HTTPException) are JSON too."""

    def setUp(self):
        self.app = create_app()

        @self.app.route("/_boom")
        def _boom():
            # an unexpected bug whose message leaks an internal name
            raise KeyError("secret_column")

        self.client = self.app.test_client()

    def test_unknown_url_is_json_404(self):
        r = self.client.get("/does-not-exist")
        self.assertEqual(r.status_code, 404)
        self.assertTrue(r.is_json)
        self.assertEqual(r.get_json(), {"error": "not found"})

    def test_bad_int_in_url_is_json_404(self):
        # <int:list_id> does not match "abc": Flask's own 404
        r = self.client.get("/lists/abc")
        self.assertEqual(r.status_code, 404)
        self.assertEqual(r.get_json(), {"error": "not found"})

    def test_wrong_method_is_json_405_with_allow_header(self):
        # get_response() keeps Werkzeug's headers: Allow lists the methods
        r = self.client.put("/lists")
        self.assertEqual(r.status_code, 405)
        self.assertEqual(r.get_json(), {"error": "method not allowed"})
        allowed = {m.strip() for m in r.headers["Allow"].split(",")}
        self.assertTrue({"GET", "POST"} <= allowed)

    def test_unexpected_bug_is_json_500_without_details(self):
        # an uncaught exception becomes InternalServerError (an HTTPException)
        self.app.logger.disabled = True  # the traceback still goes to the logs
        r = self.client.get("/_boom")
        self.assertEqual(r.status_code, 500)
        self.assertEqual(r.get_json(), {"error": "internal server error"})
        self.assertNotIn("secret_column", r.get_data(as_text=True))

    def test_app_errors_keep_their_own_handler(self):
        # the most specific handler wins: AppError is not swallowed by HTTPException
        r = self.client.get("/auth/me")
        self.assertEqual(r.get_json(), {"error": "not logged in"})


if __name__ == "__main__":
    unittest.main()
