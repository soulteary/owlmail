# P03 staged release template

[release.yml](release.yml) is an **inactive template** for rehearsing private
staging, independent review and promotion of the same archive. GitHub Actions
runs the [standalone release workflow](../../../.github/workflows/release.yml).
For normal releases follow the [English guide](../../../docs/en/Releasing.md)
or the [Chinese guide](../../../docs/zh-CN/Releasing.md). Public builds keep
multiuser startup disabled.

Run the offline checks from the repository root with Python 3.9+ and Bash.

```sh
python3 -B -m unittest discover -s scripts/release
```

The checks use synthetic fixtures and simulated registry commands. They verify
the archive, platform manifests, approval digests and promotion order. They
do not create tags, access storage, authorize a deployment or publish images.

## Requirements for a future staged release

Before adopting the template, test it in an isolated repository with separate
protected environments. Limit deployments to reviewed release tags, require
independent reviewers and prevent self-approval. Use short-lived HTTPS access
to one private object. Keep access URLs and approval records out of logs,
dispatch inputs, commits and public artifacts.

| Environment | Environment secrets | Responsibility |
|---|---|---|
| `release-stage` | `STAGE_PUT_URL` | Upload a new private object with `If-None-Match: *`. Deny anonymous reads, overwrites and redirects. |
| `release-review` | `STAGE_GET_URL`, `QA_ACCEPTED_SHA256` | Independently verify the archive, its executables and the native images. Record the accepted SHA-256. |
| `release-publish` | `STAGE_GET_URL`, `RELEASE_APPROVED_SHA256` | Authorize distribution of that same archive in a separate review. |

The template expects to replace `.github/workflows/release.yml` in the isolated
repository. [bundle.py](../bundle.py) binds the active workflow, tag object,
commit, source tree and build inputs into the manifest. Keep a single release
workflow active. In the staged design a tag push only stages the archive.
A manual run on the same tag supplies the accepted `archive_sha256`. Both
review and publication must verify the original bytes against their own
approval digest before the release job signs and publishes. Replacing a build
or changing its digest requires fresh review.
