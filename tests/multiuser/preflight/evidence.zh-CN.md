# P01 · 区分历史预演与目标证据

[English](evidence.md) · [准备清单](README.zh-CN.md) · [目标环境模板](target.example.json) · [证据索引模板](evidence.example.json)

**离线工具最多给出 `needs_human_review`。** 它核对脱敏记录间的一致性。签认内容、真实控权、制品来源和是否批准部署由独立复核人核实。工具不会连接服务、读取引用指向的记录、签发授权或开放多人模式。

## 复现 SIM-Orchard / SIM-01

在 OwlMail 仓库根目录使用 Python 3.9+。

```sh
python3 -B tests/multiuser/preflight/release_review.py
python3 -B -m unittest discover -s tests/multiuser/preflight
```

[预演](release_review.py)只读取固定模拟材料和 [v0.16.0 历史记录](sim-01.v0.16.0.json)。该文件保留[发布提交](https://github.com/soulteary/owlmail/commit/2f569bb624733afa58758d91e919e7a80231c613)的版本、个人 API 操作数、OpenAPI 与历史评审的规范摘要以及当时的 U0 配对版本。更改此文件的任一字段都会使预演失败。`historical_pins.owlmail` 是当时 U0 的依赖引用，发布提交另见顶层 `commit`。

[独立回归](test_release_review.py)检查当前版本与 OpenAPI 一致、公开启动仍受限及上游配对版本。当前源码版本为 0.16.0 时，另逐项核对其内容与历史记录。后续调整公开契约时，应复核当前断言，保留旧预演决议 `keep_public_gate_closed`。预演中的两份制品是文本样本。它们和 P02 实验程序均不能充当真实部署签认。

## 登记一组待复核的目标记录

按环境、批次、平台及交付形式分别在仓库外的受限位置创建两份模板副本。只填脱敏代号和摘要。姓名、邮箱、验证码、凭据、原始配置与邮件始终留在各自受控系统。以下命令使用两个副本的本地路径。

1. 按[目标清单规则](README.zh-CN.md#登记目标环境)填写 `kind=target` 的清单。资料未齐时保留 `null`，先运行 `check.py` 查看缺口。
2. 在收集每份正式记录时，固定该记录所对应的完整清单摘要。工具将解析后的 JSON 按 Python `json.dumps(value, sort_keys=True)` 序列化为 UTF-8，再计算 SHA-256。空格、换行和字段顺序不影响结果。
3. 在 `kind=target_evidence` 的索引中按下表登记。逐项从原始材料读取引用和摘要。若环境、策略、配置或制品变化，另建批次并补做受影响的验证。不要给历史记录换填新摘要。

```sh
python3 -B tests/multiuser/preflight/check.py "$TARGET_INVENTORY"
python3 -B tests/multiuser/preflight/evidence.py --inventory-sha256 "$TARGET_INVENTORY"
python3 -B tests/multiuser/preflight/evidence.py "$TARGET_INVENTORY" "$TARGET_EVIDENCE"
```

| 索引字段 | 核验依据 |
|---|---|
| `artifacts` | 与清单 T17.0 一致的平台、交付形式、制品清单引用、候选及门禁对照的程序摘要。OCI 另需两份平台清单摘要，二进制交付时这两项均为 `null` |
| `T02`、`T16`、`T17` | 分别登记身份、通知和候选恢复的证据。三者的环境、批次、配置和独立复核人须与清单 `common` 匹配。`owner_ref` 分别对应 `identity_owner_ref`、`delivery_owner_ref`、`release_owner_ref` |
| `inventory_sha256` | 每份记录形成时的目标清单摘要。材料齐备时，可用上述第二条命令复核。正式候选替换联调候选时，须在正式制品上复验并登记新结果 |
| `evidence_ref`、`signoff_ref` | 各项受限证据和签认记录的唯一编号。若材料合并存放，给不同记录分配可区分的编号。T17 引用独立复核记录，正式放行另行决议 |

复核人须独立于各负责人及两位参与者。`SIM-` 代号、SIM-01 文本制品摘要、重复 JSON 键、未定义字段和内嵌授权均被拒绝。两个空模板配对时应返回 `1`。退出码 `2` 表示文件、结构或值无效，`1` 表示缺项或阻断，`0` 仅表示本次检查完成且可提交人工复核。摘要命令只检查目标清单。完整索引校验只输出固定标签，不能证明编号所指材料真实存在。工具始终保留 `release_approved=false` 和 `pilot_approved=false`。

[已记录的四份 P02 实验程序](p02.v0.16.0.json)的 SHA-256 也不能填入目标制品字段。其他未知制品的来源仍须由复核人确认。
