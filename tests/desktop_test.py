"""Offline Desktop policy tests and a real detached supervisor with a fake local GUI."""
import asyncio
import contextlib
import io
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

import safeclaude_test as base
sc = base.sc


class Desktop(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="sample-home-")
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.root = self.home / ".safeclaude"
        self.binary = self.home / "Applications/Claude.app/Contents/MacOS/Claude"
        self.binary.parent.mkdir(parents=True)
        self.binary.write_text("#!/bin/sh\nexit 0\n")
        self.binary.chmod(0o700)
        self.stack = contextlib.ExitStack()
        self.addCleanup(self.stack.close)
        self.stack.enter_context(mock.patch.object(sc,"HOME",self.home))
        self.stack.enter_context(mock.patch.object(sc,"ROOT",self.root))
        self.stack.enter_context(mock.patch.object(sc,"sys",mock.Mock(platform="darwin",executable=sys.executable)))
        self.stack.enter_context(contextlib.redirect_stdout(io.StringIO()))

    def test_install_guard_only_and_restore(self):
        with mock.patch.object(sc,"desktop_signature") as signature, mock.patch.object(sc,"preflight") as probe:
            with self.assertRaises(sc.Stop):
                sc.apply("desktop",20111)
            self.assertFalse(self.root.exists())
            sc.plan("desktop",20111,True)
            signature.assert_not_called()
            probe.assert_not_called()
            sc.apply("desktop",20111,True)
            self.assertTrue(sc.verify("desktop")["guard"])
            self.assertEqual(probe.call_count,2)
            self.assertEqual(signature.call_count,2)
            self.assertIn("desktop",(self.root/"desktop"/sc.START).read_text())
            self.assertIn("已停用",sc.rollback("desktop"))
            self.assertFalse((self.root/"desktop").exists())

    def test_signature_requirement(self):
        with mock.patch.object(sc.subprocess,"run",return_value=subprocess.CompletedProcess([],0)) as cmd:
            sc.desktop_signature(str(self.binary))
        argv=cmd.call_args.args[0]
        self.assertEqual(argv[0],"/usr/bin/codesign")
        self.assertIn("--strict",argv)
        self.assertIn("com.anthropic.claudefordesktop",argv[-2])
        self.assertIn("Q6L2SF6YDW",argv[-2])
        self.assertEqual(Path(argv[-1]),self.binary.parents[2])

    def test_invalid_signature_before_probe(self):
        with mock.patch.object(sc.subprocess,"run",return_value=subprocess.CompletedProcess([],1)), \
             mock.patch.object(sc,"preflight") as probe:
            with self.assertRaises(sc.Stop):
                sc.apply("desktop",20111,True)
            probe.assert_not_called()
        self.assertFalse(self.root.exists())

    def test_unknown_identity_denied(self):
        fake=self.home/"Applications"/"untrusted"
        fake.write_text("hello")
        fake.chmod(0o700)
        self.binary.unlink()
        self.binary.symlink_to(fake)
        self.assertIsNone(sc.program("desktop"))
        with self.assertRaises(sc.Stop):
            sc.desktop_location(self.binary)

    def test_no_desktop_on_other_platforms(self):
        sc.sys.platform="linux"
        self.assertIsNone(sc.program("desktop"))
        with self.assertRaises(sc.Stop):
            sc.start("desktop")
        self.assertFalse(self.root.exists())

    def test_existing_app_and_unknown_status_do_not_launch(self):
        for lines in [["/Applications/Claude.app/Contents/MacOS/Claude"],["Claude Helper (Renderer)"],[]]:
            with mock.patch.object(sc,"mac_query",return_value=lines),mock.patch.object(sc,"verify") as verify:
                with self.assertRaises(sc.Stop):
                    sc.start("desktop")
                verify.assert_not_called()

    def test_desktop_args_do_not_inherit_auth(self):
        cfg={"bin":str(self.binary),"guard":True,"port":20111}
        with mock.patch.object(sc,"mac_query",return_value=["/bin/other"]), \
             mock.patch.dict(os.environ,{"ANTHROPIC_API_KEY":"test","ALL_PROXY":"test","NODE_OPTIONS":"test"}):
            args,env=sc.application("desktop",cfg,40122)
        self.assertEqual(args,[str(self.binary),"--proxy-server=http://127.0.0.1:40122"])
        self.assertEqual(env["HTTPS_PROXY"],"http://127.0.0.1:40122")
        for key in ("ANTHROPIC_API_KEY","ALL_PROXY","NODE_OPTIONS"):
            self.assertNotIn(key,env)
        self.assertFalse(self.root.exists())

    def test_activity_attribution(self):
        tree=["90 1","91 90","92 91","93 1"]
        for lines,ok in [(["p92","n127.0.0.1:44321->127.0.0.1:40122"],True),
                         (["p93","n127.0.0.1:44321->127.0.0.1:40122"],False),
                         (["p91","n127.0.0.1:40122->127.0.0.1:44321"],False),
                         (["p91","n127.0.0.1:44321->127.0.0.1:40123"],False),([],False)]:
            with mock.patch.object(sc,"mac_query",side_effect=[tree,lines]):
                self.assertEqual(sc.desktop_seen(90,40122),ok)

    def test_status_separates_evidence(self):
        self.root.mkdir(mode=0o700)
        with sc.live_session("desktop") as mark:
            mark(b"a")
            self.assertIn("未确认 Desktop 连入",sc.live_summary("desktop"))
            mark(b"d")
            self.assertIn("曾观察到 Desktop 连入",sc.live_summary("desktop"))
            mark(b"b")
            self.assertIn("后台已阻断",sc.live_summary("desktop"))

    def test_desktop_dynamic_monitor(self):
        async def observe():
            child=mock.Mock(pid=90,returncode=0)
            child.poll.side_effect=[None,None,0]
            gate=mock.Mock(tasks={1},port=23456)
            gate.blocked.is_set.return_value=False
            mark=mock.Mock()
            with mock.patch.object(sc,"desktop_seen",return_value=True):
                await sc.supervise("desktop",gate,child,mark=mark)
            mark.assert_called_once_with(b"D")
        asyncio.run(observe())


