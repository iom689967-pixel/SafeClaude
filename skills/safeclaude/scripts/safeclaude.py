#!/usr/bin/env python3
"""SafeClaude | Local launch profiles. Python 3.9+, no third-party packages."""
import argparse
import asyncio
import contextlib
import errno
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import select
import shlex
import shutil
import signal
import socket
import ssl
import stat
import subprocess
import sys
import tempfile
import time
import uuid

VERSION = "0.4.0"
HOME = Path.home()
ROOT = HOME / ".safeclaude"
WIN = os.name == "nt"
START = "start.cmd" if WIN else "start.command"
HOST = {"code": "api.anthropic.com", "web": "claude.ai", "desktop": "claude.ai"}
LABEL = {"code": "Claude Code", "web": "独立网页", "desktop": "Claude Desktop（macOS 试验）"}
MAC_DESKTOP_ID = "com.anthropic.claudefordesktop"
MAC_TEAM = "Q6L2SF6YDW"
OS_ENV = {"PATH": "/usr/bin:/bin:/usr/sbin:/sbin", "LC_ALL": "C"}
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


def desktop_binaries():
    return tuple(d / "Claude.app/Contents/MacOS/Claude"
                 for d in (Path("/Applications"), HOME / "Applications"))


def desktop_location(binary):
    need(sys.platform == "darwin", "Desktop 试验入口仅支持 macOS。")
    need(binary and Path(binary) in desktop_binaries() and trusted(binary)
         and Path(binary).resolve() == Path(binary),
         "请使用标准 Applications 目录下的 Claude.app。不要替换现有启动器。")


def desktop_signature(binary):
    """Require a valid Apple-anchored signature with the expected app identity."""
    desktop_location(binary)
    rule = ('anchor apple generic and identifier "' + MAC_DESKTOP_ID +
            '" and certificate leaf[subject.OU] = "' + MAC_TEAM + '"')
    try:
        result = subprocess.run(["/usr/bin/codesign", "--verify", "--strict", "--all-architectures",
                                 "-R="+rule, str(Path(binary).parents[2])],
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL, env=OS_ENV, timeout=18, check=False)
    except (OSError, subprocess.TimeoutExpired):
        raise Stop("无法完成 Desktop 签名校验，已停止。") from None
    need(result.returncode == 0, "Desktop 签名或发行身份不匹配，请核对官方应用。")


def mac_query(argv):
    """Fixed local commands only. Never include process arguments, paths or PIDs in output."""
    try:
        result = subprocess.run(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, env=OS_ENV, timeout=3, check=False)
        if result.returncode == 0 and len(result.stdout) < 3000000:
            return result.stdout.decode("utf-8", "replace").splitlines()
    except (OSError, subprocess.TimeoutExpired):
        pass
    return []


def desktop_idle():
    rows = mac_query(["/bin/ps", "-axo", "comm="])
    need(rows, "无法核实 Desktop 是否已退出，已停止。")
    names = [row.strip().rsplit("/", 1)[-1] for row in rows]
    need(not any(name == "Claude" or name.startswith("Claude Helper") for name in names),
         "已发现 Desktop 或 Helper。请先保存并正常退出应用，工具不会强制关闭它。")


def desktop_seen(pid, port):
    """Confirm at least one client-side TCP socket belongs to the launched process tree."""
    parents = {}
    for line in mac_query(["/bin/ps", "-axo", "pid=,ppid="]):
        pair = line.split()
        if len(pair) == 2 and all(x.isdigit() for x in pair):
            parents[pair[0]] = pair[1]
    if str(pid) not in parents:
        return False
    group = {str(pid)}
    for _ in range(6):
        children = {p for p, parent in parents.items() if parent in group}
        if children <= group:
            break
        group.update(children)
    if len(group) > 256:
        return False
    rows = mac_query(["/usr/sbin/lsof", "-nP", "-a", "-p", ",".join(sorted(group)),
                      "-iTCP@127.0.0.1:"+str(port), "-sTCP:ESTABLISHED", "-Fpn"])
    selected = False
    for line in rows:
        if line.startswith("p"):
            selected = line[1:] in group
        elif selected and re.fullmatch(r"n127\.0\.0\.1:\d+->127\.0\.0\.1:"+str(port), line):
            return True
    return False


def program(kind):
    if kind == "desktop":
        if sys.platform != "darwin":
            return None
        return next((str(p) for p in desktop_binaries() if trusted(p) and p.resolve() == p), None)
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


# Only the explicitly selected local proxy can receive outbound TCP connections.
# The app owns its TLS session. Never parse or persist application traffic.
GUARD_DOMAINS = ("claude.ai", "anthropic.com", "claude.com", "claudeusercontent.com")
GUARD_INTERVAL = 30
GUARD_LIMIT = 64
LEGACY_HASH = "2aefa80f3a20361432da8c8769b7d30725347b9003fd51742d94a8694b57558c"
V2_HASH = "240bdf205bee7dba77b13586d7a36cd14500297bccd602b98a319d690bce4077"
V3_HASH = "b80b00f16a9b4bd3628b6d877a1ed58c7e50bb37d39d1627143b642c9bc4dcf8"


