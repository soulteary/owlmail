# T17.2 · 单机升级及独立回退

[English](standalone_check.md) · [联合预演](README.zh-CN.md) · [单机检查程序](standalone_check.py)

在隔离的 macOS ARM64 主机上使用普通用户，从仓库根目录运行。按 [SIM-01 联合预演](README.zh-CN.md)准备 P04 程序，另行取得并校验官方 v0.16.0 的 `owlmail-darwin-arm64`。`RELEASE` 指向该程序，`CANDIDATE` 指向 P04 评审程序。检查程序固定两者摘要，复制到临时目录后复核。P02 对照程序不可替代官方旧版本。

```sh
python3 -B -m unittest discover -s tests/multiuser/rehearsal -p 'test_standalone_check.py'
python3 -B tests/multiuser/rehearsal/standalone_check.py \
  --release "$RELEASE" --candidate "$CANDIDATE"
```

第一条命令仅运行离线单元测试。第二条执行本机回环升级和回退，使用 Python 3.9 以上版本的标准库。无需现有邮箱、用户凭据、身份平台或目标服务地址。

## 两种存储各复验一次

单机配置仅设置回环监听、动态端口和相对邮件路径。显式 SQLite 组另有相对索引路径。两个程序使用相同的配置内容，不设置身份参数。每次启动核对监听进程、版本、提交标识及就绪状态。

| 阶段 | 可见 / 已读 | 观察 |
|---|---|---|
| 官方版本写入 | 2 / 1 | 提交三封含 SIM-01 日历附件的邮件，删除其中一封，停机后制作独立备份 |
| P04 升级 | 2 / 1 | 使用原配置和数据，检查已删除邮件没有复现 |
| P04 新收件 | 3 / 2 | 新邮件到达，原有邮件保持不变 |
| P04 重启 | 3 / 2 | 复核邮件、原文、日历与已读状态 |
| 官方版本回退 | 2 / 1 | 从停机备份另建工作副本，仅打开此副本 |
| 回退后写入 | 3 / 1 | 审核新收件及原有邮件，确认升级目录与备份内容均未改变 |

每套检查通过 SMTP 提交测试邮件，逐次比对 WebSocket 到达、删除事件和 REST 中的邮件 ID。复查带日期的邮件时间、正文、已读、原文及 ICS 字节、附件文件名以及落盘顺序字段。停机目录清单核对相对路径、权限及文件摘要，拒绝共享文件和符号链接。回退副本只保留备份时的数据。升级后新增的邮件留在升级目录。

## 带兼容性和 Agent 检查的完整命令

事先备好 [MailDev 3.0.1 对比依赖](../../compat/maildev/README.md)、对应 Node.js 以及支持竞态检测的 Go 工具链和缓存依赖。`MAILDEV` 指向受信任的本地安装目录，例如 `tests/compat/maildev/node_modules/maildev`。

```sh
python3 -B tests/multiuser/rehearsal/standalone_check.py \
  --release "$RELEASE" --candidate "$CANDIDATE" --maildev "$MAILDEV" --mcp
```

- `--maildev` 在内存中使用冻结的 P04 版本和提交标识，仅排除 0.17.0 新增的 `facade_controls` 补充观测。沿用已登记的 16 条接口、默认关闭对照、两项规则、原生转发及延迟 DATA 检查。转发目标仅为本机丢弃式观察器，既有差异单独计数，新增差异会终止检查。
- `--mcp` 对[现有 Go SDK 示例](../../../examples/testing/mcp/README.zh-CN.md)启用竞态检测，执行只读 HTTP 和 stdio、可选动作、重启及转发冲突场景。候选程序保持普通构建，测试不下载 Go 依赖，跳过项不计通过。
- 未选择的项目在报告中为 `null`。只输出模拟编号、程序和配置摘要、数量及结果。此项仅覆盖 macOS ARM64 的本机单机兼容性。目标卷、生产增量合并和线上回退仍需另验，程序不执行发布或签认。
