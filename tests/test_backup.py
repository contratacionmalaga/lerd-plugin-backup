import io
import json
import tarfile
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
import lerd_api
import lerd_host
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
        self.settings = {"/api/services/presets": []}
        self.posts = []
        self.replies = {}
        case = self

        class Lerd(http.server.BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                assert self.headers["X-Lerd-Plugin-Token"] == token
                body = self.rfile.read(int(self.headers["Content-Length"]))
                case.posts.append((self.path, self.headers["Content-Type"], body))
                if self.path == "/api/services/presets/mariadb?version=11":
                    self.send_response(200)
                    self.send_header("Content-Type","application/x-ndjson")
                    self.end_headers()
                    for event in case.install_events:
                        if event.get("name") == "mariadb-11":
                            case.engines.append(case.installed_engine)
                        self.wfile.write(json.dumps(event).encode()+b"\n")
                    return
                if self.path == "/api/runs" and self.path not in case.replies:
                    link = json.loads(body)
                    case.sites.append(dict(name="sample", path=link["dir"]))
                    case.replies[self.path] = dict(run=dict(link, id="one", status="done"))
                if self.path == "/api/open-folder":
                    self.send_response(204)
                    self.end_headers()
                    return
                self.send_response(200)
                self.end_headers()
                self.wfile.write(json.dumps(case.replies.get(self.path, {"ok": True})).encode())

            def do_GET(self):
                assert self.headers["X-Lerd-Plugin-Token"] == token
                records = {"/api/sites": case.sites, "/api/databases": case.engines,
                           "/api/services": case.services, **case.settings}
                if self.path not in records and self.path.endswith("/config"):
                    self.send_error(400)
                    return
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
            (lerd_host, dict(RESTORES=self.output)),
            (lerd_api, dict(DATA=self.data, COPIES=self.copies, RESTORES=self.output)),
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

    def test_download_is_conditional_and_private(self):
        self.copies.mkdir()
        file = self.copies / "demo archive.tar.gz.gpg"
        file.write_bytes(b"fixture")
        job = dict(action="create", state="done", path=str(file))
        with patch("lerd_api.request", return_value=True) as request:
            self.assertEqual(lerd_api.download_path(job), "copies/demo archive.tar.gz.gpg")
            request.assert_called_once_with("plugin-files/backup?path=copies%2Fdemo+archive.tar.gz.gpg", head=True)
            request.reset_mock()
            link = self.copies / "link.tar.gz.gpg"
            link.symlink_to(self.key)
            for path in (link, self.key, self.copies / "bad.lerd-snapshot"):
                self.assertIsNone(lerd_api.download_path(dict(job, path=str(path))))
            request.assert_not_called()
        with patch("lerd_api.request", side_effect=ValueError("not supported")):
            self.assertIsNone(lerd_api.download_path(job))

    def test_reject_advanced_operations(self):
        file = self.sql_fixture()
        for flag in ("images", "accounts", "php", "link", "extras", "adapt", "repair",
                     "replaceRoot", "write", "probe"):
            with self.subTest(flag=flag), self.assertRaises(ValueError):
                dashboard.arguments(dict(action="restore", confirmed=True, to="new",
                                         password=self.key.read_text(), file=str(file), **{flag: True}))
        self.assertFalse(self.posts)

    def transfer_fixture(self, version, bad=None):
        import hashlib
        archive = self.copies / f"full-{version}.tar.gz.gpg"
        self.copies.mkdir(exist_ok=True)
        image = b"sample transfer"
        meta = dict(id="1"*64, sha256=hashlib.sha256(image).hexdigest())
        transfer = {"mariadb": dict(accounts=1, image=meta)}
        plan = dict(site=dict(name="sample"), extra=None, transfer=transfer,
                    sql=[dict(service="mariadb", database="reports", engine="mariadb")])
        if version == 4:
            plan["phpBundle"] = dict(meta, id="2"*64)
        with archive.open("wb") as file, backup.cipher(self.key.read_bytes(), output=file) as stream:
            with tarfile.open(fileobj=stream, mode="w|gz") as tar:
                backup.add_bytes(tar, "manifest.json", dict(format=version, projects={"sample":plan}))
                prefix = ".lerd-backup/.transfer/"
                if bad != "missing":
                    backup.add_bytes(tar, prefix + "sample/mariadb.json", [] if bad == "count" else [{"private":"fixture"}])
                for i in range(1, version-1):
                    info = tarfile.TarInfo(prefix + str(i)*64 + ".tar")
                    info.size = len(image)
                    tar.addfile(info, io.BytesIO(image[::-1] if bad == "digest" else image))
                tar.add(self.root / "sample", "sample", recursive=False)
                backup.add_bytes(tar, "sample/test.json", {"ok": True})
                backup.add_bytes(tar, ".lerd-backup/sample/site.json", {})
                backup.add_bytes(tar, ".lerd-backup/sample/sql/mariadb/reports.sql", {})
                backup.add_bytes(tar, "links.json", {})
        return archive

    def test_full_transfer_read_only(self):
        for version in (3, 4):
            file = self.transfer_fixture(version)
            self.cli("verify", file)
            self.cli("restore", file, "--to", str(version))
            dest = self.output / str(version)
            self.assertTrue((dest/"sample/test.json").exists())
            self.assertTrue((dest/".lerd-backup/sample/sql/mariadb/reports.sql").exists())
            self.assertFalse((dest/".lerd-backup/.transfer").exists())
        self.assertFalse(self.posts)

    def test_damaged_transfer_cancelled(self):
        for bad in ("digest", "missing", "count"):
            archive = self.transfer_fixture(4, bad)
            self.cli("restore", archive, "--to", bad, ok=False)
            self.assertFalse((self.output / bad).exists())
        self.assertFalse(self.posts)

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

    @unittest.skipUnless(shutil.which("restic"), "restic 0.17+ required")
    def test_portable_restores_without_original_repository(self):
        self.cli("all", "--incremental")
        marker = next(self.copies.glob("*.lerd-snapshot"))
        self.cli("portable", marker, "--site", "sample", ok=False)
        self.cli("portable", marker, "--out", self.root, ok=False)
        saved = self.key.read_bytes()
        self.key.write_text(secrets.token_hex(24))
        self.cli("portable", marker, ok=False)
        self.assertFalse(list(self.copies.glob("*.gpg")))
        self.key.write_bytes(saved)
        self.cli("portable", marker)
        archive, = self.copies.glob("portable-*.tar.gz.gpg")
        # Only the single file should be necessary on another computer.
        (self.copies / "lerd-restic").rename(self.root / "offline")
        marker.rename(self.root / "offline-marker")
        self.cli("verify", archive)
        self.cli("restore", archive, "--to", "portable")
        for project in ("sample", "other"):
            self.assertEqual((self.output / "portable" / project / "draft.txt").read_text(),
                             "work in progress")

    def legacy_volume(self, name, extra, marker, content):
        self.copies.mkdir(exist_ok=True)
        archive = self.copies / (name + ".gpg")
        plans = {name: dict(site={"name": name}, sql=[], extra=extra)}
        with archive.open("wb") as file, backup.cipher(self.key.read_bytes(), output=file) as stream:
            with tarfile.open(fileobj=stream, mode="w|gz") as tar:
                backup.add_bytes(tar, "manifest.json", dict(format=1, projects=plans))
                info = tarfile.TarInfo(name)
                info.type = tarfile.DIRTYPE
                info.mode = 0o700
                tar.addfile(info)
                backup.add_bytes(tar, f".lerd-backup/{name}/site.json", {})
                info = tarfile.TarInfo(f".lerd-backup/{name}/{extra}/{marker}")
                info.size = len(content)
                tar.addfile(info, io.BytesIO(content))
                backup.add_bytes(tar, "links.json", {})
        return archive

    def test_legacy_volume_recovery_stays_in_plugin_storage(self):
        for name, marker, content in [("openship", "data/PG_VERSION", b"16\n"),
                                      ("rustrak", "rustrak.db", (self.root / "sample/local.db").read_bytes())]:
            file = self.legacy_volume(name, name, marker, content)
            self.cli("verify", file)
            self.cli("restore", file, "--to", name, "--activate-data", ok=False)
            self.cli("restore", file, "--to", name)
            folder = self.output / name / ".lerd-backup" / name / name
            self.assertEqual((folder / marker).read_bytes(), content)
            with self.assertRaises(ValueError):
                dashboard.arguments(dict(action="restore", confirmed=True, file=str(file), extras=True,
                                         to="new", password=self.key.read_text()))
        self.assertFalse(self.posts)
        self.assertFalse((self.root / ".openship").exists())

    def test_reject_invalid_volume_metadata(self):
        for name, extra, marker in [("other", "openship", "data/PG_VERSION"),
                                    ("rustrak", "rustrak", "rustrak.db"),
                                    ("outside", "../outside", "file")]:
            archive = self.legacy_volume(name, extra, marker, b"")
            self.cli("restore", archive, "--to", name, ok=False)
            self.assertFalse((self.output / name).exists())

    def test_open_folder_only_accepts_known_destinations(self):
        self.copies.mkdir()
        self.output.mkdir()
        with patch.dict(os.environ, LERD_METHOD="POST"):
            self.assertTrue(dashboard.api("browse", {"reveal": "copies"})["opened"])
            self.assertEqual(json.loads(self.posts[0][2]), {"path": str(self.copies)})
            with self.assertRaises(ValueError):
                dashboard.api("browse", {"reveal": "copies", "path": str(self.root)})
            with self.assertRaises(ValueError):
                dashboard.api("browse", {"reveal": "result"})
            target = self.output / "example"
            target.mkdir()
            (target / ".lerd-backup").symlink_to(self.root)
            dashboard.save(dict(action="restore", state="done", path=str(target),
                                projects=[dict(extra="openship")]))
            with self.assertRaises(ValueError):
                dashboard.api("browse", {"reveal": "volumes"})
            self.assertEqual(len(self.posts), 1)
            with patch.object(backup, "request", side_effect=ValueError("not available")):
                self.assertEqual(dashboard.reveal("result"), {"opened": False, "path": str(target)})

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
        if shutil.which("restic"):
            incremental = job("create", site="sample", out=state["default"], incremental=True)
            result = job("portable", file=incremental["path"], whole=True)
            self.assertTrue(result["path"].endswith(".tar.gz.gpg"))
            self.assertEqual(job("verify", file=result["path"])["projects"][0]["name"], "sample")
        args, _ = self.pair_fixture()
        pair = job("create", site="sample", out=state["default"], pair=True, expectedSql=args.expected_sql)
        self.assertEqual([x["kind"] for x in pair["parts"]], ["codigo", "mariadb"])
        self.assertEqual(pair["parts"][1]["count"], 9)
        self.assertEqual(pair["parts"][1]["databases"], args.expected_sql)
        for part in pair["parts"]:
            result = job("verify", file=part["path"])
            self.assertEqual(result["projects"][0]["component"], part["kind"])
        volume = self.legacy_volume("openship", "openship", "data/PG_VERSION", b"16\n")
        result = job("restore", file=str(volume), to="legacy", confirmed=True)
        self.assertIn("sin activar", result["message"])
        self.assertTrue(api("browse", {"reveal": "volumes"})["opened"])
        self.assertEqual(json.loads(self.posts[-1][2])["path"], str(self.output / "legacy/.lerd-backup"))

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

    def sql_fixture(self):
        for service in ("mariadb-11", "postgres-17"):
            self.engines.append(dict(service=service, status="active", dump_format="sql",
                                     supports_create=True, supports_import=True, databases=[]))
        self.engines[0]["databases"] = [dict(name="sales"), dict(name="logs")]
        self.sites[0]["databases"] = [dict(service="mariadb-11", database=n) for n in ("sales", "logs")]
        self.cli("all")
        self.engines[0]["databases"] = []
        return next(self.copies.glob("*.gpg"))

    def test_sql_import_opt_in_and_multipart(self):
        import email.parser
        archive = self.sql_fixture()
        self.cli("verify", archive)
        self.cli("restore", archive, "--to", "files")
        self.assertEqual(self.posts, [])
        self.cli("restore", archive, "--site", "sample", "--to", "restored", "--import-db")
        self.assertEqual(len(self.posts), 4)
        for index, name in enumerate(("logs", "sales")):
            create, upload = self.posts[index*2:index*2+2]
            self.assertEqual(create[0], "/api/databases/mariadb-11/create")
            self.assertEqual(json.loads(create[2]), {"name": name})
            self.assertEqual(upload[0], "/api/databases/mariadb-11/import")
            form = email.parser.BytesParser().parsebytes(
                b"Content-Type: " + upload[1].encode() + b"\r\n\r\n" + upload[2])
            fields = [(part.get_param("name", header="content-disposition"), part.get_payload(decode=True))
                      for part in form.get_payload()]
            self.assertEqual(fields, [("database", name.encode()), ("file", b"-- mariadb-11/" + name.encode())])

    def test_preflight_has_no_side_effects(self):
        archive = self.sql_fixture()
        args = ["restore", archive, "--to", "failed", "--import-db"]
        self.cli(*args, "--service", "postgres-17", ok=False)
        self.cli(*args, "--service", "unlisted", ok=False)
        self.engines[0]["databases"] = [dict(name="sales")]
        self.cli(*args, ok=False)
        self.engines[0].update(databases=[], supports_import=False)
        self.cli(*args, ok=False)
        self.engines[0].update(supports_import=True)
        archive.write_bytes(archive.read_bytes()[:-25])
        self.cli(*args, ok=False)
        self.assertFalse((self.output / "failed").exists())
        self.assertEqual(self.posts, [])

    def test_api_failure_stops_and_keeps_staged_files(self):
        archive = self.sql_fixture()
        create = "/api/databases/mariadb-11/create"
        upload = "/api/databases/mariadb-11/import"
        self.replies[create] = {"ok": False, "error": "concurrent creation"}
        self.cli("restore", archive, "--to", "race", "--import-db", ok=False)
        self.assertEqual([p[0] for p in self.posts], [create])
        self.replies = {upload: {"ok": True, "errors": 1, "issues": ["PRIVATE SQL"]}}
        result = self.cli("restore", archive, "--to", "partial", "--import-db", ok=False)
        self.assertNotIn(b"PRIVATE SQL", result.stderr)
        self.assertEqual([p[0] for p in self.posts], [create, create, upload])
        self.assertTrue((self.output / "partial/.lerd-backup/sample/sql/mariadb-11/logs.sql").is_file())

    def install_fixture(self):
        import lerd_host
        file = self.sql_fixture()
        self.sites.clear()
        self.installed_engine = self.engines.pop(0)
        self.settings["/api/services/presets"] = [
            dict(name="mariadb", installed_tags=["10.11"], versions=[
                dict(tag="11", image="docker.io/library/mariadb:11"),
                dict(tag="10.11", image="docker.io/library/mariadb:10.11"),
                dict(tag="12", image="unknown:12"),
                dict(tag="latest", image="docker.io/library/mariadb:latest")])]
        self.settings["/api/image-estimate?preset=mariadb&version=11"] = dict(
            image="docker.io/library/mariadb:11", bytes=12345, local=False)
        self.assertEqual(len(lerd_host.maria_versions()), 1)
        self.install_events = [dict(phase="waiting_ready"), dict(phase="done", name="mariadb-11")]
        return dict(file=str(file), action="restore", sql=True, site="sample", confirmed=True, trusted=True,
                    password=self.key.read_text(), to="test", service="mariadb-11", allowInstall=True,
                    installMaria=lerd_host.quote("11"), linkSites=True, trustedCode=True, approvedSites=["sample"],
                    confirmedSql=["mariadb-11/logs", "mariadb-11/sales"])

    def test_install_import_link_and_back_up_again(self):
        data = self.install_fixture()
        args = dashboard.arguments(data)
        backup.read_copy(args)
        self.assertEqual(args.linked, ["sample"])
        self.assertEqual([x[0] for x in self.posts], ["/api/services/presets/mariadb?version=11"] +
                         ["/api/databases/mariadb-11/" + x for x in ("create", "import")] * 2 + ["/api/runs"])
        self.assertEqual(json.loads(self.posts[-1][2]),
                         dict(kind="link", dir=str(self.output / "test/sample")))
        self.assertEqual(list(lerd_api.inventory()), ["sample"])
        self.cli("project", "sample")
        self.cli("verify", next(self.copies.glob("sample-*.gpg")))

    def test_missing_approval_and_registry_collisions(self):
        data = self.install_fixture()
        for key in ("allowInstall", "trustedCode", "trusted", "confirmed", "approvedSites"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                dashboard.arguments({**data, key: False})
        self.sites.append(dict(name="SAMPLE", path=str(self.root / "other")))
        with self.assertRaisesRegex(ValueError, "ocupado"):
            backup.read_copy(dashboard.arguments(data))
        self.sites.clear()
        self.services.append(dict(name="mariadb-11", status="inactive"))
        with self.assertRaisesRegex(ValueError, "no está disponible"):
            backup.read_copy(dashboard.arguments(data))
        self.assertEqual(self.posts, [])

    def test_refuse_changed_image_or_site_selection(self):
        data = self.install_fixture()
        for extra in [dict(approvedSites=["other"]), dict(installMaria={**data["installMaria"], "size":1}),
                      dict(service="mariadb-12"), dict(confirmedSql=["mariadb-11/sales"])]:
            with self.subTest(keys=list(extra)), self.assertRaises(ValueError):
                backup.read_copy(dashboard.arguments({**data, **extra}))
        self.assertEqual(self.posts, [])

    def test_incomplete_preset_stream_never_imports(self):
        data = self.install_fixture()
        for events in [[], [dict(phase="done",name="other")], [dict(phase="error",error="private")],
                       [dict(phase="installing_config")]]:
            self.install_events = events
            with self.assertRaisesRegex(ValueError, "No se confirmó"):
                backup.read_copy(dashboard.arguments(data))
        self.assertEqual([p[0] for p in self.posts], ["/api/services/presets/mariadb?version=11"] * 4)

    def test_link_must_finish_and_register(self):
        import lerd_host
        from urllib.parse import urlencode
        root = self.output / "site"
        site = root / "sample"
        site.mkdir(parents=True)
        run = dict(kind="link",id="task",dir=str(site),status="running")
        self.replies["/api/runs"] = dict(run=run)
        path = "/api/runs?" + urlencode(dict(dir=str(site)))
        with patch("lerd_host.time.sleep"):
            for status in ("failed", "done"):
                self.settings[path] = dict(runs=[dict(run,status=status)])
                with self.assertRaisesRegex(ValueError, "vinculación"):
                    lerd_host.link(root, {"sample": {}})
            self.sites.append(dict(name="sample", path=str(site)))
            self.assertEqual(lerd_host.link(root, {"sample": {}}), ["sample"])

    def test_private_paths_not_accepted_as_linked_restores(self):
        for root in [self.data, self.data / "keys", self.output / "test/sample",
                     self.output / "test/.lerd-backup/sample"]:
            root.mkdir(parents=True, exist_ok=True)
            self.sites[:] = [dict(name="sample", path=str(root))]
            with self.assertRaises(ValueError):
                lerd_api.inventory()

    def test_occupied_database_after_install_stops_before_link(self):
        data = self.install_fixture()
        self.installed_engine["databases"] = [dict(name="sales")]
        with self.assertRaisesRegex(ValueError, "ya existe"):
            backup.read_copy(dashboard.arguments(data))
        self.assertEqual(len(self.posts), 1)
        self.assertFalse((self.output / "test").exists())

    def test_link_failure_keeps_files_and_imported_databases(self):
        data = self.install_fixture()
        self.replies["/api/runs"] = {"error": "failed"}
        args = dashboard.arguments(data)
        with self.assertRaisesRegex(ValueError, "vinculación"):
            backup.read_copy(args)
        self.assertTrue(args.published)
        self.assertTrue((args.to / "sample/local.db").is_file())
        self.assertEqual(sum(p[0].endswith("/import") for p in self.posts), 2)
        self.assertEqual(self.posts[-1][0], "/api/runs")

    def test_mapped_service_cannot_link_stale_connections(self):
        data = self.install_fixture()
        data.update(service="mariadb-13", installMaria=None)
        with self.assertRaisesRegex(ValueError, "conexiones"):
            backup.read_copy(dashboard.arguments(data))
        self.assertFalse(self.posts)

    def pair_fixture(self):
        names = ["sales_" + str(i) for i in range(9)]
        self.engines.append(dict(service="mariadb-131", status="active", dump_format="sql",
                                 supports_create=True, supports_import=True, databases=[dict(name=n) for n in names]))
        self.sites[0]["databases"] = [dict(service="mariadb-131", database=n) for n in names]
        plans = backup.inventory("sample")
        params = dict(action="create", site="sample", out=str(self.copies), password=self.key.read_text(),
                      pair=True, expectedSql=backup.sql_selection(plans))
        return dashboard.arguments(params), plans

    def test_ownership_rewrite_does_not_hide_sql_failures(self):
        from sql_restore import check_report
        note = {"message": "DEFINER clauses naming users the local engine does not have", "count": 4}
        self.assertEqual(check_report({"ok": True, "skipped": [note]}), 4)
        self.assertEqual(check_report({"ok": True}), 0)
        for override in [{"ok":False}, {"errors":1}, {"omitted":1}, {"issues":["failed"]},
                         {"skipped":[note, {"message":"unrecognized", "count":1}]},
                         {"skipped":[dict(note, count=False)]}, {"skipped":"unrecognized"}]:
            with self.subTest(override=override), self.assertRaises(ValueError):
                check_report({"ok":True, "skipped":[note], **override})

    def test_pair_nine_separate_and_recoverable(self):
        args, plans = self.pair_fixture()
        results = backup.create_pair(args, plans, lambda *_: None)
        code, sql = [Path(p["path"]) for p in results]
        self.assertEqual(results[1]["count"], 9)
        self.assertEqual(code.name.split("-codigo.")[0], sql.name.split("-mariadb.")[0])
        self.cli("verify", code)
        self.cli("verify", sql)
        self.cli("restore", code, "--to", "code")
        project = self.output / "code/sample"
        self.assertEqual((project/"draft.txt").read_text(), "work in progress")
        self.assertTrue((project/".env").is_file())
        self.assertFalse((project.parent/".lerd-backup/sample/sql").exists())
        self.engines[0]["databases"] = []
        self.cli("restore", sql, "--to", "db", "--import-db")
        self.assertFalse((self.output/"db/sample").exists())
        self.assertEqual(len(self.posts), 18)
        for i in range(9):
            dump = self.output / f"db/.lerd-backup/sample/sql/mariadb-131/sales_{i}.sql"
            self.assertEqual(dump.read_text(), f"-- mariadb-131/sales_{i}")

    def test_pair_rejects_inventory_change_and_omissions(self):
        args, plans = self.pair_fixture()
        for attr, value in [("expected_sql", []), ("incremental", True), ("allow_missing", True)]:
            with patch.object(args, attr, value), self.assertRaises(ValueError):
                backup.create_pair(args, plans, lambda *_: None)
        plans["sample"]["missing"] = ["mariadb-131/unavailable"]
        with self.assertRaises(ValueError):
            backup.create_pair(args, plans, lambda *_: None)
        self.assertFalse(list(self.copies.glob("*.gpg")))

    def test_pair_preserves_code_on_export_failure(self):
        args, plans = self.pair_fixture()
        events = []
        with patch("backup.export_sql", side_effect=ValueError("SQL failed")), self.assertRaises(ValueError):
            backup.create_pair(args, plans, lambda kind, phase, data: events.append((kind,phase,len(data))))
        self.assertEqual(events[-1], ("mariadb", "writing", 1))
        self.assertEqual(len(list(self.copies.glob("*.gpg"))), 1)
        self.cli("verify", next(self.copies.glob("*-codigo.tar.gz.gpg")))

    def test_pair_fails_on_source_digest_mismatch(self):
        args, plans = self.pair_fixture()
        real = backup.write_archive
        def damaged(*a, **kw):
            real(*a, **kw)
            kw["audit"]["sample/draft.txt"] = bytes(32)
        with patch("backup.write_archive", side_effect=damaged), self.assertRaisesRegex(ValueError, "SHA-256"):
            backup.create_pair(args, plans, lambda *_: None)
        self.assertFalse(list(self.copies.glob("*.gpg")))

    def test_dashboard_trust_and_selection(self):
        archive = self.sql_fixture()
        data = dict(file=str(archive), action="restore", sql=True, confirmed=True,
                    password=self.key.read_text(), to="trust", confirmedSql=["mariadb-11/logs"])
        with self.assertRaises(ValueError):
            dashboard.arguments(data)
        data["trusted"] = True
        with self.assertRaises(ValueError):
            backup.read_copy(dashboard.arguments(data))
        self.assertFalse(self.posts)
        data["confirmedSql"].append("mariadb-11/sales")
        data["service"] = "mysql"
        self.engines.append(dict(service="mysql", status="active", dump_format="sql",
                                 supports_create=True, supports_import=True, databases=[]))
        backup.read_copy(dashboard.arguments(data))
        self.assertEqual([p[0].split("/")[3] for p in self.posts], ["mysql"] * 4)

    def test_lerd_settings_and_legacy_database_mapping(self):
        self.sites[0].update(domain="shop.test", domains=["shop.test"], services=["cache", "mail"])
        self.settings = {
            "/api/sites/shop.test/nginx?scope=server": dict(exists=True, content="# site"),
            "/api/sites/shop.test/nginx?scope=location": dict(exists=True, content="# location"),
            "/api/services/cache/config": dict(supported=True, exists=True, content="# service"),
        }
        (self.data / "config.json").write_text(json.dumps({
            "sites": {"sample": {"databases": [{"service": "mysql", "database": "shop"}]}}}))
        self.engines = [dict(service="mysql", status="active", databases=[dict(name="shop")])]
        self.cli("project", "sample")
        self.cli("restore", next(self.copies.glob("*.gpg")), "--to", "config")
        meta = self.output / "config/.lerd-backup/sample"
        self.assertEqual((meta / "nginx/shop.test.conf").read_text(), "# site")
        self.assertEqual((meta / "nginx/shop.test.location.conf").read_text(), "# location")
        self.assertEqual((meta / "services/cache.conf").read_text(), "# service")
        self.assertFalse((meta / "services/mail.conf").exists())
        self.assertTrue((meta / "sql/mysql/shop.sql").is_file())
        self.assertFalse(self.posts)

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
