"""Migration guardrails. No live Lerd registry or database is modified."""
import io
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import backup
import dashboard
import transfer as t


class TransferTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.row = dict(user="writer", host="10.0.0.0/255.255.255.0",
                        digest="*"+"A"*40, grants={"sales_24":["SELECT"]})
        self.info = {"accounts":1}
        self.plan = dict(site=dict(path=str(self.root/"demo"), domains=["demo.test"]),
                         sql=[dict(service="mariadb-10",database="sales_24",engine="mariadb",auth=None)],
                         missing=[], extra=None, transfer={"mariadb-10":self.info})
        self.plans = {"demo":self.plan}
        (self.root/"demo").mkdir()

    def test_scoped_accounts(self):
        for delta in [dict(user="ROOT"),dict(user="mysql"),dict(host="'"),dict(digest="plain"),
                      dict(grants={"other":["SELECT"]}),dict(grants={"sales_24":["GRANT OPTION"]}),
                      dict(grants={"sales_24":["CREATE USER"]}),dict(grants={"sales_24":["SELECT; DROP"]})]:
            with self.assertRaises(ValueError):
                t.validate(dict(self.row, **delta), {"sales_24"})
        groups = [([self.row],{"sales_24"})]*2
        users = t.combine(groups)
        self.assertEqual(len(users),1)
        with patch.object(t,"client",return_value=["writer@10.0.0.0/255.255.255.0"]):
            with self.assertRaises(ValueError):
                t.check_users(None,users)
        with patch.object(t,"client") as run:
            t.apply_users(None,users)
            sql=run.call_args.args[1]
            self.assertIn("sales\\_24",sql)
            self.assertNotIn("IF NOT EXISTS",sql)
            self.assertNotIn("GRANT OPTION",sql)

    def test_private_grants(self):
        stream=io.BytesIO()
        entries={t.account_path("demo","mariadb-10"):[self.row]}
        with patch.object(backup,"dump",side_effect=lambda tar,n,i,w:backup.add_bytes(tar,backup.dump_path(n,i),{})):
            backup.write_archive(stream,self.plans,self.root,bundle=(entries,{}))
        stream.seek(0)
        plans,_,_=backup.extract(stream,None,None)
        self.assertNotIn(self.row["digest"],json.dumps(plans))
        self.assertEqual(dashboard.summary(plans)[0]["users"],1)
        stream.seek(0)
        stage=self.root/"stage"
        plans,_,_=backup.extract(stream,stage,None,restore=SimpleNamespace(accounts=True,images=False))
        self.assertEqual(plans["demo"]["_accounts"]["mariadb-10"],[self.row])
        self.assertNotIn(self.row["digest"],json.dumps(dashboard.summary(plans)))
        self.assertFalse((stage/t.PRIVATE).exists())

    def test_domain_collision_and_link(self):
        with self.assertRaises(ValueError):
            t.preflight_links(self.root,self.plans,[dict(name="other",path="/tmp/other",domains=["demo.test"])])
        sites=[]
        def record(*args,cwd):
            self.assertEqual(args,("link",))
            sites.append(dict(name=cwd.name,path=str(cwd)))
        with patch.object(t,"lerd",side_effect=record):
            t.link_sites(self.root,self.plans,lambda:sites)
            self.assertEqual(len(sites),1)
            with self.assertRaises(ValueError):
                t.link_sites(self.root,self.plans,lambda:sites)

    def test_dashboard_defaults_and_legacy(self):
        f=self.root/"file.gpg"
        f.touch()
        with patch.object(dashboard,"local",return_value=f),patch.object(dashboard,"destination",return_value=self.root):
            args=dashboard.arguments(dict(action="restore",password="test phrase 123",confirmed=True))
            self.assertFalse(args.link_sites or args.images or args.accounts)
            with self.assertRaises(ValueError):
                dashboard.arguments(dict(action="restore",password="test phrase 123",confirmed=True,images=True))
        self.assertEqual(t.members({"legacy":dict(sql=[])}),{})
        with self.assertRaises(ValueError):
            t.prepare(self.plans,SimpleNamespace(accounts=True,images=False,incremental=True),self.root,self.root)

    def test_image_metadata_and_service(self):
        meta=dict(id="a"*64,arch="amd64",port=3306,sha256="b"*64)
        for delta in [dict(port=1),dict(id="../invalid"),dict(sha256="xyz")]:
            with self.assertRaises(ValueError):
                t.check_image(dict(meta,**delta))
        cfg=t.service_config("maria",meta,"localhost/example:1")
        self.assertEqual(cfg["ports"],["127.0.0.1:3306:3306"])
        self.assertEqual(cfg["environment"]["MARIADB_ROOT_HOST"],"localhost")
        (self.root/"services").mkdir()
        (self.root/"services/maria.yaml").touch()
        with patch.object(t,"podman",return_value="amd64"), self.assertRaises(ValueError):
            t.prepare_server("maria",meta,None,self.root,self.root)
