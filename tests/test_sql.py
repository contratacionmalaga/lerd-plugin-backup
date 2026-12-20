"""Opt-in SQL round trip. Only uses a disposable, offline Podman container."""
import os
from pathlib import Path
import secrets
import subprocess as sp
import tempfile
import time
import unittest

from engines import Server


@unittest.skipUnless(os.environ.get("TEST_IMAGE"), "set TEST_IMAGE and TEST_ENGINE for the SQL integration test")
class SQLRoundTrip(unittest.TestCase):
    def test_engine(self):
        engine = os.environ["TEST_ENGINE"]
        name = engine + "-backup-test-" + secrets.token_hex(6)
        server = Server(name, engine, "container")
        variable = {"postgres": "POSTGRES_PASSWORD", "mariadb": "MARIADB_ROOT_PASSWORD",
                    "mysql": "MYSQL_ROOT_PASSWORD"}[engine]
        # Never publish a port or mount an existing database directory.
        options = ["--tmpfs", "/var/lib/mysql:rw,size=1024m"] if engine == "mysql" else []
        extra = ["--innodb-use-native-aio=OFF", "--mysqlx=OFF", "--skip-name-resolve"] if engine == "mysql" else []
        sp.run(["podman", "run", "--pull=never", "--rm", "--detach", "--network=none",
                *options, "--name", server.container, "-e", variable, os.environ["TEST_IMAGE"], *extra],
               env=dict(os.environ, **{variable: secrets.token_hex(24)}), check=True)
        try:
            for _ in range(90):
                try:
                    process = sp.check_output(["podman", "exec", server.container, "cat", "/proc/1/comm"],
                                              text=True).strip()
                    if process in ("postgres", "mariadbd", "mysqld") and server.query("SELECT 1") == ["1"]:
                        break
                except sp.CalledProcessError:
                    pass
                time.sleep(1)
            else:
                sp.run(["podman", "logs", "--tail", "20", server.container], check=False)
                self.fail("database did not start")
            server.query("CREATE DATABASE sample")
            def query(sql):
                args = (["psql", "-XAt", "-v", "ON_ERROR_STOP=1", "-d", "sample", "-c", sql] if server.pg else
                        [engine, "--protocol=socket", "-uroot", "-NB", "sample", "-e", sql])
                return sp.check_output(server.command(*args), text=True).strip()
            query("CREATE TABLE example (value INTEGER); INSERT INTO example VALUES (42)")
            charset, collation = server.catalog()["sample"]
            with tempfile.TemporaryDirectory() as tmp:
                dump = Path(tmp) / "sample.sql"
                with dump.open("wb") as stream:
                    server.dump("sample", stream)
                server.query("DROP DATABASE sample")
                server.restore(dict(database="sample", charset=charset, collation=collation), dump)
                self.assertEqual(query("SELECT value FROM example"), "42")
        finally:
            if engine == "mysql":
                sp.run(server.command("mysqladmin", "--protocol=socket", "-uroot", "shutdown"),
                       timeout=30, check=False)
            sp.run(["podman", "stop", "--ignore", "-t", "15", server.container], check=True)
