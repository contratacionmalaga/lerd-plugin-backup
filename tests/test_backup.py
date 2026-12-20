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

import http.server
import threading

os.environ["LERD_PLUGIN_DATA"] = str(Path(tempfile.gettempdir()).resolve() / "backup-test-placeholder")
import backup
import boundaries
import dashboard


class ProjectTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.data = self.root / "state"
        self.data.mkdir()
        self.copies = self.data / "copies"
        self.output = self.data / "restores"
        self.key = self.data / "keys" / "secret"
        self.key.parent.mkdir()
        self.key.write_text(secrets.token_hex(32))
        self.key.chmod(0o600)
        token = secrets.token_hex(20)
        self.engines = []
        self.services = []
        self.binary = self.root / "lerd"
        self.binary.write_text("""#!/usr/bin/env python3
import sys, os
from pathlib import Path
assert "LERD_API_TOKEN" not in os.environ
assert sys.argv[1:3] == ["db:export", "--service"]
assert sys.argv[4] == "--database" and sys.argv[6] == "--output"
assert Path(sys.argv[7]).is_relative_to(Path(os.environ["LERD_PLUGIN_DATA"]))
Path(sys.argv[7]).write_text("-- " + sys.argv[3] + "/" + sys.argv[5])
""")
        self.binary.chmod(0o700)
        case = self

        class Lerd(http.server.BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                assert self.headers["X-Lerd-Plugin-Token"] == token
                records = {"/api/sites": case.sites, "/api/databases": case.engines,
                           "/api/services": case.services}
                if case.redirect:
                    self.send_response(302)
                    self.send_header("Location", "https://example.invalid/")
                    self.end_headers()
                    return
                self.send_response(200)
                self.end_headers()
                self.wfile.write(json.dumps(records[self.path]).encode())

        self.redirect = False
        server = http.server.HTTPServer(("127.0.0.1", 0), Lerd)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.env = dict(os.environ, HOME=str(self.root), LERD_PLUGIN_DATA=str(self.data),
                        LERD_BIN=str(self.binary), LERD_API_URL="http://127.0.0.1:%d" % server.server_port,
                        LERD_API_TOKEN=token, LERD_PLUGIN_DIR=str(Path(backup.__file__).parent))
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
        for module, values in [
            (boundaries, dict(DATA=self.data, COPIES=self.copies, RESTORES=self.output)),
            (backup, dict(DATA=self.data, COPIES=self.copies, RESTORES=self.output)),
            (dashboard, dict(DATA=self.data, DEFAULT=self.copies, PREFS=self.data / "prefs.json",
                             LOCK=self.data / "lock", STATE=self.data / "job.json")),
        ]:
            patcher = patch.multiple(module, **values)
            patcher.start()
            self.addCleanup(patcher.stop)
        patcher = patch.dict(os.environ, self.env)
        patcher.start()
        self.addCleanup(patcher.stop)

    def cli(self, action, *args, ok=True):
        proc = subprocess.run([sys.executable, "-B", backup.__file__, action, *args, "--key-file", self.key],
                              cwd=self.root, env=self.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.assertEqual(proc.returncode == 0, ok, proc.stderr[-500:])
        return proc

    def test_roundtrip(self):
        self.cli("all", "--out", self.copies)
        archive = next(self.copies.glob("all-*.gpg"))
        self.cli("verify", archive)
        output = self.output / "out"
        self.cli("restore", archive, "--site", "sample", "--to", output)
        self.assertFalse((output / "other").exists())
        self.assertEqual((output / "sample/inside").read_text(), "work in progress")
        self.assertFalse((output / "sample/outside").is_symlink())
        self.assertEqual((output / "sample/.git/HEAD").read_text(), "ref: refs/heads/main\n")
        db = sqlite3.connect(output / "sample/local.db")
        self.assertEqual(db.execute("SELECT value FROM sample").fetchall(), [(42,)])
        db.close()
        self.cli("restore", archive, "--to", output, ok=False)
        self.cli("restore", archive, "--to", self.output / "both")
        self.assertTrue((self.output / "both/other/local.db").is_file())
        self.key.write_text(secrets.token_hex(32))
        self.cli("restore", archive, "--to", self.output / "wrong", ok=False)
        self.assertFalse((self.output / "wrong").exists())

    @unittest.skipUnless(shutil.which("restic"), "restic 0.17+ required")
    def test_incremental(self):
        blob = self.root / "sample/data.bin"
        blob.write_bytes(os.urandom(4 * 1024 * 1024))
        self.cli("all", "--out", self.copies, "--incremental")
        first = next(self.copies.glob("*.lerd-snapshot"))
        (self.root / "sample/draft.txt").write_text("new version")
        (self.root / "other/draft.txt").unlink()
        self.cli("all", "--out", self.copies, "--incremental")
        second, = set(self.copies.glob("*.lerd-snapshot")) - {first}
        self.assertLess(json.loads(second.read_text())["added"], blob.stat().st_size)
        self.cli("verify", second)
        self.cli("restore", first, "--site", "sample", "--to", self.output / "first")
        self.cli("restore", second, "--to", self.output / "second")
        self.assertEqual((self.output / "first/sample/draft.txt").read_text(), "work in progress")
        self.assertEqual((self.output / "second/sample/draft.txt").read_text(), "new version")
        self.assertFalse((self.output / "second/other/draft.txt").exists())
        self.assertEqual(blob.read_bytes(), (self.output / "second/sample/data.bin").read_bytes())

    def test_corruption(self):
        self.cli("project", "sample", "--out", self.copies)
        archive = next(self.copies.glob("sample-*.gpg"))
        archive.write_bytes(archive.read_bytes()[:-25])
        self.cli("restore", archive, "--to", self.output / "bad", ok=False)
        self.assertFalse((self.output / "bad").exists())

    def test_multi_db_override(self):
        path = self.root / "sample"
        (path / ".env").write_text("DB_HOST=lerd-mysql\nDB_DATABASE=shop\nDB_LOG_DATABASE=old\n")
        (path / ".env.lerd_override").write_text("DB_LOG_DATABASE=logs\n")
        self.assertEqual(backup.databases(path, {}, {}), {("mysql", "shop"), ("mysql", "logs")})
        (path / ".env").write_text("DB_HOST=external.invalid\nDB_DATABASE=shop\n")
        with self.assertRaises(ValueError):
            backup.databases(path, {}, {})

    def test_sql_via_lerd(self):
        for service in ("mariadb-11", "mysql", "postgres"):
            self.engines.append(dict(service=service, status="active", port=3306,
                                     databases=[dict(name="shop"), dict(name="shop_testing")]))
        self.sites[0]["databases"] = [dict(service=e["service"], database="shop") for e in self.engines]
        self.sites[0]["private"] = self.env["LERD_API_TOKEN"]
        self.cli("project", "sample", "--testing")
        archive = next(self.copies.glob("*.gpg"))
        self.cli("restore", archive, "--to", "sql")
        meta = self.output / "sql/.lerd-backup/sample"
        self.assertNotIn(self.env["LERD_API_TOKEN"], (meta / "site.json").read_text())
        for e in self.engines:
            for db in ("shop", "shop_testing"):
                service = e["service"]
                dump = meta / "sql" / service / (db + ".sql")
                self.assertEqual(dump.read_text(), f"-- {service}/{db}")
        self.cli("restore", archive, "--to", "unsafe", "--import-db", ok=False)

    def test_custom_service_and_failed_export(self):
        self.services.append(dict(name="mariadb-11", published_port=3311, status="active"))
        (self.root / "sample/.env").write_text("DB_HOST=localhost\nDB_PORT=3311\nDB_DATABASE=shop\n")
        self.assertEqual(backup.inventory("sample")["sample"]["unlisted"], ["mariadb-11/shop"])
        self.binary.write_text("#!/bin/sh\nexit 1\n")
        self.cli("all", ok=False)
        self.assertFalse(list(self.copies.iterdir()))

    def test_access_boundaries(self):
        self.copies.mkdir()
        link = self.copies / "outside"
        link.symlink_to(self.root)
        for path in (self.root, self.copies / "..", link, link / "sub"):
            self.cli("all", "--out", path, ok=False)
            with self.assertRaises(ValueError):
                dashboard.browse(dict(path=str(path)))
            with self.assertRaises(ValueError):
                dashboard.configure(dict(out=str(path)))
        self.cli("all")
        archive = next(self.copies.glob("*.gpg"))
        self.cli("restore", archive, "--to", self.root / "escape", ok=False)
        self.cli("restore", archive, "--to", "../escape", ok=False)
        self.assertFalse((self.root / "escape").exists())
        self.assertIsNone(dashboard.browse({})["parent"])
        self.assertIsNone(dashboard.browse({"restore": True})["parent"])
        self.assertNotIn("LERD_API_TOKEN", boundaries.child_env())

    def test_loopback_only(self):
        self.redirect = True
        with self.assertRaises(ValueError):
            backup.registered()
        for url in ("http://127.0.0.1:123@host:80", "http://example.invalid:80", "http://127.0.0.1:9/path"):
            with patch.dict(os.environ, LERD_API_URL=url), self.assertRaises(ValueError):
                backup.registered()

    def test_dashboard_end_to_end(self):
        import time

        def api(action, payload=None):
            env = dict(self.env, LERD_METHOD="POST" if payload else "GET")
            response = subprocess.run([sys.executable, "-B", dashboard.__file__, action],
                                      input=json.dumps(payload or {}), text=True, env=env,
                                      capture_output=True, check=True, timeout=30)
            result = json.loads(response.stdout)
            self.assertNotIn("error", result)
            return result

        def job(action, **fields):
            password = self.key.read_text()
            info = api("run", dict(action=action, password=password, **fields))["job"]
            deadline = time.monotonic() + 30
            while info["state"] == "running" and time.monotonic() < deadline:
                time.sleep(0.1)
                info = api("status")["job"]
            self.assertEqual(info["state"], "done", info)
            self.assertNotIn(password, json.dumps(info))
            return info

        state = api("state")
        self.assertEqual(state["default"], str(self.copies))
        created = job("create", site="sample", out=state["default"])
        verified = job("verify", file=created["path"])
        self.assertEqual(verified["projects"][0]["name"], "sample")
        restored = job("restore", file=created["path"], to="recovered", confirmed=True)
        self.assertEqual((self.output / "recovered/sample/draft.txt").read_text(), "work in progress")
        self.assertEqual(restored["path"], str(self.output / "recovered"))

    def test_cli_and_dashboard_reject_unsafe_paths(self):
        self.copies.mkdir()
        self.output.mkdir()
        (self.output / "link").symlink_to(self.root)
        (self.copies / "fake.gpg").symlink_to(self.key)
        for path in (self.root, self.output / "link" / "new", self.output / "../escape"):
            with self.assertRaises(ValueError):
                dashboard.destination(path, restore=True)
        with self.assertRaises(ValueError):
            dashboard.arguments(dict(action="verify", password=self.key.read_text(), file="fake.gpg"))
        self.cli("verify", self.copies / "fake.gpg", ok=False)
        self.assertNotIn("fake.gpg", str(dashboard.browse({})["files"]))

    def test_schedule(self):
        with patch.object(dashboard, "start", return_value={"id": "test"}) as start:
            dashboard.tick()
            start.assert_not_called()
            args = dict(out=str(self.copies), site="sample", hours=1, password=secrets.token_hex(24))
            self.copies.mkdir()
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
                backup.dbname(value)
        with self.assertRaises(ValueError):
            dashboard.arguments({"action": "restore", "file": "x", "password": "short"})

if __name__ == "__main__":
    unittest.main()