class Background(unittest.TestCase):
    run_sc=base.Offline.run_sc
    guarded=base.Offline.guarded
    deploy=base.Offline.deploy

    @classmethod
    def setUpClass(cls):
        base.Offline.setUpClass()
        for attr in ("tmp","ca","servers","a","b"):
            setattr(cls,attr,getattr(base.Offline,attr))

    @classmethod
    def tearDownClass(cls):
        base.Offline.tearDownClass()

    def setUp(self):
        base.Offline.setUp(self)

    def test_reject_non_guard_and_cli(self):
        self.deploy(self.a,"web")
        self.run_sc("start","web","--background",code=1)
        self.run_sc("start","code","--background",code=1)
        self.assertFalse(self.mark.exists())

    def test_exit_before_ready_not_success(self):
        self.guarded("web")
        out=self.run_sc("start","web","--background",code=1)
        self.assertIn("立即退出",out)
        self.assertNotIn("后台守护已启动",out)
        self.assertIn("未发现本版守护会话",self.run_sc("status","web"))

    def until(self, message):
        for _ in range(25):
            if message in self.run_sc("status","web"):
                return
            time.sleep(.1)
        self.fail(message)

    def test_detached_lifetime_block_and_cleanup(self):
        gui=self.home/".local/bin/chromium"
        gui.write_text("#!"+sys.executable+"\n"+r'''
import sys, time
from pathlib import Path
from urllib.parse import urlsplit
port=urlsplit(next(a.split("=",1)[1] for a in sys.argv if a.startswith("--proxy-server="))).port
home=Path.home()
(home/"marker").write_text(str(port))
for _ in range(240):
    if (home/"exit").exists():
        break
    time.sleep(.1)
''')
        self.guarded("web")
        try:
            self.assertIn("后台守护已启动",self.run_sc("menu",stdin="W\nyes\n\n"))
            self.until("后台守护运行中 1")
            port=int(self.mark.read_text())
            self.assertNotEqual(port,int(self.a))
            self.assertIn("已有守护会话",self.run_sc("start","web","--background",code=1))
            self.servers[0].reject=True
            with socket.create_connection(("127.0.0.1",port),timeout=3) as client:
                client.sendall(b"CONNECT claude.ai:443 HTTP/1.1\r\n\r\n")
                try:
                    self.assertFalse(client.recv(1))
                except ConnectionResetError:
                    pass
            self.servers[0].reject=False
            self.until("后台已阻断 1")
            self.assertFalse((self.home/"Library/LaunchAgents").exists())
        finally:
            self.servers[0].reject=False
            (self.home/"exit").touch()
        self.until("未发现本版守护会话")
        self.assertEqual(list((self.root/"sessions").iterdir()),[])
        self.run_sc("verify","web")


if __name__=="__main__":
    unittest.main(verbosity=2)
