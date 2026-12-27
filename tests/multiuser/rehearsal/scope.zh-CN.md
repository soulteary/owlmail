# T02.3 · 独立复核与适用范围

[English](scope.md) · [联合预演](README.zh-CN.md) · [参与者](participants.zh-CN.md) · [身份与代理](authority.zh-CN.md) · [原始模型](../preflight/signoff.zh-CN.md)

从仓库根目录执行。第一条命令只使用固定的 SIM-01 清单，第二条运行独立复核的专项回归。

```sh
python3 -B tests/multiuser/rehearsal/run.py
python3 -B -m unittest discover -s tests/multiuser/rehearsal -p test_scope_review.py
```

## 记录的边界

查看 `offline.T02.3.scope`。按联合预演说明运行固定的本机程序对后，再看 `loopback.T02.3.scope`。两份范围只有 `source` 不同。离线参与者记录不能拼接到本机负责人记录。身份、代理、A、B 与复核角色 `SIM-QA` 必须相互独立。复核程序比对原清单、原模型摘要、两个角色的证据和双方的逐封可见性。

- 范围只覆盖 `SIM-Team` 中的 `SIM-A`、`SIM-B` 和 `SIM-Domain` 下的三个样本路由。不能推断同域其他地址的权限。
- `SIM-Route-A` 改绑后仅将未来投递交给 B，修订 4。`SIM-Route-A2` 归 A，修订 2。`SIM-Route-B` 保持阻断，修订 3。
- 仅预演 `explicit-history`。`verified-email` 只用于离线对照。
- `validity` 只关联本轮 `SIM-01` 和 `SIM-Config1`。更换批次或配置就要生成新记录。`assertion_ttl_seconds=86400` 描述模拟验证声明的寿命。`target_expires_at=null` 表示没有授予目标权限，也不存在无限期授权。
- `domain_wide=false`，`approved_policies` 和 `human_signatures` 为空。目标测试、试点批准与发布批准均为假，公开门禁保持 `keep_closed`。真实环境需要单独的审批范围、有效期和独立复核人。

## 哪些变更需要复验

`retest_rules` 保留原清单的五组规则。`retest_by_change` 列出 24 个变更项各自影响的任务。[复核程序](scope_review.py)的 `retest_for(changes)` 接收非空变更项列表，合并所有命中的规则，按原顺序去重。空列表或未知项会使查询失败。

| 变更 | 复验范围 |
|---|---|
| 身份源、命名空间、代理、主体生命周期、地址映射或回收、认领策略、连续控权、适用范围 | T02 及依赖身份的 T16、T17 |
| 命名空间 | 额外核对既有邮箱归属 |
| Phorge、Gorge、路由、队列、租约、账本或重试策略 | T16 及 T17 的投递重启与对账 |
| 卷、备份工具、运行身份或证书恢复 | T17.3 及受影响的身份、TLS 与投递 |
| 提交、构建选项、程序或镜像摘要 | 重新固定制品并复验受影响的 T17 及目标端到端路径 |

例如 `["namespace", "queue"]` 同时命中前三行。只执行队列检查会遗漏身份与既有邮箱的复核。
