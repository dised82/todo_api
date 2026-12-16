"""Tests of the shared connection and of its clean shutdown.

conn_inst.py : one shared Connexion + atexit.register(conn.pool.stop)
conn.py      : __del__ is only an ALARM (ResourceWarning if the pool was not closed)

Each test starts a separate python process, because what we check happens
when the interpreter stops. `-X dev` shows the ResourceWarnings
(they are hidden by default).
"""

import unittest

from .base import run_python


class TestConnShutdown(unittest.TestCase):
    def test_import_and_exit_is_clean(self):
        # importing funcs creates the shared conn; at exit, atexit closes the pool
        # BEFORE finalization -> no PythonFinalizationError, no ResourceWarning
        r = run_python("import app.tools.funcs; print('ok')", "-X", "dev")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.strip(), "ok")
        self.assertNotIn("Error", r.stderr)
        self.assertNotIn("ResourceWarning", r.stderr)

    def test_forgotten_pool_raises_the_alarm(self):
        # a Connexion destroyed while still open -> __del__ warns (guard 4)
        # and closes the pool itself as a safety net
        code = (
            "import gc\n"
            "from app.data.conn import Connexion\n"
            "c = Connexion()\n"
            "del c\n"
            "gc.collect()\n"
        )
        r = run_python(code, "-X", "dev")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("ResourceWarning", r.stderr)
        self.assertIn("Connexion was not closed", r.stderr)

    def test_stopped_pool_is_silent(self):
        # pool closed by its owner -> is_open is False -> __del__ returns (guard 3)
        code = (
            "import gc\n"
            "from app.data.conn import Connexion\n"
            "c = Connexion()\n"
            "c.pool.stop()\n"
            "print(c.is_open)\n"
            "del c\n"
            "gc.collect()\n"
        )
        r = run_python(code, "-X", "dev")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.strip(), "False")
        self.assertNotIn("ResourceWarning", r.stderr)

    def test_half_built_object_is_silent(self):
        # object created WITHOUT __init__ (no _pool attribute):
        # __del__ must return on guard 2 instead of crashing
        code = (
            "import gc\n"
            "from app.data.conn import Connexion\n"
            "c = Connexion.__new__(Connexion)\n"
            "del c\n"
            "gc.collect()\n"
        )
        r = run_python(code, "-X", "dev")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stderr, "")


if __name__ == "__main__":
    unittest.main()
