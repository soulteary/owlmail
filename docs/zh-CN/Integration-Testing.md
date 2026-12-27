# 使用 OwlMail 进行集成测试

让被测应用通过 SMTP 将邮件投递到 OwlMail，触发业务行为，再用原生 HTTP API
检查收信结果。每个测试都生成唯一的批次 ID。应用无法添加自定义邮件头时，使用唯一收件人。

## 启动固定版本的测试网关

```bash
docker run --rm -d --name owlmail-test \
  -p 127.0.0.1:1025:1025 \
  -p 127.0.0.1:1080:1080 \
  ghcr.io/soulteary/owlmail:0.17.0

attempt=0
until curl --fail --silent --connect-timeout 1 --max-time 2 http://127.0.0.1:1080/readyz >/dev/null; do
  attempt=$((attempt + 1))
  if [ "$attempt" -ge 30 ]; then
    docker logs owlmail-test
    exit 1
  fi
  sleep 1
done
```

本地测试配置为 SMTP `127.0.0.1:1025`，不启用 TLS 与认证。要求密码学级固定镜像
时，应把标签替换为发布验证阶段记录的
`ghcr.io/soulteary/owlmail@sha256:<digest>`。

本地示例使用上面固定的稳定版镜像。仓库的 PR 检查会针对当前检出的源码构建二进制，
运行相同测试。游标、按批次筛选和邮件检查的发布历史见 [0.11.1 发布说明](../en/Release-0.11.1.md)。

## 推荐使用投递游标

1. 在触发应用发信前调用 `GET /api/v1/emails/cursor`，保存游标。
2. 使用唯一的 `X-OwlMail-Run-ID` 发信，并记录精确的 SMTP 信封收件人。
3. 调用 `POST /api/v1/emails/wait`，传入 `after`、`run_id`、`recipient`、`count`
   和 `timeout_seconds`。游标之后、等待之前已收到且仍保留的邮件也会匹配。
4. 确认 `timed_out: false` 并检查 `emails`。超时仍返回 HTTP 200，也可能包含部分邮件。
   `count` 表示至少收到指定数量。
5. 调用 `POST /api/v1/emails/:id/check`，检查 `passed: true`。断言失败也会返回 HTTP 200。
6. 断言通过后用 `DELETE /api/v1/test-runs/:runID/emails` 清理本批次，检查 `deleted`、
   `failed` 和 `more_possible`，避免把部分清理当成成功。

游标在进程重启后失效。批次 ID 仅用于筛选，不提供权限隔离。详见
[README 测试流程](../../README.zh-CN.md#在-ci-中等待验证和清理)与
[投递等待契约](./Delivery-Waits-and-Test-Runs.md)。
[三种语言的示例](../../examples/testing/README.zh-CN.md)会验证相同收件人和主题的
两个批次、部分匹配超时和断言失败，再检查清理第一批次后第二批次仍可读取。

## 有界轮询流程

1. 生成 `signup+<test-run-id>@example.test` 一类不会碰撞的收件人。
2. 触发被测应用发信。
3. 使用 `to`，必要时再使用 `q`，轮询 `GET /api/v1/emails`。
4. 获取 `GET /api/v1/emails/:id`，断言主题、收件人、文本、安全化 HTML、信封与附件数。
5. 仅在需要时读取附件或原始 source。
6. 只删除当前测试的邮件，或直接销毁隔离容器。

```bash
curl --fail --get http://127.0.0.1:1080/api/v1/emails \
  --data-urlencode 'to=signup+run-42@example.test' \
  --data-urlencode 'q=验证账户' \
  --data-urlencode 'limit=10'
```

集合响应包含 `total`、`limit`、`offset` 与 `emails`。在测试自身截止时间之前，
空结果不代表投递失败。应使用有界重试与短间隔，避免固定长时间 sleep。

## 隔离选择

| 范围 | 建议隔离方式 |
|---|---|
| 单个本地测试进程 | 每个测试使用唯一收件人和主题 |
| 并行测试 Worker | 每个 Worker 一个容器，或使用 Worker 专属收件人命名空间 |
| CI Job | 每个 Job 一个一次性容器 |
| 持久测试环境 | 配置保留策略，只删除当前测试拥有的 ID |

不要在共享环境调用 `DELETE /api/v1/emails`，它会清除其他测试的邮件。读取原生 v1
邮件不会自动标记为已读。

## 常见失败

| 现象 | 检查项 |
|---|---|
| SMTP 拒绝连接 | 容器状态、端口映射和应用 SMTP 主机 |
| API 就绪但没有邮件 | 应用 Mailer 日志、信封收件人和查询过滤器 |
| 读到其他测试邮件 | 使用唯一收件人，不要只匹配主题 |
| HTML 断言不同 | 断言安全化 HTML；精确 MIME 字节使用 `/source` |
| 偶发超时 | 优先先记录 cursor，再触发并等待；采用轮询时使用唯一收件人与明确截止时间。检查应用发信日志和测试截止时间 |

JavaScript、Go、Python 的零依赖可运行示例见
[examples/testing](../../examples/testing/README.zh-CN.md)。准确路由与响应见
[API 参考](./API-Reference.md)，Agent 场景见 [AI Agent 测试](./AI-Agent-Testing.md)。
