#!/usr/bin/env python3
"""Read-only local macOS inventory. Output is formed from a closed vocabulary.
No API, network probe, log collection, shell evaluation, process arguments or files written.
"""
from collections.abc import Mapping
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
from urllib.parse import urlsplit

MISSING = "未见"
UNKNOWN = "未确认"
KEYS = ("https_proxy", "HTTPS_PROXY", "http_proxy", "HTTP_PROXY")
PROCS = ("claude", "Claude", "BitBrowser", "AdsPower", "verge-mihomo", "mihomo", "xray", "Xray")
ROWS = ("终端", "桌面主进程", "桌面 Helper", "独立浏览器进程")
BRIDGES = ("Xray", "Mihomo")
MASK = {"user": "用户配置", "project": "项目配置", "managed": "受管文件"}


def bounded(path, limit=1048576):
    """Skip non-regular files, links, unexpected ownership and oversized inputs."""
    try:
        st = path.lstat()
        if not stat.S_ISREG(st.st_mode) or st.st_size > limit or st.st_uid not in (0, os.getuid()):
            return None
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as stream:
            now = os.fstat(stream.fileno())
            if not os.path.samestat(st, now):
                return None
            data = stream.read(limit + 1)
            return data.decode("utf-8-sig") if len(data) <= limit else None
    except FileNotFoundError:
        return ""
    except (OSError, UnicodeError):
        return None


def family(name):
    if name == "claude":
        return ROWS[0]
    if name == "Claude":
        return ROWS[1]
    if name.startswith("Claude Helper"):
        return ROWS[2]
    if name.startswith(("BitBrowser", "AdsPower")):
        return ROWS[3]
    if name.lower().startswith("xray"):
        return BRIDGES[0]
    if name.lower().startswith(("verge-mihomo", "mihomo")):
        return BRIDGES[1]
    return None


class Listeners(dict):
    """Record service hints separately from socket ownership. No identifiers in the report."""
    def __init__(self):
        super().__init__()
        self.groups = {}
        self.links = {}


def socket_map(raw, services=None):
    """Keep only loopback port associations and app categories, discard all remote details."""
    listeners, pairs, active = Listeners(), {}, set()
    bound, connections = set(), []
    pid, owner, addr = "", None, ""
    endpoint = r"(127[.]0[.]0[.]1|\[::1\]|\*):(\d+)"
    for line in raw.splitlines():
        if line.startswith("p"):
            pid, owner, addr = line[1:], None, ""
        elif line.startswith("c"):
            owner = family(line[1:])
            addr = ""
        elif line.startswith("f"):
            addr = ""
        elif line.startswith("n"):
            addr = line[1:]
        elif owner and line.startswith("TST="):
            if line == "TST=LISTEN":
                match = re.fullmatch(endpoint, addr)
                if match:
                    pair = match[1], int(match[2])
                    bound.add((pid, pair))
                    if owner in BRIDGES:
                        listeners.setdefault(pair, set()).add(owner)
                        if services and pid in services:
                            listeners.groups.setdefault(services[pid], set()).add(pair)
            if line == "TST=ESTABLISHED" and owner in ROWS + BRIDGES:
                active.add(owner)
                link = re.fullmatch(endpoint + "->" + endpoint, addr)
                if link and "*" not in (link[1], link[3]):
                    connections.append((pid, owner, (link[1], int(link[2])), (link[3], int(link[4]))))
            addr = ""
    # lsof shows both ends of loopback TCP, including replies to ephemeral client ports.
    # Apply the same-PID check only after parsing all LISTEN records, regardless of order.
    for pid, owner, src, dest in connections:
        if (pid, src) in bound or (pid, ("*", src[1])) in bound:
            continue
        if owner in BRIDGES and dest not in listeners:
            continue
        pairs.setdefault(owner, set()).add(dest)
        if owner in BRIDGES:
            group = (services or {}).get(pid, "未归属")
            listeners.links.setdefault(owner, {}).setdefault(group, set()).add(dest)
    return listeners, pairs, active


def observe(cmd):
    try:
        run = subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                             stderr=subprocess.DEVNULL, timeout=6, check=False,
                             env={"PATH": "/usr/bin:/bin:/usr/sbin:/sbin", "LC_ALL": "C"})
        if (run.returncode == 0 or (cmd[0] == "/usr/sbin/lsof" and run.returncode == 1)) \
                and run.stdout and len(run.stdout) <= 3000000:
            return run.stdout.decode("utf-8", "replace")
    except (OSError, subprocess.TimeoutExpired):
        pass
    return ""


