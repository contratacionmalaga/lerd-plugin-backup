import json
import os
from pathlib import Path
import secrets
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import backup
import dashboard
from engines import Server, engine_for, dbname


class ProjectTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.data = self.root / "state"
        self.key = self.root / "key"
        self.key.write_text(secrets.token_hex(32))
        self.key.chmod(0o600)
        self.env = dict(os.environ, HOME=str(self.root), LERD_PLUGIN_DATA=str(self.data),
                        XDG_DATA_HOME=str(self.root / "data"), XDG_CONFIG_HOME=str(self.root / "config"))
        self.registry = self.root / "data/lerd"
        self.registry.mkdir(parents=True)
        self.sites = []
        for name in ["sample", "other"]:
            site = self.root / name
            site.mkdir()
            (site / ".env").write_text("DB_CONNECTION=sqlite\nDB_DATABASE=local.db\n")
            (site / ".git").mkdir()
            (site / ".git/HEAD").write_text("ref: refs/heads/main\n")
            (site / "draft.txt").write_text("work in progress")
            (site / "inside").symlink_to("draft.txt")
            (site / "outside").symlink_to("../key")
            db = sqlite3.connect(site / "local.db")
            db.execute("CREATE TABLE sample (value INT)")
            db.execute("INSERT INTO sample VALUES (42)")
            db.commit()
            db.close()
            self.sites.append(dict(name=name, path=str(site)))
        (self.registry / "sites.yaml").write_text(json.dumps(dict(sites=self.sites)))

    def cli(self, action, *args, ok=True):
        proc = subprocess.run([sys.executable, "-B", backup.__file__, action, *args, "--key-file", self.key],
                              cwd=self.root, env=self.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.assertEqual(proc.returncode == 0, ok, proc.stderr[-500:])
        return proc

    def test_roundtrip(self):
        self.cli("all", "--out", self.root)
        archive = next(self.root.glob("all-*.gpg"))
        self.cli("verify", archive)
        output = self.root / "out"
        self.cli("restore", archive, "--site", "sample", "--to", output)
        self.assertFalse((output / "other").exists())
        self.assertEqual((output / "sample/inside").read_text(), "work in progress")
        self.assertFalse((output / "sample/outside").is_symlink())
        self.assertEqual((output / "sample/.git/HEAD").read_text(), "ref: refs/heads/main\n")
        db = sqlite3.connect(output / "sample/local.db")
        self.assertEqual(db.execute("SELECT value FROM sample").fetchall(), [(42,)])
        db.close()
        self.cli("restore", archive, "--to", output, ok=False)
        self.cli("restore", archive, "--to", self.root / "both")
        self.assertTrue((self.root / "both/other/local.db").is_file())
        self.key.write_text(secrets.token_hex(32))
        self.cli("restore", archive, "--to", self.root / "wrong", ok=False)
        self.assertFalse((self.root / "wrong").exists())

    @unittest.skipUnless(shutil.which("restic"), "restic 0.17+ required")
    def test_incremental(self):
        blob = self.root / "sample/data.bin"
        blob.write_bytes(os.urandom(4 * 1024 * 1024))
        self.cli("all", "--out", self.root, "--incremental")
        first = next(self.root.glob("*.lerd-snapshot"))
        (self.root / "sample/draft.txt").write_text("new version")
        (self.root / "other/draft.txt").unlink()
        self.cli("all", "--out", self.root, "--incremental")
        second, = set(self.root.glob("*.lerd-snapshot")) - {first}
        self.assertLess(json.loads(second.read_text())["added"], blob.stat().st_size)
        self.cli("verify", second)
        self.cli("restore", first, "--site", "sample", "--to", self.root / "first")
        self.cli("restore", second, "--to", self.root / "second")
        self.assertEqual((self.root / "first/sample/draft.txt").read_text(), "work in progress")
        self.assertEqual((self.root / "second/sample/draft.txt").read_text(), "new version")
        self.assertFalse((self.root / "second/other/draft.txt").exists())
        self.assertEqual(blob.read_bytes(), (self.root / "second/sample/data.bin").read_bytes())

    def test_corruption(self):
        self.cli("project", "sample", "--out", self.root)
        archive = next(self.root.glob("sample-*.gpg"))
        archive.write_bytes(archive.read_bytes()[:-25])
        self.cli("restore", archive, "--to", self.root / "bad", ok=False)
        self.assertFalse((self.root / "bad").exists())

    def test_multi_db_override(self):
        path = self.root / "sample"
        (path / ".env").write_text("DB_HOST=lerd-mysql\nDB_DATABASE=shop\nDB_LOG_DATABASE=old\n")
        (path / ".env.lerd_override").write_text("DB_LOG_DATABASE=logs\n")
        self.assertEqual(backup.databases(path, {}, {}), {("mysql", "shop"), ("mysql", "logs")})
        self.assertEqual(backup.databases(path, {}, {"databases": []}), set())
        (path / ".env").write_text("DB_HOST=external.invalid\nDB_DATABASE=shop\n")
        with self.assertRaises(ValueError):
            backup.databases(path, {}, {})

    def test_legacy_and_conflict(self):
        item = {"service": "mariadb", "database": "shop", "charset": "utf8mb4",
                "collation": "utf8mb4_general_ci"}
        plans = {"shop": {"sql": [item]}}
        args = backup.argparse.Namespace(service=None, import_db=True, activate_data=False)
        with patch.object(Server, "catalog", return_value={"shop": []}), patch.object(Server, "restore") as restore:
            with self.assertRaises(ValueError):
                backup.activate(self.root, plans, args)
            restore.assert_not_called()
        with patch.object(Server, "catalog", return_value={}), patch.object(Server, "restore") as restore:
            backup.activate(self.root, plans, args)
            restore.assert_called_once()

    def test_schedule(self):
        with patch.multiple(dashboard, DATA=self.data, PREFS=self.data / "preferences.json",
                            DEFAULT=self.root, LOCK=self.data / "job.lock", STATE=self.data / "job.json"), \
                patch.object(backup, "HOME", self.root), patch.object(backup, "LERD", self.registry), \
                patch.object(dashboard, "start", return_value={"id": "test"}) as start:
            self.data.mkdir()
            dashboard.tick()
            start.assert_not_called()
            args = dict(out=str(self.root / "backups"), site="sample", hours=1, password=secrets.token_hex(24))
            (self.root / "backups").mkdir()
            with self.assertRaises(ValueError):
                dashboard.configure(args)
            with patch("time.time", return_value=100):
                public = dashboard.configure(dict(args, consent=True))
                dashboard.tick()
                start.assert_not_called()
            self.assertNotIn("password", public)
            self.assertEqual(dashboard.PREFS.stat().st_mode & 0o777, 0o600)
            with patch("time.time", return_value=3701):
                dashboard.tick()
                dashboard.tick()
                start.assert_called_once()
            dashboard.configure(dict(args, hours=0))
            self.assertNotIn(args["password"], dashboard.PREFS.read_text())
            dashboard.tick()
            start.assert_called_once()

    def test_profiles_and_paths(self):
        for value in ("../file", "/etc/passwd", "./file", "dir/../x"):
            with self.assertRaises(ValueError):
                backup.valid_path(value)
        for value in ("mysql", "sys", "template1", "postgres", "a;drop", "-opt"):
            with self.assertRaises(ValueError):
                dbname(value)
        for name in ("openship", "rustrak"):
            self.assertIsNone(backup.profile(name, {"extra": None}))
        with self.assertRaises(ValueError):
            dashboard.arguments({"action": "restore", "file": "x", "password": "short"})

    def test_engines(self):
        for kind in ("postgres", "mysql", "mariadb"):
            self.assertEqual(engine_for(kind + "-dev"), kind)
            server = Server(kind, kind)
            with patch("engines.sp.run") as run:
                server.dump("shop", None)
                cmd = run.call_args.args[0]
                self.assertIn({"postgres": "pg_dump", "mysql": "mysqldump",
                               "mariadb": "mariadb-dump"}[kind], cmd)
                self.assertEqual(cmd[-1], "shop")
        with self.assertRaises(ValueError):
            engine_for("unsupported")


if __name__ == "__main__":
    unittest.main()
