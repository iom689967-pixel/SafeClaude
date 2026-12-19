# SafeClaude Skill 0.1.0 · 试用版

[回到首页](../README.md) · [查看 Skill](../skills/safeclaude/SKILL.md) · [查看本机脚本](../skills/safeclaude/scripts/safeclaude.py) · [下载源码](https://github.com/iom689967-pixel/SafeClaude/archive/refs/heads/main.zip)

假设你平时用一个网络，想给 Claude Code 或网页单独指定一个已批准的本地 HTTP 代理。这套工具会先检查电脑，预览改动，得到确认后测试端口，再创建独立的启动入口。以后从这个入口打开，每次都会重新检查。

**先看条件。** 需要 Python 3.9 或更新版本、可信的本机 HTTP CONNECT 代理端口、已安装的对应应用和正常的 Claude 使用资格。仅限[服务支持地区](https://www.anthropic.com/legal/supported-regions)及获授权的网络。工具不提供账号、额度、节点或 VPS，也不会修改你的全局代理、TUN、登录项或 Claude 配置。

| 想用的入口 | 已实现的部分 | 还需要什么 |
| --- | --- | --- |
| Claude Code 终端 | 检查常用配置冲突，为新进程设置 HTTP 和 HTTPS 代理 | 官方命令行程序、单独确认的端口。外部工具也可能继承变量 |
| Claude 网页版 | 用专用资料目录和单一代理启动 Chrome、Chromium 或 Edge | 已安装受支持浏览器。新资料需要本人登录，其他网页也可能使用该端口 |
| Mac 上的 Claude Desktop | 可为 Clash Verge Rev 测试副本生成进程规则 | 已有 Mihomo 环境，必须在实机核对。本版没有原生安装包或系统级断网保护 |

## 第一次使用

在目标电脑[下载项目](https://github.com/iom689967-pixel/SafeClaude/archive/refs/heads/main.zip)，解压，在包含 `install.py` 的目录打开终端。先看[安装器](../install.py)和[脚本](../skills/safeclaude/scripts/safeclaude.py)。以下命令适用于 macOS 和 Linux，Windows 可将 `python3` 换成 `py -3`。不用管理员权限。

### 方式一 · 让本机 AI 帮你配置

已经可以使用 Claude Code 时，执行一次安装。

```sh
python3 -I -B install.py
```

在本机 Claude Code 新会话中输入下面这句话。

```text
/safeclaude 先只读检查我的环境。我想让网页版和终端分别使用独立的端口，告诉我缺什么，暂时不要修改。
```

使用本机 Codex 时改用 `python3 -I -B install.py --target codex`，然后输入 `$safeclaude 检查本机 Claude 网络配置`。两种安装互相独立。云端工作区的检查结果只能说明云端环境。

安装器会把五个文件复制到个人目录 `~/.claude/skills/safeclaude` 或 `~/.agents/skills/safeclaude`。重复安装相同版本没有副作用。已有不同版本或手工修改时会停止，需先保留旧目录。加上 `--check` 只检查文件，加上 `--disable` 将相同版本移入个人归档，已部署的应用入口单独撤回。

### 方式二 · 还没法使用 Claude Code

无需先登录 AI，直接运行本地向导。

```sh
python3 -I -B skills/safeclaude/scripts/safeclaude.py setup
```

1. 选 1 配置终端，选 2 配置独立网页。两者都需要时，分两次操作。
2. 只输入已知用途的本机 HTTP 代理端口号。别输入节点地址、订阅、密码或 API 密钥。仅有普通日常端口时先停下，核实其用途。
3. 阅读预览。输入 `yes` 才会做网络检查，并在通过后写入。直接回车取消。向导不会自动启动应用。
4. 在独立终端或文件管理器中打开下表的入口。先关闭该专用浏览器的旧窗口。直接点原应用图标依然使用原设置。

| 入口 | macOS / Linux | Windows 原生程序 |
| --- | --- | --- |
| 终端 | `~/.safeclaude/code/start.command` | `%USERPROFILE%\.safeclaude\code\start.cmd` |
| 网页 | `~/.safeclaude/web/start.command` | `%USERPROFILE%\.safeclaude\web\start.cmd` |

Mac 访达按 ⇧⌘G，输入 `~/.safeclaude`。终端用户建议在要工作的项目目录执行启动命令。Code 使用启动时的当前目录，不从正在运行的 Code 会话嵌套启动。

## 它检查到哪一步

- **只读预检**会找应用、检查代理变量名和常用设置文件中是否有冲突。不读取登录资料，不扫描端口。遇到已有代理配置、自定义网关或无法解析的配置，先本地核实，保留原文件。找不到程序时请核对安装位置，Windows 的 Code 要求原生 `.exe`。
- **连接检查**只向指定的回环端口发 CONNECT，请代理连接 `api.anthropic.com:443`（Code）或 `claude.ai:443`（Web），然后执行证书及主机名验证。代理可见目标域名。检查不附带凭据，不发对话，也不调用 IP 查询服务。认证失败、超时或证书异常时停止，不尝试备用出口。不要关闭证书校验。
- **实际启动**会运行应用，应用会按其自身逻辑发出请求。工具不监控后续流量。若需核实路径，先对上目标进程和策略，再检查独立出口证据。TLS 通过不能证明已登录、能对话、最终出口正确，或中途断线一定阻断。浏览器内的组织策略、扩展、系统服务、DNS、UDP 和外部工具可能有各自的行为。
- **没有独立端口**且已有自管的 Clash Verge Rev 环境时，可查看[实验扩展和恢复步骤](../skills/safeclaude/references/checks.md)。只使用可还原的副本。该扩展不会被安装器应用。配置中如有组织限制，保留现行规则并联系管理员。

## 验证与撤回

以下以终端为例，网页版把 code 换成 web。验证会进行网络检查。报告命令只生成九项空白底稿，观察结果按[验收说明](checks.md)补充。撤回前先保存工作并退出目标会话。

```sh
python3 -I -B skills/safeclaude/scripts/safeclaude.py verify code
python3 -I -B skills/safeclaude/scripts/safeclaude.py report code
python3 -I -B skills/safeclaude/scripts/safeclaude.py rollback code --confirm
```

第一次撤回停用入口，后续更新可逐次恢复到上一个版本。应用和浏览器资料不会被删除。更新中出现一般写入或校验错误会尝试自动恢复。异常掉电或强制中断后若看到更新锁，请停止使用该入口，检查 `~/.safeclaude` 中的归档后再恢复。归档、配置与浏览器资料可能含本机路径和敏感数据，请勿上传。

## 验证范围

在 Linux 临时用户目录，用本地模拟代理、一次性证书和替身应用验证。测试覆盖安装和停用、授权取消、端口拒绝、证书不可信、两入口隔离、配置冲突、异常回滚和报告脱敏。JavaScript 测试检查生成的规则和冲突拒绝。未在真实 Mac、Windows、Claude Code 会话或 Mihomo 引擎上验收，未发出真实 Claude 请求。

开发者可在 Linux 上用 Python 3.9+、OpenSSL 3 和 Node.js 18+ 运行。

```sh
python3 -B -m unittest discover -s tests -p '*_test.py' -v
node tests/verge_test.cjs
```

参考 [Claude Code Skills](https://code.claude.com/docs/en/skills)、[代理配置](https://code.claude.com/docs/en/network-config)、[Codex 本机目录](https://learn.chatgpt.com/docs/build-skills)、[Chromium 代理参数](https://www.chromium.org/developers/design-documents/network-settings/)、[Clash Verge Rev 脚本](https://www.clashverge.dev/guide/script.html) 和 [Mihomo 入站规则](https://wiki.metacubex.one/en/config/inbound/listeners/)。