def service_roles(jobs, processes):
    """Classify only matching user jobs, including helpers started by a shell wrapper."""
    roles = {}
    for line in jobs.splitlines():
        row = line.split(None, 2)
        if len(row) != 3 or not row[0].isdigit() or "claude" not in row[2].lower():
            continue
        for marker, name in (("desktop", "桌面"), ("bridge", "桥接"), ("browser", "浏览器")):
            if marker in row[2].lower():
                roles[row[0]] = name
                break
    parents = {}
    for line in processes.splitlines():
        row = line.split()
        if len(row) == 2 and all(part.isdigit() for part in row):
            parents[row[0]] = row[1]
    result = roles.copy()
    for pid in parents:
        cur = pid
        for _ in range(6):
            if cur in roles:
                result[pid] = roles[cur]
                break
            cur = parents.get(cur)
            if not cur:
                break
    return result


def mac_sockets():
    cmd = ["/usr/sbin/lsof", "-nP", "+c", "0", "-a"]
    for name in PROCS:
        cmd += ["-c", name]
    cmd += ["-iTCP", "-FpcnT"]
    raw = observe(cmd)
    if not raw:
        return None
    jobs = observe(["/bin/launchctl", "list"])
    parents = observe(["/bin/ps", "-axo", "pid=,ppid="]) if jobs else ""
    return socket_map(raw, service_roles(jobs, parents))


def env_signals(env):
    if not isinstance(env, Mapping):
        return None
    vals = [env[k] for k in KEYS if k in env]
    endpoints, alerts = set(), set()
    for val in vals:
        try:
            parsed = urlsplit(val) if isinstance(val, str) else None
            if not parsed or parsed.scheme not in ("http", "https") or not parsed.port:
                alerts.add("代理格式待核对")
            elif parsed.hostname in ("127.0.0.1", "::1", "localhost"):
                host = {"::1": "[::1]"}.get(parsed.hostname, parsed.hostname)
                endpoints.add((host, parsed.port))
            else:
                alerts.add("存在非回环代理")
        except (ValueError, UnicodeError):
            alerts.add("代理格式待核对")
    if len(set(v for v in vals if isinstance(v, str))) > 1:
        alerts.add("同层代理设置不一致")
    if any(k in env for k in ("all_proxy", "ALL_PROXY")):
        alerts.add("其他工具可能读取 ALL_PROXY")
    for k in ("NO_PROXY", "no_proxy"):
        if k in env:
            things = {v.strip().lower() for v in str(env[k]).split(",")}
            if "*" in things:
                alerts.add("存在全局代理例外")
            if any(re.search(r"claude|anthropic", item) for item in things):
                alerts.add("代理例外含 Claude 或 Anthropic 字样，需核对实际匹配范围")
            elif things.difference({"", "*", "127.0.0.1", "::1", "[::1]", "localhost", ".local"}):
                alerts.add("存在额外代理例外")
    if any(k in env for k in ("ANTHROPIC_BASE_URL", "CLAUDE_CODE_PROXY_URL",
                              "CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_VERTEX",
                              "CLAUDE_CODE_USE_FOUNDRY", "CLAUDE_CODE_USE_MANTLE")):
        alerts.add("存在自定义网关或提供方设置")
    if str(env.get("NODE_TLS_REJECT_UNAUTHORIZED")) == "0":
        alerts.add("发现关闭 TLS 校验的设置")
    return endpoints, alerts


def config_signals(home, cwd, env, managed):
    yield "当前执行环境", env_signals(env)
    root = home / ".claude"
    if env.get("CLAUDE_CONFIG_DIR"):
        alt = Path(env["CLAUDE_CONFIG_DIR"])
        if not alt.is_absolute() or not alt.is_relative_to(home) or ".." in alt.parts:
            yield MASK["user"], None
            root = None
        else:
            root = alt
    locations = []
    if root:
        locations += [(MASK["user"], root / n) for n in ("settings.json", "settings.local.json")]
    for folder in (cwd, *cwd.parents):
        if folder == home or folder == Path("/"):
            break
        locations += [(MASK["project"], folder / ".claude" / n)
                      for n in ("settings.json", "settings.local.json")]
    locations.append((MASK["managed"], managed / "managed-settings.json"))
    drop = managed / "managed-settings.d"
    if drop.is_dir() and not drop.is_symlink():
        locations.extend((MASK["managed"], p) for p in sorted(drop.glob("*.json"))[:32])
    for title, path in locations:
        if any(p.is_symlink() for p in path.parents if p != home and p.is_relative_to(home)):
            yield title, None
            continue
        raw = bounded(path)
        if raw == "" and not path.exists():
            continue
        try:
            yield title, env_signals(json.loads(raw).get("env", {}))
        except (ValueError, TypeError, AttributeError, RecursionError):
            yield title, None


