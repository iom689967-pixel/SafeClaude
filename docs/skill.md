# SafeClaude Skill 0.4.0 · 试用版

[回到首页](../README.md) · [查看 Skill](../skills/safeclaude/SKILL.md) · [查看本机脚本](../skills/safeclaude/scripts/safeclaude.py) · [下载源码](https://github.com/iom689967-pixel/SafeClaude/archive/refs/heads/main.zip)

假设你平时用一个网络，想给 Claude Code 或网页单独指定一个已批准的本地 HTTP 代理。这套工具会先检查电脑，预览改动，得到确认后测试端口，再创建独立的启动入口。以后从这个入口打开，每次都会重新检查。

**先看条件。** 需要 Python 3.9 或更新版本、可信的本机 HTTP CONNECT 代理端口、已安装的对应应用和正常的 Claude 使用资格。仅限[服务支持地区](https://www.anthropic.com/legal/supported-regions)及获授权的网络。工具不提供账号、额度、节点或 VPS，也不会修改你的全局代理、TUN、登录项或 Claude 配置。

| 想用的入口 | 已实现的部分 | 还需要什么 |
| --- | --- | --- |
| Claude Code 终端 | 检查常用配置冲突，为新进程设置 HTTP 和 HTTPS 代理 | 官方命令行程序、单独确认的端口。外部工具也可能继承变量 |
| Claude 网页版 | 用专用资料目录和单一代理启动 Chrome、Chromium 或 Edge | 已安装受支持浏览器。新资料需要本人登录，其他网页也可能使用该端口 |
| Mac 上的 Claude Desktop | 可用试验启动入口、前后台会话守护和连接观察 | 需已安装的官方应用，尚待实机验收。不能证明全部流量都经过入口 |

## 已有配置的 Mac，先只读复核

解压后在项目根目录执行下面的命令。**无需安装、无需输入端口。** 仅限本人有权管理的 Mac，Python 3.9+。命令不联网、不切换配置、不启动应用，结果只显示在终端。

```sh
python3 -I -B skills/safeclaude/scripts/audit_mac.py
```

也可在已安装本版的本地 Claude Code 输入 `/safeclaude 只读提取现有 Mac 配置，不部署、不改动`。普通预检用 doctor。只读提取会多检查终端配置、启动器线索、登录项文件名、Clash 生成配置及相关进程的当前 TCP 连接。地址和端口只用临时代号表示。若从项目根目录运行，看到的是该目录上下文，别处的项目可能有不同设置。

- 分别看终端、桌面主进程、Helper 和独立浏览器。只有浏览器进程的记录无法归属到具体站点。
- 用[六项复核方法](../skills/safeclaude/references/existing.md)区分上游约束、备用路径、设置来源、启动检查、运行中复核及更新恢复。
- 遇到已有守护、端口或配置差异，先保留原环境。静态脚本线索不代表守护正在运行。启动器预检不能证明运行中阻断。工具不提取服务器参数，不验证账号状态。

## 菜单与离线状态

解压并查看源码后，macOS 可打开 `Start.command`，Windows 可打开 `Start.cmd`。Linux、macOS 也可以在项目目录执行 `python3 -I -B install.py --menu`，Windows 终端可用 `py -3 -I -B install.py --menu`。需要 Python 3.9+。请保留系统安全设置。打开菜单本身不会安装、发出外部请求或启动应用。

第一次建议选 1 看状态，再选 2 做本机演练。选 3 可配置独立入口，选 4 或 5 确认后启动 Code 或网页，选 6 可撤回。选 7 或 8 是安装或升级 AI 技能，分别对应 Claude Code 和 Codex。Mac 还可选 9 复核现有配置，无需重装。只想运行向导时无须先安装技能。回车退出菜单。

在已有部署上单独查看状态时，无需重新输入端口或访问 Claude。

```sh
python3 -I -B skills/safeclaude/scripts/safeclaude.py status
```

最后加 `code`、`web` 或 `desktop` 可只查一个入口。已配置表示启动文件存在。守护运行中表示本版会话持有锁且最近状态有效。已阻断时先保存工作，退出该会话，核对原代理后重新启动。普通模式、0.2.0 及更早的启动器和未从此工具启动的应用不会被算作活跃守护。详见[状态说明](../skills/safeclaude/references/checks.md#识别当前状态)。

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

安装器会把七个文件复制到个人目录 `~/.claude/skills/safeclaude` 或 `~/.agents/skills/safeclaude`。重复安装相同版本没有副作用。从未经修改的 0.1.0、0.2.0 或 0.3.0 升级时用 `python3 -I -B install.py --upgrade`，旧文件会归档。手工改动的目录会保留。升级不触碰任何已部署入口。要让旧启动器也显示会话状态，先保存并退出对应应用，再选 3 按原有端口和保护模式更新启动入口，核对预览后确认。仅为查看状态无需覆盖旧入口。加上 `--check` 只检查文件，加上 `--disable` 将相同版本移入个人归档，已部署的应用入口单独撤回。

### 方式二 · 还没法使用 Claude Code

无需先登录 AI，直接运行本地向导。

```sh
python3 -I -B skills/safeclaude/scripts/safeclaude.py setup
```

1. 仅做启动预检选 1（终端）或 2（独立网页）。加会话守护选 3（终端）或 4（独立网页）。要配置两种应用时，分两次操作。
2. 只输入已知用途的本机 HTTP 代理端口号。若提示有唯一候选，且你明确知道当前环境指定的就是那个入口，也可输入 `env`。别输入节点地址、订阅、密码或 API 密钥。仅有普通日常端口时先停下，核实其用途。
3. 阅读预览。输入 `yes` 才会做网络检查，并在通过后写入。直接回车取消。向导不会自动启动应用。
4. 在独立终端或文件管理器中打开下表的入口。先关闭该专用浏览器的旧窗口。直接点原应用图标依然使用原设置。

| 入口 | macOS / Linux | Windows 原生程序 |
| --- | --- | --- |
| 终端 | `~/.safeclaude/code/start.command` | `%USERPROFILE%\.safeclaude\code\start.cmd` |
| 网页 | `~/.safeclaude/web/start.command` | `%USERPROFILE%\.safeclaude\web\start.cmd` |

Mac 访达按 ⇧⌘G，输入 `~/.safeclaude`。终端用户建议在要工作的项目目录执行启动命令。Code 使用启动时的当前目录，不从正在运行的 Code 会话嵌套启动。

## Mac Desktop 试验入口

**尚未通过真实 Mac 的应用验收。** 已有正常运行的专用启动器时，请先用菜单 9 检查，保留原设置。该功能只适用于获授权的环境。需要系统级强制隔离的用户请勿依赖本入口。

1. 在 Mac 菜单选 **3 → 5**，选择已确认归属的本机 HTTP 代理。先看预览，输入 yes 才会部署。工具识别系统或个人 Applications 目录里的 Claude.app，核对签名和应用身份，验证入口后写入专用启动文件。
2. 保存工作，正常退出原有 Claude Desktop。**D** 在前台启动，**B** 在后台启动。两者都沿用应用现有资料。检测到旧实例、Helper 或无法确认状态时会拒绝重复启动。不会强退应用或改写系统代理。
3. 选 **1** 查看 SafeClaude 会话。D 前台运行会占用当前终端，另开菜单选 1 即可。其他启动器的线索请看选项 9，其中的浏览器识别限 BitBrowser 和 AdsPower。看到“曾观察到 Desktop 连入”表示本机采样发现启动的主进程或子进程曾连接该入口。“未确认”也可能是空闲或短连接。两者都不能证明公网出口和所有网络路径。
4. 后台守护确认启动后可关闭菜单终端。在应用中保存工作，按 **⌘Q** 完全退出，再选 **1** 确认会话消失。关闭窗口未必会退出应用。需要撤回配置时才选 **6 → 3**，这个操作不会停止仍在运行的会话。

守护网页在 macOS 或 Linux 可选 **W** 后台启动。后台按本次会话工作，不创建系统服务和登录项，不自动恢复被阻断的会话。交互式 Claude Code 保留前台使用。命令行也可用 `start desktop --background` 或 `start web --background`。请从[命令与撤回步骤](../skills/safeclaude/references/checks.md#桌面试验入口与后台模式)查看完整条件。

[Electron 代理参数说明](https://www.electronjs.org/docs/latest/api/command-line-switches#--proxy-serveraddressport)描述的是遵守该参数的 HTTP、HTTPS 和 WebSocket 请求。Claude Desktop 的扩展、更新、Cowork 和其他子进程可能独立联网。本项目无法确认每个版本对参数的支持。另见[官方 Mac 部署说明](https://support.claude.com/en/articles/12611117-deploy-claude-desktop-for-macos)和[Apple 签名核验说明](https://developer.apple.com/library/archive/technotes/tn2206/)。

## 会话守护

**首次使用建议先演练。** 下面的命令只使用本机临时端口和模拟数据，检查正常传输、故障时断开、拒绝新请求和重新建立入口。不修改现有配置，也不会发出外网请求。

```sh
python3 -I -B skills/safeclaude/scripts/safeclaude.py guard-test
```

如果要启用，用向导选 3 或 4。熟悉命令行的用户也可以先做离线预览。把示例端口替换为已确认用途的本机端口。

```sh
python3 -I -B skills/safeclaude/scripts/safeclaude.py plan code --port 18791 --guard
```

确认接受下一段列出的范围和影响后，才把 `plan` 换成 `apply` 并在末尾加 `--confirm`。同一入口已有守护时，不能用普通模式直接覆盖。前台守护时保留终端窗口。

- 入口只转发发往 claude.ai、anthropic.com、claude.com、claudeusercontent.com 及其子域的 TCP 443 隧道，目标以 CONNECT 请求为准。仅在可信单用户环境使用。网页会新建守护专用资料，可能需要重新登录。第三方登录、插件和联网工具可能受限。
- 启动前和运行中都检查 CONNECT 与 TLS。每轮结束约 30 秒后再次复查。上游建立隧道失败或检查失败，会关闭经过这个临时入口的现有连接，阻止新的转发。检测有延迟，已发出的数据无法撤回。
- 上游恢复后仍保持阻断。保存工作，退出该会话，核实原代理恢复后从专用入口重新打开。无须结束其他应用或变更系统代理。已有的出口核对或更严格的保护条件应保留。
- 限制仅作用于本入口。直接启动的程序、忽略代理的连接、其他服务和 UDP 不在覆盖范围内。守护不检测公网地址是否变化，也不能强制应用的所有请求使用代理。详见[范围和恢复](../skills/safeclaude/references/checks.md#会话守护)。

## 它检查到哪一步

- **只读预检**会找应用、检查代理变量名和常用设置文件中是否有冲突。不读取登录资料，不扫描端口。遇到已有代理配置、自定义网关或无法解析的配置，先本地核实，保留原文件。找不到程序时请核对安装位置，Windows 的 Code 要求原生 `.exe`。
- **连接检查**只向指定的回环端口发 CONNECT，请代理连接 `api.anthropic.com:443`（Code）或 `claude.ai:443`（Web），然后执行证书及主机名验证。代理可见目标域名。检查不附带凭据，不发对话，也不调用 IP 查询服务。认证失败、超时或证书异常时停止，不尝试备用出口。不要关闭证书校验。
- **实际启动**会运行应用，应用会按其自身逻辑发出请求。普通模式不做运行中复查。若需核实路径，先对上目标进程和策略，再检查独立出口证据。TLS 通过不能证明已登录、能对话、最终出口正确，或中途断线一定阻断。浏览器内的组织策略、扩展、系统服务、DNS、UDP 和外部工具可能有各自的行为。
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

在 Linux 临时用户目录，用合成的 Mac 设置、连接快照、本地模拟代理、一次性证书和替身应用验证。测试覆盖安装和停用、授权取消、端口拒绝、证书不可信、两入口隔离、配置冲突、异常回滚和报告脱敏。另有一次约 30 秒的演练，检查定时复核失败时旧连接关闭、新连接受阻、另一入口仍可用和重建恢复。JavaScript 测试检查生成的规则和冲突拒绝。菜单、升级、会话状态与守护在 Linux 隔离环境测试。后台网页用替身进程验证菜单退出、连接拒绝和退出清理。Mac 签名、进程树与套接字归属用模拟数据测试。尚未在真实 Mac、Windows、Claude 会话或 Mihomo 引擎上验收新版启动和守护。没有发出真实 Claude 请求。

开发者可在 Linux 上用 Python 3.9+、OpenSSL 3 和 Node.js 18+ 运行。

```sh
python3 -B -m unittest discover -s tests -p '*_test.py' -v
python3 -B tests/guard_cycle.py
node tests/verge_test.cjs
```

参考 [Claude Code Skills](https://code.claude.com/docs/en/skills)、[代理配置](https://code.claude.com/docs/en/network-config)、[Codex 本机目录](https://learn.chatgpt.com/docs/build-skills)、[Chromium 代理参数](https://www.chromium.org/developers/design-documents/network-settings/)、[Clash Verge Rev 脚本](https://www.clashverge.dev/guide/script.html) 和 [Mihomo 入站规则](https://wiki.metacubex.one/en/config/inbound/listeners/)。
