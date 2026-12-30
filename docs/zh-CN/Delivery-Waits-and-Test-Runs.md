# 投递等待与测试运行

[English](../en/Delivery-Waits-and-Test-Runs.md) · [简体中文](./Delivery-Waits-and-Test-Runs.md)

示例使用 [OwlMail 0.17.1](./Release-0.17.1.md)。
[0.11.1 发布说明](./Release-0.11.1.md) 记录了投递游标、按批次筛选和清理功能。

## 等待本次投递

在触发应用发信**之前**取得游标。即使邮件在等待请求发出之前就已到达，也能查到游标之后仍保留的邮件。

```sh
curl http://localhost:1080/api/v1/emails/cursor
# {"cursor":"<process-epoch>:<sequence>"}
```

发信时添加 `X-OwlMail-Run-ID: checkout-42`。将下方的 `<cursor>` 替换为刚才取得的值。

```sh
curl -H 'Content-Type: application/json' \
  -d '{"after":"<cursor>","run_id":"checkout-42","recipient":"user@example.test","count":1,"timeout_seconds":30}' \
  http://localhost:1080/api/v1/emails/wait
```

`recipient` 区分大小写，精确匹配完整的 SMTP 信封收件人。邮件头里的 `To` 可能与此不同。
`run_id` 精确匹配批次邮件头。批次 ID 长度为 1 至 128 个字符，允许 ASCII 字母、数字、
`.`、`_`、`:` 和 `-`。不提供该头时邮件不分组，重复或无效的头会导致 SMTP 拒收。
重新加载 EML 后分组仍然保留。分组仅用于筛选，不提供权限隔离。

响应包含 `emails`、`cursor`、`timed_out` 和 `waited_milliseconds`。
`count` 默认为 1，可设为 1 至 100，表示至少收到指定数量。接口返回最早匹配的保留邮件，
不能据此证明只投递了一次。默认等待 30 秒，最长 120 秒。正常超时返回 HTTP 200、
`timed_out: true` 和已匹配的部分邮件。若数量不足，重试时使用**原始游标**。
邮件在超时后仍可能到达。

同一邮箱最多同时等待 64 个请求。超出限额返回 429 和 `Retry-After: 1`，服务关闭时
等待请求返回 503，无效游标和上一进程的游标返回 400。服务重启后需重新取得游标。
删除邮件和执行保留策略会影响可重放的数据，请在所有相关断言完成后再清理。
等待接口读取快照，不修改已读状态。HTTP 断开后请求是否取消取决于服务框架，等待仍受时限约束。

## 只清理指定批次

列表、预览和导出接口均支持 `run_id` 与 `recipient`，可与其他筛选条件组合。
测试完成后，使用本批次的 ID 清理邮件。

```sh
curl -X DELETE http://localhost:1080/api/v1/test-runs/checkout-42/emails
```

检查返回的 `deleted`、`failed` 和 `more_possible`。每次最多处理 1000 个 ID 的快照，
保护中继任务仍需使用的邮件。若 `more_possible` 为真，继续按同一批次清理。
快照不包含之后到达的邮件。在共享实例上不要清空整个邮箱。

## MCP 只读等待

[Agent 示例](./AI-Agent-Testing.md)在同一个 OwlMail 进程中取得游标并等待投递。
独立的 stdio 观察进程有自己的游标。`list_emails` 和 `search_emails` 支持
`run_id`、`recipient` 并返回 `cursor`。触发应用后，将该游标作为 `after` 传给
`wait_for_email`，同时指定批次和精确的 `recipient`。有 `after` 时不能使用子串筛选
`to`。省略 `after` 时只等待调用之后的新投递。游标等待同时受 MCP 的并发限制和邮箱等待配额约束。

MCP 的 `wait_for_email` 不接受 `count`，返回 `matched`、`timed_out` 和至多一条
`email` 摘要。只有 REST 等待接口使用 `count` 和 `emails` 数组。`wait_for_email` 只读。[HTTP 扩展工具](MCP-Reference.md)可以删除单封邮件，按批次清理由测试程序通过 REST 完成。