def approved_connect(header):
    """Return a canonical destination or deny it. Never forward client headers."""
    if len(header) > 16384 or not header.endswith(b"\r\n\r\n"):
        return None
    lines = header[:-4].split(b"\r\n")
    found = re.fullmatch(rb"CONNECT ([A-Za-z0-9.-]{1,253}):443 HTTP/1\.[01]", lines[0])
    if not found:
        return None
    host = found[1].decode("ascii").lower()
    if not all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", part)
               for part in host.split(".")):
        return None
    if not any(host == base or host.endswith("." + base) for base in GUARD_DOMAINS):
        return None
    for line in lines[1:]:
        name, sep, value = line.partition(b":")
        if (not sep or not re.fullmatch(rb"[A-Za-z0-9_-]+", name) or
                name.lower() in (b"proxy-authorization", b"content-length", b"transfer-encoding")):
            return None
        if name.lower() == b"host" and value.strip().lower() not in (host.encode(), (host+":443").encode()):
            return None
    return host + ":443"


class SessionGate:
    """One disposable listener for one supervised session. A fault latches it shut."""
    def __init__(self, port):
        need(port_ok(port), "守护需要已确认的本地 HTTP 入口。")
        self.upstream = port
        self.server = None
        self.blocked = asyncio.Event()
        self.sockets = set()
        self.tasks = set()

    async def __aenter__(self):
        self.server = await asyncio.start_server(self.accept, "127.0.0.1", 0, limit=16384,
                                                 reuse_address=False, backlog=GUARD_LIMIT)
        self.port = self.server.sockets[0].getsockname()[1]
        if self.port == self.upstream or not port_ok(self.port):
            self.server.close()
            await self.server.wait_closed()
            raise Stop("临时入口冲突，已停止。")
        return self

    async def __aexit__(self, *exc):
        self.trip()
        self.server.close()
        await self.server.wait_closed()
        if self.tasks:
            await asyncio.gather(*self.tasks, return_exceptions=True)

    def trip(self):
        # Keep the port reserved while the child lives. Never reopen on recovery.
        self.blocked.set()
        for stream in tuple(self.sockets):
            stream.transport.abort()
        for task in tuple(self.tasks):
            if task is not asyncio.current_task():
                task.cancel()

    def accept(self, reader, writer):
        if self.blocked.is_set() or len(self.tasks) >= GUARD_LIMIT:
            writer.transport.abort()
            return
        self.sockets.add(writer)
        task = asyncio.create_task(self.session(reader, writer))
        self.tasks.add(task)

        def completed(done):
            self.tasks.discard(done)
            self.sockets.discard(writer)
            writer.close()
            if not done.cancelled() and done.exception() is not None:
                self.trip()
        task.add_done_callback(completed)

    async def pump(self, src, dst):
        while not self.blocked.is_set():
            chunk = await src.read(65536)
            if not chunk or self.blocked.is_set():
                break
            dst.write(chunk)
            await dst.drain()

    async def session(self, client, local):
        peer = None
        pumps = []
        try:
            try:
                header = await asyncio.wait_for(client.readuntil(b"\r\n\r\n"), 4)
            except (OSError, asyncio.IncompleteReadError, asyncio.LimitOverrunError, asyncio.TimeoutError):
                return
            target = approved_connect(header)
            del header
            if not target:
                local.write(b"HTTP/1.1 403 Forbidden\r\nConnection: close\r\n\r\n")
                await local.drain()
                return
            if self.blocked.is_set():
                return
            try:
                remote, peer = await asyncio.wait_for(
                    asyncio.open_connection("127.0.0.1", self.upstream, limit=16384), 2)
                self.sockets.add(peer)
                if self.blocked.is_set():
                    return
                peer.write(("CONNECT "+target+" HTTP/1.1\r\nHost: "+target+"\r\n\r\n").encode("ascii"))
                await asyncio.wait_for(peer.drain(), 2)
                reply = await asyncio.wait_for(remote.readuntil(b"\r\n\r\n"), 4)
                if not re.fullmatch(rb"HTTP/1\.[01] 200(?: [^\r\n]*)?", reply.split(b"\r\n", 1)[0]):
                    self.trip()
                    return
            except (OSError, asyncio.TimeoutError, asyncio.IncompleteReadError, asyncio.LimitOverrunError):
                self.trip()
                return
            if self.blocked.is_set():
                return
            local.write(b"HTTP/1.1 200 Connection established\r\n\r\n")
            await local.drain()
            pumps = [asyncio.create_task(self.pump(client, peer)),
                     asyncio.create_task(self.pump(remote, local))]
            await asyncio.wait(pumps, return_when=asyncio.FIRST_COMPLETED)
        except (OSError, asyncio.TimeoutError):
            pass
        finally:
            if peer:
                self.sockets.discard(peer)
                peer.close()
            for task in pumps:
                task.cancel()
            if pumps:
                await asyncio.gather(*pumps, return_exceptions=True)

    async def check(self, kind):
        try:
            need(not self.blocked.is_set(), "本次守护已停止转发。")
            await asyncio.wait_for(asyncio.to_thread(probe, kind, self.port), 9)
            need(not self.blocked.is_set(), "守护检查过程中连接失败。")
        except Exception:
            self.trip()
            raise Stop("守护入口未通过 CONNECT 或 TLS 复查，已停止转发。") from None


