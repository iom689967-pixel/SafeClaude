"""Extended offline drill with the real supervisor interval. Run on Linux, no public network."""
import socketserver
import subprocess
import sys
import threading
import time
import unittest

import safeclaude_test as base


class Cycle(unittest.TestCase):
    def test_cycle(self):
        # Reuse the signed local fixtures and isolated dummy HOME, never the real user's app.
        cls = type(self)
        cls.tmp = self.lab.tmp
        cls.ca = self.lab.ca
        cls.a, cls.b = self.lab.a, self.lab.b
        self.servers = self.lab.servers
        base.Offline.setUp(self)
        self.guarded()
        self.deploy(self.b,"web")
        app = self.home/".local/bin/claude"
        app.write_text("#!"+sys.executable+"\n"+r'''
from urllib.parse import urlsplit
from pathlib import Path
import socket, ssl, os, time
home=Path.home()
p=urlsplit(os.environ["HTTPS_PROXY"])
assert p.hostname=="127.0.0.1"
def connect():
    wire=socket.create_connection(("127.0.0.1",p.port),timeout=3)
    try:
        wire.sendall(b"CONNECT api.anthropic.com:443 HTTP/1.1\r\nHost: api.anthropic.com:443\r\n\r\n")
        result=wire.recv(300)
        if result.startswith(b"HTTP/1.1 200 "):
            return ssl.create_default_context().wrap_socket(wire,server_hostname="api.anthropic.com")
        assert not result
    except (ConnectionResetError,BrokenPipeError):
        pass
    wire.close()
    return None
with connect() as conn:
    conn.settimeout(44)
    (home/"ready").touch()
    try:
        assert not conn.recv(1)
    except ConnectionResetError:
        pass
    (home/"closed").touch()
    for i in range(150):
        if (home/"restore").exists():
            break
        time.sleep(.05)
    assert (home/"restore").exists()
    assert connect() is None
    (home/"latched").touch()
''')
        def await_signal(name, timeout):
            until = time.monotonic()+timeout
            while time.monotonic()<until and proc.poll() is None:
                if (self.home/name).exists():
                    return
                time.sleep(.05)
            self.fail("Timed out waiting for the local test application")
        with subprocess.Popen([str(self.root/"code/start.command")],cwd=self.home,env=self.env,
                              stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True) as proc:
            try:
                await_signal("ready",8)
                active = self.run_sc("status","code")
                self.assertIn("守护运行中 1", active)
                self.assertNotIn("守护运行中 1", self.run_sc("status","web"))
                begin=time.monotonic()
                self.servers[0].reject=True
                await_signal("closed",43)
                seconds=time.monotonic()-begin
                self.assertGreater(seconds,24)
                self.assertIsNone(proc.poll())
                for _ in range(5):
                    if "已阻断 1" in self.run_sc("status","code"):
                        break
                    time.sleep(.1)
                else:
                    self.fail("Blocked session did not appear in the status query")
                self.run_sc("verify","web")
                self.servers[0].reject=False
                count=len(self.servers[0].events)
                (self.home/"restore").touch()
                out,err=proc.communicate(timeout=9)
                self.assertTrue((self.home/"latched").is_file())
                self.assertEqual(proc.returncode,1)
                self.assertEqual(out.count("已阻断"),1)
                self.assertNotIn("private-hint",out+err)
                self.assertEqual(count,len(self.servers[0].events))
                self.assertIn("未发现本版守护会话",self.run_sc("status","code"))
                self.run_sc("verify","code")
                print("PASS: established TLS closed in %.1fs, test app stayed alive, separate web probe succeeded, new connection blocked after recovery, fresh preflight passed." % seconds)
            finally:
                self.servers[0].reject=False
                (self.home/"restore").touch()

    run_sc = base.Offline.run_sc
    guarded = base.Offline.guarded
    deploy = base.Offline.deploy

    @classmethod
    def setUpClass(cls):
        cls.lab=base.Offline
        cls.lab.setUpClass()
        old=cls.lab.servers[0]
        class Hold(base.LocalProxy):
            def handle(self):
                self.request.settimeout(50)
                self.server.events.append(self.rfile.readline(4096))
                while self.rfile.readline(4096) not in (b"\r\n", b""):
                    pass
                if self.server.reject:
                    self.wfile.write(b"HTTP/1.1 503 Unavailable\r\n\r\n")
                    return
                self.wfile.write(b"HTTP/1.1 200 OK\r\n\r\n")
                try:
                    with self.server.ctx.wrap_socket(self.connection,server_side=True) as tls:
                        tls.recv(1)
                except OSError:
                    pass
        replacement=socketserver.ThreadingTCPServer(("127.0.0.1",0),Hold)
        replacement.daemon_threads=True
        replacement.ctx=old.ctx
        replacement.reject=False
        replacement.events=[]
        threading.Thread(target=replacement.serve_forever,daemon=True,args=(0.05,)).start()
        old.shutdown()
        old.server_close()
        cls.lab.servers[0]=replacement
        cls.lab.a=str(replacement.server_address[1])

    @classmethod
    def tearDownClass(cls):
        cls.lab.tearDownClass()


if __name__=="__main__":
    unittest.main(verbosity=2)
