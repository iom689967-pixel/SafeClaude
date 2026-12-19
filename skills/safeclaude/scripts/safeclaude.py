#!/usr/bin/env python3
"""SafeClaude | Local launch profiles. Python 3.9+, no third-party packages."""
import argparse
import contextlib
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shlex
import shutil
import socket
import ssl
import stat
import sys
import tempfile
import time
import uuid

VERSION = "0.1.0"
HOME = Path.home()
ROOT = HOME / ".safeclaude"
WIN = os.name == "nt"
START = "start.cmd" if WIN else "start.command"
HOST = {"code": "api.anthropic.com", "web": "claude.ai"}
VARS = ("http_proxy", "https_proxy", "all_proxy", "no_proxy")
BYPASS = "localhost,127.0.0.1,::1,.local"
CHECKS = ("路径基线", "日常切换", "应用复核", "启动拦截", "新连接", "存量连接",
          "回退路径", "影响范围", "恢复")


class Stop(Exception):
    """Only fixed, non-sensitive messages reach stdout/stderr."""


def need(ok, message):
    if not ok:
        raise Stop(message)


def port_ok(port):
    return type(port) is int and 1024 <= port <= 65535


def digest(data):
    return hashlib.sha256(data).hexdigest()


def private_dir(path, create=False):
    if create and not path.is_symlink():
        path.mkdir(mode=0o700, exist_ok=True)
    st = path.lstat()
    need(stat.S_ISDIR(st.st_mode) and not getattr(st, "st_file_attributes", 0) & 1024,
         "拒绝链接或非目录路径。")
    if not WIN:
        need(st.st_uid == os.geteuid() and not st.st_mode & 0o077,
             "目录所有权或权限不符合要求。请检查个人目录，程序不会修改现有权限。")


def present(path):
    return os.path.lexists(str(path))


def local_env_port():
    vals = {os.getenv(k) for v in VARS[:2] for k in (v, v.upper()) if os.getenv(k)}
    if len(vals) == 1:
        m = re.fullmatch(r"http://(?:127\.0\.0\.1|localhost):([0-9]{4,5})/?", vals.pop())
        if m and port_ok(int(m[1])):
            return int(m[1])
    return None


def has_override():
    # Only inspect setting names. Never read browser data, session logs or credential files.
    if any(os.getenv(k) for k in ("ANTHROPIC_BASE_URL", "CLAUDE_CODE_USE_BEDROCK",
                                  "CLAUDE_CODE_USE_VERTEX", "CLAUDE_CODE_USE_FOUNDRY",
                                  "CLAUDE_CODE_USE_MANTLE", "CLAUDE_CODE_PROXY_URL")):
        return True
    config = Path(os.getenv("CLAUDE_CONFIG_DIR") or HOME / ".claude")
    paths = [config / "settings.json", config / "settings.local.json"]
    here = Path.cwd()
    for ancestor in (here, *here.parents):
        paths.extend(ancestor / ".claude" / n for n in ("settings.json", "settings.local.json"))
    managed = (Path("/Library/Application Support/ClaudeCode") if sys.platform == "darwin"
               else Path("C:/Program Files/ClaudeCode") if WIN else Path("/etc/claude-code"))
    paths.append(managed / "managed-settings.json")
    paths.extend((managed / "managed-settings.d").glob("*.json"))
    for path in set(paths):
        if not present(path):
            continue
        try:
            st = path.lstat()
            if not stat.S_ISREG(st.st_mode) or st.st_size > 2_000_000:
                return True
            env = json.loads(path.read_text(encoding="utf-8-sig")).get("env", {})
            for key in env.keys():
                if key.lower() in VARS or key.upper().startswith(("ANTHROPIC_BASE_URL",
                         "CLAUDE_CODE_USE_", "CLAUDE_CODE_PROXY_")):
                    return True
        except (OSError, ValueError, AttributeError):
            return True
    return False


