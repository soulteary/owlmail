# T17.2 · 本机启动、目录与超时复验

[English](api_check.md) · [联合预演](README.zh-CN.md) · [候选验收](../candidate/README.zh-CN.md) · [完整浏览器验收](../browser/README.zh-CN.md)

先按候选验收说明在隔离的 P04 评审源码中运行 `verify.py --explicit-only` 和有头浏览器检查。以下补充命令只接受[联合预演](loopback.py)固定的本机 ARM64 评审与对照程序。它会新建临时目录、证书、合成身份与回环监听，结束后清理。不要使用已有邮箱或部署凭据。

```sh
python3 -B tests/multiuser/rehearsal/api_check.py \
  --candidate "$CANDIDATE" --gated "$GATED" \
  --chrome "$CHROME_BIN" --browser-dir "$BROWSER_DIR"
```

- `doctor_read_only` 在有效配置、未批准的历史策略和缺少权威库的独立副本上，核对退出码、就绪结果、具体检查项及文件内容和权限。有效配置应通过，后两种应失败，均不得改写存储。
- `cross_mode_refusals` 分别用单机和多人模式尝试打开另一模式的非空目录。两次都应在发布监听信息前因存储类型不符退出。核对两个邮件目录内容与权限，再以正确配置重开多人目录核对两人的邮件。
- `browser_timeout` 使用无头 Chromium。模拟代理在两位测试用户之间切换，Playwright 暂停一次手动刷新产生的 `/me/mailbox` 请求，既不伪造响应也不主动中断。等待页面约十秒的自身超时，核对旧列表与详情已清空。再次刷新后只允许显示另一人的邮件。记录从拦截请求到观察到不可用提示的毫秒数，9 至 20 秒是本机观察容差。
- 不传 `--chrome` 时该项为 `null`。需要浏览器时，`BROWSER_DIR` 指向已按 `tests/browser/bun.lock` 安装依赖的目录，`CHROME_BIN` 指向本机程序。离线测试命令为 `python3 -B -m unittest discover -s tests/multiuser/rehearsal -p 'test_api_check.py'`。

实际使用的是本机评审程序和新建邮箱。上游身份、网络停滞和场景配置均为模拟。真实前后台切换和 401 仍由有头检查覆盖。此检查不签认部署、不修改公开门禁。