async def guard_preflight(kind, port):
    async with SessionGate(port) as gate:
        await gate.check(kind)


def preflight(kind, port, guard):
    if guard:
        asyncio.run(guard_preflight(kind, port))
    else:
        probe(kind, port)


def try_lock(fd, writer):
    """The supervisor holds the first byte for the entire session, including after a fault."""
    try:
        if WIN:
            import msvcrt
            os.lseek(fd, 0, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_NBLCK if writer else msvcrt.LK_NBRLCK, 1)
        else:
            import fcntl
            mode = fcntl.LOCK_EX if writer else fcntl.LOCK_SH
            fcntl.flock(fd, mode | fcntl.LOCK_NB)
        return True
    except OSError as e:
        if e.errno in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
            return False
        raise


@contextlib.contextmanager
def live_session(kind):
    """Per-session private lease. No PID, port, app path, traffic or credentials."""
    folder = ROOT / "sessions"
    private_dir(folder, create=True)
    fd, name = tempfile.mkstemp(prefix=kind+"-", suffix=".live", dir=folder)
    identity = None
    try:
        identity = os.fstat(fd)
        os.write(fd, b" S")
        need(try_lock(fd, True), "无法建立本次守护状态，请重试。")

        def mark(state):
            # Status is advisory. Do not end a healthy session on a later disk error.
            try:
                os.lseek(fd, 1, os.SEEK_SET)
                os.write(fd, state)
            except OSError:
                with contextlib.suppress(OSError):
                    os.ftruncate(fd, 1)
        yield mark
    finally:
        os.close(fd)
        with contextlib.suppress(OSError):
            if identity and os.path.samestat(identity, os.lstat(name)):
                os.unlink(name)


def session_flag(path):
    """An unlocked file is a leftover, even if its timestamp is recent."""
    try:
        stat1 = path.lstat()
        if (not stat.S_ISREG(stat1.st_mode) or stat1.st_nlink != 1
                or getattr(stat1, "st_file_attributes", 0) & 1024
                or (not WIN and (stat1.st_uid != os.geteuid() or stat1.st_mode & 0o077))):
            return "unknown"
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
        with os.fdopen(os.open(path, flags | getattr(os, "O_BINARY", 0)), "rb", buffering=0) as fh:
            now = os.fstat(fh.fileno())
            if not os.path.samestat(stat1, now) or now.st_size != 2:
                return "unknown"
            if try_lock(fh.fileno(), False):
                return None
            fh.seek(1)
            state = fh.read(1)
            prefix = "bg-" if state.islower() else ""
            if state.upper() == b"B":
                return prefix + "blocked"
            if not -2 <= time.time() - now.st_mtime <= GUARD_INTERVAL + 15:
                return "unknown"
            return prefix + {b"A": "active", b"S": "starting", b"D": "seen"}.get(state.upper(), "unknown")
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        return "unknown"


def live_summary(kind):
    folder = ROOT / "sessions"
    try:
        if not present(ROOT):
            return "未发现本版守护会话"
        private_dir(ROOT)
        if not present(folder):
            return "未发现本版守护会话"
        private_dir(folder)
        states = [session_flag(p) for p in folder.glob(kind+"-*.live")]
    except (Stop, OSError):
        return "会话状态无法读取"
    running = "守护运行中（未确认 Desktop 连入）" if kind == "desktop" else "守护运行中"
    names = (("active", running), ("seen", "守护运行中（曾观察到 Desktop 连入）"),
             ("blocked", "已阻断"), ("starting", "启动中"), ("unknown", "状态未确认"))
    return "、".join(f"{tag}{label} {states.count(prefix+key)}" for prefix,tag in (("", ""),("bg-", "后台"))
                    for key, label in names if prefix+key in states) or \
        "未发现本版守护会话"


async def supervise(kind, gate, child, interval=GUARD_INTERVAL, mark=None):
    """Leave the application alive so the user can save work. Never kill other processes."""
    deadline = time.monotonic() + interval
    notified = False
    observed = False
    sample_at = 0.0
    while child.poll() is None:
        if gate.blocked.is_set():
            if not notified:
                if mark:
                    mark(b"B")
                print("守护已阻断本入口的新旧连接。请保存工作并退出，修复后从专用入口重新启动。", flush=True)
                notified = True
        elif time.monotonic() >= deadline:
            try:
                await gate.check(kind)
                if mark:
                    mark(b"D" if observed else b"A")
            except Stop:
                gate.trip()
            deadline = time.monotonic() + interval
            continue
        elif kind == "desktop" and not observed and gate.tasks and time.monotonic() >= sample_at:
            sample_at = time.monotonic() + 5
            observed = await asyncio.to_thread(desktop_seen, child.pid, gate.port)
            if observed and mark and not gate.blocked.is_set() and child.poll() is None:
                mark(b"D")
        await asyncio.sleep(0.2)
    return 1 if gate.blocked.is_set() else child.returncode


@contextlib.contextmanager
def gui_lock(kind):
    """Serialize launches of the same GUI profile without changing the application."""
    if kind == "code" or WIN:
        yield
        return
    with (ROOT / kind / "profile.json").open("rb") as handle:
        need(try_lock(handle.fileno(), True), "此图形入口已有守护会话，请先正常退出。")
        yield


