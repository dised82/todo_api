"""Shared helpers for the tests.

These tests use the REAL database (the one in config.data_url).
Every test that needs a user creates a temporary one and deletes it at the
end: `on delete cascade` then removes its sessions too, so the DB is left clean.
"""

import secrets
import subprocess
import sys
import unittest
from pathlib import Path

from app.tools.conn_inst import conn

# project root (the folder that contains app/ and tests/)
ROOT = Path(__file__).resolve().parent.parent


def run_python(code: str, *flags: str) -> subprocess.CompletedProcess:
    """Run `code` in a NEW python process (from the project root).

    Needed for everything that happens at interpreter shutdown (atexit, __del__):
    it can only be observed by starting and stopping a separate interpreter.
    """
    return subprocess.run(
        [sys.executable, *flags, "-c", code],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,  # we inspect returncode ourselves
    )


class DBTestCase(unittest.TestCase):
    """Base class: gives each test a temporary user in self.user_id."""

    def setUp(self):
        # random username (<= 25 chars, the column limit) so tests never collide
        username = "test_" + secrets.token_hex(8)
        row = conn.post("users", ["username", "password_hash"], [username, "x"])
        self.user_id = row["id"]

    def tearDown(self):
        # deleting the user also deletes its sessions (on delete cascade)
        conn.delete("users", "id", self.user_id)
