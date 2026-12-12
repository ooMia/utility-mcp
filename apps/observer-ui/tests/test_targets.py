import tempfile
import unittest
from pathlib import Path

from backend.main import require_device
from backend.monitoring_store import MonitoringStore
from backend.targets import load_targets
from fastapi import HTTPException


class Targets(unittest.TestCase):
    def test_registration(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "config.toml"
            self.assertEqual(load_targets(path), {})
            entry = '[[targets]]\nid="host"\nkind="local"\nname="WSL"\n'
            path.write_text(entry * 2)
            with self.assertRaises(ValueError):
                load_targets(path)
            path.write_text(entry)
            for _ in range(2):
                store = MonitoringStore(path.with_suffix(".db"), load_targets(path))
                store.initialize()
                view = store.overview()
                self.assertEqual(len(view["devices"]), 1)
                self.assertEqual(view["history"], [])
                self.assertEqual(view["events"], [])
            with self.assertRaises(HTTPException) as exc:
                require_device("missing")
            self.assertEqual(exc.exception.status_code, 404)

    def test_explicit_local_profile(self):
        from backend.targets import local_targets

        with tempfile.TemporaryDirectory() as folder:
            db = Path(folder) / "measurement.sqlite3"
            targets = local_targets(str(db))
            self.assertEqual({t.kind for t in targets.values()}, {"local", "sqlite"})
            self.assertEqual(targets["measurement"].address, str(db))
            self.assertFalse(db.exists())
            with self.assertRaises(ValueError):
                local_targets("")
