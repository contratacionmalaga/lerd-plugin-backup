from pathlib import Path
import tempfile
import json
import unittest
from unittest.mock import patch
from types import SimpleNamespace
import portable as m
import transfer as t
import dashboard


class WorkstationTests(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.dest=Path(d.name)
        self.root=self.dest/"demo"
        self.root.mkdir()
        self.base=self.root/".env"
        self.base.write_text("DB_HOST=lerd-mariadb-131\nDB_APP_DATABASE=shop_1\nDB_APP_USERNAME='root' # user\nDB_APP_PASSWORD=\nDB_OUT_HOST=remote\nDB_OUT_DATABASE=shop_1\nDB_OUT_USERNAME=root\n")
        self.over=self.root/".env.lerd_override"
        self.over.write_text("DB_APP_USERNAME=root\nDB_APP_PASSWORD=old\n")
        self.sql=dict(service="mariadb-131",engine="mariadb",database="shop_1")
        self.plan={"site":{},"sql":[self.sql],"_accounts":{"mariadb-131":[]},
                   "missing":[],"originNet":"10.89.0.0/24"}
        self.plans={"demo":self.plan}
        self.net="10.77.0.0/24"
        self.servers={"mariadb-131":None}

    def test_scoped_replacement(self):
        inactive=self.root/".env.production"
        inactive.write_text("DB_APP_USERNAME=root\n")
        m.describe(self.root,self.plan)
        self.assertEqual(len(self.plan["connections"]),1)
        accounts,changes=m.plan_replacements(self.dest,self.plans,self.net,[])
        account=next(iter(accounts.values()))
        self.assertNotIn(account["password"],json.dumps(dashboard.summary(self.plans)))
        with patch.object(t,"client") as send:
            m.create_replacements(accounts,changes,self.servers)
            grant=send.call_args.args[1]
            self.assertIn("GRANT SELECT ON",grant)
            self.assertIn("shop\\_1",grant)
            self.assertIn("10.77.0.0/255.255.255.0",grant)
            self.assertNotIn("GRANT OPTION",grant)
        self.assertIn("DB_OUT_USERNAME=root",self.base.read_text())
        self.assertEqual(inactive.read_text(),"DB_APP_USERNAME=root\n")
        for f in [self.base,self.over]:
            self.assertIn("DB_APP_USERNAME="+account["user"],f.read_text())
            self.assertIn("DB_APP_PASSWORD="+account["password"],f.read_text())

    def test_write_only_by_consent(self):
        with self.assertRaises(ValueError):
            m.plan_replacements(self.dest,self.plans,self.net,["demo/mariadb-131/other"])
        a,c=m.plan_replacements(self.dest,self.plans,self.net,["demo/mariadb-131/shop_1"])
        with patch.object(t,"client") as send:
            m.create_replacements(a,c,self.servers)
            self.assertIn("GRANT SELECT, INSERT, UPDATE, DELETE ON",send.call_args.args[1])
            self.assertNotIn("ALL",send.call_args.args[1])

    def test_revokes_new_user_if_grant_fails(self):
        prev=self.base.read_bytes()
        a,c=m.plan_replacements(self.dest,self.plans,self.net,[])
        with patch.object(t,"client",side_effect=[[],ValueError(),[]]) as send:
            with self.assertRaises(ValueError):
                m.create_replacements(a,c,self.servers)
            self.assertTrue(send.call_args.args[1].startswith("DROP USER "))
        self.assertEqual(prev,self.base.read_bytes())
        self.assertEqual(len(list(self.root.iterdir())),2)

    def test_ambiguous_env(self):
        for suffix in ["DB_APP_USERNAME=root\n","DB_APP_URL=example\n","DB_APP_PASSWORD=second\n"]:
            old=self.base.read_bytes()
            self.base.write_bytes(old+suffix.encode())
            with self.assertRaises(ValueError):
                m.plan_replacements(self.dest,self.plans,self.net,[])
            self.base.write_bytes(old)

    def test_refuse_env_link(self):
        self.over.unlink()
        self.over.symlink_to(self.base)
        with self.assertRaises(ValueError):
            m.plan_replacements(self.dest,self.plans,self.net,[])

    def test_remap_only_original_network(self):
        hosts=["10.89.0.0/255.255.255.0","10.89.0.5","127.0.0.1","10.5.0.0/255.255.255.0","%"]
        rows={("app",host):dict(host=host) for host in hosts}
        result=m.remap({"mariadb-131":rows},self.plans,self.net)["mariadb-131"]
        self.assertEqual(set(k[1] for k in result),{*hosts[1:],"10.77.0.0/255.255.255.0"})
        rows["app","10.77.0.0/255.255.255.0"]={}
        with self.assertRaises(ValueError):
            m.remap({"mariadb-131":rows},self.plans,self.net)

    def test_stale_network_refused(self):
        args=SimpleNamespace(adapt=True,accounts=True,replace_root=False,network=self.net,service=None,import_db=True)
        with patch.object(m,'network',return_value="10.88.0.0/24"),self.assertRaises(ValueError):
            m.options(args)

    def test_php_capsule_restrictions(self):
        meta=dict(version='8.5',kind='php',chain=['a'*64,'b'*64],id='a'*64,arch='amd64',sha256='c'*64)
        site=dict(php_version='8.5',runtime='fpm-custom')
        m.php_meta(meta,site)
        for change in [dict(chain=['../']),dict(version='8.6'),dict(chain=['a'*64]*2),dict(kind='maria')]:
            with self.assertRaises(ValueError):
                m.php_meta(dict(meta,**change),site)
        with self.assertRaises(ValueError):
            m.php_tag("8.5;sh")

    def test_probe_does_not_send_admin_credentials(self):
        with patch.object(m.sp,"run") as call:
            self.assertEqual(m.probe(self.dest,self.plans)[0][1],"ROOT")
            call.assert_not_called()