def trusted(path):
    p = Path(path)
    if not p.is_absolute() or not p.is_file() or not os.access(p, os.X_OK):
        return False
    if ".." in p.parts:
        return False
    if WIN:
        bases = [HOME / ".local", HOME / ".claude"]
        bases += [Path(os.environ[k]) for k in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA")
                  if os.environ.get(k)]
        return p.suffix.lower() == ".exe" and all(
            any(f.is_relative_to(b) for b in bases) for f in (p, p.resolve()))
    # Ignore binaries located in arbitrary projects or writable public directories.
    allowed = [Path(p) for p in ("/usr", "/opt", "/Applications", "/bin", "/snap")]
    allowed += [HOME / d for d in (".local", ".claude", "Applications", ".nvm", ".volta",
                                    ".asdf", ".npm-global", ".fnm", ".local/share/fnm")]
    for item in (p, p.resolve()):
        if not any(item.is_relative_to(parent) for parent in allowed):
            return False
        for component in (item, *item.parents):
            if component == HOME or component == Path("/"):
                break
            s = component.stat()
            if s.st_uid not in (0, os.geteuid()) or s.st_mode & 0o002:
                return False
    return True


def program(kind):
    if kind == "code":
        paths = [shutil.which("claude.exe" if WIN else "claude"),
                 HOME / ".local/bin" / ("claude.exe" if WIN else "claude"),
                 Path("/opt/homebrew/bin/claude"), Path("/usr/local/bin/claude")]
    elif WIN:
        paths = [Path(os.environ[k]) / part for k in ("PROGRAMFILES", "PROGRAMFILES(X86)",
                 "LOCALAPPDATA") if os.environ.get(k)
                 for part in ("Google/Chrome/Application/chrome.exe",
                              "Microsoft/Edge/Application/msedge.exe")]
    else:
        paths = [base / name for base in (Path("/Applications"), HOME / "Applications")
                 for name in ("Google Chrome.app/Contents/MacOS/Google Chrome",
                              "Chromium.app/Contents/MacOS/Chromium",
                              "Microsoft Edge.app/Contents/MacOS/Microsoft Edge")]
        paths += [shutil.which(n) for n in ("google-chrome", "chromium", "chromium-browser",
                                             "microsoft-edge")]
    return next((str(p) for p in paths if p and trusted(p)), None)


def probe(kind, port):
    """CONNECT with no application data, cookies, auth, HTTP fallback or external DNS here."""
    need(port_ok(port), "需要已获准的本机 HTTP 端口，范围 1024–65535。")
    host = HOST[kind]
    endpoint = host + ":443"
    request = ("CONNECT " + endpoint + " HTTP/1.1\r\nHost: " + endpoint + "\r\n\r\n").encode("ascii")
    stage = "本机端口未就绪。请核对端口和代理运行状态。"
    deadline = time.monotonic() + 6
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=2) as s:
            stage = "CONNECT 未通过。请检查本机端口是否支持 HTTP 隧道及目标域名。"
            s.sendall(request)
            buf = bytearray()
            while not buf.endswith(b"\r\n\r\n"):
                left = deadline - time.monotonic()
                need(left > 0 and len(buf) < 16384, stage)
                s.settimeout(left)
                b = s.recv(1)
                need(bool(b), stage)
                buf += b
            line = bytes(buf).split(b"\r\n", 1)[0]
            need(not re.match(rb"HTTP/1\.[01] 407\b", line),
                 "本机代理要求认证。请在已授权的客户端完成认证，不要在对话里发密码。")
            need(re.match(rb"HTTP/1\.[01] 200(?: |$)", line), stage)
            stage = "TLS 证书或握手未通过。请核对时间、信任链和网络策略，勿关闭校验。"
            ctx = ssl.create_default_context()
            left = deadline - time.monotonic()
            need(left > 0, stage)
            s.settimeout(left)
            with ctx.wrap_socket(s, server_hostname=host):
                pass
    except OSError:
        raise Stop(stage) from None


def env_for(port):
    env = {k: v for k, v in os.environ.items() if k.lower() not in VARS}
    for key in ("http_proxy", "https_proxy", "no_proxy"):
        env[key] = env[key.upper()] = BYPASS if key == "no_proxy" else f"http://127.0.0.1:{port}"
    return env


def wrapper(kind, python):
    need(Path(python).is_absolute() and not any(c in python for c in "\r\n\x00"),
         "Python 路径无效。")
    if WIN:
        need(not any(c in python for c in '"%!^&|<>'), "请使用常规路径的 Python。")
        return ('@echo off\r\nsetlocal DisableDelayedExpansion\r\n"'+python+
                '" -I -B "%~dp0runner.py" start '+kind+'\r\nif errorlevel 1 pause\r\n').encode()
    return ('#!/bin/sh\nexec '+shlex.quote(python)+
            ' -I -B "$(/usr/bin/dirname "$0")/runner.py" start '+kind+'\n').encode()


