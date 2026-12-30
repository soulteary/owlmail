# 发布流程

本文面向 OwlMail 维护者。每个发布版本由签名或附注的语义化版本标签标识，例如
`v0.17.1`。GitHub Release 二进制与容器镜像必须从同一个标签构建。

## 事实来源

- `VERSION` 记录不带 `v` 前缀的当前文档版本（包括预发布版本）；发布标签必须与该值一致。
- `CHANGELOG.md` 记录用户可感知的改动。
- `docs/en/Release-X.Y.Z.md` 是 GitHub Release 使用的英文发布正文。
- `docs/zh-CN/Release-X.Y.Z.md` 是对应的中文发布说明。
- `.github/workflows/release.yml` 从标签构建正式二进制、许可证与声明包、校验和、逐二进制 SBOM、
  来源证明、签名及多架构发布镜像。
- `.github/workflows/docker.yml` 只从 `refs/heads/main` 发布开发用 `main` 与
  `sha-*` 快照，手动运行也受同一限制。它不更新 `latest` 或 SemVer 别名；这些标签
  由正式发布工作流管理。

发布工作流会把英文策划版说明放在 GitHub 自动生成的变更列表之前。手动运行时，
如果版本标签或对应发布说明文件不存在，工作流会失败。

## 发布前检查

- [ ] 功能、修复、依赖、Go Report Card 与发布文档 PR 均已合并。
- [ ] `VERSION` 与准备创建的标签及 README 中的当前版本示例一致。
- [ ] `CHANGELOG.md` 及中英文发布说明覆盖从上一个标签开始的最终差异。
- [ ] 发布说明中没有未处理占位符或未经验证的兼容性承诺。
- [ ] 精确 `main` 提交上的必要检查均通过。
- [ ] `go test -race ./...`、`go vet ./...`、`go mod verify`、浏览器与文档测试通过。
- [ ] `govulncheck ./...` 没有可达漏洞，或每个例外都已记录。
- [ ] `.bun-version` 与发布工作流中固定的 Go、Bun、`govulncheck` 版本符合本次
  发布使用的工具链。
- [ ] 多架构 Docker 构建成功。
- [ ] 使用持久数据进行升级冒烟测试前，已备份完整邮件目录。

- [ ] 检查 Web 界面、API、WebSocket 和 MCP 的浏览器 `Origin` 校验。使用默认工具集时，
  验证文档所述的 `*` 关闭开关。配置客户端策略或启用任一 HTTP 扩展工具后，确认 Web 或 MCP 来源列表
  含有 `*` 时程序会拒绝启动。
- [ ] 确认 SMTPS 监听端口无法绑定时程序会拒绝启动。
- [ ] 重放模糊测试种子语料并确认通过，核对当前版本示例与 `VERSION` 一致。

## 创建发布标签

更新本地 `main`，记录准确提交，然后创建一个附注标签：

下方以 `v0.17.1` 演示命令语法；执行前应确认所选版本尚未发布，且 `VERSION`
与中英文发布说明一致。

```bash
git switch main
git pull --ff-only
git status --short
git rev-parse HEAD
git tag -a v0.17.1 -m "OwlMail v0.17.1"
git push origin v0.17.1
```

不要移动或复用已经发布的标签。如需修正，应创建新的补丁版本。

## 0.17.1 单机发布流程

推送 Git 标签会启动[当前发布工作流](../../.github/workflows/release.yml)，必须通过[公开范围检查](../../scripts/release/public_scope.py)。
正常二进制和镜像继续拒绝以 `-mode multiuser` 启动。文末的 P03 模板保留备用。
本次发布无需配置 P03 的私有存储、审批摘要或 `archive_sha256` 参数。

1. 在标签对应的提交上核对依赖、代码格式、`go vet`、Go 竞态测试、`govulncheck`、浏览器资源与文档。检查五个程序及其版本元数据、SPDX SBOM、声明包、校验和与签名。
2. 按摘要上传多架构镜像到 GHCR，此时不分配版本标签。按公开镜像处理，隔离评审版本不得进入此流程。
3. 在 `linux/amd64` 和 `linux/arm64` 原生运行器上按摘要启动镜像，检查内置命令 `/app/owlmail healthcheck --container`。保持镜像默认探针设置，确认引擎自动调度并报告 `healthy`。核对就绪状态、程序版本和标签提交。手动探针成功无法证明引擎已自动调度。
4. 两个平台均通过后，才为同一摘要添加准确版本标签及符合条件的别名。使用前复核签名、来源证明和镜像索引。发布后记录摘要与实际探针结果。

任一步失败后，先核对运行日志、GitHub Release 和 GHCR，确认哪些制品已经公开。
仅在尚未发布时，才可对同一标签和提交手动重试。手动请求的版本与 Git 引用必须匹配，确保 OIDC 身份绑定到该标签。

