# T17.5 · 开放与发布的假设路径

[English](decision_paths.md) · [联合预演](README.zh-CN.md) · [实现](decision_paths.py) · [离线测试](test_decision_paths.py)

**三种书面选择都是假设样例。** `rehearse` 只接收固定的 SIM-Orchard / SIM-01 清单。`hypothetical_steps` 表示在样例中假设已具备的条件，`would_require_next` 表示下一项所需记录。值为 `null` 仅表示该分支到此结束。没有执行 A01 或 A02，也没有签名、发行、部署或开放入口。

| 书面选择 | 条件与终点 |
| --- | --- |
| `keep_closed` | 仅记录维持关闭。没有下游动作。 |
| `limited_pilot` | 假设独立复核无阻断、候选评审完成、维护者已有书面选择。仍需指定参与者和单独的试点部署范围。先登录后投递，完成 A01 后停止。 |
| `public_open` | 仍需进行两人试点。A01 完成后才检查公开分发记录和发布物，再单独核对目标部署记录。按两人、一个组、限定范围三步复核。 |

九个样例分别停在不同步骤。仅完成候选评审时仍需书面选择。同意开放时仍需试点范围。即使有分发记录，也要核验发布页、签名、校验和、清单、来源证明、镜像别名、下载与单机升级回退。每次扩展均需复核登录、投递、积压、配额和告警。

`SIM-Maintainer` 和 `SIM-Deploy` 是本次新增的模拟角色，分别记录维护者的选择与部署范围。复用 `SIM-QA` 和 `SIM-Release` 分别核对证据与分发范围。仅在独立项目和约定域内推演 SIM-A 与 SIM-B 的 `explicit-history` 策略。其余范围仅使用代号。`SIM-Hypothetical-Artifact` 不指向实际制品，不会将实验程序提升为正式候选。

每项要求绑定选择、环境、批次、配置、作用域和制品占位符的摘要。16 个反例逐项检验缺项、顺序、角色复用和范围越界。以下命令从仓库根目录执行。

```sh
python3 -BO -m unittest discover -s tests/multiuser/rehearsal -p 'test_decision_paths.py'
```
