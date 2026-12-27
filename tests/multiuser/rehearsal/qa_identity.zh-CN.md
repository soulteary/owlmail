# T17.4 · 身份和历史归属复核

[English](qa_identity.md) · [联合预演](README.zh-CN.md) · [复核代码](qa_identity.py)

`SIM-QA` 是模拟角色。复核只覆盖 SIM-Orchard / SIM-01 的两名参与者和 `explicit-history`。真实目录、代理、渠道控制和人工签认仍待确认。`verified-email` 只作离线对照。

1. 根据原始观察重建 [T02.3 记录](review_decision.py)。无论重放还是传入同轮参考，均核对历史摘要。检查两人、身份负责人、代理负责人和复核人五个角色分开，目录、命名空间、域、配置和有效范围一致。
2. 逐封比对七份历史副本。A 原地址的修订 4 归 B，A 的旧邮件仍归 A。每人可见两封，三份历史副本继续隔离。T16.1 首封通知以原始路由核对，T16.2 的八份通知和两份对照按当前路由、登录阶段和删除记录重算归属。日历中的身份摘要引用离线记录，回环外层另引同平台记录。
3. 核对 T16.4、T17.2 和 T17.3 对身份记录的引用。离线恢复后的十一份副本中只比较七份共同样本。回环另查恢复和独立回退的个人可见数量、跨箱读取拒绝、当前路由与增量收件人。归属不一致时停止复核，不出具签名。

在仓库根目录运行[离线测试](test_qa_identity.py)。

```sh
python3 -BO -m unittest discover -s tests/multiuser/rehearsal -p test_qa_identity.py
```