def read_reg(path, limit):
    st = path.lstat()
    need(stat.S_ISREG(st.st_mode) and st.st_nlink == 1 and st.st_size <= limit,
         "文件类型或大小异常，已停止。")
    if not WIN:
        need(st.st_uid == os.geteuid() and not st.st_mode & 0o022, "文件所有者或权限异常。")
    return path.read_bytes()


def snapshot(path, kind):
    private_dir(path)
    need({f.name for f in path.iterdir()} == {"profile.json", START, "runner.py"},
         "入口中有未知文件或缺少文件，保留现场。")
    raw = read_reg(path / "profile.json", 16384)
    obj = json.loads(raw)
    need(isinstance(obj, dict) and obj.get("kind") == kind and obj.get("schema") == 1
         and port_ok(obj.get("port")) and isinstance(obj.get("bin"), str)
         and isinstance(obj.get("python"), str)
         and re.fullmatch(r"(?:[0-9a-f]{32})?", str(obj.get("prev")))
         and isinstance(obj.get("prev"), str), "入口配置异常。")
    check = obj.pop("integrity", None)
    need(digest(canonical(obj)) == check and
         digest(read_reg(path / "runner.py", 250000)) == obj.get("runner") and
         read_reg(path / START, 16384) == wrapper(kind, obj["python"]),
         "入口文件有手工改动，拒绝覆盖或执行。")
    return obj


def canonical(obj):
    return (json.dumps(obj, sort_keys=True, ensure_ascii=True) + "\n").encode()


def active(kind):
    if present(ROOT):
        private_dir(ROOT)
    p = ROOT / kind
    return snapshot(p, kind) if present(p) else None


@contextlib.contextmanager
def exclusive():
    private_dir(ROOT, create=True)
    lock = ROOT / ".updating"
    try:
        lock.mkdir(mode=0o700)
    except FileExistsError:
        raise Stop("有正在进行或未完成的更新，请先检查更新状态。") from None
    try:
        yield
    finally:
        lock.rmdir()


def fresh_file(path, data, mode):
    with path.open("xb") as handle:
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())
    if not WIN:
        path.chmod(mode)


def swap(kind, new, retired, expected):
    target = ROOT / kind
    moved = False
    if present(target):
        need(not present(retired), "归档冲突，已停止。")
        target.rename(retired)
        moved = True
    try:
        if new is not None:
            new.rename(target)
        need(active(kind) == expected, "切换后文件校验未通过。")
    except BaseException:
        if new is not None and present(target):
            target.rename(new)
        if moved:
            retired.rename(target)
        raise


def check_app(kind, binary):
    need(binary and trusted(binary), "缺少受信任的本机应用，请确认官方安装位置。")
    if kind == "code":
        need(not has_override(), "发现网关、代理设置冲突或配置无法解析，请在本地复核。")
        need(os.getenv("NODE_TLS_REJECT_UNAUTHORIZED") != "0", "检测到 TLS 校验关闭，停止启动。")
    if WIN and kind == "code":
        need(Path(binary).name.lower() == "claude.exe", "仅支持原生 Claude Code。")


def apply(kind, port):
    binary = program(kind)
    check_app(kind, binary)
    active(kind)
    probe(kind, port)
    source = Path(__file__).read_bytes()
    row = dict(schema=1, kind=kind, port=port, bin=binary, python=sys.executable,
               runner=digest(source), version=VERSION)
    with exclusive():
        old = active(kind)
        if old and all(old.get(k) == v for k, v in row.items()):
            return "入口已一致，CONNECT 和 TLS 已复核，无需重写。"
        row["prev"] = uuid.uuid4().hex if old else ""
        data = canonical(dict(row, integrity=digest(canonical(row))))
        temp = Path(tempfile.mkdtemp(prefix=".stage-", dir=ROOT))
        try:
            fresh_file(temp / "runner.py", source, 0o600)
            fresh_file(temp / START, wrapper(kind, sys.executable), 0o700)
            fresh_file(temp / "profile.json", data, 0o600)
            need(snapshot(temp, kind) == row, "候选文件不一致。")
            swap(kind, temp, ROOT / (".saved-" + row["prev"]), row)
        finally:
            if present(temp):
                shutil.rmtree(temp)
    return f"已部署 ~/.safeclaude/{kind}/{START}，探针通过。尚未启动应用。"


