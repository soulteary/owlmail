# P05 · 多人候选验收

[English](Acceptance.md) · [本机 CLI](candidate/README.zh-CN.md) · [浏览器](browser/README.zh-CN.md) · [U3](Candidate-CLI.zh-CN.md)

## 公开 CI 与 SIM-01

[公开作业](../../.github/workflows/integration-examples.yml)使用仓库内的示例和合成记录。使用 Python 3.9+，在源码根目录可离线复跑以下检查。

```sh
python3 -B -m unittest discover -s tests/multiuser -p 'test_u3.py'
python3 -B -m unittest discover -s tests/multiuser -p 'test_native*.py'
python3 -B -m unittest discover -s tests/multiuser/candidate
python3 -B tests/multiuser/native_delivery.py --mock
python3 -B -m unittest discover -s scripts/release
```

这些命令不接触候选程序、容器引擎和目标部署。`mock_consistent` 仅表示 SIM-01 中生产者、任务、账本、副本和回写能够对账。真实首信记录使用[五组脱敏字段](native_delivery.example.json)，由部署方从各自来源独立采集。

## 隔离评审分支

在应用了 P04 的独立副本中运行，使用与候选一致的 OpenAPI JSON/YAML。只给验收程序传入 `--explicit-only`，OwlMail 本身没有这个开关。公开版对照应拒绝多人启动。评审候选只接受 `explicit-history`，拒绝 `verified-email` 及其余 24 组无效配置。恢复后保留旧信的隔离状态，验证已读、配额、删除、再次收信和二次重启。原有双策略实验继续单独核对延期归并。

```sh
python3 -B tests/multiuser/candidate/verify.py --candidate "$CANDIDATE" --gated "$GATED" --explicit-only
python3 -B tests/multiuser/native_probe.py --image "$IMAGE" --binary-sha256 "$IMAGE_BINARY_SHA256"
python3 -B tests/multiuser/browser/run.py --binary "$CANDIDATE" --chrome "$CHROME_BIN" --browser-dir "$BROWSER_DIR" --explicit-only
python3 -B tests/multiuser/u3.py --stargate "$STARGATE" --phorge "$PHORGE" --gorge "$GORGE" --image "$IMAGE" --sha256 "$IMAGE_BINARY_SHA256" --explicit-only
```

- 浏览器先验证无控权时列表为空，再为 A、B 分别建立未来路由，随后投递。核对真实前后台切换、请求中断、身份变化、401 和单机 WebSocket。
- U3 在独占网段串行运行 U2、U1，每次生成新的项目和卷。[单策略覆盖文件](compose.explicit.yaml)将第二后端置于断网的反例配置中。要求其在创建控制库前因策略错误退出。转发、业务投递、地址轮换和停机检查仅面向第一个后端。旧版双策略实验仅供隔离比较。
- U2 使用脚本驱动的 legacy worker，U1 使用共享 Mailpit。两者都不能代替目标部署的原生调度、独立验信及签认。不得把已有项目、邮箱目录或数据卷提供给这些实验。

## 受限作业

[受限工作流](../../.github/workflows/multiuser-acceptance.yml)仅在私有评审仓库的受保护分支手动执行。为 `multiuser-acceptance` 环境设置独立审核人和允许的分支，使用带 `owlmail-acceptance` 标签的独占、一次性、非 root Linux 执行器。预装 Go、Python 3.10+、SQLite、OpenSSL、支持 bcrypt 的 `htpasswd`、Node、桌面 Chromium、Xvfb、Docker 和支持 `!override` 的 Compose。准备按 `tests/browser/bun.lock` 安装的 Playwright 依赖。运行时只使用隔离网络和只读输入，构建上游依赖时按需访问软件源。

在该环境设置以下变量，文件和源码目录均须在工作树外使用绝对路径。

| 变量 | 内容 |
|---|---|
| `REVIEW_COMMIT` | 将要执行的已核对提交，必须与本次工作流提交一致 |
| `CLI`、`CLI_SHA256` | 下载版同平台可执行文件及其 SHA-256。工作流核对程序的 Git 元数据 |
| `CANDIDATE`、`GATED`、`GATED_SHA256` | 同平台的镜像内程序副本、旧版对照程序及对照 SHA-256 |
| `IMAGE`、`IMAGE_BINARY_SHA256` | 已在本机的 `仓库名@sha256:平台清单摘要` 和镜像内程序的 SHA-256。`CANDIDATE` 必须与该程序相同 |
| `CHROME_BIN`、`BROWSER_DIR` | 浏览器可执行文件、含 `node_modules` 的独立测试目录 |
| `STARGATE`、`PHORGE`、`GORGE` | [固定版本](../../examples/multiuser/u0/versions.json)的干净本地源码树 |
| `INVENTORY`、`EVIDENCE` | [目标清单](preflight/target.example.json)的已填写副本和五组脱敏首信记录，禁止使用模拟数据 |

受限作业核对脱敏记录与平台、程序和 OCI 清单。原生探针加上 `--review-commit "$REVIEW_COMMIT"`，在启动前检查镜像的 OCI revision 与 version 标签是否分别等于评审提交和工作树的 VERSION。结束后复核程序摘要。若下载版与镜像内程序摘要不同，分别执行本机 CLI 和浏览器测试。所有必需检查都须完成，通过后仍需人工复核。不上传浏览器状态、用户信息、邮件、日志、展开的 Compose 配置或候选制品。业务结果不明时先对账，不自动补发。

## 探针与首封通知的取证边界

[原生探针](native_probe.py)只接受本地不可变镜像 ID 或仓库摘要，禁止拉取和使用已有卷。它在启动前核对镜像内程序的实际字节，使用合成 TLS 和 SMTP 配置。程序以 UID/GID 1000 和 PID 1 运行。默认探针检查镜像的健康命令、调度参数和实际自动执行记录，并独立检查存活、就绪及个人 API。邮件目录暂时不可写时，服务必须存活且不就绪。此后恢复写权限、停止并重启同一个临时容器，再次检查自动调度。

在本地 Podman 上先加 `--engine podman` 测默认行为。如需对照，再额外加 `--explicit-health`。两份报告分别记录 `probe` 与 `packaged_metadata`。显式参数只能用于比较，不能抵消默认配置的失败。身份和 SMTP 收信由同一程序摘要的 CLI 和浏览器检查另行覆盖。

[首封通知校验器](native_delivery.py)只读取本地脱敏文件。用 [P01](preflight/evidence.zh-CN.md) 的 `--inventory-sha256` 固定同批清单。按模板分别填写生产者、消费者、账本、收件和回写的五个独立 `source_ref`。同一对象沿用同一代号。首封通知发送给参与者 B，收件端对解码后的正文与 ICS 附件字节独立计算 SHA-256，与生产端约定的相同字节口径核对。只记录摘要和代号，不录入正文、地址或认证资料。

```sh
python3 -B tests/multiuser/native_delivery.py --inventory "$INVENTORY" --evidence "$EVIDENCE" --binary-sha256 "$IMAGE_BINARY_SHA256"
```

只有一次尝试、一份正确副本、终态接受、回写修订一致且无待回写时，完整目标记录才可进入人工复核。校验器不连接目标、不代发邮件、不补发结果未知的任务，也不签认。