async def guarded_start(kind, cfg, worker=False):
    async with SessionGate(cfg["port"]) as gate:
        await gate.check(kind)
        unchanged(kind, cfg)
        args, env = application(kind, cfg, gate.port)
        if not worker:
            print("守护入口已通过 CONNECT 和 TLS，运行中每 30 秒复查。请保留此终端。", flush=True)
        with live_session(kind) as record:
            def mark(value):
                record(value.lower() if worker else value)
            quiet = dict(stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL) if worker else {}
            child = subprocess.Popen(args, env=env, **quiet)
            mark(b"A")
            if worker:
                await asyncio.sleep(.6)
                need(child.poll() is None, "应用启动后立即退出，未确认后台会话。")
                if gate.blocked.is_set():
                    mark(b"B")
                try:
                    print("GUARD_BLOCKED" if gate.blocked.is_set() else "GUARD_READY", flush=True)
                except BrokenPipeError:
                    pass
                with open(os.devnull, "wb") as sink:
                    os.dup2(sink.fileno(), sys.stdout.fileno())
            # Ctrl+C belongs to the foreground application, not to the gate.
            original = signal.signal(signal.SIGINT, lambda *_: None)
            try:
                return await supervise(kind, gate, child, mark=mark)
            finally:
                signal.signal(signal.SIGINT, original)


def background_start(kind):
    """No login item or persistent daemon. The detached supervisor owns one GUI child."""
    need(kind in ("desktop", "web") and sys.platform in ("darwin", "linux"),
         "后台会话仅支持 macOS Desktop 和 macOS/Linux 守护网页。")
    cfg = active(kind)
    need(cfg and cfg.get("guard") and compatible(cfg), "请先配置兼容的守护入口。")
    if kind == "desktop":
        desktop_location(cfg["bin"])
    cmd = [sys.executable, "-I", "-B", str(Path(__file__).resolve()), "start", kind, "--session-worker"]
    proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL, start_new_session=True, close_fds=True)
    with proc.stdout as channel:
        ready = select.select([channel], [], [], 50)[0]
        need(ready, "启动结果暂未确认。请用 status 核实，不要重复启动。")
        reply = channel.readline(512).strip()
    if reply not in (b"GUARD_READY", b"GUARD_BLOCKED"):
        with contextlib.suppress(subprocess.TimeoutExpired):
            proc.wait(timeout=1)
        if reply.startswith(b"STOP ") and len(reply) < 490:
            raise Stop(reply[5:].decode("utf-8", "replace"))
        raise Stop("后台启动未确认。请检查应用、已有会话与代理后再试。")
    if reply == b"GUARD_BLOCKED":
        print("后台守护已阻断。请保存工作并退出应用，核实代理后重新打开。")
    else:
        print("后台守护已启动，可关闭菜单终端。退出应用后守护自动结束。")
    print("重新打开菜单选 1 查看当前会话。启动不代表实际应用流量已验证。")
    print("保存工作并完全退出应用即可结束守护。菜单 6 仅撤回配置。")


async def guard_test():
    """Loopback-only fault drill. No application, external server, proxy or files."""
    header = b"CONNECT claude.ai:443 HTTP/1.1\r\nHost: claude.ai:443\r\n\r\n"
    hits = []
    reject = asyncio.Event()
    failed = "模拟守护演练未通过，请检查本机回环权限。"

    async def fixture(reader, writer):
        try:
            await reader.readuntil(b"\r\n\r\n")
            hits.append(True)
            if reject.is_set():
                writer.write(b"HTTP/1.1 503 Unavailable\r\n\r\n")
            else:
                writer.write(b"HTTP/1.1 200 OK\r\n\r\n")
                await writer.drain()
                writer.write(await reader.readexactly(2))
                await writer.drain()
                await reader.read(1)
        except (OSError, asyncio.IncompleteReadError):
            pass
        finally:
            writer.close()

    async def attempt(port, expect_ok):
        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        try:
            writer.write(header)
            await writer.drain()
            if expect_ok:
                need((await reader.readuntil(b"\r\n\r\n")).startswith(b"HTTP/1.1 200 "), failed)
                writer.write(b"ok")
                await writer.drain()
                need(await reader.readexactly(2) == b"ok", failed)
                return reader, writer
            need(not await reader.read(1), failed)
        except (ConnectionResetError, BrokenPipeError):
            need(not expect_ok, failed)
        finally:
            if not expect_ok:
                writer.close()

    async with await asyncio.start_server(fixture, "127.0.0.1", 0) as server:
        port = server.sockets[0].getsockname()[1]
        async with SessionGate(port) as gate:
            conn, holder = await attempt(gate.port, True)
            try:
                reject.set()
                await attempt(gate.port, False)
                need(gate.blocked.is_set(), failed)
                try:
                    need(not await conn.read(1), failed)
                except ConnectionResetError:
                    pass
                reject.clear()
                await attempt(gate.port, False)
                need(len(hits) == 2, failed)
            finally:
                holder.close()
        async with SessionGate(port) as fresh:
            _, holder = await attempt(fresh.port, True)
            holder.close()
            need(len(hits) == 3, failed)
    print("本机模拟通过 · 正常传输、上游拒绝后关闭旧连接、拒绝新连接、重建入口恢复。")
    print("仅用回环替身，未访问外网、验证真实证书或启动应用。")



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
         and (kind != "desktop" or obj.get("guard") is True)
         and type(obj.get("guard", False)) is bool
         and ("guard" in obj or obj.get("runner") == LEGACY_HASH)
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


