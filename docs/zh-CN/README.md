# OwlMail 文档

OwlMail 是面向开发者、CI 和 AI Agent 的自托管邮件测试与投递验证平台。

## 📸 预览

![OwlMail 预览](../../.github/assets/preview.png)

## 🎥 演示视频

![演示视频](../../.github/assets/realtime.gif)

## 🌍 Languages / 语言 / Sprachen / Langues / Lingue / 言語 / 언어

- [English](../README.md#english) | [简体中文](../README.md#简体中文) | [Deutsch](../README.md#deutsch) | [Français](../README.md#français) | [Italiano](../README.md#italiano) | [日本語](../README.md#日本語) | [한국어](../README.md#한국어)

---

## 📚 文档结构

### 主要文档

- **[配置参考](./Configuration-Reference.md)**
  - 完整参数、默认值、环境变量别名与优先级。

- **[投递等待与测试运行](./Delivery-Waits-and-Test-Runs.md)**
  - 触发邮件前获取 cursor，按测试运行与收件人精确等待，并只清理该次测试的数据。
    0.17.1 已包含这些能力。
- **[邮件断言与投递状态（English）](../en/Email-Verification-UI.md)**
  - 在邮箱中验证内容、查看失败投递并手动重试。0.17.1 已包含这些能力。
- **[可复现投递故障（English）](../en/Fault-Injection.md)**与
  **[离线配置和恢复诊断（English）](../en/Configuration-Doctor.md)**
  - 本地 HTTP/SMTP 故障接收器，以及只读的启动配置、持久 Relay 恢复检查。
- **[浏览器与容器回归检查（English）](../en/Browser-Regression-Testing.md)**
  - 运行真实浏览器测试并验证镜像中健康检查的行为。

- **[集成测试](./Integration-Testing.md)**
  - 确定性 SMTP 捕获、REST 断言、并行隔离与故障定位。
  - **可运行示例**：[JavaScript、Go、Python 与 Compose](../../examples/testing/README.zh-CN.md)
  - **其他语言**：[English](../en/Integration-Testing.md)

- **[CI 快速入门](./CI-Quickstart.md)**
  - 一次性 Sidecar 生命周期、Readiness、日志制品、超时与 Digest 固定。
  - **其他语言**：[English](../en/CI-Quickstart.md)

- **[AI Agent 测试](./AI-Agent-Testing.md)**与 **[MCP 参考](./MCP-Reference.md)**
  - Streamable HTTP 和 stdio 接入、工具限制，以及先取游标再触发发信和等待投递的流程。
  - **其他语言**：[AI Agent Testing](../en/AI-Agent-Testing.md) | [MCP Reference](../en/MCP-Reference.md)

- **[测试配方](./Testing-Recipes.md)**
  - 注册、密码重置、附件、MIME Source、负向投递、恢复、Webhook 与 Relay 配方。
  - **其他语言**：[English](../en/Testing-Recipes.md)

- **[架构](./Architecture.md)**与 **[安全模型](./Security-Model.md)**
  - 组件职责、数据流、单实例边界、信任模型与部署清单。
  - **其他语言**：[Architecture](../en/Architecture.md) | [Security Model](../en/Security-Model.md)

- **[API 参考](./API-Reference.md)**
  - 完整路由清单、请求与响应约定、鉴权、原生 WebSocket 事件、curl 示例，以及
    当前 MailDev 迁移边界。
  - **机器可读合约**：[OpenAPI 3.1 JSON](../../openapi/openapi.json) | [YAML](../../openapi/openapi.yaml)
  - **其他语言**：[English](../en/API-Reference.md)

- **[运维与排障](./Operations.md)**
  - 本地与 Docker 部署、持久化、安全默认值、TLS、就绪检查、Webhook 容量、
    备份升级、关闭边界和故障定位。
  - **其他语言**：[English](../en/Operations.md)

- **[Relay 规则与恢复](./Operations.md#出站-relay-tls-与阶段超时)**
  - 选择收件人与 TLS 模式，核对任务状态，恢复投递前检查重复发送风险。参见[恢复机制（英文）](../en/Relay-Recovery.md)。

- **[Sendmail 兼容 CLI](./Sendmail.md)**
  - PHP `sendmail_path`、Cron 与传统程序用法，SMTP/TLS/AUTH 配置、信封处理、
    稳定退出码和安全边界。
  - **其他语言**：[English](../en/Sendmail.md) | [Deutsch](../de/Sendmail.md) | [Français](../fr/Sendmail.md) | [Italiano](../it/Sendmail.md) | [日本語](../ja/Sendmail.md) | [한국어](../ko/Sendmail.md)

- **[从 MailDev 迁移前离线核对自动转发规则](./Relay-Rule-Migration.md)**

- **[Webhook 消息转发](./Webhook-Forwarding.md)**
  - 使用内置 `/webhooks` 配置器，或手动配置邮件过滤、自定义消息模板、HMAC
    签名、失败重试，以及与 `soulteary/webhook` 的对接。
  - **可运行示例**：[最小、过滤、自定义、多目标、纯文本与 Compose 联动](../../examples/webhooks/README.zh-CN.md)
  - **其他语言**：[English](../en/Webhook-Forwarding.md)

- **[OwlMail × MailDev × MailCatcher × Mailpit - 功能、API 与迁移指南](./Comparison-and-Migration.md)**
  - 基于源码核对四者的能力差异、API 不兼容项与迁移检查清单，每个项目都固定到已审查的提交。
  - **其他语言**: [English](../en/Comparison-and-Migration.md) | [Deutsch](../de/Comparison-and-Migration.md) | [Français](../fr/Comparison-and-Migration.md) | [Italiano](../it/Comparison-and-Migration.md) | [日本語](../ja/Comparison-and-Migration.md) | [한국어](../ko/Comparison-and-Migration.md)

### 发布历史

当前版 [0.17.1](./Release-0.17.1.md) 和上一版 [0.17.0](./Release-0.17.0.md) 的发布说明包含安装、验证、升级和回滚步骤。参见[变更记录](../../CHANGELOG.md)和[英文发布历史](../en/README.md#release-history)。

| 系列 | 早期版本（从新到旧） |
|---|---|
| 0.16.x | [0.16.0](./Release-0.16.0.md) |
| 0.15.x | [0.15.6](./Release-0.15.6.md) · [0.15.5](./Release-0.15.5.md) · [0.15.4](./Release-0.15.4.md)（发布未完成） · [0.15.3](./Release-0.15.3.md) · [0.15.2](./Release-0.15.2.md) · [0.15.1](./Release-0.15.1.md) · [0.15.0](./Release-0.15.0.md) |
| 0.14.x – 0.12.x | [0.14.0](./Release-0.14.0.md) · [0.14.0-alpha.1](./Release-0.14.0-alpha.1.md)（预发布） · [0.13.0](./Release-0.13.0.md) · [0.12.0](./Release-0.12.0.md) |
| 0.11.x | [0.11.4](./Release-0.11.4.md) · [0.11.3](./Release-0.11.3.md) · [0.11.2](./Release-0.11.2.md) · [0.11.1](./Release-0.11.1.md) · [0.11.0](./Release-0.11.0.md)（发布未完成） |
| 0.10.x – 0.5.x | [0.10.1](./Release-0.10.1.md) · [0.10.0](./Release-0.10.0.md) · [0.9.0](./Release-0.9.0.md) · [0.8.0](./Release-0.8.0.md) · [0.7.0](./Release-0.7.0.md) · [0.6.0](./Release-0.6.0.md) · [0.5.0](./Release-0.5.0.md) |

### 历史内部文档

- **[API 重构记录](./internal/API_Refactoring_Record.md)**
  - 记录无版本路由迁移到 `/api/v1/` 的历史实现过程；当前契约以 API 参考为准。
  - **其他语言**: [English](../en/internal/API_Refactoring_Record.md) | [Deutsch](../de/internal/API_Refactoring_Record.md) | [Français](../fr/internal/API_Refactoring_Record.md) | [Italiano](../it/internal/API_Refactoring_Record.md) | [日本語](../ja/internal/API_Refactoring_Record.md) | [한국어](../ko/internal/API_Refactoring_Record.md)

### 维护者文档

- **[发布流程](./Releasing.md)**
  - 标签、二进制/校验和与容器验证、冒烟测试，以及发布前后检查清单。
  - **其他语言**：[English](../en/Releasing.md)

## 多人模式实施资料（未发布）

正常程序仅支持单机启动。以下资料用于隔离候选评审。

- [候选验收、恢复与门禁决定](Multiuser-Candidate.md) · [实施进度与发布门禁](Multiuser-Progress.md)
- [技术设计](Multiuser-Design.md) · [分阶段实施清单](Multiuser-Implementation-Plan.md)
- [Stargate 部署预览](Stargate-Deployment.md) · [收件路由运维](Recipient-Route-Operations.md)
- [多人配额、保留清理与离线迁移](Multiuser-Operations.md) · [备份恢复与崩溃演练](Multiuser-Recovery.md)
- [多人 OpenAPI、真实浏览器与容器验证](Multiuser-Validation.md)
- [隔离 NFSv4 ACL 实验室](Multiuser-NFS4-Lab.md)仅记录隔离环境下的存储验证。

## 📖 如何阅读文档

文档按语言组织在不同的目录中。每个语言目录包含：
- `README.md` - 该语言的文档索引
- 主要文档（如对比与迁移指南）
- `internal/` 子目录 - 历史实现记录

要切换语言，请使用本页顶部的语言选择器或访问[主文档索引](../README.md)。

## 🔄 贡献指南

添加新文档时：

1. 首先在 `en/` 目录中创建英文版本。
2. 在相应的语言目录中添加翻译版本。
3. 更新所有语言的 README 文件以包含新文档的链接。
4. 遵循现有的目录结构（文档在语言目录中，文件名不包含语言后缀）。

## 📝 文档分类

- **迁移指南**：帮助用户从 MailDev 迁移到 OwlMail
- **发布说明**：汇总版本改动、升级行为和已知限制
- **运维文档**：覆盖部署、故障定位和维护者发布流程
- **API 文档**：当前技术契约与历史重构记录
- **内部文档**：开发笔记和内部流程

---

有关 OwlMail 的更多信息，请访问[主 README](../../README.zh-CN.md)。
