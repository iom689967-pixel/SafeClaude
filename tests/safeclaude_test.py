"""Offline integration tests. No real proxies, accounts, or remote services."""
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

if __name__ == "__main__":
    unittest.main(verbosity=2)
