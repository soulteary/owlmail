# T16.2 · 双人个人邮箱与对照信

[English](personal_notifications.md) · [联合预演](README.zh-CN.md) · [身份适用范围](scope.zh-CN.md)

从仓库根目录运行。第一条命令使用离线样本和测试替身。第二条命令需要按联合预演说明准备的固定 P04 评审程序和 P02 对照程序，在本机独立临时存储中验证个人 API。

```sh
python3 -B -m unittest discover -s tests/multiuser/rehearsal -p test_personal_notifications.py
python3 -B tests/multiuser/rehearsal/run.py --candidate "$CANDIDATE" --gated "$GATED"
```

本轮只采用 `explicit-history`。首登前投递的四封通知始终隔离。首次验证后 A/B 各看见 0 封，再投递四封后各看见 2 封。此时分别保存两人的个人游标，再投递一封带 `SIM-Control-E` 标记的 To/Cc 对照信。两人各收到一个副本。对照信没有 ICS，单独计数。

## 如何核对

查看 `loopback.T16.2.personal`。`stages` 每步核对两人的列表、预览、读状态和统计。下表只有 `read` 行记录已读数，其余行记录可见数。

| 阶段 | 操作 | SIM-A | SIM-B |
|---|---|---:|---:|
| `with_control` | 对照信送达 | 3 | 3 |
| `read` | A 标记自己的共同事件通知为已读 | 1 | 0 |
| `deleted` | A 删除该通知 | 2 | 3 |
| `final` | A 按运行标记清理自己的对照信 | 1 | 3 |

- `downloads` 使用样本代号及 SHA-256 摘要。两人各自核对正文、HTML、原文、源文件和两份 ICS。`zip_entries` 记录每人导出的三份 EML，逐项核对文件名与原始字节。清理后再次核对 B 的三个副本。
- 合成 MIME 的 To/Cc 仍使用 `orchard.test`，游标等待使用 `example.test` 的 SMTP 信封地址。本人游标与收件地址只能匹配自己的对照信，另一收件地址的查询应超时且结果为空。
- `isolation` 要求对方游标返回 400，不可见副本与缺失对象均返回 404。混合选择的标记已读、删除和 ZIP 导出须整体拒绝，两个邮箱均保持原样。

仅在内存中关联本机副本 ID 和游标。结果不含这些值或原始邮件。身份声明和业务上游均为模拟，真实环境签认及公开放行仍待完成。