```bash
gh workflow run release.yml --ref v0.17.1 -f version=v0.17.1
```

部署回退时先停写，核对未决转发任务，在隔离目录恢复旧版程序、配置和备份。重新开启旧版 MCP 前请按 [0.17.1 回滚说明](Release-0.17.1.md#升级兼容性和回滚)核查权限。

构建前，工作流会查询 GHCR；如果准确版本标签已经存在，则以失败关闭方式停止。
因此，手动重试只适用于镜像尚未发布的阶段；镜像发布后如需修正，应创建新的补丁
版本，而不是覆盖已有制品。发布工作流也不会重新发布默认分支使用的 `sha-*` 别名。

只有请求标签仍是仓库中最新的稳定 SemVer 标签时，工作流才会更新 `latest`、主版本
和次版本别名，避免运维重试导致使用移动镜像标签的部署被降级。生成镜像标签前，
工作流会重新拉取远端标签并再次检查这个条件；同时禁用 metadata action 自动生成的
`latest`，因此只有显式守卫的别名能够发布。

## 验证发布文件

除 GitHub 自动生成的源码归档外，使用当前工作流发布的版本应包含：

- `checksums.txt`
- `checksums.txt.sigstore.json`
- `owlmail-linux-amd64`
- `owlmail-linux-amd64.spdx.json`
- `owlmail-linux-arm64`
- `owlmail-linux-arm64.spdx.json`
- `owlmail-darwin-amd64`
- `owlmail-darwin-amd64.spdx.json`
- `owlmail-darwin-arm64`
- `owlmail-darwin-arm64.spdx.json`
- `owlmail-windows-amd64.exe`
- `owlmail-windows-amd64.exe.spdx.json`
- `owlmail-licenses.tar.gz`

许可证归档由当前工作流生成；原始 `v0.10.1` 等历史版本不会自动补上该文件。

将全部文件下载到空目录并校验：

```bash
sha256sum -c checksums.txt
gh attestation verify owlmail-linux-amd64 --repo soulteary/owlmail
cosign verify-blob \
  --bundle checksums.txt.sigstore.json \
  --certificate-identity-regexp '^https://github.com/soulteary/owlmail/.github/workflows/release.yml@refs/tags/v' \
  --certificate-oidc-issuer https://token.actions.githubusercontent.com \
  checksums.txt
```

校验和清单与 GitHub provenance 同时覆盖 5 个可执行文件及其 5 个
`*.spdx.json` SBOM，以及许可证归档。

### 许可证与声明分发

将 `owlmail-licenses.tar.gz` 解压到下载的二进制旁。`owlmail-licenses/` 包含原样的
项目 `LICENSE`、准确依赖版本的原始许可证与声明、汇总的 `THIRD_PARTY_NOTICES.txt`，
以及记录目标平台、Go 版本、模块版本与 SHA-256 的 `manifest.json`。
再分发二进制时应一并保留这些文本。

生成器以关闭 CGO 的方式检查五个发布平台的实际运行时导入，包含包内独立许可与
Go 内置第三方条款；缺少必要许可或许可为空时会失败。使用新的或空目录重新生成：

```bash
go run ./scripts/license-bundle -output dist/licenses
```

主分支构建快照包含 `dist/licenses/`；从当前源码构建的镜像把对应平台的许可包保存
到 `/usr/share/licenses/owlmail/`。该包覆盖 OwlMail 与 Go 依赖，基础镜像中的系统
组件保留各自条款。上游根声明全文保留，因此可能也包含可选组件或测试组件的说明。

### 二进制冒烟测试

至少冒烟测试一个二进制：

```bash
chmod +x owlmail-linux-amd64
./owlmail-linux-amd64 -smtp 11025 -web 11080
curl --fail http://localhost:11080/healthz
curl --fail http://localhost:11080/api/v1/version
```

两个端点及一次 SMTP 收件均成功后，停止冒烟测试进程。

## 验证容器发布

稳定版 `v0.17.1` 的发布工作流完成后，检查精确镜像标签 `0.17.1`、两个目标架构及适用的稳定别名 `0.17`、`0`、`latest` 是否指向发布摘要。`v0.14.0-alpha.1` 等预发布不能移动稳定别名。`main` 与 `sha-*` 仍为开发快照。

```bash
docker buildx imagetools inspect ghcr.io/soulteary/owlmail:0.17.1
cosign verify \
  --certificate-identity-regexp '^https://github.com/soulteary/owlmail/.github/workflows/release.yml@refs/tags/v' \
  --certificate-oidc-issuer https://token.actions.githubusercontent.com \
  ghcr.io/soulteary/owlmail:0.17.1
docker run --rm \
  -p 127.0.0.1:11025:1025 \
  -p 127.0.0.1:11080:1080 \
  ghcr.io/soulteary/owlmail:0.17.1
```

确认清单包含 `linux/amd64` 与 `linux/arm64`，再对容器重复健康、版本和 SMTP
冒烟测试。镜像清单还应包含 BuildKit SBOM、最高模式 provenance、GitHub
provenance、Cosign 签名，以及明确的 OCI 来源、修订、版本和 MIT 许可证标签。

## 发布后检查

- [ ] 仅在获准发布后，GitHub 才将 `v0.17.1` 标记为稳定版；预发布保持独立。
- [ ] 策划版说明显示在自动生成的 PR 列表之前。
- [ ] 所有二进制、SBOM、校验和、签名包与 GitHub Attestation 均可下载或发现，
  并通过校验。
- [ ] 容器版本标签和移动标签指向预期清单。
- [ ] 已记录正式多架构清单的 digest，供精确部署使用。
- [ ] 发布镜像的 Cosign 签名与 OCI Attestation 通过验证。
- [ ] 使用文档要求的 Go 版本执行 `@v0.17.1` 安装成功。
- [ ] README 与发布说明中的安装命令均可解析。
- [ ] 所有发布失败或已知限制均已补充到发布正文与变更日志。

## P03 私有暂存流程保留模板

[P03 工作流模板](../../scripts/release/p03/release.yml)存放于 `.github/workflows/` 目录外，GitHub Actions 不会运行它。
以下步骤仅适用于未来经复核后明确启用该模板作为 `.github/workflows/release.yml` 的版本。
示例中的 `APPROVED_TAG` 必须指向已启用该流程的标签。0.17.1 不使用下方的 P03 分发命令。

使用新流程前，先配置**三个受保护环境**。限制为经过复核的发布标签，要求独立复核、禁止自行批准，并限制环境管理权限。分别签发短期、单对象 HTTPS 访问地址，只能写入对应环境的密钥。禁止在工作流入参、日志、提交或公开制品中放入下载地址、令牌或审批原件。

| 环境 | 环境密钥 | 职责 |
|---|---|---|
| `release-stage` | `STAGE_PUT_URL` | 向新的私有对象写入一次，强制条件写入 `If-None-Match: *`，禁止匿名读取、覆盖和重定向 |
| `release-review` | `STAGE_GET_URL`、`QA_ACCEPTED_SHA256` | 只读。独立复核人验证候选原件后，登记已验收的归档 SHA-256 |
| `release-publish` | `STAGE_GET_URL`、`RELEASE_APPROVED_SHA256` | 只读。发布负责人单独批准分发同一份摘要对应的制品 |

推送标签仅触发暂存。同标签手动运行且留空 `archive_sha256` 时，使用新对象重试暂存。构建作业检查依赖、格式、`go vet`、竞态测试、`govulncheck`、Bun 和程序元数据。CLI 与容器统一使用提交的 UTC 时间。归档包含五个程序、逐程序 SPDX SBOM、声明包、校验和与含来源证明的双平台 OCI 归档。暂存时关闭公开 Actions 制品及 Docker 构建记录上传。源码、标签、日志和归档摘要可能公开，私有评审代码应远离公开引用和主分支的快照工作流。

在检出同一标签的隔离环境中，从受限存储取回归档。设置 `TAG`、`ARCHIVE`、`ACCEPTED_SHA256`（从独立记录取得）及 `NEW_DIRECTORY`（仓库外的新私有目录）。以下命令仅核对归档，不执行程序。

```bash
python3 -B scripts/release/bundle.py verify --tag "$TAG" --archive "$ARCHIVE" \
  --sha256 "$ACCEPTED_SHA256" --output "$NEW_DIRECTORY"
```

逐项比对 `manifest.json` 中的提交、依赖、平台清单与各镜像内 `/app/owlmail` 的摘要。另行记录 CLI、浏览器、原生镜像和恢复验收。多人模式需要把 T02、T16、T17 决议关联到同一候选和配置。重建或漂移后须重新复核。CI 不授予部署资格。

验收后，由获准维护者在标签上请求分发。以下仅演示语法，**禁止重跑已发布标签**。

```bash
gh workflow run release.yml --ref "$APPROVED_TAG" -f version="$APPROVED_TAG" \
  -f archive_sha256="$ACCEPTED_SHA256"
```

验收和发布作业分别下载原件，逐一比对各自环境登记的摘要及入参。只有发布作业拥有写入与签名权限。它签名校验和、生成 GitHub 证明、保留摘要复制完整 OCI 索引、复核远端摘要并签名索引，全程不重建。验证完成前保留存储对象和验收回执。部分发布时先人工对账，再处理下一版本。

使用 Python 3.9+ 和 Bash 执行 `python3 -B -m unittest discover -s scripts/release`，可在本地重放 SIM-Orchard / SIM-01 的合成归档漂移测试。它不接触真实存储、GitHub 审批、签名或发布。
