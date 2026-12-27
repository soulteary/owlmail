# T02.3 · A 与 B 的个人箱复核

[English](participants.md) · [联合预演](README.zh-CN.md) · [逐封归属](copies.zh-CN.md) · [地址回收](routes.zh-CN.md)

从仓库根目录运行。第一条命令复核原有离线模型。第二条使用临时样本和本地进程的测试替身。

```sh
python3 -B tests/multiuser/rehearsal/run.py
python3 -B -m unittest discover -s tests/multiuser/rehearsal -p test_participants.py
```

查看 `offline.T02.3.participants`。按[联合预演说明](README.zh-CN.md)同时提供固定的候选和对照程序后，还可查看 `loopback.T02.3.participants`。每轮同时复核两个主体，任何一条不符都会使整轮失败。

| 检查项 | SIM-A | SIM-B |
|---|---|---|
| 记录代号 | SIM-Participant-A | SIM-Participant-B |
| 验证渠道 | SIM-BoxA | SIM-BoxB |
| 原址 → 当前收件路由 | SIM-Route-A → SIM-Route-A2 | SIM-Route-B → SIM-Route-A |
| 当前地址验证后、运维改绑前 | `bound` | `conflict` |
| 改绑前后均可见 | SIM-Copy-A-01 | SIM-Copy-B-01 |
| 再投递并重启后追加可见 | SIM-Copy-A-02 | SIM-Copy-B-02 |

`expected` 依据[固定参与者预期](../preflight/participant_mock.py)逐封生成。`observed` 从当前演练的归属和可见记录取得。改绑前后各有五封信，每人可见一封，另四封不可见。后来的两封尚未到达，不计入隐藏集合。最终每人可见两封，另五封不可见，其中三封始终隔离。

回环路径核对双方的个人 API 与存储记录。B 接手 A 原址后仍不能查看 A 的旧信。换址或证据过期不增加权限。B 的首封日历通知须与 T16.1 的收件副本、正文及日历摘要一致。恢复后还要核对同一条投递记录、原副本 ID 保持一致的检查结果和双方可见数量。输出仅包含模拟代号和核验结果。

`old_login_invalidated` 源于离线上游模型。回环进程仅接收合成身份声明。两个渠道的独立性、真实会话失效与参与者本人确认仍需单独的目标环境证据。两条记录均保留 `human_confirmed=false` 和 `target_tested=false`。模拟结果不能用于批准试点或发布。
