# Phorge Calendar notifications in the two-user lab

[中文](README.zh-CN.md) · [Identity and mailbox tests](../README.md) · [Source pins](../../../examples/multiuser/u0/versions.json)

The [image builder](build.py) checks the exact Phorge and Gorge commits,
rejects dirty sources and copies the Phorge Git archive into a disposable
PHP 8.5.12 image. The only additional binary is the pinned
`gorge-file-storage`. Phorge generates profile images during account lookup,
and its historical local and SQL file engines are read-only. The file service
listens on loopback and stores bytes on tmpfs. The separate Gorge mailer
receives email over the private `notification` network.

## Integration contract

Build from the OwlMail root with Python 3, Git, tar, Go and a native Linux
amd64 or arm64 Docker engine. First-time builds require network access.

```sh
scratch="$(mktemp -d)"
export PHORGE_IMAGE="owlmail-u2-phorge:$(openssl rand -hex 12)"
python3 -B tests/multiuser/phorge/build.py --work "$scratch/build" --image "$PHORGE_IMAGE"
```

Use `--phorge` and `--gorge` to reuse clean source directories with the
pinned HEADs. [This overlay](compose.phorge.yaml) adds `phorge-db` and
`phorge` to a fresh Compose project. The caller must supply the actual
`gorge` service at `http://gorge:7080` with one isolated test SMTP destination
and no provider fallback. No host ports, host mounts or external networks
are required. Use a unique project for each test run.

1. Start `phorge` and its database with `docker compose up -d --wait phorge`.
   The database creates a fresh password in a project-local volume.
2. Pipe the lab's random Gorge token (at least 16 characters) to
   `docker compose exec -T phorge /lab/control init` on stdin. The PHP
   configuration stays on tmpfs. The command applies the upstream schema
   migrations and creates two approved users with verified test addresses.
3. After the isolated relay is ready for a given mailbox policy, invoke
   `docker compose exec -T phorge /lab/control notify pre-explicit`.
   Valid batches are `pre-explicit`, `pre-verified`, `post-explicit` and
   `post-verified`. Keep this database for all batches. Wait for a successful
   report before switching delivery backends.
4. Stop the disposable project with its volumes after the parent test
   finishes. A failed batch may have delivered some messages. The guard
   refuses a second execution. Inspect the receiver before starting a new lab.

## What a successful batch proves

[The driver](events.php) uses the upstream Calendar creation transaction.
Calendar is a prototype at this revision, so the private lab enables
prototype applications. Each event has a restrictive view policy, and
the host and invitee rules give access to A, B or both. Each user is
queried separately to verify access before publication. The host is a
recipient. Self-action email is enabled by Phorge's default preferences.

The [controller](control) runs the original `bin/worker execute` in two
stages. It checks the SQL queue before each stage and verifies the matching
successful archive rows afterward. It runs three
`PhabricatorApplicationTransactionPublishWorker` jobs followed by four
`PhabricatorMetaMTAWorker` jobs. Each notification goes through the original
`PhabricatorMailGorgeAdapter` with an exclusive mailer configuration.
Each user receives one private event and one copy of the shared event.

The JSON report names the batch, worker counts, event audiences and
recipients by role. It gives the subject suffix, ICS filename and digest
from the queued notification. Compare these against the receiver's actual
messages. The plain-text body contains `Agenda U2-pre-explicit-AB.` for
the shared pre-login event. The native attachment uses `text/calendar`.

The pinned release retired the SQL taskmaster. This one-shot worker test
exercises the SQL queue and PHP business workers without a competing
consumer. It does not exercise the production Gorge scheduler, leasing,
retry policies or native durable delivery ledger. A positive PHP report
does not prove mailbox delivery without the receiver checks.
