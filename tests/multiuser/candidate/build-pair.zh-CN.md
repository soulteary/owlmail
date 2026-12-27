# SIM-01 隔离构建两套 CLI

[English](build-pair.md) · [本机进程验收](README.zh-CN.md) · [部署证据](../preflight/release.zh-CN.md)

[P02 构建工具](build_pair.py)为 [SIM-Orchard 预演](../preflight/README.zh-CN.md)生成两套私有程序。对照程序使用正式 v0.16.0 源码树。候选程序仅在一次性仓库重现此前实验对 `internal/config/mode.go` 的调整，仍执行配置、SMTP 系统账号与可信代理身份检查。两者均使用普通 CLI 构建，无测试标签。工具不会运行程序、修改原工作树、发布文件或批准部署。

## 在私有构建机复现

准备 POSIX 系统、Python 3.9+、Git 2.28+、Go 1.27.5，以及对应标签所需的本地 Go 依赖缓存。需要包含附注标签 `v0.16.0` 的 Git 仓库，单独的源码 ZIP 缺少标签对象。在无发布凭据的环境中，从项目根目录运行。选用仓库外允许执行文件的私有临时目录。

```sh
review=$(mktemp -d /tmp/owlmail-p02.XXXXXXXX)
python3 -B tests/multiuser/candidate/build_pair.py --output "$review/pair"
python3 -B tests/multiuser/preflight/batch17.py --pair "$review/pair"
```

输出必须是尚不存在的绝对路径，父目录须已存在。缺依赖、标签变化、源码差异超出预期或程序元数据不符都会中止。工具依据正式发布记录核对标签对象、提交和代码树。正式发布时另行验证签名。

临时仓库只读取本地 Git 对象。构建时关闭模块下载、工作区覆盖和工具链自动下载，执行 `go mod verify`。构建时间固定为标签时间 2026-12-26 16:36:55 UTC。候选提交仅存在于临时仓库，重跑可复现其本地编号。原始工作树中的应用代码保持不变。

## 核对输出

批次校验器将规范化后的 JSON 清单与单独留存的 SIM-01 构建基线对照，再逐一核对程序摘要和内嵌元数据。清单或程序发生变化时，须独立复核后才能采用新基线。

- `manifest.json` 记录工具链、源码对象、依赖摘要、程序版本、候选差异摘要、规范化构建参数、文件大小和 SHA-256。其中的时间是固定构建输入，不代表实际执行耗时。
- `gated/` 和 `candidate/` 目录各有 `owlmail-darwin-arm64` 与 `owlmail-linux-arm64`。程序必须带有匹配的干净源码修订和目标平台。两个应用版本后缀分别是 `-p02-gated` 与 `-p02-candidate`。
- 批次报告仅读取四个程序，预期 `tasks.P02.status` 为 `local_files_checked`。历史 T17 文本样本单独保留。程序只供私有一次性环境使用，数据仅限模拟。本次核验不冻结正式候选。

在私有 macOS arm64 环境另行运行进程验收时，先核对[工具要求](README.zh-CN.md#运行)，然后沿用同一评审目录。

```sh
python3 -B tests/multiuser/candidate/verify.py \
  --candidate "$review/pair/candidate/owlmail-darwin-arm64" \
  --gated "$review/pair/gated/owlmail-darwin-arm64"
```

离线单元测试只依赖 Python，使用模拟构建数据。

```sh
python3 -B -m unittest discover -s tests/multiuser/candidate
```

## 复核七封邮件的历史归属

在独占的 macOS arm64 测试环境，沿用上述临时评审目录和本机进程验收依赖，另运行以下命令。需要 Go 1.27.5 在 PATH 中。

```sh
python3 -B tests/multiuser/candidate/verify_history.py --pair "$review/pair"
```

[七封信复验](verify_history.py)核对 P02 两套程序，使用合成身份、临时凭据、回环 HTTP 和 STARTTLS，按 SIM-01 的 `explicit-history` 路由序列完成阻断、换址、重新分配和重启。预期 A/B 从 0/0 经 1/1 到 2/2，另 3 封隔离。地址和主体使用本机实验代号。此结果不证明真实上游控权或目标存储性能。
