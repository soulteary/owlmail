# SIM-01 isolated CLI builds

[简体中文](build-pair.zh-CN.md) · [Local process checks](README.md) · [Deployment evidence](../preflight/release.md)

[P02](build_pair.py) produces two private CLI builds for the [SIM-Orchard rehearsal](../preflight/README.md). The gated build uses the published v0.16.0 tree. The candidate reproduces the lab change to `internal/config/mode.go` in a disposable repository. It retains declarative validation, SMTP account checks and proxy identity requirements. Both builds use the normal CLI without test tags. The tool never runs the binaries, changes the source checkout, publishes files or approves deployment.

## Reproduce on a private build host

Use a POSIX host, Python 3.9+, Git 2.28+, Go 1.27.5, and a populated Go module cache for the tagged source. Use a local Git checkout containing the annotated tag `v0.16.0`. A source ZIP alone lacks the tag object. Run from the project root with publishing credentials absent. Use a private, executable temporary filesystem outside the checkout.

```sh
review=$(mktemp -d /tmp/owlmail-p02.XXXXXXXX)
python3 -B tests/multiuser/candidate/build_pair.py --output "$review/pair"
python3 -B tests/multiuser/preflight/batch17.py --pair "$review/pair"
```

The output must be a new absolute path with an existing parent. Missing dependencies, a moved tag, unexpected source changes or invalid build metadata stop the build. The tag object, commit and tree must match the recorded release. This check uses fixed object IDs. Release signature verification is a separate step.

The scratch repository reads only local Git objects. The build disables Go module downloads, workspace overrides and automatic toolchain downloads. It runs `go mod verify` and fixes build metadata to the tag timestamp, 2026-12-26 16:36:55 UTC. The candidate commit exists only in the disposable repository. Its local ID can be reproduced by rerunning P02. No application source change is written to the original checkout.

## Check the output

The batch checker compares the normalized JSON manifest against the independently recorded SIM-01 build, then checks each binary digest and its embedded metadata. A changed manifest or executable needs independent review before it can become a new baseline.

- `manifest.json` records the toolchain, source objects, dependency hashes, application versions, candidate diff digest, normalized build arguments, file sizes and SHA-256 values. The recorded time identifies the fixed build input.
- `gated/` and `candidate/` each contain `owlmail-darwin-arm64` and `owlmail-linux-arm64`. Each executable must identify its own clean revision and target. The application versions use the suffixes `-p02-gated` and `-p02-candidate`.
- The batch report checks the four files without running them. Expect `tasks.P02.status` to be `local_files_checked`. The earlier T17 text fixtures remain separate. Keep all binaries private and use only disposable, isolated services with synthetic data. Passing the local check does not freeze a release candidate.

For a separate process test on a private macOS arm64 host, follow the [runner prerequisites](README.md#run) and use the same review directory.

```sh
python3 -B tests/multiuser/candidate/verify.py \
  --candidate "$review/pair/candidate/owlmail-darwin-arm64" \
  --gated "$review/pair/gated/owlmail-darwin-arm64"
```

The offline unit tests require Python only. They use simulated build data.

```sh
python3 -B -m unittest discover -s tests/multiuser/candidate
```

## Replay the seven-message history

On a dedicated macOS arm64 test host, reuse the private directory and local process requirements above with Go 1.27.5 on PATH.

```sh
python3 -B tests/multiuser/candidate/verify_history.py --pair "$review/pair"
```

The [history test](verify_history.py) checks the P02 pair, then uses synthetic identities, disposable credentials, loopback HTTP and STARTTLS to replay SIM-01 under `explicit-history`. Block routes, rotate addresses, reassign future mail and restart. Expect A/B counts of 0/0, then 1/1 and finally 2/2 with three isolated messages. The local identities and addresses are lab aliases. Target ownership and storage performance require separate evidence.
