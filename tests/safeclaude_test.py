"""Offline integration tests. No real proxies, accounts, or remote services."""
import asyncio
import contextlib
import io
import importlib.util
import json
import os
from pathlib import Path
import shutil
import socket
import socketserver
import ssl
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest import mock

BASE = Path(__file__).resolve().parents[1]
SKILL = Path(os.getenv("TEST_SAFECLAUDE_DIR", BASE / "skills" / "safeclaude"))
SCRIPT = SKILL / "scripts/safeclaude.py"
spec = importlib.util.spec_from_file_location("safeclaude", SCRIPT)
sc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sc)

class LocalProxy(socketserver.StreamRequestHandler):
    def handle(self):
        self.connection.settimeout(3)
        line = self.rfile.readline(4096)
        self.server.events.append(line)
        while True:
            h = self.rfile.readline(4096)
            if h in (b"\r\n", b""):
                break
            assert h.startswith(b"Host: "), "unexpected request header"
        if self.server.reject:
            self.wfile.write(b"HTTP/1.1 407 Auth\r\nX: private-hint\r\n\r\n")
            return
        self.wfile.write(b"HTTP/1.1 200 OK\r\n\r\n")
        try:
            with self.server.ctx.wrap_socket(self.connection, server_side=True) as secure:
                if secure.recv(64):
                    self.server.events.append(b"unexpected app data")
        except (ssl.SSLError, OSError):
            pass


