# CI 快速入门

发布后，此任务使用 OwlMail 0.17.0 的一次性容器。如需复现同一镜像，请固定已验证的
manifest digest。仓库的[集成工作流](../../.github/workflows/integration-examples.yml)
编译当前检出的源码，运行游标和轮询两组示例。

## GitHub Actions

```yaml
name: integration
on: [push, pull_request]

jobs:
  email:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
      - uses: actions/setup-go@924ae3a1cded613372ab5595356fb5720e22ba16 # v6
        with:
          go-version-file: go.mod
      - name: Start OwlMail 0.17.0
        run: |
          docker run -d --name owlmail-ci \
            -p 127.0.0.1:1025:1025 \
            -p 127.0.0.1:1080:1080 \
            ghcr.io/soulteary/owlmail:0.17.0
          for attempt in $(seq 1 30); do
            curl --fail --silent --connect-timeout 2 --max-time 3 \
              http://127.0.0.1:1080/readyz && exit 0
            sleep 1
          done
          exit 1
      - name: Run cursor and polling tests
        env:
          TEST_SMTP_HOST: 127.0.0.1
          TEST_SMTP_PORT: "1025"
          TEST_MAIL_API: http://127.0.0.1:1080
        run: |
          node examples/testing/javascript/run-check.mjs
          python3 examples/testing/python/run_check.py
          OWLMAIL_RUN_INTEGRATION_TEST=1 go test ./examples/testing/go -v -count=1
      - name: Preserve container status
        if: failure()
        run: docker inspect --format '{{.State.Status}} {{.State.ExitCode}}' owlmail-ci > owlmail.log
      - uses: actions/upload-artifact@b7c566a772e6b6bfb58ed0dc250532a479d7789f # v6
        if: failure()
        with:
          name: owlmail-log
          path: owlmail.log
      - name: Stop OwlMail
        if: always()
        run: docker rm --force owlmail-ci || true
```

安全敏感仓库应把第三方 Action 固定到完整提交 SHA。如果测试运行在另一个容器中，
`127.0.0.1` 并不是 Docker 主机；应把两个容器放进同一网络并使用 OwlMail 服务名。

## CI 契约

| 边界 | 建议检查 |
|---|---|
| 进程存活 | `GET /healthz` |
| 依赖就绪 | `GET /readyz` |
| SMTP 入口 | 端口 1025 接受两个批次发往同一信封收件人的邮件 |
| 邮件断言 | `/wait` 返回 `timed_out: false` 且 `/check` 返回 `passed: true` |
| 失败证据 | 仅保留失败步骤和容器状态，排除邮件内容 |

游标示例还会验证部分匹配超时和断言失败的情况，即使 HTTP 返回 200 也能识别。
所有等待均有截止时间。

## 并行与清理

- 每个 CI Job 优先运行一个一次性 OwlMail。
- 使用 Job、Worker 和测试 ID 生成收件人。
- 不要让多个 OwlMail 进程共享可写邮件目录。
- 不要把 SMTP 或 Web API 暴露到公共 Runner 接口。
- 每个 Job 后删除容器；只有测试重启恢复时才挂载卷。

本地 Compose 和三种语言的示例见
[examples/testing](../../examples/testing/README.zh-CN.md)。测试生命周期见
[集成测试](./Integration-Testing.md)，持久化、认证、TLS 与 S3 部署见
[运维与排障](./Operations.md)。
