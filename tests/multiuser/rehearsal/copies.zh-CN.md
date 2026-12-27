# T02.2 · 七封邮件的历史归属

[English](copies.md) · [联合预演](README.zh-CN.md) · [双策略对照](policies.zh-CN.md) · [路由操作](routes.zh-CN.md)

在仓库根目录运行第一条命令即可离线检查临时 SQLite 和 MIME 样本。按联合预演说明准备 P04 与 P02 对照程序后，第二条命令会启动本机进程。

```sh
python3 -B -m unittest discover -s tests/multiuser/rehearsal -p test_copy_history.py
python3 -B tests/multiuser/rehearsal/run.py --candidate "$CANDIDATE" --gated "$GATED"
```

## 逐封核对

参见 `loopback.T02.2.history.copies`。`revision` 是 SMTP 收件时写入元数据的路由修订号。A 原址由 B 接手后，旧副本 `SIM-Copy-A-01` 仍归 A，只有后来的 `SIM-Copy-B-02` 采用新路由。主策略固定为 `explicit-history`。

| 邮件代号 | 收件路由 | 收件时修订号 | 最终归属 |
|---|---|---:|---|
| SIM-Past-A | A 原址 | 1 | 隔离 |
| SIM-Past-B | B 原址 | 1 | 隔离 |
| SIM-Copy-B-01 | B 原址 | 2 | B，含 T16.1 日历附件 |
| SIM-Copy-A-01 | A 原址 | 2 | A |
| SIM-Past-A2 | A 新址 | 1 | 隔离 |
| SIM-Copy-A-02 | A 新址 | 2 | A |
| SIM-Copy-B-02 | A 原址 | 4 | B |

## 阶段和证据

查看 `history.stages` 中的十次检查。前两次覆盖登录前、初次绑定。接着核对首批新信、首次重启、原址阻断、A 新址收信、换址验证、改绑、后续收信与完整重启。`pending` 表示路由尚待认领，`isolated` 表示已经绑定个人箱但历史仍保留在独立的旧箱。两类旧信均不应出现在个人箱。

[核验程序](copy_history.py)逐封匹配 EML、同名元数据、SMTP 信封、收件修订和入站账号。用控制库和首次绑定审计定位旧箱，双向核对身份与个人箱。运行时读取已提交的 SQLite WAL，停写后先确认日志文件已清理，再以只读方式检查。恢复和回退时复用首次观察的私有记录。

各封邮件首次出现后，其 ID、原文 SHA-256、投递事务、信封、个人或旧箱归属均须保持一致。报告只保留固定样本代号、正文与日历摘要和检查结果。随机 ID 和完整原文摘要只用于本次运行内比对。此次模拟不提供目标环境的地址回收签认。
