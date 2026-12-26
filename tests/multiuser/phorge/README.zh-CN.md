# 双用户联调中的 Phorge 日历通知

[English](README.md) · [身份与收件箱测试](../README.zh-CN.md) · [固定版本](../../../examples/multiuser/u0/versions.json)

[构建脚本](build.py) 核对 Phorge 和 Gorge 的提交及工作树状态，导出完整 Phorge 源码，
使用 PHP 8.5.12。Phorge 查询账号时会生成头像，原有的本地和 SQL 文件引擎已改为只读。
因此镜像额外带有同一提交的 `gorge-file-storage`，只监听容器内回环地址，文件写入 tmpfs。
邮件通过内部网络 `notification` 上独立运行的 Gorge 邮件服务投递。

## 联调方法

构建需要 Python 3、Git、tar、Go 和原生 Linux amd64 或 arm64 容器引擎。
首次构建需联网。在 OwlMail 仓库根目录执行以下命令。

```sh
scratch="$(mktemp -d)"
export PHORGE_IMAGE="owlmail-u2-phorge:$(openssl rand -hex 12)"
python3 -B tests/multiuser/phorge/build.py --work "$scratch/build" --image "$PHORGE_IMAGE"
```

可传入 `--phorge` 和 `--gorge` 复用干净且版本一致的源码目录。
[Compose 叠加文件](compose.phorge.yaml) 在独立项目中添加 `phorge-db` 与 `phorge`。
调用方提供 `http://gorge:7080`，只接一个隔离的 SMTP 目标，关闭外部投递和备用服务。
运行阶段无需宿主端口、宿主目录或外部网络。每次实验都应新建独立项目。

1. 使用 `docker compose up -d --wait phorge` 启动应用依赖，数据库密码随机生成，保存在项目专属卷中。
2. 将本次 Gorge 的随机令牌（至少 16 个字符）通过标准输入交给
   `docker compose exec -T phorge /lab/control init`。配置只落在 tmpfs。
   该命令执行上游数据库迁移，并创建两个已批准且测试邮箱已验证的用户。
3. 当前策略的隔离收件端就绪后，执行 `docker compose exec -T phorge /lab/control notify pre-explicit`。
   支持 `pre-explicit`、`pre-verified`、`post-explicit`、`post-verified` 四个批次。
   始终使用同一个 Phorge 数据库。每批成功返回后再切换投递目标。
4. 父级联调结束后销毁临时项目和数据卷。批次失败时可能已投递部分邮件，脚本会拒绝重复执行。
   先核对实际收件结果，再准备新的实验环境。

## 验收范围

当前提交将日历列为预览应用，临时环境显式启用该类应用。[业务脚本](events.php)
通过原生日历新建事务创建三场私密会议，分别由 A 或 B 主持。仅主持人及受邀者可见，
逐人核对实际可见范围。主持人也收到通知，沿用 Phorge 默认的“自己的操作也通知本人”偏好。

[控制脚本](control) 通过原版 `bin/worker execute` 分两步消费 SQL 任务，
检查执行前的队列及执行后的归档。先处理三个 `PhabricatorApplicationTransactionPublishWorker` 任务，
再处理四个 `PhabricatorMetaMTAWorker` 任务，唯一外发适配器为原版 `PhabricatorMailGorgeAdapter`。
每个用户收到一次独立通知和一份共同通知。

成功时返回 JSON，逐项记录批次、任务数、受邀组合、收件角色、主题末尾标识、ICS 文件名和摘要。
共同通知的正文示例为 `Agenda U2-pre-explicit-AB.`，附件类型为 `text/calendar`。
接收端还需独立核对实际邮件。

此提交已停用旧 SQL 常驻调度器。测试在无竞争消费者的隔离项目中执行真实 SQL 队列及 PHP 业务 worker。
未覆盖生产环境的 Gorge 调度服务、租约、重试和原生持久投递账本。不能仅据发送端报告确认收件成功。
