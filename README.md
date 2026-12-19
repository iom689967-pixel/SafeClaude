# SafeClaude

**A Practical Guide to Using Claude Safely**

Claude 安全使用实战指南｜网络隔离 · 独立出口 · 断网保护 · 环境检测

## 试用 SafeClaude Skill

**Mac 上已经配置好？** [只读核对现有环境](docs/skill.md#已有配置的-mac先只读复核)，无需安装或重新部署。查看终端、桌面和独立浏览器的配置线索，保留现有守护和日常网络。

给 Claude Code 和网页版分别建立启动入口。你提供已获授权的本机 HTTP 代理端口，工具负责预检、生成启动文件和回滚。日常系统代理保持原样。

**[下载安装与使用说明](docs/skill.md)** · [下载项目 ZIP](https://github.com/iom689967-pixel/SafeClaude/archive/refs/heads/main.zip) · [查看源码](skills/safeclaude/SKILL.md)

解压后在项目根目录执行 `python3 -I -B install.py`，然后在本机 Claude Code 新会话输入 `/safeclaude 检查环境`。还没法使用 Claude Code 时，直接运行下面的向导，确认前不会联网或修改配置。

```sh
python3 -I -B skills/safeclaude/scripts/safeclaude.py setup
```

需要 Python 3.9+。向导选 1、2 只做启动预检，选 3、4 增加[会话守护](docs/skill.md#会话守护)。守护每轮间隔约 30 秒，检查失败会断开经该入口的连接。它只管经过该入口的 TCP 隧道，不能保证系统全局断网或账号状态。

**想先看故障时会怎样？** 运行下面的命令即可在本机模拟拒绝、断开和恢复。不需要代理、账号或安装，不会启动应用。

```sh
python3 -I -B skills/safeclaude/scripts/safeclaude.py guard-test
```

## 切换 Clash 节点后，Claude 还走原来的出口吗？

我最早搜的是「Claude 防封」。折腾过独立浏览器、桌面端分流和终端代理之后，我更想把两个问题查清楚。**刚才那次请求是谁发的？专线断了，它有没有改走别的出口？**

项目还包括 12 章中文教程、一份可离线填写的九项验收表，以及我在不同环境中留下的测试记录。

[从第一章开始](guide/01-story.md) · [查看真实报告](examples/desktop.md) · [导出报告的离线表](tools/checklist.html) · [网络架构图](docs/routes.md) · [常见问题](guide/12-faq.md) · [MIT](LICENSE)

> **范围**　离线表只记录你观察到的结果，不会联网检测、修改配置或拦截流量。Mac 客户端还在原型阶段。本项目与 Anthropic 无隶属关系，不预测封号概率。请在[受支持](https://www.anthropic.com/legal/supported-regions)且获授权的环境中使用。

## 换了四个日常节点，我只勾了两项通过

我想在 Mac 上随时切换日常网络，同时让 Desktop 和 Claude Code 各走指定出口。一次部署里，专线探针始终返回同一个地址。可那轮测试有个决定性的细节，**Claude Desktop 全程没开。**

| 我想确认的事 | 这次实际看到什么 | 复盘结果 |
| --- | --- | --- |
| 日常切换会影响专线吗？ | 依次选择四个日常节点，日常出口发生变化，专线探针始终走 A | ✅ 探针对照通过 |
| 专线不可用时能拦住启动吗？ | 分别停止 Clash、关闭 TUN、模拟上游异常，指定入口都拒绝启动 | ✅ 受控入口通过 |
| Desktop 自己也走 A 吗？ | 没有来自桌面端的请求 | ⬜ 未测 |
| 运行中断线后，新请求会不会回退？ | 没有运行中的应用流量 | ⬜ 未测 |
| 旧连接还能传多久？ | 没有可跟踪的存量连接 | ⬜ 未测 |

按[完整九项表](examples/desktop.md)复盘，**2 项通过，7 项未测**。下一步很明确，先找到一条能归属到 Desktop 的连接，再做同样的对照。

## 选你在用的入口

| 场景 | 建议先读 |
| --- | --- |
| 网页端打不开，想确认独立浏览器是否生效 | [启动前能拦住，已经打开的页面呢？](guide/05-web.md) |
| 在 Mac 上切 Clash，希望 Desktop 不受影响 | [主进程、Helper 和生效规则怎么查](guide/06-desktop.md) |
| 终端能用，IDE 或 Desktop 里的 Code 表现不同 | [只看变量是否存在，不输出代理地址](guide/07-code.md) |
| 想知道故障后能不能继续传数据 | [停续租后，为什么又收到了 4.932 秒的数据？](guide/08-failure.md) |
| 已经有 VPS，正在考虑加备用通道 | [切换了线路，最终出口也换了吗？](guide/09-backup.md) |

## 第一次使用离线验收表

1. 在 GitHub 首页选择 **Code → Download ZIP**。解压后，用浏览器打开 `tools/checklist.html`。GitHub 上点击 HTML 文件看到的是源码。也可以复制[空白 Markdown 表](examples/blank.md)。
2. 点击「查看示例」，先看上面那次 Mac 的结果。然后选自己的入口，按[判定细则](docs/checks.md)填写。只用 A、B 等代号，不写真实地址。
3. 先观察正常请求和日常切换。如果无法确认发起进程，保留「未测」。故障演练只在无账号、可复原的测试环境做。
4. 刷新或关闭前，分别导出每个入口的 Markdown 报告。备注也会一起导出，分享前请逐行检查。

[看一个新连接通过、旧连接失败的教学案例](examples/fault.md) · [让 AI 只读复核脱敏报告](docs/review.md)

## 完整教程

| 章节 | 读完能回答什么 |
| --- | --- |
| 01 · [我的实践过程](guide/01-story.md) | 为什么一次漂亮的 IP 对照还不足以下结论？ |
| 02 · [地址变化与常见误区](guide/02-evidence.md) | 城市变了，线路也一定变了吗？ |
| 03 · [VPS、ISP、TUN 与出口](guide/03-basics.md) | 每个组件在路径上做什么？ |
| 04 · [架构与成本](guide/04-cost.md) | 什么情况值得增加中转，流量费怎么算？ |
| 05 · [网页端](guide/05-web.md) | 如何让故障真正发生在受测浏览器的路径上？ |
| 06 · [Claude Desktop](guide/06-desktop.md) | 如何区分配置、命中策略和最终出口？ |
| 07 · [Claude Code](guide/07-code.md) | 终端、IDE 和外部工具应该分别看什么？ |
| 08 · [Fail-Closed](guide/08-failure.md) | 故障发生、最后交付和进程退出有什么差别？ |
| 09 · [主备切换](guide/09-backup.md) | 两条通道会不会共享同一故障点？ |
| 10 · [九项验收](guide/10-audit.md) | 只有超时，能不能判通过？ |
| 11 · [Mac 客户端开发记录](guide/11-macos.md) | 原型离可用版本还有多远？ |
| 12 · [十二个常见问题](guide/12-faq.md) | 哪些结论可以沿用，哪些情况需要复测？ |

## 我还在查什么

我在另一次 Linux 模拟实验里，停止给网络许可续期。r8 记录里，最后一笔新数据交付最长出现在停续租后 **4.932 秒**，独立确认转发进程消失最长用了 **9.057 秒**。这两项不是同一个事件，也都不能拿来推算 Mac 的断流时间。详见[四份现场与实验记录](docs/cases.md)。

下一轮最希望补齐的是同一次测试中日常出口、应用本身的新连接和旧连接的完整记录。欢迎提交[脱敏案例或文档纠错](CONTRIBUTING.md)。

## 许可与隐私

本仓库原创教程和离线工具按 [MIT](LICENSE) 发布。没有提供客户配置、服务器订阅、账号数据或可安装的原生客户端。参与讨论前请阅读[隐私说明](SECURITY.md)。