def check_app(kind, binary, signature=True):
    if kind == "desktop":
        desktop_location(binary)
        if signature:
            desktop_signature(binary)
        return
    need(binary and trusted(binary), "缺少受信任的本机应用，请确认官方安装位置。")
    if kind == "code":
        need(not has_override(), "发现网关、代理设置冲突或配置无法解析，请在本地复核。")
        need(os.getenv("NODE_TLS_REJECT_UNAUTHORIZED") != "0", "检测到 TLS 校验关闭，停止启动。")
    if WIN and kind == "code":
        need(Path(binary).name.lower() == "claude.exe", "仅支持原生 Claude Code。")


def require_mode(old, guard):
    need(not (old and old.get("guard") and not guard),
         "现有入口已启用守护，拒绝覆盖为普通模式。请保留 --guard 或保存工作后明确撤回。")


def apply(kind, port, guard=False):
    need(kind != "desktop" or guard, "Desktop 试验入口要求显式选择 --guard。")
    binary = program(kind)
    check_app(kind, binary)
    initial = active(kind)
    require_mode(initial, guard)
    preflight(kind, port, guard)
    source = Path(__file__).read_bytes()
    row = dict(schema=1, kind=kind, port=port, bin=binary, python=sys.executable,
               runner=digest(source), version=VERSION, guard=guard)
    with exclusive():
        old = active(kind)
        need(old == initial, "预检期间入口发生变化，已取消。")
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
    mode = "运行中守护" if guard else "启动预检"
    return f"已部署 ~/.safeclaude/{kind}/{START}，{mode}模式，探针通过。尚未启动应用。"


def rollback(kind):
    need(active(kind), "没有已部署的入口。")
    with exclusive():
        old = active(kind)
        need(old, "没有已部署的入口。")
        saved = ROOT / (".saved-" + old["prev"]) if old["prev"] else None
        previous = snapshot(saved, kind) if saved else None
        swap(kind, saved, ROOT / (".retired-" + uuid.uuid4().hex), previous)
    restored = "运行中守护" if previous and previous.get("guard") else "仅启动预检"
    return ("已恢复上版入口（"+restored+"），使用前请重新验证。" if previous else "已停用首版入口。") + \
           "已归档文件，未删除浏览器资料，也未终止已有会话。"


def unchanged(kind, config):
    need(active(kind) == config and not present(ROOT / ".updating"), "验证期间配置变更，请重试。")


def compatible(config):
    if config["runner"] == digest(Path(__file__).read_bytes()):
        return True
    return config["kind"] != "desktop" and (
            (config["runner"] == LEGACY_HASH and config.get("version") == "0.1.0" and "guard" not in config) or
            (config["runner"] == V2_HASH and config.get("version") == "0.2.0" and "guard" in config) or
            (config["runner"] == V3_HASH and config.get("version") == "0.3.0" and "guard" in config))


def verify(kind, launching=False):
    config = active(kind)
    need(config, "没有已部署的入口，请先执行 plan。")
    check_app(kind, config["bin"])
    need(Path(config["python"]).is_file() and os.access(config["python"], os.X_OK)
         and os.access(ROOT / kind / START, os.X_OK),
         "启动入口或解释器不可用，请重新部署。")
    need(compatible(config), "工具版本已变化，请重新部署。")
    if not (launching and config.get("guard")):
        preflight(kind, config["port"], config.get("guard", False))
    unchanged(kind, config)
    return config


def application(kind, cfg, port):
    binary = cfg["bin"]
    args = [binary]
    env = dict(os.environ)
    if kind == "code":
        need(not os.getenv("CLAUDECODE"), "请从独立终端启动，避免嵌套 Claude Code 会话。")
        env = env_for(port)
    elif kind == "desktop":
        need(cfg.get("guard") and port_ok(port), "Desktop 仅支持守护模式。")
        desktop_location(binary)
        desktop_idle()
        allowed = ("HOME", "USER", "LOGNAME", "SHELL", "LANG", "TMPDIR", "__CF_USER_TEXT_ENCODING")
        env = {k: v for k,v in env_for(port).items() if k in allowed or k.lower() in VARS}
        env["PATH"] = OS_ENV["PATH"]
        args.append(f"--proxy-server=http://127.0.0.1:{port}")
    else:
        prefix = "web-guard-data-" if cfg.get("guard") else "web-data-"
        profile = ROOT / (prefix + str(cfg["port"]))
        private_dir(profile, create=True)
        need(not any(present(profile / n) for n in ("SingletonLock", "lockfile")),
             "请先退出专用浏览器并确认已关闭，勿删除锁文件。")
        args += ["--user-data-dir=" + str(profile), f"--proxy-server=http://127.0.0.1:{port}",
                 "--no-first-run", "--no-default-browser-check", "https://claude.ai/"]
    return args, env


