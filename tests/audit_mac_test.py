"""Read-only snapshot tests. All samples are synthetic and run in temporary directories."""
import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

BASE = Path(__file__).resolve().parents[1]
SKILL = Path(os.getenv("TEST_SAFECLAUDE_DIR", BASE/"skills/safeclaude"))
spec = importlib.util.spec_from_file_location("sc_audit",SKILL/"scripts/audit_mac.py")
a = importlib.util.module_from_spec(spec)
spec.loader.exec_module(a)
FAKE = "do-not-print-this"
TCP = """p21
cxray
f3
n127.0.0.1:20111
TST=LISTEN
f4
n127.0.0.1:32555->127.0.0.1:20112
TST=ESTABLISHED
p22
cverge-mihomo
f5
n127.0.0.1:20112
TST=LISTEN
p23
cclaude
f6
n127.0.0.1:35777->127.0.0.1:20111
TST=ESTABLISHED
p24
cClaude
f7
n[::1]:35778->[::1]:20113
TST=ESTABLISHED
p25
cClaude Helper (Renderer)
f8
n127.0.0.1:35779->127.0.0.1:20113
TST=ESTABLISHED
p26
cBitBrowser
f9
n127.0.0.1:35780->127.0.0.1:20112
TST=ESTABLISHED
p27
cOther
f10
n127.0.0.1:35781->127.0.0.1:20121
TST=ESTABLISHED
"""


