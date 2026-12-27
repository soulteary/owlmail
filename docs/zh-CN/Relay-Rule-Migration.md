# 迁移前核对自动转发收件人

[English](../en/Relay-Rule-Migration.md) · [迁移指南](Comparison-and-Migration.md) · [中继投递与恢复](../en/Relay-Recovery.md)

开启自动转发前，运行 `owlmail check-relay-rules`，逐项比较 MailDev 3.0.1 和 OwlMail 对 **SMTP 信封收件人** 的处理。每个 `-recipient` 表示一封只有一个收件人的样本邮件。建议使用虚构地址，覆盖应放行、应阻断、无关域和大小写变体。

命令仅读取显式指定的规则文件，忽略服务器配置和环境变量，不启动监听器、不发信。结果只适用于这些样本。样本一致不能替代上线审批或证明下游投递成功。

## 检查原始文件

在新建的工作目录中准备 MailDev 示例文件并检查。

```sh
printf '%s\n' '[{"allow":"*"},{"deny":"*@example.test"}]' > maildev.json
owlmail check-relay-rules -auto-relay-rules maildev.json \
  -recipient qa@example.test -recipient control@ok.test
```

预期**退出码为 1**。第一个收件人原本被 MailDev 阻断，迁移到 OwlMail 后会被放行。第二个对照收件人两边均放行。核清差异前请保持自动转发关闭。

| 输入 | MailDev | OwlMail |
|---|---|---|
| 先 `allow *` 再 `deny *@example.test`，样本 `qa@example.test` | 阻断 | 放行 |
| 仅 `allow qa@example.test`，样本 `other@example.test` | 放行 | 阻断 |
| 仅 `deny QA@example.test`，样本 `qa@example.test` | 放行 | 阻断 |
| 统一转发到 `sink@example.test`，规则为 `deny *` | 阻断 | 放行 |

[MailDev](https://github.com/maildev/maildev/blob/96db5ad2c3680c682d8e57c7c8834c83f8c0ee7a/packages/smtp/src/relay.ts#L272-L297) 未命中时默认放行，按文件顺序取最后一个匹配项。它使用的 `wildstring` 1.0.9 对精确匹配区分大小写，对带星号的匹配忽略大小写。[OwlMail](../../internal/outgoing/outgoing.go) 先执行拒绝规则，再执行允许规则，均不区分大小写。存在允许列表时，未命中默认阻断。若文件为一个空数组，两边都放行所有地址。

**统一转发地址。** 如果两边使用同一个固定目标，请显式传入 `-auto-relay-addr sink@example.test`。MailDev 会对这个目标应用规则，OwlMail 则直接使用该地址，即使存在 `deny *` 也会放行。省略此选项时只比较原始收件人。此检查不覆盖两边固定地址不同的情形或手动转发。

## 验证拟采用的规则

对第一个示例，去掉宽泛的允许规则即可让两个样本的决议与原先相符。请保留原文件，另写拟采用的规则。

```sh
printf '%s\n' '[{"deny":"*@example.test"}]' > owlmail.json
owlmail check-relay-rules -auto-relay-rules maildev.json \
  -owlmail-rules owlmail.json \
  -recipient qa@example.test -recipient control@ok.test
```

预期**退出码为 0**。仍需检查两项结果是否符合业务意图。启用真实目的地前，应在隔离的 SMTP 接收器上验证经过复核的文件和实际信封收件人。规则、统一地址或收件人格式变化时重新核验。服务端使用 `-auto-relay-rules` 加载最终确认的 OwlMail 文件，`-owlmail-rules` 仅用于本离线命令。

## CI 使用约定

- **0** 表示样本一致，**1** 表示至少一个样本的决议不同，**2** 表示参数错误、输入不受支持或检查失败。CI 遇到非零退出码应停止。帮助命令退出码为 0，不生成报告。
- 检查完成后，标准输出包含一份 JSON 报告。`results` 保持参数顺序，`sample` 从 1 开始，`maildev` 和 `owlmail` 分别记录两边的决议。`change` 为 `same`、`newly_allowed` 或 `newly_blocked`，顶层另有新增放行数和新增阻断数。`rules_sha256` 标识 MailDev 原始文件，`owlmail_rules_sha256` 标识拟采用的 OwlMail 文件，默认使用相同的文件内容。
- 默认报告不含地址。`-show-addresses` 会额外输出原始收件人 `recipient` 和实际比较目标 `target`。命令行参数可能出现在进程列表或日志中。
- 提供 1 至 256 个纯 ASCII 地址，不带显示名、带引号的本地部分或通配符。每份普通 JSON 文件最多 1 MiB，最多 1,000 条规则。每个对象只能有一个小写键 `allow` 或 `deny`。模式为 1 至 254 个不含空白的可打印 ASCII 字节，最多一个 `*`。重复键或不支持的模式均会报错。这些限制仅适用于比较命令。

参见[离线测试](../../cmd/owlmail/check_relay_rules_test.go)和[双服务测试样本](../../tests/compat/maildev/README.md)。