class Offline(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="sc lab ")
        work = Path(cls.tmp.name)
        cls.ca = work / "test.crt"
        key = work / "test.key"
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-noenc", "-days", "1",
                        "-keyout", str(key), "-out", str(cls.ca), "-subj", "/CN=loopback",
                        "-addext", "subjectAltName=DNS:api.anthropic.com,DNS:claude.ai"],
                       capture_output=True, check=True)
        cls.servers = []
        for i in range(3):
            srv = socketserver.TCPServer(("127.0.0.1", 0), LocalProxy)
            srv.ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            srv.ctx.load_cert_chain(cls.ca, key)
            srv.reject = i == 2
            srv.events = []
            threading.Thread(target=srv.serve_forever, daemon=True, args=(0.05,)).start()
            cls.servers.append(srv)
        cls.a, cls.b, cls.bad = [str(x.server_address[1]) for x in cls.servers]

    @classmethod
    def tearDownClass(cls):
        for srv in cls.servers:
            srv.shutdown()
            srv.server_close()
        cls.tmp.cleanup()

    def setUp(self):
        self.home = Path(tempfile.mkdtemp(dir=self.tmp.name))
        self.root = self.home / ".safeclaude"
        bin_dir = self.home / ".local/bin"
        bin_dir.mkdir(parents=True)
        self.mark = self.home / "marker"
        for name in ("claude", "chromium"):
            exe = bin_dir / name
            exe.write_text("""#!/bin/sh
printf '%s\\n' "$https_proxy" "$HTTP_PROXY" "$no_proxy" "$ALL_PROXY" "$@" > "$HOME/marker"
""")
            exe.chmod(0o700)
        self.env = dict(HOME=str(self.home), SSL_CERT_FILE=str(self.ca),
                        PATH=str(bin_dir)+":/usr/bin:/bin", ALL_PROXY="private-hint",
                        NO_PROXY="*", HTTPS_PROXY="https://private-hint:8877", LANG="C.UTF-8")

    def run_sc(self, *argv, code=0, exe=None, stdin=""):
        cmd = [sys.executable, "-I", "-B", str(SCRIPT)] if exe is None else [str(exe)]
        res = subprocess.run(cmd + list(argv), capture_output=True, text=True,
                             env=self.env, cwd=self.home, timeout=12, input=stdin)
        self.assertEqual(res.returncode, code, (argv, res.stdout, res.stderr))
        for secret in ["private-hint", str(self.home)]:
            self.assertNotIn(secret, res.stdout + res.stderr)
        return res.stdout + res.stderr

    def deploy(self, port, kind="code", rc=0):
        return self.run_sc("apply", kind, "--port", port, "--confirm", code=rc)

    def test_setup_approval(self):
        n = len(self.servers[0].events)
        self.run_sc("setup", stdin="1\n"+self.a+"\nno\n")
        self.run_sc("setup", stdin="1\n")
        self.assertFalse(self.root.exists())
        self.assertEqual(len(self.servers[0].events), n)
        self.run_sc("setup", stdin="1\n"+self.a+"\nyes\n")
        self.assertTrue((self.root/"code"/"start.command").exists())
        self.assertFalse(self.mark.exists())

    def test_setup_web(self):
        self.run_sc("setup", stdin="2\n"+self.b+"\nyes\n")
        self.run_sc("verify", "web")
        self.assertFalse(self.mark.exists())

    def test_no_implicit_change(self):
        n = len(self.servers[0].events)
        self.run_sc("doctor")
        self.run_sc("plan", "code", "--port", self.a)
        self.run_sc("apply", "code", "--port", self.a, code=2)
        self.run_sc("rollback", "code", code=2)
        self.assertFalse(self.root.exists())
        self.assertEqual(len(self.servers[0].events), n)

    def test_redaction_and_env(self):
        self.deploy("http://private-hint:test@localhost:2025", rc=1)
        self.run_sc("plan", "private-hint", "--port", "2", code=2)
        for x in ("0", "80", "65536", "99999", "env", "-1"):
            self.deploy(x, rc=1)
        self.env["HTTPS_PROXY"] = "http://localhost:" + self.a
        self.env["http_proxy"] = "http://127.0.0.1:" + self.b
        self.deploy("env", rc=1)
        self.env.pop("http_proxy")
        self.deploy("env")

    def test_apply_then_launcher(self):
        self.deploy(self.a)
        self.run_sc("verify", "code")
        path = self.root/"code/start.command"
        self.run_sc(exe=path)
        self.assertEqual(self.mark.read_text().splitlines(), ["http://127.0.0.1:"+self.a]*2
                         + [sc.BYPASS, ""])
        self.assertEqual(self.env["NO_PROXY"], "*")
        self.assertEqual(self.servers[0].events[-1], b"CONNECT api.anthropic.com:443 HTTP/1.1\r\n")
        self.assertEqual(path.stat().st_mode & 0o777, 0o700)

    def test_separate_web(self):
        self.deploy(self.a)
        self.deploy(self.b, "web")
        self.run_sc(exe=self.root/"web/start.command")
        args = self.mark.read_text()
        self.assertIn("--user-data-dir="+str(self.root/("web-data-"+self.b)), args)
        self.assertIn("--proxy-server=http://127.0.0.1:"+self.b, args)
        self.assertIn("https://claude.ai/", args)
        self.assertEqual(self.servers[1].events[-1], b"CONNECT claude.ai:443 HTTP/1.1\r\n")
        self.run_sc("rollback", "web", "--confirm")
        self.assertTrue((self.root/("web-data-"+self.b)).is_dir())
        self.run_sc("verify", "code")

    def test_lock_browser(self):
        self.deploy(self.b, "web")
        folder = self.root/("web-data-"+self.b)
        folder.mkdir(mode=0o700)
        (folder/"SingletonLock").symlink_to("nonexistent")
        self.run_sc("start", "web", code=1)
        self.assertFalse(self.mark.exists())

    def test_tls_fail_and_no_app_start(self):
        self.deploy(self.a)
        self.env.pop("SSL_CERT_FILE")
        self.assertIn("TLS", self.run_sc(exe=self.root/"code/start.command", code=1))
        self.assertFalse(self.mark.exists())

    def test_closed_port(self):
        with socket.socket() as s:
            s.bind(("127.0.0.1",0))
            self.deploy(str(s.getsockname()[1]), rc=1)
            self.assertFalse(self.root.exists())

    def test_rejected_after_install(self):
        self.deploy(self.a)
        self.servers[0].reject = True
        try:
            self.assertIn("认证", self.run_sc("start","code",code=1))
            self.assertFalse(self.mark.exists())
        finally:
            self.servers[0].reject = False

    def test_rollback(self):
        self.deploy(self.a)
        before = (self.root/"code/profile.json").read_bytes()
        self.assertIn("无需重写", self.deploy(self.a))
        self.deploy(self.bad, rc=1)
        self.assertEqual(before, (self.root/"code/profile.json").read_bytes())
        self.deploy(self.b)
        self.run_sc("rollback","code","--confirm")
        self.assertEqual(before, (self.root/"code/profile.json").read_bytes())
        self.run_sc("verify","code")
        self.run_sc("rollback","code","--confirm")
        self.assertFalse((self.root/"code").exists())
        self.run_sc("start","code",code=1)

    def test_interrupted_update(self):
        self.deploy(self.a)
        old = self.root / "code"
        original = (old / "profile.json").read_bytes()
        with mock.patch.object(sc,"ROOT", self.root), mock.patch.object(sc, "program",
                   return_value=str(self.home/".local/bin/claude")), mock.patch.object(sc, "probe"), \
             mock.patch.object(sc, "check_app"), mock.patch.object(sc,"active",side_effect=[
                 sc.snapshot(old,"code"), sc.snapshot(old,"code"), None]):
            with self.assertRaises(sc.Stop):
                sc.apply("code",int(self.b))
        self.assertEqual((old/"profile.json").read_bytes(), original)
        self.run_sc("verify","code")

    def test_symlink(self):
        other = self.home/"other"
        other.mkdir()
        self.root.symlink_to(other)
        self.deploy(self.a,rc=1)
        self.assertFalse(list(other.iterdir()))

    def test_edited_profile_protected(self):
        self.deploy(self.a)
        f = self.root/"code/profile.json"
        row = json.loads(f.read_text())
        row["port"] = int(self.b)
        f.write_text(json.dumps(row))
        self.run_sc("start","code",code=1)
        self.deploy(self.a,rc=1)
        self.run_sc("rollback","code","--confirm",code=1)
        self.assertFalse(self.mark.exists())

    def test_modified_wrapper(self):
        self.deploy(self.a)
        (self.root/"code/start.command").write_text("private-hint")
        self.deploy(self.b,rc=1)

    def test_unsafe_override(self):
        self.deploy(self.a)
        self.env["ANTHROPIC_BASE_URL"] = "https://private-hint"
        self.run_sc("start", "code", code=1)
        self.env.pop("ANTHROPIC_BASE_URL")
        d = self.home/".claude"
        d.mkdir()
        path = d/"settings.json"
        for conf in ('{"env":{"https_proxy":"private-hint"}}', 'not json', '{"env":{"NO_PROXY":"*"}}'):
            path.write_text(conf)
            self.run_sc("start","code",code=1)
            self.assertEqual(path.read_text(), conf)
        self.assertFalse(self.mark.exists())

    def test_report(self):
        self.deploy(self.a)
        report = self.run_sc("report","code")
        self.assertEqual(report.count("| 未测 |"), 9)
        self.assertNotIn(self.a, report)

    def test_missing_program(self):
        (self.home/".local/bin/claude").unlink()
        self.deploy(self.a,rc=1)

    def test_insecure_permissions(self):
        self.root.mkdir(mode=0o755)
        self.deploy(self.a,rc=1)

    def test_update_lock(self):
        self.deploy(self.a)
        (self.root/".updating").mkdir()
        self.deploy(self.b,rc=1)
        self.run_sc("start","code",code=1)

    def guarded(self, kind="code", rc=0):
        return self.run_sc("apply", kind, "--port", self.a, "--guard", "--confirm", code=rc)

    def test_dry_run_and_loopback_drill(self):
        before = [len(s.events) for s in self.servers]
        self.assertIn("运行中守护",self.run_sc("plan","code","--port",self.a,"--guard"))
        self.run_sc("apply","web","--port",self.a,"--guard",code=2)
        self.run_sc("setup",stdin="4\n"+self.a+"\nno\n")
        self.assertIn("模拟通过",self.run_sc("guard-test"))
        self.assertEqual(before,[len(s.events) for s in self.servers])
        self.assertFalse(self.root.exists())
        self.assertFalse(self.mark.exists())

    def test_status_no_network_or_write(self):
        n=[len(s.events) for s in self.servers]
        status=self.run_sc("status")
        self.assertIn("Claude Code",status)
        self.assertIn("未发现 SafeClaude 专用入口",status)
        self.assertIn("独立网页",status)
        self.assertNotIn("独立网页",self.run_sc("status","code"))
        self.assertIn("未发现本版守护会话",status)
        self.assertFalse(self.root.exists())
        self.assertFalse(self.mark.exists())
        self.assertEqual(n,[len(s.events) for s in self.servers])

    def test_mac_menu_only_on_request(self):
        with mock.patch.object(sys, "platform", "darwin"), \
             mock.patch("builtins.input", side_effect=["9",""]), \
             mock.patch.object(sc.subprocess,"run",return_value=subprocess.CompletedProcess([],0)) as invoked, \
             mock.patch.object(sc,"setup",side_effect=AssertionError("setup")), \
             contextlib.redirect_stdout(io.StringIO()) as out:
            sc.menu()
        self.assertIn("只读检查 Mac",out.getvalue())
        self.assertEqual(invoked.call_count,1)
        self.assertEqual(invoked.call_args.args[0],
                         [sys.executable,"-I","-B",str(SCRIPT.with_name("audit_mac.py"))])
        self.assertFalse(self.root.exists())

    def test_prerequisites_before_port(self):
        (self.home/".local/bin/claude").unlink()
        out=self.run_sc("setup",stdin="3\n",code=1)
        self.assertIn("请先安装官方",out)
        self.assertNotIn("已确认归属的本机",out)
        self.assertFalse(self.root.exists())

    def test_menu_approvals_and_rollback(self):
        before=len(self.servers[0].events)
        self.run_sc("menu",stdin="3\n3\n"+self.a+"\nno\n\n")
        self.assertFalse(self.root.exists())
        self.assertEqual(before,len(self.servers[0].events))
        self.run_sc("menu",stdin="3\n3\n"+self.a+"\nyes\n4\nno\n6\n1\nno\n\n")
        self.assertFalse(self.mark.exists())
        self.assertTrue((self.root/"code/profile.json").is_file())
        self.run_sc("menu",stdin="4\nyes\n")
        self.assertTrue(self.mark.is_file())
        self.run_sc("menu",stdin="6\n1\nyes\n\n")
        self.assertFalse((self.root/"code").exists())

    def test_explicit_env_only(self):
        self.env["HTTPS_PROXY"]="http://localhost:"+self.a
        self.run_sc("setup",stdin="1\n\n")
        self.assertFalse(self.root.exists())
        self.run_sc("setup",stdin="1\nenv\nyes\n")
        self.assertEqual(json.loads((self.root/"code/profile.json").read_text())["port"],int(self.a))

    def test_status_counts_sessions_and_modes(self):
        self.guarded()
        with mock.patch.object(sc,"ROOT",self.root), sc.live_session("code") as first, sc.live_session("code") as second:
            first(b"A")
            second(b"A")
            out=self.run_sc("status","code")
            self.assertIn("守护运行中 2",out)
            self.assertNotIn(self.a,out)
            second(b"B")
            out=self.run_sc("status","code")
            self.assertIn("守护运行中 1",out)
            self.assertIn("已阻断 1",out)
            self.assertNotIn("已阻断",self.run_sc("status","web"))
            self.assertIn("已阻断 1",self.run_sc("report","code"))
            for item in (self.root/"sessions").iterdir():
                self.assertIn(item.read_bytes(),[b" A",b" B"])
        self.assertFalse(list((self.root/"sessions").iterdir()))
        self.assertIn("未发现本版守护会话",self.run_sc("status"))

    def test_stale_and_stopped_session_not_reported_active(self):
        self.guarded()
        with mock.patch.object(sc,"ROOT",self.root), sc.live_session("code") as mark:
            mark(b"A")
            lease=next((self.root/"sessions").iterdir())
            os.utime(lease,(1,1))
            self.assertIn("状态未确认",self.run_sc("status","code"))
        lease.write_bytes(b" A")
        lease.chmod(0o600)
        self.assertIn("未发现本版守护会话",self.run_sc("status","code"))
        self.assertTrue(lease.exists())

    def test_session_link_not_followed(self):
        self.guarded()
        folder=self.root/"sessions"
        folder.mkdir(mode=0o700)
        sample=self.home/"private-hint"
        sample.write_text("private-hint")
        (folder/"code-sample.live").symlink_to(sample)
        self.assertIn("状态未确认",self.run_sc("status","code"))
        self.assertEqual(sample.read_text(),"private-hint")

    def test_status_corrupt_config(self):
        self.guarded()
        profile=self.root/"code/profile.json"
        profile.write_text("private-hint")
        out=self.run_sc("status","code")
        self.assertIn("配置待检查",out)
        self.assertNotIn("启动入口",out)
        self.assertEqual(profile.read_text(),"private-hint")

    def test_guard_downgrade_and_rollback(self):
        self.deploy(self.a)
        profile=self.root/"code/profile.json"
        original=profile.read_bytes()
        self.guarded()
        self.assertTrue(json.loads(profile.read_text())["guard"])
        self.assertIn("无需重写",self.guarded())
        self.assertIn("运行中守护",self.run_sc("doctor"))
        self.assertIn("拒绝覆盖",self.deploy(self.a,rc=1))
        self.assertIn("运行中守护",self.run_sc("verify","code"))
        self.assertIn("仅启动预检",self.run_sc("rollback","code","--confirm"))
        self.assertEqual(original,profile.read_bytes())
        self.run_sc("verify","code")
        self.assertFalse(self.mark.exists())

    def test_guard_start_rejects_bad_tls_and_bad_upstream(self):
        self.guarded()
        good=self.env.pop("SSL_CERT_FILE")
        self.run_sc("start","code",code=1)
        self.env["SSL_CERT_FILE"]=good
        self.servers[0].reject=True
        try:
            self.run_sc(exe=self.root/"code/start.command",code=1)
            self.guarded(rc=1)
        finally:
            self.servers[0].reject=False
        self.assertFalse(self.mark.exists())

    def test_guard_setup_and_launcher(self):
        for choice,kind in [("3","code"),("4","web")]:
            self.run_sc("setup",stdin=choice+"\n"+self.a+"\nyes\n")
            self.run_sc(exe=self.root/kind/"start.command")
            marker=self.mark.read_text()
            self.assertNotIn("http://127.0.0.1:"+self.a+"\n",marker)
            if kind=="code":
                self.assertTrue(marker.startswith("http://127.0.0.1:"))
                self.assertEqual(marker.splitlines()[0],marker.splitlines()[1])
                self.assertNotIn("private-hint",marker)
            else:
                self.assertIn("--proxy-server=http://127.0.0.1:",marker)
                self.assertIn("--user-data-dir="+str(self.root/("web-guard-data-"+self.a)),marker)
                self.assertFalse((self.root/("web-data-"+self.a)).exists())
            self.run_sc("rollback",kind,"--confirm")
            self.assertFalse((self.root/kind).exists())

    def test_guard_forbidden_requests(self):
        for target in ("api.anthropic.com:443","CLAUDE.AI:443","app.claude.com:443",
                       "a.b.claudeusercontent.com:443"):
            self.assertEqual(sc.approved_connect(("CONNECT "+target+" HTTP/1.1\r\n\r\n").encode()),
                             target.lower())
        for request in ("GET https://claude.ai/ HTTP/1.1","CONNECT claude.ai:80 HTTP/1.1",
                        "CONNECT xclaude.ai:443 HTTP/1.1","CONNECT x..claude.com:443 HTTP/1.1",
                        "CONNECT example.invalid:443 HTTP/1.1","CONNECT 127.0.0.1:443 HTTP/1.1",
                        "CONNECT claude.ai:443 HTTP/1.1\r\nHost: other.invalid",
                        "CONNECT claude.ai:443 HTTP/1.1\r\nProxy-Authorization: private-hint",
                        "CONNECT claude.ai:443 HTTP/1.1\r\nTransfer-Encoding: chunked"):
            self.assertIsNone(sc.approved_connect((request+"\r\n\r\n").encode()))

    def test_guard_forbidden_host_never_reaches_proxy(self):
        async def exercise():
            async with sc.SessionGate(int(self.a)) as gate:
                reader,writer=await asyncio.open_connection("127.0.0.1",gate.port)
                writer.write(b"CONNECT other.invalid:443 HTTP/1.1\r\n\r\n")
                await writer.drain()
                self.assertIn(b"403",await reader.read())
                writer.close()
                self.assertFalse(gate.blocked.is_set())
        count=len(self.servers[0].events)
        asyncio.run(asyncio.wait_for(exercise(),4))
        self.assertEqual(count,len(self.servers[0].events))

    def test_guard_periodic_fault(self):
        async def exercise():
            async with sc.SessionGate(int(self.a)) as gate:
                await gate.check("code")
                self.servers[0].reject=True
                child=mock.Mock()
                child.poll.return_value=None
                task=asyncio.create_task(sc.supervise("code",gate,child,interval=0.05))
                await asyncio.wait_for(gate.blocked.wait(),4)
                self.servers[0].reject=False
                n=len(self.servers[0].events)
                await asyncio.sleep(.35)
                self.assertEqual(n,len(self.servers[0].events))
                self.assertTrue(gate.blocked.is_set())
                self.assertFalse(task.done())
                child.terminate.assert_not_called()
                child.kill.assert_not_called()
                child.poll.return_value=0
                self.assertEqual(await asyncio.wait_for(task,2),1)
        output=io.StringIO()
        try:
            with contextlib.redirect_stdout(output),mock.patch.dict(os.environ,self.env,clear=True):
                asyncio.run(asyncio.wait_for(exercise(),8))
        finally:
            self.servers[0].reject=False
        self.assertEqual(output.getvalue().count("已阻断"),1)

    def test_guard_real_child_and_tunnel(self):
        self.guarded()
        app=self.home/".local/bin/claude"
        app.write_text("#!"+sys.executable+"\n"+r'''
import os, socket, ssl, sys
from pathlib import Path
from urllib.parse import urlsplit
proxy=urlsplit(os.environ["HTTPS_PROXY"])
assert proxy.hostname=="127.0.0.1"
target="api.anthropic.com"
with socket.create_connection(("127.0.0.1",proxy.port),timeout=3) as conn:
    conn.sendall(b"CONNECT api.anthropic.com:443 HTTP/1.1\r\nHost: api.anthropic.com:443\r\nX-Dummy: private-hint\r\n\r\n")
    assert conn.recv(256).startswith(b"HTTP/1.1 200 ")
    with ssl.create_default_context().wrap_socket(conn,server_hostname=target):
        Path.home().joinpath("marker").write_text("connected")
sys.exit(7)
''')
        before=len(self.servers[0].events)
        self.run_sc(exe=self.root/"code/start.command",code=7)
        self.assertEqual(self.mark.read_text(),"connected")
        self.assertEqual(self.servers[0].events[before:],[b"CONNECT api.anthropic.com:443 HTTP/1.1\r\n"]*2)

if __name__ == "__main__":
    unittest.main(verbosity=2)
