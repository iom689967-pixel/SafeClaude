---
name: safeclaude
description: "SafeClaude 本地网络部署与验收。用户想复现 Claude 使用环境、把 Claude Code 或网页与日常代理分开、检查本地 HTTP 代理冲突、生成 Clash Verge Rev 测试配置、验证启动拦截或撤回 SafeClaude 配置时使用。适用于 macOS、Linux 及原生 Windows 的本地会话。"
---

# SafeClaude

先检查再部署。以目标电脑上的实际结果为准。仅用于获授权并受支持的环境。不得规避地区、账号或组织限制，不预测封号，不收集登录凭据。不要调用模型或代发消息。

## 先选执行位置

- 必须在用户要配置的那台电脑执行。云端沙盒不能验收个人 Mac。只能访问云端时，说明限制，提供下载目录中的本地向导命令 `python3 -I -B skills/safeclaude/scripts/safeclaude.py setup`，或按用户已授权的方式在目标机执行。不要把云端用户目录当成本机。
- 脚本路径是本文件所在目录的 [scripts/safeclaude.py](scripts/safeclaude.py)。在 Claude Code 可用 `${CLAUDE_SKILL_DIR}`。在其他宿主用实际资源目录的绝对路径。调用时路径加引号，不把用户输入当 shell 命令。以下用 SC 代指 `python3 -I -B "脚本绝对路径"`，Windows 用 `py -3 -I -B`。需 Python 3.9+，仅用标准库，不用管理员权限。
- 先执行 `SC doctor`。只读、离线、不回显地址。若只问检查、原理或可行性，到相应范围就停。用户未指定目标且无法推断时，一次问清用终端、网页版或 Desktop，以及已有的可信本机 HTTP 端口。禁止扫描端口、读取密码或输出原始配置。

## 按目标执行

1. 终端选 `code`，独立 Chrome、Chromium 或 Edge 选 `web`。二者分别处理。Desktop、缺专用入口、需要复核九项结果时先读 [验收与可选配置](references/checks.md)。Desktop 仅提供 macOS 试验规则，无原生客户端。没有可用入口时先报告缺口，不擅自使用日常代理。
2. 用 `SC plan code --port 18791` 预览。将示例入口和端口替换为已确认的值，只接受 1024–65535 的本机端口。已确认环境里的唯一 HTTP 代理正是指定入口时可用 `--port env`。不得仅据候选存在自动选用。不要在聊天中索取 URL、密码或令牌。
3. 说明将新建或替换的入口、应用范围和网络动作。每次 apply、verify、start 只经指定回环端口向 code 的 api.anthropic.com 或 web 的 claude.ai 做 CONNECT 和 TLS 检查。代理能看到目标域名。启动后应用会正常联网。Code 的子进程可能继承变量，Web 会创建单独浏览器资料。尊重受管网络策略。只有用户明确授权这些改动后才执行 `SC apply code --port 18791 --confirm`。只改 `~/.safeclaude/`，不改全局网络或 Claude 原配置。
4. apply 成功已做连接预检和落盘校验。需要复核已有入口时执行 `SC verify code`。失败时停止并解释错误，不关闭证书验证、不切直连、不私自重配。只在用户明确要求启动时执行 `SC start code` 或 `SC start web`。不要从正在运行的 Claude Code 嵌套开启交互式 Code。给出独立终端的启动入口，macOS/Linux 为 `~/.safeclaude/code/start.command`，Windows 为 `%USERPROFILE%\.safeclaude\code\start.cmd`。网页用 web 替代 code。直接打开原应用不经过这些检查。
5. 需要撤销且获授权时先让用户保存工作并正常退出目标会话，再执行 `SC rollback code --confirm`。首次部署回退会停用入口，多次部署回退一版。保留归档与浏览器资料，不清空用户数据。已运行的进程不会随之退出。若安装后验收不通过，恢复本次真实改动，幂等无改动时不要回退旧版。
6. 需要记录时执行 `SC report code`，按验收说明补齐证据。用中文报告做了什么、实际验证了什么、还缺什么、如何启动和撤回。绝不把 TLS 成功写成已登录、已验证最终出口或运行中强制断网。
