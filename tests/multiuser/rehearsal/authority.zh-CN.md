# T02.3 · 身份与代理负责人记录

[English](authority.md) · [联合预演](README.zh-CN.md) · [T02.1 判定](identity.zh-CN.md) · [原身份契约](../preflight/identity.zh-CN.md)

在仓库根目录运行。第一条命令输出联合预演的 JSON，第二条单独复核两份负责人记录及拒绝条件。

```sh
python3 -B tests/multiuser/rehearsal/run.py
python3 -B -m unittest discover -s tests/multiuser/rehearsal -p test_authority.py
```

## 离线证据

查看 `offline.T02.3.authorities`。两个负责角色均取自固定清单，且与模拟复核人及两名参与者互异。每份记录使用独立代号和证据摘要，共享同一个环境、批次、配置、命名空间和策略。

| 记录 | 模拟负责人 | 复核内容 |
|---|---|---|
| `identity` | `SIM-Identity` | 身份源版本、目录、主体生命周期、独立验证渠道、通知地址映射、回收方案、断言期限及 32 条判定 |
| `proxy` | `SIM-Platform` | 私有连接来源、受信代理与后端的对应关系、清除外来身份字段、仅复制成功认证返回的三个获准字段、失败或超时停止转发 |

模型假定目录主体 ID 不复用，`SIM-BoxA`、`SIM-BoxB` 和业务收件箱彼此独立。断言有效期为 86,400 秒。换址、恢复原址或达到有效期后均需重新验证。认证超时在代理处停止，控制库不可用则在下游停止，两种情况都返回 503。`assertion_ttl_seconds` 仅表示模拟断言的时长，不能用作签认有效期。

## 进程观察

按[联合预演](README.zh-CN.md)准备两份固定程序，再检查 `loopback.T02.3.authorities`。模型中的 `SIM-Team` 和 `SIM-Domain` 映射到临时实验的 `main` 和 `example.test`。`proxy.downstream` 核对回环地址、受信范围、三个身份字段的映射、收件域、单一策略及 TLS 设置。摘要只覆盖固定配置，省略随机端口、账号材料和证书。

本地程序检查缺少身份返回 401、首次验证前后均看不到旧信、B 的首封通知在声明失效或换址时保留原副本，以及旧地址阻断与未来投递改绑后的状态。上游身份、目录、时间和代理仍为模拟。`directory_tested`、`assertion_age_measured` 和 `upstream_tested` 保持 `false`。

`matches=true` 表示固定样本相互吻合。`human_confirmed=false`、`target_tested=false`。实际联调还需身份和平台代理负责人分别提供身份生命周期、独立控权、刷新时限、真实代理与后端入口的受限证据，并由独立复核人确认适用范围。