def rollback(kind):
    need(active(kind), "没有已部署的入口。")
    with exclusive():
        old = active(kind)
        need(old, "没有已部署的入口。")
        saved = ROOT / (".saved-" + old["prev"]) if old["prev"] else None
        previous = snapshot(saved, kind) if saved else None
        swap(kind, saved, ROOT / (".retired-" + uuid.uuid4().hex), previous)
    return ("已恢复上版入口，使用前请重新验证。" if previous else "已停用首版入口。") + \
           "已归档文件，未删除浏览器资料，也未终止已有会话。"


def verify(kind):
    config = active(kind)
    need(config, "没有已部署的入口，请先执行 plan。")
    check_app(kind, config["bin"])
    need(Path(config["python"]).is_file() and os.access(config["python"], os.X_OK)
         and os.access(ROOT / kind / START, os.X_OK),
         "启动入口或解释器不可用，请重新部署。")
    need(config["runner"] == digest(Path(__file__).read_bytes()), "工具版本已变化，请重新部署。")
    probe(kind, config["port"])
    need(active(kind) == config and not present(ROOT / ".updating"), "验证期间配置变更，请重试。")
    return config


def start(kind):
    cfg = verify(kind)
    binary, port = cfg["bin"], cfg["port"]
    args = [binary]
    env = dict(os.environ)
    if kind == "code":
        need(not os.getenv("CLAUDECODE"), "请从独立终端启动，避免嵌套 Claude Code 会话。")
        env = env_for(port)
    else:
        profile = ROOT / ("web-data-" + str(port))
        private_dir(profile, create=True)
        need(not any(present(profile / n) for n in ("SingletonLock", "lockfile")),
             "请先退出专用浏览器并确认已关闭，勿删除锁文件。")
        args += ["--user-data-dir=" + str(profile), f"--proxy-server=http://127.0.0.1:{port}",
                 "--no-first-run", "--no-default-browser-check", "https://claude.ai/"]
    print("启动前 CONNECT 和 TLS 通过。应用路径及对话结果仍待核实。", flush=True)
    os.execve(binary, args, env)


def inspect(kind):
    try:
        cfg = active(kind)
        return ("已配置" if cfg["runner"] == digest(Path(__file__).read_bytes())
                else "入口版本与当前脚本不同") if cfg else "未配置"
    except (Stop, ValueError, OSError, TypeError):
        return "配置待检查"


def doctor():
    print(f"SafeClaude {VERSION} · {platform.system()} · 仅本执行环境 · 离线")
    for kind in HOST:
        app = "找到应用" if program(kind) else "未找到支持的应用"
        print(f"{kind}  {app} · {inspect(kind)}")
    print("本机 HTTP 端口候选", "有，需核实用途" if local_env_port() else "未得出唯一候选")
    print("Code 配置检查", "需复核网关或配置" if has_override() else "常用位置未见明显冲突")
    print("已设置的变量名", ", ".join(sorted(k for k in os.environ if k.lower() in VARS)) or "无")
    if sys.platform == "darwin":
        for app in ("Claude", "Clash Verge"):
            found = any((d / (app + ".app")).is_dir() for d in (Path("/Applications"), HOME / "Applications"))
            print(app, "常用目录存在" if found else "常用目录未见")
    print("未验证外网或实际应用流量。不会自动修改已有应用、系统代理或订阅。")


def plan(kind, port):
    old = active(kind)
    print(f"{kind}  {'更新并备份' if old else '新建'} ~/.safeclaude/{kind}/{START}")
    print("仅使用已授权的本地 HTTP 端口。部署、验证和每次启动前通过它检查", HOST[kind], "的 CONNECT 与 TLS。")
    print("仅子进程及其继承者使用代理变量。" if kind == "code"
          else "首次启动创建独立浏览器资料目录。该浏览器的其他网页也可能使用此端口。")
    print("失败不尝试直连。可用 rollback 还原入口。当前尚未写入或联网。")
    need(port_ok(port), "需指定一个已确认归属的端口。")
    check_app(kind, program(kind))
    print("离线预检通过，待确认后执行 apply。")


