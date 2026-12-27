# T17.2 · Linux ARM64 原生镜像预演

[English](image_check.md) · [联合预演](README.zh-CN.md) · [运行程序](image_check.py) · [OCI 复核](image_check_oci.py)

可选 Podman 预演使用固定的 P04 Linux ARM64 程序、SIM-01 改绑后的双人身份与 `explicit-history` 策略。在指定本地基础镜像上替换程序，得到隔离评审镜像。未构建公开发行版 Dockerfile，也不推送镜像。

## 本机复验

需要 ARM64 主机、Linux ARM64 Podman 引擎、Python 3.9 以上版本、OpenSSL 和 `htpasswd`。本机须已有运行程序中 `BASE`、`PYTHON` 对应的两份镜像，脚本禁用拉取。参照[联合预演](README.zh-CN.md)构建 Linux P04 程序并将路径存入 `CANDIDATE`。在仓库根目录执行，使用工作树外的私有临时目录。Podman 虚拟机须支持自动调度健康检查。

```sh
umask 077
scratch=$(mktemp -d)
python3 -B tests/multiuser/rehearsal/image_check.py \
  --candidate "$CANDIDATE" --layout "$scratch/layout" > "$scratch/result.json"
```

单独留存结果中的 `oci.index_digest`。将留存值赋给 `INDEX_DIGEST`，可在不运行容器、无需网络的环境中重新核对布局。

```sh
python3 -B tests/multiuser/rehearsal/image_check.py \
  --layout "$scratch/layout" --verify-index "$INDEX_DIGEST"
```

## 核对结果

- `image_id` 应等于 `oci.config_digest`。Podman 直接导出 OCI 时可能丢失 Docker 健康检查指令。这里保留 Docker 归档的原始配置与顺序一致的未压缩镜像层，生成单平台 OCI 布局，核对健康参数和最后一层的程序。引擎内清单与离线 OCI 清单分别记录摘要。未验证镜像仓库或其他运行时。
- `probes.default` 使用镜像内指令，`probes.explicit` 另以 Podman 参数显式指定。每组使用独立临时卷，关闭外部网络，不映射端口，根文件系统只读。短时初始化进程准备卷后，OwlMail 以 PID 1、UID/GID 1000 运行。仅实验客户端共享回环网络。
- 每组在启动与重启后分别等待一次新的自动探针成功，另执行 `healthcheck --container`，增加 `--ready` 核对就绪。取消实验邮件目录写权限时，就绪必须失败，存活必须保持。恢复权限并等到就绪后才投递。
- [客户端](image_check_client.py)核对两位模拟用户登录，通过认证的隐式 TLS 给 B 投递一封邮件。正常停止并重启后先复核原信，再投递第二封。A 始终没有邮件，B 最终恰有两封，逐字节核对原文。客户端、临时证书及配置均不进入镜像。
- 脚本清理本轮容器、卷和本地镜像标签。OCI 布局仅限私有保存。通过预演不构成真实部署签认、生产恢复目标验收或公开发布授权。
