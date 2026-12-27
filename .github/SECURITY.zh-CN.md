# 安全策略

## Languages / 语言 / Sprachen / Langues / Lingue / 言語 / 언어

[English](https://github.com/soulteary/owlmail/security/policy) | [简体中文](https://github.com/soulteary/owlmail/blob/main/.github/SECURITY.zh-CN.md) | [Deutsch](https://github.com/soulteary/owlmail/blob/main/.github/SECURITY.de.md) | [Français](https://github.com/soulteary/owlmail/blob/main/.github/SECURITY.fr.md) | [Italiano](https://github.com/soulteary/owlmail/blob/main/.github/SECURITY.it.md) | [日本語](https://github.com/soulteary/owlmail/blob/main/.github/SECURITY.ja.md) | [한국어](https://github.com/soulteary/owlmail/blob/main/.github/SECURITY.ko.md)

## 支持的版本

我们目前支持以下版本的安全更新：

| 版本 | 支持状态 |
| ---- | -------- |
| 0.17.x | ✅ 支持 |
| 0.16.x | ✅ 支持 |
| 0.15.x | ✅ 支持 |
| 0.14.x (Alpha) | Preview; multiuser gate CLOSED |
| 0.13.x | ✅ 支持 |
| 0.12.x | ✅ 支持 |
| 0.11.x | ✅ 支持 |
| 0.10.x | ✅ 支持 |
| 0.9.x | ✅ 支持 |
| 0.8.x 及更早版本 | ❌ 不支持 |

## 报告安全漏洞

我们非常重视 OwlMail 的安全性。如果您发现了安全漏洞，请**不要**在公共 Issue 中报告。

### 如何报告

请通过以下方式报告安全漏洞：

1. **发送邮件**：发送到 [security@owlmail.dev](mailto:security@owlmail.dev)
   - 请使用描述性的主题行
   - 包含漏洞的详细描述
   - 提供复现步骤（如果可能）
   - 说明潜在的影响

2. **等待响应**：我们会在 48 小时内确认收到您的报告

3. **处理流程**：
   - 我们会评估漏洞的严重性
   - 如果确认是安全漏洞，我们会：
     - 开发修复方案
     - 准备安全公告
     - 发布修复版本
   - 我们会定期更新您关于处理进度的信息

### 报告内容

为了帮助我们更好地理解和修复漏洞，请在报告中包含：

- **漏洞类型**：例如 SQL 注入、XSS、权限提升等
- **受影响的功能**：具体哪个功能或组件受到影响
- **复现步骤**：详细的步骤说明如何复现漏洞
- **潜在影响**：漏洞可能造成的后果
- **建议的修复方案**（如果有）

### 漏洞奖励

虽然我们目前没有正式的漏洞奖励计划，但我们非常重视安全贡献，并会在适当的时候公开致谢（在您同意的情况下）。

## 安全最佳实践

### 对于用户

- **及时更新**：保持 OwlMail 更新到最新版本
- **网络安全**：在生产环境中使用 HTTPS/TLS
- **访问控制**：配置适当的认证和授权
- **环境隔离**：不要在公共网络上暴露未受保护的实例
- **敏感信息**：不要在代码或配置中硬编码密码或密钥

### HTML 邮件预览隔离

OwlMail 将捕获的 HTML 邮件视为不可信内容。服务端会移除主动内容和不安全的
URL scheme，约束样式表链接与内联样式，并为外部链接设置安全的 `target` 和
`rel`。Web 收件箱随后在无任何授权项的 `srcdoc` sandbox iframe 中渲染结果，
不允许脚本、表单、弹窗、同源权限或顶层导航；iframe 同时使用
`referrerpolicy="no-referrer"` 和严格的内容安全策略（CSP）。

远程图片、字体、样式表和媒体可能泄露邮件已被查看、查看者 IP，以及请求中的
追踪标识。OwlMail 默认阻止这些请求。**加载远程内容**是仅针对当前邮件、不会
持久化的主动例外，适合检查邮件模板的视觉效果；启用后，浏览器将访问邮件作者
指定的远程服务。CID 图片会映射到 OwlMail 的本地附件接口，无需启用远程内容。

多层隔离并不意味着可以安全地将 OwlMail 直接暴露到公网。捕获的邮件可能包含
敏感数据，仍应启用身份验证并限制网络访问。

### 对于开发者

- **依赖更新**：定期更新依赖包以获取安全补丁
- **代码审查**：仔细审查所有代码更改
- **安全测试**：在开发过程中进行安全测试
- **最小权限**：遵循最小权限原则
- **输入验证**：始终验证和清理用户输入

## 已知安全问题

我们会在修复后公开已知的安全问题。查看 [Security Advisories](https://github.com/soulteary/owlmail/security/advisories) 了解详情。

## 安全更新

安全更新会通过以下方式发布：

- GitHub Releases
- 安全公告（Security Advisories）
- 项目文档更新

## 联系方式

- **安全问题**：[security@owlmail.dev](mailto:security@owlmail.dev)
- **一般问题**：在 [GitHub Issues](https://github.com/soulteary/owlmail/issues) 中提交

## 致谢

我们感谢所有负责任地报告安全问题的研究人员和用户。您的贡献帮助我们保持 OwlMail 的安全。
