# T16.2 · 双人通知浏览器核对

[English](browser_notifications.md) · [联合预演](README.zh-CN.md) · [个人 API](personal_notifications.zh-CN.md) · [Playwright 安装](../../browser/README.md)

在本机隔离环境按联合预演说明准备两份固定的 ARM64 程序。安装 Node.js 和 `tests/browser` 锁定版本的 Playwright。将 `CHROME_BIN` 设为可信本机 Chromium 或 Chrome 可执行文件的绝对路径，或将 `PLAYWRIGHT_BROWSERS_PATH` 设为配套浏览器缓存的绝对路径。每次运行会创建独立临时主目录。使用单独的依赖目录时，将 `NODE_PATH` 设为其中 `node_modules` 的绝对路径。

```sh
python3 -B tests/multiuser/rehearsal/run.py --candidate "$CANDIDATE" --gated "$GATED" --browser
```

仅显式指定 `--browser` 才启动无头 Chromium。指定后若浏览器不可用或观察不符，整轮失败。离线预演和 Linux 卷预演无需浏览器。`browser` 为 `null` 表示未运行这项检查。此处观察每个阶段的界面快照，真实后台标签页和轮询由[另一组桌面测试](../browser/README.zh-CN.md)覆盖。

## 六次快照

查看 `loopback["T16.2"].browser`。每个阶段为两名模拟参与者各建一个独立浏览器上下文，只允许请求临时回环地址的 GET 操作。标记已读和删除由个人 API 测试执行。

| 阶段 | 可见 A/B | 已读 A/B | 日历附件 A/B |
|---|---|---|---|
| `first_login` 首登验证后 | 0/0 | 0/0 | 0/0 |
| `post` 第二批送达 | 2/2 | 0/0 | 2/2 |
| `control` 加入 To/Cc 对照信 | 3/3 | 0/0 | 2/2 |
| `read` A 标记共同通知已读 | 3/3 | 1/0 | 2/2 |
| `deleted` A 删除共同通知 | 2/3 | 0/0 | 1/2 |
| `final` A 清理自己的对照信 | 1/3 | 0/0 | 1/2 |

[Playwright 脚本](../browser/notifications.cjs)检查双方绑定状态、预览总数、界面上的全部副本 ID、已读样式、HTML、纯文本及原文标签页。浏览器从详情页的附件链接取回日历，核对 ICS 文件名和内容。每个非空邮箱均通过页面请求完整 ZIP，[本机校验程序](browser_notifications.py)逐项核对归档成员及原文字节。此处验证浏览器接收的 HTTP 内容，未测试系统文件保存对话框。

公开结果只保留阶段、计数与核对状态。浏览器不接收 SMTP 账号材料。身份声明仍为模拟，`target_tested=false`。
