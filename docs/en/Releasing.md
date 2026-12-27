# Release process

This guide is for OwlMail maintainers. A release is identified by a signed or
annotated semantic-version tag such as `v0.17.0`. GitHub release binaries and
container images must be built from that same tag.

## Sources of truth

- `VERSION` records the current documentation version, including prereleases without the `v`
  prefix. A release tag must match this value.
- `CHANGELOG.md` records user-visible changes.
- `docs/en/Release-X.Y.Z.md` is the curated English release body.
- `docs/zh-CN/Release-X.Y.Z.md` is the corresponding Chinese release note.
- `.github/workflows/release.yml` builds formal binaries, license/notice bundles,
  checksums, per-binary SBOMs, provenance, signatures, and multi-architecture release images from
  tags.
- `.github/workflows/docker.yml` publishes development `main` and `sha-*`
  snapshots only from `refs/heads/main`, including manual runs. It never updates
  `latest` or SemVer aliases; the formal release workflow owns those tags.

The release workflow prepends the curated English note to GitHub's generated
change list. It refuses manual runs for a missing tag or missing release-note
file.

## Pre-release checklist

- [ ] All feature, fix, dependency, report-card, and release-documentation PRs are merged.
- [ ] `VERSION` matches the version being tagged and the current README examples.
- [ ] `CHANGELOG.md` and both language release notes describe the final diff from the previous tag.
- [ ] No release note contains unresolved placeholders or unsupported compatibility claims.
- [ ] Required checks on the exact `main` commit are green.
- [ ] `go test -race ./...`, `go vet ./...`, `go mod verify`, browser tests, and documentation tests pass.
- [ ] `govulncheck ./...` reports no reachable vulnerability, or every exception is documented.
- [ ] `.bun-version` and the release workflow's pinned Go, Bun, and
  `govulncheck` versions match the intended release toolchain.
- [ ] A multi-architecture Docker build succeeds.
- [ ] The complete mail directory has been backed up for any upgrade smoke test using persistent data.

- [ ] Check browser `Origin` validation for the Web UI, API, WebSocket and MCP.
  Test the documented `*` opt-out with the default tools. With a client policy or any optional
  HTTP tool enabled, verify that `*` in either origin list prevents startup.
- [ ] Confirm that startup fails if the SMTPS listener cannot bind.
- [ ] Replay the fuzz seed corpora and check that current examples match `VERSION`.

## Create the release tag

Update local `main`, record the exact commit, then create one annotated tag:

The commands use `v0.17.0` as a syntax example. Confirm that the chosen version
has not already been published and that `VERSION` and both release notes match
before running them.

```bash
git switch main
git pull --ff-only
git status --short
git rev-parse HEAD
git tag -a v0.17.0 -m "OwlMail v0.17.0"
git push origin v0.17.0
```

Do not move or reuse a published release tag. If a release needs a correction,
make a new patch version.

## Standalone publication for 0.17.0

Pushing the Git tag starts [the active release workflow](../../.github/workflows/release.yml).
The [public scope check](../../scripts/release/public_scope.py) must pass.
Normal binaries and images continue to refuse `-mode multiuser`. The private
P03 template at the end of this guide is inactive. This release needs no P03
storage URLs, approval digests or `archive_sha256` input.

1. Check the tagged source, dependencies, formatting, `go vet`, Go race tests,
   `govulncheck`, browser assets and documentation. Verify the five binaries,
   their VCS metadata, SPDX SBOMs, notices, checksums and signatures.
2. Upload the multi-platform image to GHCR by digest without assigning a
   version tag. Treat this image as public. Keep review-only builds out of
   this workflow.
3. Run the image by digest on native `linux/amd64` and `linux/arm64` runners.
   Inspect the built-in `/app/owlmail healthcheck --container` command.
   Start without health overrides and verify that the engine reports
   `healthy`. Check readiness and compare the reported version and commit
   with the Git tag. A manual probe alone cannot confirm scheduling.
4. Only after both checks pass, assign the exact version and any eligible
   aliases to that same digest. Verify the signature, provenance and image
   index before using the image. Record the digest and probe results after
   publication.

If a check fails, inspect the run and check GitHub Releases and GHCR for
partial publication. Retry only an unpublished version, at the same tag
and commit. The manual ref and version must match to keep the OIDC identity
bound to the tag.