def static_hints(home, binary):
    hints = set()
    for path in [home / ".zshrc", home / ".zprofile", home / ".bash_profile", home / ".bashrc"]:
        raw = bounded(path)
        if not raw:
            continue
        body = "\n".join(s for s in raw.splitlines() if not s.lstrip().startswith("#"))
        if re.search(r"(?im)^\s*(?:export\s+)?(?:https?|all|no)_proxy\s*=", body):
            hints.add("启动文件中有代理赋值")
        if re.search(r"(?im)^\s*(?:alias\s+claude\s*=|(?:function\s+)?claude\s*\()", body):
            hints.add("有自定义终端入口")
        if re.search(r"(?i)claude[^\n]{0,70}(?:guard|watch|check|repair)", body):
            hints.add("启动文件含守护相关字样")
    if binary:
        path = Path(binary)
        if (path.is_absolute() and path.is_relative_to(home) and ".." not in path.parts
                and not any(p.is_symlink() for p in path.parents if p.is_relative_to(home))):
            raw = bounded(path, 262144)
            if raw and raw.startswith("#!"):
                hints.add("终端入口是脚本")
                raw = "\n".join(s for s in raw.splitlines() if not s.lstrip().startswith("#"))
                if re.search(r"(?im)^.*guard\b[^\n]{0,64}\bcheck\b", raw):
                    hints.add("有启动前守护检查线索")
                if re.search(r"(?i)\b(lsof|pgrep|nc|is_listening|proxy_up)\b", raw):
                    hints.add("有进程或端口检查线索")
                if re.search(r"(?i)(expected_ip|locked_ip|check_exit|check_egress|verify_exit|check_ip|exit_ip)", raw):
                    hints.add("有出口核对线索")
                if re.search(r"(?i)\b(while|watch|watchdog|monitor|sleep)\b", raw):
                    hints.add("有持续复查线索")
                if "--settings" in raw:
                    hints.add("有会话配置参数")
    agents = home / "Library/LaunchAgents"
    try:
        if agents.is_dir() and not agents.is_symlink():
            for path in agents.glob("*.plist"):
                if re.search("claude|xray|mihomo", path.name, re.I):
                    hints.add("有相关登录项文件")
                if re.search("claude.*guard|guard.*claude", path.name, re.I):
                    hints.add("有 Claude 守护登录项文件")
    except OSError:
        hints.add("登录项无法读取")
    return sorted(hints)


def verge_signals(home):
    # Read the generated YAML's simple fields only. Never load custom YAML tags or run scripts.
    base = home / "Library/Application Support"
    for folder in ("io.github.clash-verge-rev.clash-verge-rev", "io.github.clash-verge-rev"):
        root = base / folder
        if root.is_symlink() or base.is_symlink():
            continue
        text = bounded(root / "clash-verge.yaml", 6 * 1024 * 1024)
        if not text:
            continue
        flags = set()
        mode = re.search(r"(?im)^mode:\s*(rule|global|direct)\s*$", text)
        if mode:
            flags.add({"rule": "规则模式", "global": "全局模式", "direct": "直连模式"}[mode[1].lower()])
        tun = re.search(r"(?im)^tun:[ \t]*\n((?:[ \t][^\n]*(?:\n|$))+)", text)
        if tun:
            enabled = re.search(r"(?im)^[ \t]+enable:[ \t]*(true|false)[ \t]*$", tun[1])
            if enabled:
                flags.add("TUN 声明开启" if enabled[1].lower() == "true" else "TUN 声明关闭")
        for line in text.splitlines():
            if re.match(r"^\s*-\s*", line) and re.search("PROCESS-(PATH|NAME)", line, re.I):
                if re.search("Claude", line, re.I):
                    flags.add("存在 Claude 进程规则文本")
                if re.search("Claude Helper", line, re.I):
                    flags.add("存在 Helper 规则文本")
        return sorted(flags) or [UNKNOWN]
    return [UNKNOWN]