class Audit(unittest.TestCase):
    def setUp(self):
        box = tempfile.TemporaryDirectory(prefix="private-home-")
        self.addCleanup(box.cleanup)
        self.home = Path(box.name)
        self.cwd = self.home / "project"
        self.cwd.mkdir()
        self.managed = self.home/"mdm"
        self.executable = self.home/".local/bin/claude"
        self.env = {"api_key":FAKE, "https_proxy": "http://name:"+FAKE+"@127.0.0.1:20111"}

    def emit(self, sock=TCP):
        s = a.build(self.home, self.cwd, self.env, self.managed, str(self.executable),
                    a.socket_map(sock) if sock else None)
        for private in (FAKE, str(self.home), "127.0.0.1", "20111", "20112", "20113",
                        "20121", "[::1]", "example.invalid"):
            self.assertNotIn(private, s)
        return s

    def write(self, file, text):
        p = self.home/file
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
        return p

    def test_known_links(self):
        out = self.emit()
        self.assertIn("终端 · 入口 1（Xray 监听）",out)
        self.assertIn("Xray · 入口 2（Mihomo 监听）",out)
        self.assertIn("独立浏览器进程 · 入口 2",out)
        self.assertIn("桌面 Helper · 入口 4",out)
        self.assertIn("桌面主进程 · 入口 3",out)
        self.assertNotIn("已通过",out)

    def test_return_edges_are_not_new_entries(self):
        reverse = """p21
cxray
n127.0.0.1:20111->127.0.0.1:35777
TST=ESTABLISHED
p22
cverge-mihomo
n127.0.0.1:20112->127.0.0.1:32555
TST=ESTABLISHED
"""
        self.assertEqual(self.emit(reverse + TCP), self.emit(TCP + reverse))
        _, links, _ = a.socket_map(reverse + TCP)
        self.assertEqual(links["Xray"], {("127.0.0.1",20112)})
        self.assertNotIn("Mihomo",links)
        self.assertNotIn("入口 5",self.emit(reverse + TCP))

    def test_listener_scope(self):
        sample = """p13
cClaude
n[::1]:24678->[::1]:20113
TST=ESTABLISHED
n*:24678
TST=LISTEN
p14
cClaude
n127.0.0.1:24678->127.0.0.1:20113
TST=ESTABLISHED
p15
cxray
n127.0.0.1:38761->127.0.0.1:34412
TST=ESTABLISHED
"""
        _, links, _ = a.socket_map(sample)
        self.assertEqual(links, {"桌面主进程":{("127.0.0.1",20113)}})

    def test_guard_wrapper(self):
        self.write(".local/bin/claude",'#!/bin/sh\nif ! "$GUARD" check; then exit 2; fi\n"$GUARD" watch &\n')
        out=self.emit()
        self.assertIn("启动前守护检查",out)
        self.assertIn("持续复查",out)
        self.write(".local/bin/claude",'#!/bin/sh\n# guard check; guard watch\n')
        self.assertNotIn("启动前守护检查",self.emit())

    def test_service_roles(self):
        jobs="21\t0\ttest.claude.browser\n22 0 test.claude.bridge\n40 0 test.claude.desktop\n- 0 test.claude.desktop\n60 0 test.another.browser"
        ps="41 40\n42 41\n43 61\n61 43\n62 60\n"
        sample=TCP+"p42\ncXray\nn127.0.0.1:30122\nTST=LISTEN\n"
        roles=a.service_roles(jobs,ps)
        self.assertEqual(roles,{"21":"浏览器","22":"桥接","40":"桌面","41":"桌面","42":"桌面"})
        out=a.build(self.home,self.cwd,self.env,self.managed,None,a.socket_map(sample,roles))
        self.assertIn("浏览器相关服务 · 入口 1（Xray 监听）",out)
        self.assertIn("桥接相关服务 · 入口 2（Mihomo 监听）",out)
        self.assertIn("桌面相关服务 · 入口 3（Xray 监听）",out)
        self.assertNotIn("test.claude",out)
        self.assertNotIn("30122",out)

    def test_parallel_services_do_not_share_attribution(self):
        sample=TCP+"""p50
cxray
n127.0.0.1:37411->127.0.0.1:20114
TST=ESTABLISHED
p51
cmihomo
n127.0.0.1:20114
TST=LISTEN
"""
        out = a.build(self.home,self.cwd,self.env,self.managed,None,
                      a.socket_map(sample,{"21":"浏览器","22":"桥接"}))
        self.assertIn("Xray（浏览器相关服务） · 入口 2（Mihomo 监听）\n",out)
        self.assertIn("Xray（未归属服务） · 入口 3（Mihomo 监听）\n",out)
        self.assertNotIn("20114",out)
        idle=sample.replace("n127.0.0.1:32555->127.0.0.1:20112\nTST=ESTABLISHED\n","")
        out=a.build(self.home,self.cwd,self.env,self.managed,None,
                    a.socket_map(idle,{"21":"浏览器","22":"桥接"}))
        self.assertNotIn("Xray（浏览器相关服务）",out)
        self.assertIn("Xray（未归属服务）",out)

    def test_no_proxy_scope(self):
        self.env["no_proxy"]="localhost,example.invalid"
        out=self.emit()
        self.assertNotIn("含 Claude",out)
        self.assertIn("存在额外代理例外",out)
        self.env["NO_PROXY"]="*,.Claude.example.invalid"
        out=self.emit()
        self.assertIn("存在全局代理例外",out)
        self.assertIn("代理例外含 Claude",out)

    def test_contradictory_scopes(self):
        self.write(".claude/settings.json",json.dumps({"env":{"HTTP_PROXY":"http://127.0.0.1:20111"}}))
        self.write("project/.claude/settings.local.json",json.dumps({"env":{
            "no_proxy":"*","http_proxy":"http://127.0.0.1:20112","ANTHROPIC_BASE_URL":"https://example.invalid"}}))
        self.write("mdm/managed-settings.d/dept.json",json.dumps({"env":{"no_proxy":"example.invalid"}}))
        out = self.emit()
        for k in ("用户配置","项目配置","受管文件","全局代理例外","额外代理例外","多个本机","网关"):
            self.assertIn(k,out)

    def test_static_only(self):
        self.write(".zshrc","export HTTPS_PROXY="+FAKE+"\nalias claude='never execute'\n")
        self.write("Library/LaunchAgents/private.claudeguard.plist",FAKE)
        self.write(".local/bin/claude","#!/bin/sh\nexit_ip=x\nlsof\nwhile true; do sleep 3; done")
        self.write("Library/Application Support/io.github.clash-verge-rev.clash-verge-rev/clash-verge.yaml",
                   "mode: rule\ntun:\n  enable: true\nrules:\n  - PROCESS-NAME,Claude Helper,"+FAKE+"\n")
        out = self.emit("")
        for k in ("有自定义终端入口","持续复查","有出口核对","守护登录项文件","Helper 规则文本",
                  "TUN 声明开启","未取得相关的已建立连接","未测"):
            self.assertIn(k,out)

    def test_redact_invalid(self):
        self.env["https_proxy"] = "http://[invalid"
        self.write(".claude/settings.json",FAKE)
        self.write("project/.claude/settings.local.json",'{"env":null}')
        out=self.emit()
        self.assertIn("格式待核对",out)
        self.assertIn("未能读取",out)

    def test_no_read_through_links(self):
        x=self.write("real.json",'{"env":{"NO_PROXY":"*"}}')
        target=self.home/".claude/settings.json"
        target.parent.mkdir()
        target.symlink_to(x)
        text=self.emit()
        self.assertIn("未能读取",text)
        self.assertNotIn("全局代理例外",text)

    def test_avoid_reading_special_files(self):
        huge=self.write("large","X"*1025)
        self.assertIsNone(a.bounded(huge,1024))
        pipe=self.home/"fake"
        os.mkfifo(pipe)
        self.assertIsNone(a.bounded(pipe))

    def test_no_site_inference(self):
        out=self.emit("p1\ncClaude\nn127.0.0.1:20111->example.invalid:443\nTST=ESTABLISHED\n")
        self.assertIn("未据此确认",out)

    def test_offline(self):
        self.write(".zshrc","echo "+FAKE+"\n")
        before=[(x, x.stat().st_mtime_ns) for x in self.home.rglob("*")]
        with mock.patch("socket.socket",side_effect=AssertionError("network")), \
             mock.patch("subprocess.run",side_effect=AssertionError("exec")):
            self.emit()
        self.assertEqual(before,[(x, x.stat().st_mtime_ns) for x in self.home.rglob("*")])

    def test_macos_flow(self):
        fake=subprocess.CompletedProcess([],0,stdout=TCP.encode())
        with mock.patch.object(sys,"platform","darwin"),mock.patch.object(sys,"argv",["audit_mac.py"]), \
             mock.patch.object(Path,"home",return_value=self.home),mock.patch.object(Path,"cwd",return_value=self.cwd), \
             mock.patch.dict(os.environ,self.env,clear=True),mock.patch.object(a.shutil,"which",return_value=None), \
             mock.patch.object(subprocess,"run",return_value=fake) as child, \
             contextlib.redirect_stdout(io.StringIO()) as out:
            a.main()
        cmd=child.call_args_list[0].args[0]
        self.assertEqual(cmd[0],"/usr/sbin/lsof")
        self.assertIn("-nP",cmd)
        self.assertIn("-iTCP",cmd)
        self.assertNotIn(FAKE,out.getvalue())
        self.assertIn("当前执行环境 · 入口 1（Xray 监听）",out.getvalue())
        self.assertEqual([c.args[0] for c in child.call_args_list[1:]],
                         [["/bin/launchctl","list"],["/bin/ps","-axo","pid=,ppid="]])

    def test_skip_wrong_machine(self):
        with mock.patch.object(sys,"platform","linux"),mock.patch.object(a,"build") as build:
            with self.assertRaises(SystemExit):
                a.main()
            build.assert_not_called()

    def test_missing_observer(self):
        with mock.patch.object(subprocess,"run",side_effect=OSError(FAKE)):
            self.assertIsNone(a.mac_sockets())

    def test_gateway_and_tls(self):
        self.env["https_proxy"]="https://example.invalid:443"
        self.env["NODE_TLS_REJECT_UNAUTHORIZED"]="0"
        self.env["CLAUDE_CONFIG_DIR"]="/outside"
        out=self.emit()
        self.assertIn("存在非回环",out)
        self.assertIn("关闭 TLS",out)
        self.assertIn("未能读取",out)

if __name__ == "__main__":
    unittest.main(verbosity=2)
