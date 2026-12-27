# T17.3 · SIM-01 恢复点与缺失副本

[English](cold_model.md) · [联合预演](README.zh-CN.md) · [原始模型](../preflight/restore_mock.py) · [回环备份](cold_vault.zh-CN.md)

**用户邮箱仍缺 1 份副本。** 预演已离线保全 1 封新信及其唯一一次投递尝试。结果仍为 `unknown`，自动重发 0 次。增量尚未导入，入口保持关闭，用户服务未恢复。

在仓库根目录运行以下离线测试。测试仅使用仓库内的 SIM-01 清单与临时存储，无需监听端口、候选程序或外部数据。

```sh
python3 -B -O -m unittest discover -s tests/multiuser/rehearsal -p 'test_cold_model.py'
```

## 重跑原始模型

[`rehearse`](cold_model.py) 重新执行文件与 SQLite 恢复流程，并和原始 SIM-01 发布评审中的 `tasks["T17.3"]` 核对。不同环境的 SQLite 文件可能不同，跨次比较只剔除 `backup.bytes`、`backup.archive_sha256` 和 `backup.manifest_sha256`。每次执行仍校验当次归档和文件清单。`model_sha256` 覆盖其余字段按键排序、脱敏前的 JSON。输出以路由代号替换地址，省略路径。

1. 暂停创建和领取任务，清点投递尝试，关闭入口，等待维护任务结束，关闭写入方并检查独占状态。首次清点时写入方、在途尝试及结果未知的尝试均为 0。后续新增的尝试来自独立分支。
2. 将 26 个文件恢复到新位置。依次处理收件日志、加载邮件、清理待处理记录、核对合并日志并执行首次维护。`SIM-Deleted` 已进入待删除区，原有的 12 份索引副本未计入它。清除 `SIM-Expired` 后剩 11 份，重启和独立回退均未让这两份邮件重现。
3. 4 份个人副本及同一封共享邮件的 2 份副本使 A、B 各可见 3 份。A 已读 `SIM-Shared-A`，B 已读 `SIM-Copy-B-01`。两人配额上限分别为 3 和 4，剩余 0 和 1。另有 3 份历史副本隔离、1 份等待、1 份因 A 配额已满延期合并。`SIM-Route-A` 在修订 4 转给 B，`SIM-Route-A2` 在修订 2 归 A，`SIM-Route-B` 在修订 3 保持阻断。历史归属不变。
4. 确认控制库缺失、密钥来源缺失、权限变化、日历附件变化及混用检查点均被拒绝。再次启动与独立回退副本的结果均须相符。旧版程序未获准使用。

回环备份以原始 **7 份**邮件副本为起点。上述从 12 份清理至 11 份及共享邮件的用例属于离线模型。

## 分开阅读两组时间

| 证据范围 | 模拟停写后的秒数 | 缺失副本数 |
| --- | --- | --- |
| 仅基础备份 | 第 120 秒取一致点，第 180 秒宣布恢复，缺口 60 秒 | `missing.base_only = 1` |
| 基础备份加已核清的离线增量 | 第 180 秒完成保全，模拟 RPO 为 0 秒 | `missing.after_preservation = 0` |
| 恢复后的用户邮箱 | 未导入、未重新开放 | `missing.user_visible = 1` |

第 900 秒完成隔离验收，模拟 RTO 为 720 秒。模拟停写 960 秒，预设窗口为 1,800 秒。以上结果均为 `timing_measured=false`。

回环流程核清这一份增量后，`measure` 根据本机的 14 个 `monotonic_ns` 读数计算间隔。`timing_ms.intervals` 以每段结束事件为键，给出相邻事件间的毫秒数，省略原始时钟读数。

| 顺序 | 事件含义 |
| --- | --- |
| `pause → inventory → stopped` | 暂停创建和领取，完成在途清点，关闭入口并等待进程退出 |
| `checkpoint → backup → captured → incident` | 确认一致点，完成冷备份，保全分支增量，宣布进入隔离恢复 |
| `restore → doctor → first_start → restart → accepted` | 恢复到新位置，完成离线诊断，两次启动并分别核验和停机，通过隔离验收 |
| `rollback → end` | 完成独立回退验证和最终对账，入口仍然关闭 |

`base_only_gap` 和 `preserved_gap` 分别从 `checkpoint` 和 `captured` 计至 `incident`。保全后经过的时间可以大于零，同时没有遗漏副本。实验 `rto` 从 `incident` 计至 `accepted`。`freeze` 只记录 `pause` 至 `end` 的停写观察时长，包含回退环节。用户实际停机时长和目标环境恢复指标仍待验证。