def build(home, cwd, env, managed, binary, sockets):
    lines = ["# SafeClaude · Mac 只读快照", "", "## 终端配置来源", ""]
    names, all_ports, warnings = {}, set(), set()
    listeners, pairs, active = sockets or ({}, {}, set())

    def label(pair):
        if pair not in names:
            names[pair] = "入口 " + str(len(names) + 1)
        roles = listeners.get(pair, set())
        return names[pair] + ("（" + " / ".join(sorted(roles)) + " 监听）" if roles else "（监听者未确认）")

    for title, signals in config_signals(home, cwd, env, managed):
        if signals is None:
            warnings.add("有配置未能读取或解析")
            lines.append("- " + title + " · " + UNKNOWN)
            continue
        ports, alerts = signals
        all_ports |= ports
        warnings |= alerts
        lines.append("- " + title + " · " + ("、".join([label(p) for p in sorted(ports)] + sorted(alerts))
                                                   or "未见回环代理配置"))
    if len(all_ports) > 1:
        warnings.add("发现多个本机地址或端口，核对优先级和用途")
    if any(a == "*" for a, _ in listeners):
        warnings.add("发现非回环限定的相关监听，需复核访问范围")
    lines.extend(["", "## 配置线索（不能证明已启用）", "",
                  "- 终端及登录项 · " + ("、".join(static_hints(home, binary)) or UNKNOWN),
                  "- Clash 生成文件 · " + "、".join(verge_signals(home))])
    # Number observed listeners before assigning identifiers for unknown sockets.
    for pair in sorted(listeners):
        if any(pair in values for values in pairs.values()):
            label(pair)
    if getattr(listeners, "groups", None):
        lines.extend(["", "## 登录项进程树与监听（名称仅提示用途）", ""])
        for group, ports in sorted(listeners.groups.items()):
            lines.append("- " + group + "相关服务 · " + "、".join(label(p) for p in sorted(ports)[:12]))
    lines.extend(["", "## 当前可见 TCP 连接", ""])
    if not sockets or not active:
        lines.append("- 未取得相关的已建立连接，保留未测。")
    for name in ROWS + BRIDGES:
        targets = pairs.get(name, set())
        links = getattr(listeners, "links", {}).get(name, {})
        if links and (listeners.groups or any(group != "未归属" for group in links)):
            for group, destinations in sorted(links.items()):
                scope = group + "相关服务" if group != "未归属" else "未归属服务"
                lines.append("- " + name + "（" + scope + "） · " +
                             "、".join(label(p) for p in sorted(destinations)[:12]))
        elif targets:
            lines.append("- " + name + " · " + "、".join(label(p) for p in sorted(targets)[:12]))
        elif name in active:
            lines.append("- " + name + " · 有连接，未据此确认本机路径")
    if pairs.get(ROWS[0]) and all_ports and not pairs[ROWS[0]].intersection(all_ports):
        warnings.add("终端进程连接与配置代号未对上，需区分其他本地工具或不同地址写法")
    lines.extend(["", "## 仍需核对", ""])
    lines.extend("- " + note for note in sorted(warnings))
    lines.extend(["- 代号仅在本次快照内有效。不同端口可能使用同一最终出口。",
                  "- 浏览器进程没有归属到特定网页。静态线索不能证明守护正在工作。",
                  "- 最终出口、账号可用性、运行中断网保护、UDP 和恢复均未测。"])
    return "\n".join(lines)


def main():
    if len(sys.argv) != 1 or sys.platform != "darwin" or sys.version_info < (3, 9):
        sys.exit("请在目标 Mac 用 Python 3.9+ 直接执行，不接受参数。未采集。")
    try:
        report = build(Path.home(), Path.cwd(), os.environ, Path("/Library/Application Support/ClaudeCode"),
                       shutil.which("claude"), mac_sockets())
        print(report)
    except (OSError, ValueError, RuntimeError, TypeError, OverflowError):
        sys.exit("只读快照未完成。请在本机检查权限与文件格式，无需发送原始配置。")


if __name__ == "__main__":
    main()