def start(kind, worker=False):
    if worker:
        need(kind in ("desktop", "web") and sys.platform in ("darwin", "linux") and
             (active(kind) or {}).get("guard"), "后台需要受支持的图形守护入口。")
    if kind == "code":
        need(not os.getenv("CLAUDECODE"), "请从独立终端启动，避免嵌套 Claude Code 会话。")
    if kind == "desktop":
        need(sys.platform == "darwin", "Desktop 试验入口仅支持 macOS。")
        desktop_idle()
    cfg = verify(kind, launching=True)
    need(not worker or cfg.get("guard"), "入口模式已变更，已停止。")
    if cfg.get("guard"):
        with gui_lock(kind):
            unchanged(kind, cfg)
            raise SystemExit(asyncio.run(guarded_start(kind, cfg, worker)))
    args, env = application(kind, cfg, cfg["port"])
    print("启动前 CONNECT 和 TLS 通过。应用路径及对话结果仍待核实。", flush=True)
    os.execve(cfg["bin"], args, env)


def inspect(kind):
    try:
        cfg = active(kind)
        if not cfg:
            return "未发现 SafeClaude 专用入口"
        if not compatible(cfg):
            return "入口版本与当前脚本不同"
        legacy = "，旧启动器" if cfg["runner"] in (LEGACY_HASH, V2_HASH) else ""
        mode = "运行中守护" if cfg.get("guard") else "仅启动预检"
        return f"已配置（{mode}{legacy}）"
    except (Stop, ValueError, OSError, TypeError):
        return "配置待检查"


def entry_path(kind):
    return ("%USERPROFILE%\\.safeclaude\\" + kind + "\\" + START if WIN
            else f"~/.safeclaude/{kind}/{START}")


def readiness(kind, cfg=None):
    binary = cfg["bin"] if cfg else program(kind)
    if kind == "desktop" and sys.platform != "darwin":
        return "Desktop 试验入口仅支持 macOS。"
    if kind == "desktop" and not binary:
        return "未找到标准位置的 Claude.app，请核实官方安装位置。"
    if not binary:
        return ("请先安装官方 Claude Code，或先选择网页版。" if kind == "code"
                else "请先安装 Chrome、Chromium 或 Edge，或选择已安装的 Claude Code。")
    try:
        check_app(kind, binary, signature=False)
        if cfg:
            need(compatible(cfg), "请用对应版本检查启动入口，勿覆盖现有文件。")
            need(Path(cfg["python"]).is_file() and os.access(cfg["python"], os.X_OK)
                 and os.access(ROOT / kind / START, os.X_OK), "请检查启动文件或 Python 的执行权限。")
    except Stop as exc:
        return str(exc)
    return ""


def status(kind=None):
    print(f"SafeClaude {VERSION} · 本机状态 · 离线")
    for key in ((kind,) if kind else HOST):
        if not kind and key == "desktop" and sys.platform != "darwin":
            continue
        label = LABEL[key]
        print(f"\n{label} · {inspect(key)}")
        live = live_summary(key)
        print("  会话", live)
        if key == "desktop":
            print("  只统计本次启动的 Desktop 进程树。连入证据不能证明全部连接都经过入口。")
        if "已阻断" in live:
            print("  保存工作并退出受影响的会话，核实原代理恢复后再打开专用入口。")
        try:
            cfg = active(key)
            issue = readiness(key, cfg)
            if cfg and cfg["runner"] in (LEGACY_HASH, V2_HASH):
                print("  旧启动器不报告实时状态。可保留使用，或用新版向导按原设置更新。")
            if issue:
                print("  下一步", issue)
            elif cfg:
                print("  启动入口", entry_path(key))
            else:
                print("  已有其他启动方式可继续保留。需要新入口时再运行 setup。")
        except (Stop, OSError, ValueError, TypeError, RuntimeError):
            print("  配置待检查，请保留原文件，暂不重新部署。")
    print("\n显示可识别的本机守护会话。普通模式、0.2 及更早的启动器、直接打开的应用不在统计内。")
    print("未测试公网出口或账号。")


def doctor():
    print(f"SafeClaude {VERSION} · {platform.system()} · 仅本执行环境 · 离线")
    for kind in HOST:
        if kind == "desktop" and sys.platform != "darwin":
            continue
        app = "找到应用" if program(kind) else "未找到支持的应用"
        print(f"{kind}  {app} · {inspect(kind)} · {live_summary(kind)}")
    print("本机 HTTP 端口候选", "有，需核实用途" if local_env_port() else "未得出唯一候选")
    print("Code 配置检查", "需复核网关或配置" if has_override() else "常用位置未见明显冲突")
    print("已设置的变量名", ", ".join(sorted(k for k in os.environ if k.lower() in VARS)) or "无")
    if sys.platform == "darwin":
        for app in ("Claude", "Clash Verge"):
            found = any((d / (app + ".app")).is_dir() for d in (Path("/Applications"), HOME / "Applications"))
            print(app, "常用目录存在" if found else "常用目录未见")
    print("未验证外网或实际应用流量。不会自动修改已有应用、系统代理或订阅。")


