# T17.2 · Native image rehearsal on Linux ARM64

[简体中文](image_check.zh-CN.md) · [SIM-01](README.md) · [Runner](image_check.py) · [OCI checks](image_check_oci.py)

The optional Podman run uses the exact P04 Linux ARM64 binary, the SIM-01 post-reassignment identities and the `explicit-history` policy. It builds a private review image by replacing the program in a pinned local base. It neither builds the public release Dockerfile nor publishes an image.

## Run locally

Use an ARM64 workstation with a Linux ARM64 Podman engine, Python 3.9+, OpenSSL and `htpasswd`. The two existing local image IDs must match `BASE` and `PYTHON` in the runner. Base and client pulls are disabled. Start in the repository root with `CANDIDATE` pointing to the Linux P04 build described in the [joint rehearsal](README.md). Keep the new layout in private temporary storage outside the checkout. A Podman machine must have its own automatic health scheduling enabled.

```sh
umask 077
scratch=$(mktemp -d)
python3 -B tests/multiuser/rehearsal/image_check.py \
  --candidate "$CANDIDATE" --layout "$scratch/layout" > "$scratch/result.json"
```

Store the reported `oci.index_digest` with the local evidence. To verify the layout again using that independently retained value, run the following command. Verification requires neither a container engine nor network access.

```sh
python3 -B tests/multiuser/rehearsal/image_check.py \
  --layout "$scratch/layout" --verify-index "$INDEX_DIGEST"
```

## Read the result

- `image_id` must equal `oci.config_digest`. Podman can discard the Docker health instruction during an OCI export. The runner builds a single-platform OCI layout from the Docker archive's original configuration and ordered uncompressed layers. It checks the stored health settings and the executable in the final layer. The local engine's manifest and the offline OCI manifest have separate digests. No registry or second runtime is tested.
- `probes.default` uses the packaged command. `probes.explicit` repeats it with explicit Podman options. Each case has a fresh volume, no external network, no published ports and a read-only root. A short preparatory process initializes the volume. OwlMail runs as PID 1 with UID/GID 1000. Only the test client shares its loopback network.
- Each case verifies a scheduled success on startup and again after restart, runs `healthcheck --container` and adds `--ready` for readiness. Removing write permission from the test mail directory must fail readiness while liveness succeeds. Restore permissions and wait for readiness before delivery.
- The [client](image_check_client.py) checks two synthetic logins and sends one message to B over authenticated implicit TLS. After a clean restart B must retain it. A second delivery must leave A with zero messages and B with exactly two, verified byte for byte. The client and lab credentials remain outside the image.
- The runner removes its containers, volumes and local image tag. Keep the layout private. A successful run does not approve a deployment, claim production recovery objectives or authorize a public release.