def report(kind):
    print(f"# SafeClaude · {kind} · {platform.system()}\n")
    print(f"本机入口{inspect(kind)}。未读取历史会话或进行联网测试。\n")
    print("| 观察项 | 结果 | 脱敏证据 |\n| --- | --- | --- |")
    for i, label in enumerate(CHECKS, 1):
        print(f"| {i:02} {label} | 未测 | |")
    print("\n请按真实证据更新。独立探针不能证明目标进程出口、账号状态或运行中断网保护。")


class Parser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(2, "参数不正确。只传入口名与本机端口号，切勿传地址或凭据。\n")


def setup():
    doctor()
    print("本地向导 · 适用于已有可信 HTTP 入口的电脑。直接回车退出。")
    try:
        kind = input("选择入口 [1] Claude Code   [2] 独立网页  ").strip()
        if not kind:
            return
        kind = {"1": "code", "2": "web"}.get(kind)
        need(kind, "请选择 1 或 2。")
        raw = input("已确认归属的本机 HTTP 端口号（不填密码或 URL）  ").strip()
        if not raw:
            return
        need(re.fullmatch("[0-9]{4,5}", raw) and port_ok(int(raw)), "请输入有效的本机端口号。")
        port = int(raw)
        plan(kind, port)
        print("只继续处理本次选择。代理可看到目标域名。已有入口会备份，应用不会自动启动。")
        if input("确认使用该授权端口验证 TLS 并部署？输入 yes 继续  ").strip() != "yes":
            print("已取消，未写入、未联网。")
            return
    except (EOFError, KeyboardInterrupt):
        print("已取消，未写入、未联网。")
        return
    print(apply(kind, port))
    print(f"在独立终端打开 ~/.safeclaude/{kind}/{START}。关闭应用后可用 rollback 撤回入口。")


def main():
    parser = Parser(description="SafeClaude · 默认仅在本机只读检查", allow_abbrev=False)
    commands = parser.add_subparsers(dest="op")
    for name, help_text in [("doctor", "只读检查"), ("setup", "本机交互向导"), ("plan", "离线预览"),
                            ("apply", "验证并部署"), ("verify", "验证已部署的入口"),
                            ("start", "复核后启动"), ("report", "生成九项报告底稿"),
                            ("rollback", "撤回上次部署")]:
        sub = commands.add_parser(name, help=help_text, allow_abbrev=False)
        if name not in ("doctor", "setup"):
            sub.add_argument("kind", choices=HOST)
        if name in ("plan", "apply"):
            sub.add_argument("--port", required=True, help="本机 HTTP 端口号，或 env 表示已确认的唯一环境端口")
        if name in ("apply", "rollback"):
            sub.add_argument("--confirm", action="store_true", required=True)
    opt = parser.parse_args()
    if not opt.op or opt.op == "doctor":
        doctor()
    elif opt.op == "setup":
        setup()
    elif opt.op in ("plan", "apply"):
        port = local_env_port() if opt.port == "env" else (
            int(opt.port) if re.fullmatch("[0-9]{4,5}", opt.port) else None)
        need(port_ok(port), "端口无效或候选不唯一。请在本机确认独立 HTTP 入口，勿粘贴完整配置。")
        if opt.op == "plan":
            plan(opt.kind, port)
        else:
            print(apply(opt.kind, port))
    elif opt.op == "verify":
        verify(opt.kind)
        print("入口文件、CONNECT 与 TLS 通过，实际应用出口与运行中保护未测。")
    elif opt.op == "start":
        start(opt.kind)
    elif opt.op == "rollback":
        print(rollback(opt.kind))
    else:
        report(opt.kind)


if __name__ == "__main__":
    try:
        need(sys.version_info >= (3, 9), "需要 Python 3.9 或更高版本。")
        main()
    except Stop as exc:
        sys.exit("已停止 · " + str(exc))
    except (OSError, ValueError, KeyError, TypeError, RuntimeError):
        sys.exit("已停止 · 本机文件、权限或执行环境异常，请复核。未打印敏感路径。")