def plan(kind, port, guard=False):
    need(kind != "desktop" or guard, "Desktop 试验入口仅支持 --guard。")
    old = active(kind)
    require_mode(old, guard)
    print(f"{kind}  {'更新并备份' if old else '新建'} ~/.safeclaude/{kind}/{START}")
    print("仅使用已授权的本地 HTTP 端口。部署、验证和每次启动前通过它检查", HOST[kind], "的 CONNECT 与 TLS。")
    if kind == "desktop":
        print("macOS 试验入口，会复用现有 Desktop 资料。部署及启动前核对签名。")
        print("代理参数可能未覆盖应用、Helper、更新与外部工具。要求强隔离时请保留原方案。")
    else:
        print("仅子进程及其继承者使用代理变量。" if kind == "code"
              else "首次启动创建独立浏览器资料目录。该浏览器的其他网页也可能使用此端口。")
    if guard:
        print("运行中守护 · 建立临时回环端口，仅接受指定域的 HTTPS 隧道。每 30 秒复查。")
        print("故障将中断经此入口的连接，需重启恢复。第三方登录和工具可能受限，不影响外部会话。")
    else:
        print("仅启动预检，运行中不复查。")
    print("失败不尝试直连。可用 rollback 还原入口。当前尚未写入或联网。")
    need(port_ok(port), "需指定一个已确认归属的端口。")
    check_app(kind, program(kind), signature=False)
    print("离线预检通过，待确认后执行 apply。")


def report(kind):
    print(f"# SafeClaude · {kind} · {platform.system()}\n")
    print(f"本机入口{inspect(kind)}。未读取历史会话或进行联网测试。\n")
    print(f"本版守护会话 · {live_summary(kind)}。此项不代表真实流量验收结果。\n")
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
        mac = " [5] Desktop（试验）" if sys.platform == "darwin" else ""
        choice = input("仅启动预检 [1] Claude Code [2] 独立网页\n加运行中守护 [3] Claude Code [4] 独立网页"+mac+"  ").strip()
        if not choice:
            return
        kind = {"1": "code", "2": "web", "3": "code", "4": "web"}.get(choice)
        if choice == "5" and sys.platform == "darwin":
            kind = "desktop"
        guard = choice in ("3","4","5")
        need(kind, "请选择当前系统支持的入口编号。")
        old = active(kind)
        require_mode(old, guard)
        issue = readiness(kind)
        need(not issue, issue)
        candidate = local_env_port()
        if candidate:
            print("检测到唯一的回环 HTTP 端口候选。只有已核实它的用途时才输入 env 选用。")
        if old:
            print("已有配置。更新会保留上版，当前会话请先保存并退出。")
        raw = input("已确认归属的本机 HTTP 端口号（不填密码或 URL）  ").strip()
        if not raw:
            return
        port = candidate if raw == "env" else (int(raw) if re.fullmatch("[0-9]{4,5}", raw) else None)
        need(port_ok(port), "请提供已确认的本机 HTTP 端口号，范围 1024–65535。")
        plan(kind, port, guard)
        print("只继续处理本次选择。代理可看到目标域名。已有入口会备份，应用不会自动启动。")
        if input("确认使用该授权端口验证 TLS 并部署？输入 yes 继续  ").strip() != "yes":
            print("已取消，未写入、未联网。")
            return
    except (EOFError, KeyboardInterrupt):
        print("已取消，未写入、未联网。")
        return
    print(apply(kind, port, guard))
    print("在独立终端打开", entry_path(kind), "。关闭应用后可用 rollback 撤回入口。")


def menu(install=None):
    print(f"SafeClaude {VERSION}  |  本机向导")
    print("可先查看状态或模拟断线，无需账号和代理。配置入口需已授权的本机 HTTP 代理。")
    audit = Path(__file__).with_name("audit_mac.py")
    offer_audit = sys.platform == "darwin" and audit.is_file() and not audit.is_symlink()
    while True:
        print("\n[1] 查看状态    [2] 模拟断线    [3] 配置入口")
        print("[4] 启动 Code   [5] 启动网页    [6] 撤回入口")
        if install:
            print("[7] 安装或升级 Claude Code 技能    [8] 安装或升级 Codex 技能")
        if offer_audit:
            print("[9] 只读检查 Mac 现有配置与连接线索（浏览器仅检查 BitBrowser 和 AdsPower）")
        gui = {}
        if sys.platform == "darwin":
            print("[D] 启动 Desktop 试验入口    [B] 后台启动 Desktop")
            gui.update({"d": "desktop", "b":"desktop"})
        if sys.platform in ("darwin", "linux"):
            print("[W] 后台启动守护网页")
            gui["w"] = "web"
        try:
            choice = input("选择编号或字母，回车退出  ").strip().lower()
            if choice in ("", "0"):
                return
            if choice == "1":
                status()
            elif choice == "2":
                asyncio.run(asyncio.wait_for(guard_test(), 10))
            elif choice == "3":
                setup()
            elif choice in ("4", "5") or choice in gui:
                kind = gui.get(choice, "code" if choice == "4" else "web")
                background = choice in ("b","w")
                cfg = active(kind)
                need(cfg, "尚无此入口，先选 3 完成配置。")
                need(not background or cfg.get("guard"), "后台只适用于守护模式。")
                issue = readiness(kind, cfg)
                need(not issue, issue)
                print(inspect(kind), "启动前经指定代理验证 CONNECT 和 TLS，应用随后会联网。")
                if kind == "desktop":
                    print("将打开现有 Claude.app 资料。代理覆盖未验收，请先保存并退出已有实例。")
                if background:
                    print("后台每轮间隔约 30 秒复查，故障会断开此入口。正常退出应用后自动结束，不设置自启。")
                elif cfg.get("guard"):
                    print("守护中每轮间隔约 30 秒，故障会断开本入口连接。请保留此终端，另开菜单选 1 查看状态。")
                if input("输入 yes 启动  ").strip() == "yes":
                    if background:
                        background_start(kind)
                    else:
                        start(kind)
            elif choice == "6":
                targets = {"1": "code", "2": "web"}
                if sys.platform == "darwin":
                    targets["3"] = "desktop"
                options = " ".join("["+n+"] "+LABEL[k] for n,k in targets.items())
                kind = targets.get(input("撤回哪个入口？"+options+"，回车取消  ").strip())
                if not kind:
                    continue
                cfg = active(kind)
                need(cfg, "尚无此入口，无需撤回。")
                print("撤回不会停止正在运行的会话。请先完全退出应用。")
                print("将恢复上版入口，保护模式可能改变。" if cfg["prev"] else "将停用首次部署的入口。")
                if input("保存工作并退出该会话后，输入 yes 撤回  ").strip() == "yes":
                    print(rollback(kind))
            elif install and choice in ("7","8"):
                target = "claude" if choice == "7" else "codex"
                print("仅在个人目录安装或升级", target, "技能。原版会归档，保留已部署的启动入口。")
                if input("输入 yes 确认  ").strip() == "yes":
                    install(target)
            elif offer_audit and choice == "9":
                read_reg(audit, 250000)
                result = subprocess.run([sys.executable, "-I", "-B", str(audit)], stdin=subprocess.DEVNULL,
                                        check=False, timeout=30)
                need(result.returncode == 0, "未完成 Mac 复核，未改动配置。")
            else:
                print("请选择列表中的编号。")
        except (KeyboardInterrupt, EOFError):
            return
        except Stop as exc:
            print("已停止 ·", exc)
        except (OSError, ValueError, KeyError, TypeError, RuntimeError, asyncio.TimeoutError,
                subprocess.TimeoutExpired):
            print("操作未完成。请核实应用、文件权限或配置，保留现有文件。")