```bash
gh workflow run release.yml --ref v0.17.0 -f version=v0.17.0
```

For a deployment rollback, stop writes, reconcile outstanding relay jobs and
restore the previous binary, configuration and backup in isolation. Follow
the [0.17.0 rollback instructions](Release-0.17.0.md#upgrade-compatibility-and-rollback)
before re-enabling MCP on an older version.

Before building, the workflow queries GHCR and fails closed if the exact version
tag already exists. A manual retry is therefore valid only before that image has
been published; after publication, make a new patch release instead of replacing
the existing artifact. The release workflow does not republish the default
branch's `sha-*` alias.

The workflow updates `latest`, major, and minor aliases only when the requested
tag is still the repository's newest stable SemVer tag, so an operational retry
cannot downgrade users of moving image tags. Immediately before generating the
image tags, the workflow fetches the remote tags and revalidates this condition.
The metadata action's automatic `latest` flavor is disabled so only the
explicitly guarded alias can be published.

## Verify published artifacts

In addition to GitHub's automatic source archives, a release made with the
current workflow contains:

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

The license archive is produced by the current workflow; historical releases
such as the original `v0.10.1` do not gain it retroactively.

Download all files into an empty directory and verify them:

```bash
sha256sum -c checksums.txt
gh attestation verify owlmail-linux-amd64 --repo soulteary/owlmail
cosign verify-blob \
  --bundle checksums.txt.sigstore.json \
  --certificate-identity-regexp '^https://github.com/soulteary/owlmail/.github/workflows/release.yml@refs/tags/v' \
  --certificate-oidc-issuer https://token.actions.githubusercontent.com \
  checksums.txt
```

The checksum manifest and GitHub provenance attestations cover all five
executables, all five adjacent `*.spdx.json` SBOMs, and the license archive.

### License and notice distribution

Extract `owlmail-licenses.tar.gz` alongside downloaded binaries. Its
`owlmail-licenses/` directory includes the unchanged project `LICENSE`, exact
upstream license and notice files, a combined `THIRD_PARTY_NOTICES.txt`, and
`manifest.json` recording target platforms, Go version, module versions, and
SHA-256 hashes. Preserve those texts when redistributing the binary.

The generator inspects runtime imports with CGO disabled for all five release
platforms, including package-specific and Go-vendored terms. It fails if a
required license is absent or empty. Regenerate in a new or empty directory:

```bash
go run ./scripts/license-bundle -output dist/licenses
```

Main-branch build snapshots include `dist/licenses/`. Images built from this
source include the target-specific bundle at `/usr/share/licenses/owlmail/`.
The bundle covers OwlMail and its Go dependencies; base-image operating-system
packages retain their own terms. Upstream root notices are kept in full and
may mention optional or test components as well.

### Binary smoke test

Smoke-test at least one binary:

```bash
chmod +x owlmail-linux-amd64
./owlmail-linux-amd64 -smtp 11025 -web 11080
curl --fail http://localhost:11080/healthz
curl --fail http://localhost:11080/api/v1/version
```

Stop the smoke-test process after both endpoints and one SMTP receipt succeed.

## Verify container publication

After the stable `v0.17.0` release workflow completes, verify the exact `0.17.0` tag, both target architectures, and the eligible stable aliases `0.17`, `0`, and `latest` against the release digest. Prereleases such as `v0.14.0-alpha.1` must not move those aliases. `main` and `sha-*` remain development snapshots.

```bash
docker buildx imagetools inspect ghcr.io/soulteary/owlmail:0.17.0
cosign verify \
  --certificate-identity-regexp '^https://github.com/soulteary/owlmail/.github/workflows/release.yml@refs/tags/v' \
  --certificate-oidc-issuer https://token.actions.githubusercontent.com \
  ghcr.io/soulteary/owlmail:0.17.0
docker run --rm \
  -p 127.0.0.1:11025:1025 \
  -p 127.0.0.1:11080:1080 \
  ghcr.io/soulteary/owlmail:0.17.0
```

Confirm the manifest lists `linux/amd64` and `linux/arm64`, then repeat the
health, version, and SMTP smoke tests against the container. The manifest also
has BuildKit SBOM and maximum-mode provenance attestations, a GitHub provenance
attestation, and explicit OCI source, revision, version, and MIT license labels.

## Post-release checklist

- [ ] GitHub marks `v0.17.0` as a stable release only after authorized publication; prereleases remain separate.
- [ ] The curated note appears before the generated pull-request list.
- [ ] Every binary, SBOM, checksum, signature bundle, and GitHub attestation is
  downloadable or discoverable and verified.
- [ ] Container version and moving tags resolve to the expected manifest.
- [ ] The published multi-architecture manifest digest is recorded for exact deployments.
- [ ] The release image's Cosign signature and OCI attestations verify.
- [ ] Go installation with `@v0.17.0` succeeds on the documented Go version.
- [ ] README and release-note installation commands resolve.
- [ ] Any release failure or known limitation is added to the release body and changelog.

## P03 private staging template for future use

The [P03 workflow template](../../scripts/release/p03/release.yml) is stored
outside `.github/workflows/`. GitHub Actions does not run it. The rest of
this section applies only to a future release that explicitly adopts the
template as `.github/workflows/release.yml` after review. In its examples,
`APPROVED_TAG` must name a tag that actually contains the activated workflow.
Do not use the P03 dispatch command for 0.17.0.

Provision three **protected environments** before using the workflow. Restrict them to reviewed release tags, require independent reviewers, prevent self-review and restrict environment administration. Use separate short-lived, single-object HTTPS capabilities. Store them only in the named environments. Never put a download URL, token or actual approval record in a dispatch input, log, commit or public artifact.

| Environment | Environment secrets | Responsibility |
|---|---|---|
| `release-stage` | `STAGE_PUT_URL` | Write once to a new private object. Require conditional PUT (`If-None-Match: *`), no anonymous GET, no overwrite, no redirects |
| `release-review` | `STAGE_GET_URL`, `QA_ACCEPTED_SHA256` | Read only. An independent reviewer records the accepted archive SHA-256 after verifying this exact candidate |
| `release-publish` | `STAGE_GET_URL`, `RELEASE_APPROVED_SHA256` | Read only. The release owner separately authorizes distribution of that same digest |

A tag push only stages the release. A manual request at the same tag without `archive_sha256` retries staging into a fresh object. The tag-bound job checks dependencies, formatting, `go vet`, race-enabled tests, `govulncheck`, Bun checks and executable metadata. It builds with the commit's UTC timestamp for both CLI and image, captures five executables with SPDX SBOMs, notices, checksums and a private two-platform OCI archive with provenance. Public Actions artifacts and Docker build records are disabled for staging. Source, tag, run logs and archive digest can be public. Keep private review code off public refs and away from the main branch snapshot workflows.

In an isolated checkout at the same tag, retrieve the private archive from controlled storage. Set `TAG`, `ARCHIVE`, `ACCEPTED_SHA256` (from an independent record) and `NEW_DIRECTORY` (a fresh private path outside the checkout). The following command does not execute the packaged programs.

```bash
python3 -B scripts/release/bundle.py verify --tag "$TAG" --archive "$ARCHIVE" \
  --sha256 "$ACCEPTED_SHA256" --output "$NEW_DIRECTORY"
```

Compare `manifest.json` against the accepted commit, dependencies, platform manifests and per-platform `/app/owlmail` bytes. Record any required CLI, browser, native image and recovery checks separately. For multiuser releases bind T02, T16 and T17 decisions to this exact configuration and candidate. Any rebuild or drift requires renewed review. CI cannot grant a deployment decision.

After acceptance, an authorized maintainer requests promotion at the tag. **Never rerun a published tag.**

```bash
gh workflow run release.yml --ref "$APPROVED_TAG" -f version="$APPROVED_TAG" \
  -f archive_sha256="$ACCEPTED_SHA256"
```

Both protected jobs independently download and recheck the original against their own recorded digest and the dispatch input. Only the publishing job has write and signing permissions. It signs the checksums, issues GitHub attestations, copies the complete OCI index with digest preservation, verifies registry digests and signs the exact index. It never rebuilds. Keep the storage object and review receipts until verification is complete. A partial publication calls for manual reconciliation before another release.

The offline SIM-Orchard / SIM-01 drift tests use synthetic bytes and require Python 3.9+ with Bash. Run `python3 -B -m unittest discover -s scripts/release`. This exercises neither external storage nor GitHub approvals, signing or publication.
