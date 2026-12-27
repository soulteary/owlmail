# T16.1 · SIM-01 首封通知

[English](delivery.md) · [原场景](../preflight/delivery.zh-CN.md) · [核对程序](../native_delivery.py)

在仓库根目录使用 Python 3.9 或更高版本运行。

```sh
python3 -B tests/multiuser/rehearsal/run.py
python3 -BO -m unittest discover -s tests/multiuser/rehearsal -p test_delivery.py
```

第一条命令输出 JSON，`offline.T16.1` 记录临时 SQLite 和 MIME 离线演练结果。
如需同时验证本地 CLI，请按[联合预演说明](README.zh-CN.md)准备两个本地文件。

```sh
python3 -B tests/multiuser/rehearsal/run.py --candidate "$CANDIDATE" --gated "$GATED"
```

查看 `loopback.T16.1`，应有 `transport=implicit_tls_loopback`。
模拟业务端只创建一个事件，在同一事务中写入通知与 outbox。
独立线程轮询同一临时 SQLite 主库，领取任务并取得租约，提交前复核收件人与授权，
记录唯一一次尝试。`upstream/metamta.sqlite` 随整个安装目录进入 T17.1 备份。

场景将 B 的合成 orchard 地址映射到 CLI 中的 `b@example.test`。
唯一投递路径使用临时系统账号 `gorge`，通过隐式 TLS 连接 127.0.0.1，
校验证书与 IP 地址，不配置备用外发。接受后，消费者在账本修订号为 2、待回写、
模拟 PHP 视图仍为 0 时关闭数据库连接。重新打开后只补一次回写，再执行一次应更新
0 条。补写过程不调用 SMTP 客户端。

A 应看到 0 封，B 应看到 1 封。收件端通过 B 的接口读取原文并单独下载附件，
核对主题 `SIM-Copy-B-01`、邮件头 `X-OwlMail-Delivery-ID: SIM-Delivery-01`、
解码后的正文及 ICS 原始字节。跟踪记录只保留摘要、合成标识和核验所需状态。
`native_delivery.verify` 串联业务端、消费者、账本、收件端及回写五组记录。
预期 `verification.status=mock_consistent`，尝试和副本各 1，待回写为 0。
任一不一致即停止。每次重放使用新的临时目录。

调度器和 PHP 回写均为模拟。回环演练向真实本地 OwlMail 进程提交一封合成邮件。
两种结果都保留 `live_delivery=false` 和 `target_tested=false`，
未接入实际部署的上游、目标环境或生产收件人。演练不构成试点或正式开放批准。

单封结果核对后，进入[双人通知 T16.2](calendar_delivery.zh-CN.md)的新收件环境。