def main():
    parser = Parser(description="SafeClaude · 默认仅在本机只读检查", allow_abbrev=False)
    commands = parser.add_subparsers(dest="op")
    for name, help_text in [("doctor", "只读检查"), ("setup", "本机交互向导"), ("plan", "离线预览"),
                            ("menu", "交互菜单"), ("status", "离线查看部署与当前守护会话"),
                            ("guard-test", "回环模拟守护故障与恢复，不联网或启动应用"),
                            ("apply", "验证并部署"), ("verify", "验证已部署的入口"),
                            ("start", "复核后启动"), ("report", "生成九项报告底稿"),
                            ("rollback", "撤回上次部署")]:
        sub = commands.add_parser(name, help=help_text, allow_abbrev=False)
        if name == "status":
            sub.add_argument("kind", choices=HOST, nargs="?")
        elif name not in ("doctor", "setup", "guard-test", "menu"):
            sub.add_argument("kind", choices=HOST)
        if name in ("plan", "apply"):
            sub.add_argument("--guard", action="store_true", help="开启会话守护，复查失败时阻断该入口")
            sub.add_argument("--port", required=True, help="本机 HTTP 端口号，或 env 表示已确认的唯一环境端口")
        if name == "start":
            modes = sub.add_mutually_exclusive_group()
            modes.add_argument("--background", action="store_true", help="在后台守护图形会话，应用退出后结束")
            modes.add_argument("--session-worker", action="store_true", help=argparse.SUPPRESS)
        if name in ("apply", "rollback"):
            sub.add_argument("--confirm", action="store_true", required=True)
    opt = parser.parse_args()
    if not opt.op or opt.op == "doctor":
        doctor()
    elif opt.op == "menu":
        menu()
    elif opt.op == "status":
        status(opt.kind)
    elif opt.op == "setup":
        setup()
    elif opt.op == "guard-test":
        asyncio.run(asyncio.wait_for(guard_test(), 10))
    elif opt.op in ("plan", "apply"):
        port = local_env_port() if opt.port == "env" else (
            int(opt.port) if re.fullmatch("[0-9]{4,5}", opt.port) else None)
        need(port_ok(port), "端口无效或候选不唯一。请在本机确认独立 HTTP 入口，勿粘贴完整配置。")
        if opt.op == "plan":
            plan(opt.kind, port, opt.guard)
        else:
            print(apply(opt.kind, port, opt.guard))
    elif opt.op == "verify":
        cfg = verify(opt.kind)
        mode = "运行中守护" if cfg.get("guard") else "仅启动预检"
        print(mode + " · 入口文件、CONNECT 与 TLS 通过，实际应用出口与运行中保护未测。")
    elif opt.op == "start":
        if opt.background:
            background_start(opt.kind)
        elif opt.session_worker:
            try:
                start(opt.kind, worker=True)
            except Stop as err:
                sys.stdout.buffer.write(("STOP "+str(err)+"\n").encode("utf-8"))
                sys.stdout.buffer.flush()
                raise SystemExit(1)
        else:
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
    except (OSError, ValueError, KeyError, TypeError, RuntimeError, asyncio.TimeoutError, EOFError):
        sys.exit("已停止 · 本机文件、权限或执行环境异常，请复核。未打印敏感路径。")
