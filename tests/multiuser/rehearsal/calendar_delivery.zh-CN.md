# T16.2 · 双人日历通知投递

[English](calendar_delivery.md) · [联合预演](README.zh-CN.md) · [首封投递](delivery.zh-CN.md) · [身份范围](scope.zh-CN.md)

在仓库根目录执行。两条命令均使用固定的 SIM-01 清单和 Python 标准库。

```sh
python3 -B tests/multiuser/rehearsal/run.py
python3 -B -m unittest discover -s tests/multiuser/rehearsal -p test_calendar_delivery.py
```

## 事件与收件人

发件侧重新核对本轮 T02.3 及包含 T16.1 在内的四项前置记录。仅使用[原通知模型](../preflight/notifications_mock.py)中 `explicit-history` 的 E 组样本。收件环境从空库开始，SIM-A 使用 SIM-Route-A2，SIM-B 使用 SIM-Route-A。已阻断的 SIM-Route-B 不参与投递。

| 阶段 | 事件 | 业务通知 | ICS 附件 | 对照副本 |
|---|---|---:|---:|---:|
| 首登前 | A 私有、B 私有、共同 | 4 | 4 | 0 |
| 首登后 | A 私有、B 私有、共同 | 4 | 4 | 0 |
| To/Cc 对照 | 无 | 0 | 0 | 2 |

私有事件仅发给对应参与者。共同事件发布一次，分别给 A、B 生成两封独立通知，投递代号不同，日历内容相同。对照信单独提交一次，使用一个运行代号、两个信封收件人，不带附件。

## 如何核对投递记录

查看[发件记录](calendar_delivery.py)中的 `offline.T16.2.calendar`，选做本机进程预演时还可查看 `loopback.T16.2.calendar`。从 `events[].delivery_ids` 逐条查找 `receipts[].delivery_id` 和 `traces[delivery_id]`。每封通知关联一条邮件、发件箱记录、带租约的任务、一次尝试、修订号为 2 的接收结果、收件记录和预期副本代号。消费者提交前核对已提交的事件参与者、任务租约和完整 MIME 字节。每个阶段重新连接数据库，应用四条待回写结果，再次执行时待处理数必须为零。提交异常会终止预演，禁止自动重发。

`copy_sha256` 覆盖原始 MIME 全文字节，`ics_sha256` 覆盖解码后的附件。事件 UID、文件名、日历内容、纯文本与 HTML 正文以及收件人均须一致。报告使用路由代号，省略地址、正文、路径和随机存储 ID。`deleted` 表示后续个人操作的预期处置，收件侧另行核对每封信的实际状态。

消费者、队列、租约、回写使用临时 SQLite 模拟。离线模式不打开网络连接。选做本机进程预演时，联合程序负责隔离传输并核对收到的副本。两条路径都未验证已部署的调度器、目录或 PHP 应用。`target_tested=false`，`public_gate=keep_closed`。
