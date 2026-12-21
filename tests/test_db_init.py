from importlib import resources
from pathlib import Path
import sqlite3
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from alembic.config import Config
from alembic.script import ScriptDirectory

from nihil_history import db


class InitDbTests(unittest.TestCase):
    def setUp(self):
        self.db_path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "history.db"
        self.enterContext(patch.object(db, "load_config", return_value=SimpleNamespace(db_path=self.db_path)))
        self.enterContext(patch.object(db, "_ready", set()))
        self.migration_dir = resources.files("nihil_history").joinpath("alembic")

    def test_fast_path_head_is_the_alembic_head(self):
        self.assertFalse(db._at_head(self.db_path, self.migration_dir))  # missing DB
        db.init_db()
        self.assertTrue(db._at_head(self.db_path, self.migration_dir))
        cfg = Config()
        cfg.set_main_option("script_location", str(self.migration_dir))
        self.assertEqual(ScriptDirectory.from_config(cfg).get_heads(), [self._stamped()])

    def _stamped(self):
        with sqlite3.connect(self.db_path) as conn:
            return conn.execute("SELECT version_num FROM alembic_version").fetchone()[0]

    def test_up_to_date_db_does_not_load_alembic(self):
        db.init_db()
        db._ready.clear()
        with patch.dict(sys.modules, {"alembic": None}):  # importing alembic would raise
            db.init_db()
            db.init_db()
        self.assertEqual(db._ready, {self.db_path})

    def test_outdated_db_is_migrated(self):
        db.init_db()
        db._ready.clear()
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("UPDATE alembic_version SET version_num = '0010_add_host_ca_name'")
            conn.execute("ALTER TABLE access_links DROP COLUMN admin")
        self.assertFalse(db._at_head(self.db_path, self.migration_dir))
        db.init_db()
        self.assertTrue(db._at_head(self.db_path, self.migration_dir))


if __name__ == "__main__":
    unittest.main()
