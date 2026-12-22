"""Missing application credentials and restore-time permissions."""
import io
import json
from pathlib import Path
import tarfile
import tempfile
import unittest
from unittest.mock import patch

import backup
import dashboard
import portable
import transfer


class RepairTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dest = Path(tmp.name)
        self.root = self.dest/"demo"
        self.root.mkdir()
        self.base = self.root/".env"
        self.base.write_text("DB_HOST=lerd-mariadb\nDB_YEAR_DATABASE=year_data\n")
        self.over = self.root/".env.lerd_override"
        self.over.write_text("DB_YEAR_DATABASE=year_data\n")
        self.plan = dict(site={}, extra=None, sql=[dict(service="mariadb", database="year_data")])
        self.plans = {"demo": self.plan}
        self.key = "demo/mariadb/year_data"

    def prepare(self, write=()):
        return portable.plan_replacements(self.dest, self.plans, "10.77.0.0/24", write,
                                          repair=True, replace_root=False)

    def test_only_active_files_and_read_only_default(self):
        other = self.root/".env.work"
        other.write_text("DB_YEAR_USERNAME=old\nDB_YEAR_PASSWORD=private\n")
        portable.describe(self.root, self.plan)
        self.assertTrue(self.plan["connections"][0]["incomplete"])
        accounts, changes = self.prepare()
        self.assertFalse(accounts[self.key]["write"])
        self.assertNotIn("private", str(changes))
        self.assertNotIn(accounts[self.key]["password"], json.dumps(dashboard.summary(self.plans)))
        with patch.object(transfer, "client") as client:
            portable.create_replacements(accounts, changes, {"mariadb": None})
            self.assertIn("GRANT SELECT ON", client.call_args.args[1])
        _, env, items = portable.bindings(self.root, self.plan)
        self.assertEqual(env["DB_YEAR_HOST"],"lerd-mariadb")
        self.assertEqual(env["DB_YEAR_PORT"],"3306")
        self.assertEqual(env["DB_YEAR_USERNAME"],accounts[self.key]["user"])
        self.assertEqual(env["DB_YEAR_PASSWORD"],accounts[self.key]["password"])
        self.assertFalse(items[0]["incomplete"] or items[0]["unsupported"])
        self.assertEqual(other.read_text(),"DB_YEAR_USERNAME=old\nDB_YEAR_PASSWORD=private\n")
        with self.assertRaises(ValueError):
            self.prepare()

    def test_distinct_opt_ins_and_explicit_write(self):
        self.base.write_text(self.base.read_text()+"DB_ADMIN_DATABASE=year_data\nDB_ADMIN_USERNAME=root\n")
        accounts, changes = self.prepare([self.key])
        self.assertIn(b"DB_ADMIN_USERNAME=root",changes[self.base])
        self.assertTrue(accounts[self.key]["write"])
        with self.assertRaises(ValueError):
            self.prepare(["demo/mariadb/other"])
        accounts, changes = portable.plan_replacements(self.dest,self.plans,"10.77.0.0/24",[])
        self.assertNotIn(b"DB_YEAR_USERNAME",changes[self.base])
        accounts, changes = portable.plan_replacements(self.dest,self.plans,"10.77.0.0/24",[],repair=True)
        self.assertEqual(len(accounts),1)
        self.assertEqual(changes[self.base].count(accounts[self.key]["user"].encode()),2)

    def test_no_repair_if_ambiguous_external_or_existing(self):
        base = self.base.read_text()
        for line in ("DB_YEAR_HOST=external", "DB_YEAR_PASSWORD=existing", "DB_YEAR_PORT=3307",
                     "DB_YEAR_URL=remote", "DB_YEAR_SOCKET=socket", "DB_YEAR_HOST=$OTHER",
                     "DB_YEAR_USERNAME=app", "DB_YEAR_DATABASE=year_data", "DB_YEAR_USERNAME=$USER",
                     "DB_YEAR_USER=\nDB_YEAR_USERNAME=", "DB_CONNECTION=sqlite"):
            with self.subTest(line=line):
                self.base.write_text(base+line+"\n")
                with self.assertRaises(ValueError):
                    self.prepare()
        self.base.write_text(base)
        (self.root/".lerd.local.yaml").write_text("env_provider: vault\n")
        with self.assertRaises(ValueError):
            self.prepare()

    def test_unambiguous_service_only(self):
        self.base.write_text("DB_YEAR_DATABASE=year_data\n")
        self.assertIn(self.key,self.prepare()[0])
        self.plan["sql"].append(dict(service="mariadb-two",database="year_data"))
        with self.assertRaises(ValueError):
            self.prepare()

    def test_inventory_accepts_explicit_site_mapping_only(self):
        self.base.write_text("DB_YEAR_DATABASE=year_data\n")
        with self.assertRaises(ValueError):
            backup.databases(self.root,{}, {})
        self.assertEqual(backup.databases(self.root,{"databases":self.plan["sql"]},{}),
                         {("mariadb","year_data")})

    def test_unrepaired_connection_is_skipped(self):
        with patch.object(portable.sp,"run") as call:
            self.assertEqual(portable.probe(self.dest,self.plans)[0][1],"SKIP")
            call.assert_not_called()

    def test_legacy_manifest_rescanned(self):
        self.plan["connections"] = [{"unsupported":True}]
        stream = io.BytesIO()
        with tarfile.open(fileobj=stream,mode="w") as tar:
            backup.add_bytes(tar,"manifest.json",dict(format=1,projects=self.plans))
            tar.add(self.root,arcname="demo")
            backup.add_bytes(tar,".lerd-backup/demo/site.json",{})
            backup.add_bytes(tar,backup.dump_path("demo",self.plan["sql"][0]),{})
            backup.add_bytes(tar,"links.json",{})
        stream.seek(0)
        plans,_,_ = backup.extract(stream,None,None,raw=True)
        info = dashboard.summary(plans)[0]["connections"][0]
        self.assertTrue(info["incomplete"])
        self.assertNotIn("password",info)
        self.assertNotIn("user",info)
