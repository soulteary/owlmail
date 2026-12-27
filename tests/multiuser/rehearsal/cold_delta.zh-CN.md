# T17.3 · SIM-01 备份后的增量投递对账

[English](cold_delta.md) · [联合预演](README.zh-CN.md) · [地址回收](routes.zh-CN.md) · [原始恢复模型](../preflight/restore_mock.py)

**恢复后，用户邮箱仍少一封邮件。** 这封邮件与唯一一次投递记录都已单独保全。恢复和回退副本各保留备份时的七封邮件，入口继续关闭。

## 从仓库根目录运行

第一条命令执行[离线测试](test_cold_delta.py)，使用临时 SQLite 文件并模拟收发双方。第二条命令需要把 `CANDIDATE` 和 `GATED` 设为[本机固定版本程序](../candidate/README.zh-CN.md)的绝对路径，运行时会实际向回环进程投递邮件。

```sh
python3 -B -O tests/multiuser/rehearsal/test_cold_delta.py
python3 -B tests/multiuser/rehearsal/run.py --candidate "$CANDIDATE" --gated "$GATED"
```

## 保全流程

1. [增量脚本](cold_delta.py)使用同一份停机备份还原出的独立分支。SIM-A 已改用路由 A2，路由 A 在修订号 4 时归属 SIM-B，路由 B 仍被阻断。只有这个独立分支接收 `SIM-Delta-B`。
2. 以独占方式创建投递意图记录，标明模拟队列、执行者和唯一一次尝试。使用经过身份验证的隐式 TLS 提交一封含日历附件的邮件。本机接收端确认接收后，预演在模拟上游记账时丢弃最终确认，保留 `unknown` 并禁用重试。预演没有实际中断 TCP 连接。
3. SIM-B 能读取原文和附件，SIM-A 请求该邮件原文得到 HTTP 404。原有个人邮件的 ID 和已读状态必须一致。停机后核对信封、邮箱归属、路由修订号、EML、附件字节及元数据，确认原有七封邮件和上游检查点保持不变。
4. 私有目录（`0700`）保存六个只读文件（`0400`），分别记录投递意图、结果、路由快照、EML、日历和邮件元数据。全部重新读取并核验后才用本机单调时钟标记保全完成时间。两个已停机的恢复和回退副本都要与原检查点比对。文件变化、额外尝试或误导入邮件都会导致对账失败。

## 如何理解结果

查看 JSON 报告中的 `loopback` → `T17.3` → `lab` → `delta`。`reconciled=true` 表示接收端证据与原始 `unknown` 记录均可核对。恢复和回退均未自动重发（`automatic_resends=0`），也未导入增量（`imported=false`）。两处各缺一封邮件和一条尝试记录（`missing_copies=1`、`missing_attempts=1`）。离线保全已覆盖这两项，因此无法找回的邮件数为零（`unrecoverable_copies=0`），但用户仍看不到该邮件（`user_available=false`）。

预演期间由 `SIM-Storage` 保管增量。`SIM-Operations` 需要复核接收证据、邮箱归属与投递历史，之后才能评估是否导入和重新开放入口。本次未批准重发。脚本退出时清理临时文件，报告只保留模拟引用、计数与摘要。本次没有验证目标备份介质、生产队列、重启授权或服务可用性。
