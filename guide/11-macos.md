# 11　从守护脚本到 Mac 原型，进度到哪里了？

仓库现有[本地部署 Skill](../docs/skill.md) 和离线验收表。原生 Mac 客户端仍在探索。本章记录开发探索，不能当作客户端安装说明。

## 两条线要分开看

| 方向 | 有哪些记录 | 还有什么没有证明 |
| --- | --- | --- |
| 基于现有代理客户端的分流和守护 | 一次 Mac 样本完成专线探针对照、异常时受控启动拒绝、守护恢复 | Desktop 运行中的流量、重启、跨网络和所有协议的行为 |
| SafeClaude 原生原型 | 历史记录到 ARM64 Debug 构建及临时签名 | 正式安装、系统扩展可用、进程接管和故障期的行为 |

前者是已有组件配合脚本，后者探索系统提供的网络扩展能力。把脚本的实测结果填进原生程序的功能表，会让读者误以为下载后就能获得同样的保护。

## 我为什么还想做原生版本

一个受控启动器可以在启动前做判断。但从 Dock 直接打开、登录恢复、后台 Helper 或守护进程重启，都是不同的执行路径。我想先回答一个更小的问题：在目标应用和普通浏览器同时运行时，能否准确识别并约束前者，且后者不受影响？

[Apple Network Extension](https://developer.apple.com/documentation/networkextension/) 提供多种网络能力。需要结合具体扩展类型、签名、授权和实际加载状态逐项验证。详见[项目配置说明](https://developer.apple.com/documentation/xcode/configuring-network-extensions/)。

## 计划怎样验收客户端

1. **能复现构建**　固定上游版本，列清修改内容和依赖，复核所需权限。
2. **能确认生效**　在测试机核对实际加载状态，分别观察主程序、Helper 和无关浏览器。
3. **能解释失败**　记录专线不可用、扩展未就绪、休眠恢复和更新后的行为。
4. **能安全撤回**　移除测试策略后，确认系统路由、已有代理、日常应用恢复原状。

早期原型曾参考 [ProxyBridge](https://github.com/InterceptSuite/ProxyBridge)。当前仓库不包含其源码、二进制或签名材料。若后续分发衍生代码，将单独核对并保留[上游许可](https://github.com/InterceptSuite/ProxyBridge/blob/master/LICENSE)和署名。

---

[← 第 10 章](10-audit.md) · [教程目录](../README.md) · [第 12 章 →](12-faq.md)
