# OwlMail Operations and Troubleshooting

This guide covers repeatable local and container deployments, security defaults,
readiness, persistence, webhook capacity, shutdown behavior, and common failure
modes. See the [API Reference](./API-Reference.md) and
[Webhook Forwarding](./Webhook-Forwarding.md) for protocol details.

This guide describes OwlMail **0.17.0** and pins that release in Docker examples. It includes `doctor`, configuration-aware `healthcheck`, SMTP-only, cursor/test-run workflows, and expanded storage and outgoing readiness. See the
[0.17.0 release notes](./Release-0.17.0.md) for installation and upgrade instructions.

## Personal inboxes and rollback

The [multiuser candidate review](Multiuser-Candidate.md) keeps this release
standalone. Keep experimental data apart from standalone storage. If an
ownership, delivery or restore discrepancy appears, stop access and ingestion,
preserve the affected state and reconcile mail received since the last verified
snapshot. Follow the [offline recovery procedure](Multiuser-Candidate.md#recovery-and-rollback)
before considering any reopening. Never point a standalone instance at a
multiuser mail directory.

## Layered configuration files

Load a flat YAML or JSON object with `-config PATH` or `OWLMAIL_CONFIG_FILE`.
Use [option names](./Configuration-Reference.md) without the leading dash.
In a fresh test directory, save this as `owlmail.yaml`. Use a new mailbox
because this example removes messages older than seven days, including on
startup. It limits concurrent SMTP DATA transactions to eight and logs JSON.

```yaml
smtp: 1025
web: 1080
mail-directory: ./mail
mail-retention-days: 7
smtp-max-concurrency: 8
log-format: json
```

For JSON, save the equivalent settings as `owlmail.json` and substitute that filename in the commands below.

```json
{
  "smtp": 1025,
  "web": 1080,
  "mail-directory": "./mail",
  "mail-retention-days": 7,
  "smtp-max-concurrency": 8,
  "log-format": "json"
}
```

Use the [host binary](../../README.md#run-the-binary). Free ports 1025 and 1080
first. Run the [offline checks](./Configuration-Doctor.md) before starting the
server. A passing report covers configuration and local recovery records.
It cannot confirm a live listener or connectivity to external services.

```bash
./owlmail doctor -config ./owlmail.yaml
./owlmail -config ./owlmail.yaml
```

In another terminal, use the same working directory, configuration and environment.
Check liveness first and then readiness, including cached dependency status.

```bash
./owlmail healthcheck -config ./owlmail.yaml
./owlmail healthcheck --ready -config ./owlmail.yaml
```

To enable local metrics, add `metrics-enabled: true` and keep `web-ip: 127.0.0.1`
in the YAML file. Use `log-level: normal` for standard verbosity.

Precedence is CLI flags, MailDev-compatible environment aliases, `OWLMAIL_*`
environment variables, the configuration file, then built-in defaults. Unknown,
duplicate, nested, null, oversized, and type-invalid file values fail startup.
The file is limited to 1 MiB. Keep files containing passwords or object-storage
credentials out of source control and restrict their filesystem permissions.

## Mailbox retention and state

Use one writable process per mail directory. Keep the original EML files,
metadata and delivery records together. The optional `-mail-index-path`
SQLite query index can be rebuilt from stored messages. S3 holds decoded
attachments only. See the [storage architecture](./Architecture.md).

OwlMail can enforce age, message-count, and disk-usage limits together:

```bash
owlmail \
  -mail-retention-days 14 \
  -mail-max-messages 10000 \
  -mail-max-disk-mb 2048 \
  -mail-cleanup-interval 10m
```

Zero disables an individual limit. Cleanup runs once at startup and then in
the background. It removes the oldest messages until every configured limit is
met. The existing email stats response includes current disk bytes, configured
limits, cleanup runs, deleted messages, reclaimed bytes, and the last error.

Read state is stored atomically in `.owlmail-meta/<id>.json`; legacy messages
without metadata recover as unread. ZIP export is streamed to the client and is
bounded to 1,000 source messages and 256 MiB of raw EML data, avoiding a second
mailbox-sized in-memory buffer.

## Deployment profiles

### 1. Minimal local inbox

```bash
./owlmail
```

This listens on localhost by default: SMTP on 1025 and HTTP on 1080. Without
`-mail-directory`, raw messages and attachments are written under the
process-specific temporary directory `owlmail-<pid>` while parsed state is held
in memory. That location is not a durable archive. This profile is intended for
one developer on a trusted machine.

Liveness check:

```bash
curl --fail http://localhost:1080/healthz
```

### 2. Local inbox with persistence

```bash
mkdir -p ./owlmail-data
./owlmail -mail-directory ./owlmail-data
```

Back up the directory before changing OwlMail versions or testing an archive
created by another product. Attachment files are stored alongside OwlMail's
mail data; copying only selected files may produce incomplete messages.

OwlMail stages and syncs raw messages and attachments in the same directory,
commits attachments first, and uses the final atomic `.eml` rename as the
complete-message marker. Parse, attachment-write, or in-memory commit failures
roll back the current transaction. Startup recovery moves temporary artifacts,
orphan attachment directories, and unparseable `.eml` files into
`<mail-directory>/quarantine/` instead of loading or silently deleting damaged
data. Operators may remove reviewed entries; do not move them directly back
into the live mail directory while troubleshooting.

During MIME parsing, each decoded attachment streams through a fixed 32 KiB
copy buffer into an attachment temporary file inside the message's private
transaction staging directory. The same pass calculates the decoded byte size
and SHA-256 digest. OwlMail syncs and renames the temporary file only after the
complete part has been read; a read, write, sync, or close error removes the
partial file. The staging directory is not reachable through the attachment API.
For local storage it is atomically promoted before the `.eml` commit marker; in
S3 mode the completed staging files are streamed to object storage. The email
is added to the in-memory index, and therefore becomes API-visible, only after
the raw message, attachments, and metadata have completed their transaction.

Plain-text and HTML bodies remain in-memory strings so the existing API can
return them without another storage lookup. They are never silently truncated:
any MIME body read error rejects the transaction. For SMTP delivery their
maximum allocation is bounded by the configured whole-message limit
(`OWLMAIL_SMTP_MAX_MESSAGE_MB`, 100 MiB by default), not by a separate body
limit. Existing `.eml` files loaded at startup are kept compatible and are not
subjected to that SMTP limit; operators should therefore restore only trusted,
appropriately bounded files. Streaming body persistence is a separate future
optimization.

### Optional S3-compatible attachment storage

Decoded attachments can be stored in AWS S3 or an S3-compatible service while
raw messages, metadata, transaction markers, temporary staging files, and the
webhook outbox remain in `-mail-directory`. Local attachment storage remains the
default.

```bash
OWLMAIL_S3_ENABLED=true \
OWLMAIL_S3_ENDPOINT=http://minio:9000 \
OWLMAIL_S3_REGION=us-east-1 \
OWLMAIL_S3_BUCKET=owlmail \
OWLMAIL_S3_PREFIX=owlmail/attachments \
OWLMAIL_S3_ACCESS_KEY=replace-me \
OWLMAIL_S3_SECRET_KEY=replace-me \
OWLMAIL_S3_USE_PATH_STYLE=true \
./owlmail -mail-directory ./owlmail-data
```

The bucket must exist before OwlMail starts receiving attachments. Leave the
endpoint empty for AWS S3. Static credentials are optional: when omitted, the
AWS SDK default credential chain is used, including environment credentials,
shared configuration, and workload roles. Use path-style addressing only when
the selected S3-compatible service requires it.

### Liveness, readiness, and S3 startup policy

`GET /healthz` and `GET /api/v1/health` are process liveness checks. They do
not depend on S3, so a temporary object-storage outage does not create a
container restart loop. The image's built-in Docker healthcheck intentionally
uses `/healthz` for this reason.

`GET /readyz` and `GET /api/v1/ready` are readiness checks. With local
attachment storage they require bound SMTP listeners and a successful local
mail-directory write/sync/remove probe. Local storage is sampled asynchronously
when SMTP starts and every 30 seconds afterwards; request handlers read the
cache and reject successful results older than 45 seconds.
Shutdown immediately marks the service unready. With S3 enabled, OwlMail
runs a read-only `HeadBucket` probe in the background. If a least-privilege
policy rejects the bucket-wide operation, it falls back to `ListObjectsV2`
scoped to the attachment prefix and `MaxKeys=1`. OwlMail caches the latest result
and refreshes it every 30 seconds by default. Each probe has a five-second
deadline. An HTTP readiness request only reads that cache; it never performs or
waits for a remote S3 request.

HTTP readiness and SMTP-only `healthcheck --ready` apply the same listener,
storage, relay-worker and queue policy. If an outgoing SMTP host is configured,
both also require a cached transport/authentication probe to succeed, even if
automatic relay is disabled. The server refreshes that probe every 30 seconds
with a five-second deadline and rejects results older than 45 seconds. A live
outgoing configuration update clears the previous result and schedules a new
probe. The SMTP transaction ends with QUIT without sending MAIL, RCPT or DATA;
it cannot prove recipient acceptance or final delivery. Readiness requests
perform no network I/O and outages do not affect liveness. The HTTP response
includes `relay` and `outgoing_transport` checks, with disabled dependencies
reported as `disabled` and failure categories kept free of credentials.

```bash
OWLMAIL_S3_STARTUP_CHECK=false \
OWLMAIL_S3_HEALTH_CHECK_INTERVAL=30s \
OWLMAIL_S3_HEALTH_CHECK_TIMEOUT=5s \
./owlmail
```

The default `OWLMAIL_S3_STARTUP_CHECK=false` preserves existing startup
behavior. Readiness initially reports `checking` and HTTP `503`, then becomes
ready after a successful probe. Set the option to `true` when deployment should
fail fast on an invalid bucket, credentials, permissions, or network path. Only
the initial failure terminates startup; any later outage changes readiness to
`503` while liveness stays `200`, and the process recovers automatically after
a successful background probe.

Readiness output contains only the component status, probe timestamp, and one
of the bounded categories `pending`, `permission`, `credentials`, `not_found`,
`timeout`, `unavailable`, `unknown`, or `closed`. It never includes an SDK error,
endpoint, access key, secret key, or session token.

For Kubernetes, route restart and traffic decisions separately:

```yaml
livenessProbe:
  httpGet:
    path: /healthz
    port: 1080
readinessProbe:
  httpGet:
    path: /readyz
    port: 1080
```

OwlMail streams attachments into local staging files, writes a durable rollback
marker, uploads every object under `<prefix>/<email-id>/`, and only then commits
the `.eml` marker. A failed upload rejects the SMTP transaction and triggers prefix
cleanup; startup recovery retries cleanup after an interrupted transaction.
Each attachment upload and remote download stream has a five-minute deadline,
so an unresponsive endpoint cannot hold a storage transaction or request
indefinitely.
Single-email deletion, clear-all, and retention cleanup delete remote objects as
well as any matching legacy local attachment directory. Before deletion OwlMail
syncs a per-message deletion fence. Remote cleanup runs first; if it fails, the
raw message, metadata, local attachments, and fence remain available for a
same-process retry or automatic startup recovery. A deletion-fenced message is
never republished while cleanup is pending. Corrupt-message quarantine follows
the same remote-first rule and leaves the live `.eml` retry marker in place when
S3 is unavailable. Each remote deletion attempt has a 30-second deadline, so a
stalled endpoint releases the storage transaction lock and leaves cleanup for a
later retry.

Enabling S3 alone does not migrate existing attachments. Existing local
attachments remain readable and are removed normally, while newly received
attachments use S3. During startup, legacy attachment filenames are recovered
only when file size, extension, and SHA-256 content digest identify one unique
local file; ambiguous metadata is not persisted. Disabling S3 or changing its
bucket/prefix does not download or relocate objects. The `-mail-max-disk-mb`
limit and `storage.diskBytes` statistic cover local files only and do not
include remote object bytes.

#### Offline local-to-S3 attachment migration

Stop OwlMail and back up `-mail-directory` before migration. The command uses
the same `OWLMAIL_S3_*` variables and S3 flags as the server. Start with a
read-only preflight:

```bash
OWLMAIL_S3_ENABLED=true \
OWLMAIL_S3_REGION=us-east-1 \
OWLMAIL_S3_BUCKET=owlmail \
./owlmail migrate-attachments \
  -mail-directory ./owlmail-data \
  -dry-run
```

Remove `-dry-run` to upload. Local attachments are retained by default:

```bash
OWLMAIL_S3_ENABLED=true \
OWLMAIL_S3_REGION=us-east-1 \
OWLMAIL_S3_BUCKET=owlmail \
./owlmail migrate-attachments -mail-directory ./owlmail-data
```

Only add `-delete-local` when the verified S3 copy should become the sole
decoded attachment copy:

```bash
./owlmail migrate-attachments \
  -s3-enabled -s3-region us-east-1 -s3-bucket owlmail \
  -mail-directory ./owlmail-data \
  -delete-local
```

The preflight reads every committed EML and sidecar before the first upload.
It validates the generated filename, decoded size, and SHA-256 mapping, rejects
duplicate or unreferenced candidates, and stops the whole run instead of
guessing when a mapping is ambiguous. Version 1/2 sidecars are upgraded to
version 3 only after their MIME attachment order and the available local or
remote content verify exactly. The EML, mailbox index, read state, and sequence
are never rewritten. Dry runs perform read-only size and SHA-256 verification
for attachments already recorded in S3 and for remote-only recovery candidates;
missing or corrupted remote objects make the dry run fail without writing data.
The preflight EML scan and local-file hashing honor command cancellation, so an
operator can safely interrupt a long read-only validation before uploads begin.

Each object upload is streamed, reopened from S3, and checked for exact size
and SHA-256 before the sidecar is atomically updated. Only then may
`-delete-local` remove that one local file. The default is three retries after
the first attempt, with a five-minute deadline per attempt; customize these
with `-retries` (from 0 to 100), `-migration-attempt-timeout`, and
`-migration-retry-delay`. Progress is printed per attachment and the final
`summary` line is JSON.

The object key is deterministic, so interruption before the metadata commit is
recovered by safely overwriting and re-verifying the same object. Interruption
after the metadata commit is recovered by verifying the recorded S3 object and,
if requested, finishing local deletion without uploading again. Repeating the
command is therefore idempotent. Pending storage fences must first be resolved
by a normal OwlMail startup. This command intentionally supports only local to
S3 migration; it does not download S3 objects back to local storage.


### Choosing the healthcheck command

`/healthz` confirms that the HTTP process responds and remains independent of
storage failures. The image keeps this liveness check to avoid restart loops.
`/readyz` (also `/api/v1/ready`) returns 200 only when configured SMTP listeners
are bound, the local mail directory passes a cached write/sync/remove probe,
and any enabled external attachment store is ready; otherwise it returns 503.
Local storage is sampled before SMTP readiness and every 30 seconds afterwards.
Storage recovery appears on the next sample. Shutdown immediately makes the
service unready. Responses expose only bounded categories, never paths or raw
filesystem errors; health HTTP requests perform no storage I/O.

Use `owlmail healthcheck --ready` with the server configuration flags for a
readiness probe, or `owlmail healthcheck --ready --container` in the image.
Probe options precede normal configuration flags. Docker can opt into this
check with `--health-cmd='/app/owlmail healthcheck --ready --container'`;
Kubernetes should use `/healthz` for liveness and `/readyz` for readiness.

When outgoing relay is configured, both HTTP and SMTP-only readiness also
include `relay_job_storage`. The API owns the durable relay records and publishes
a cached status to the SMTP server. Its background check verifies the actual
`.owlmail-meta/relay-jobs` subdirectory, including write, file sync, atomic rename,
cleanup and directory sync, every 30 seconds. A stuck check changes the cache to
checking; healthy results older than 45 seconds fail readiness. Checks and
shutdown never wait for this background filesystem work.

Readiness is pending before the application registers the queue owner and until
relay recovery is started, fails immediately after a
job persistence failure, and recovers only after the owner retries the affected
records successfully. A successful directory check cannot erase an unresolved
job error. A failed initial recovery load stays unready until the service is
restarted after repair. Probes do not reopen stores or acquire another owner.
Status retention capacity fails readiness only when the next native relay job
cannot be accepted; completed records whose minimum retention has elapsed are
evictable and do not make the service unready. These dependency failures leave
`/healthz` and SMTP liveness unchanged. Unconfigured outgoing relay omits this
check, so an incoming-only deployment does not depend on unused relay storage.

### SMTP-only checks

To run without Web UI, REST, HTTP MCP or HTTP health routes, remove
Web-only options and use a persistent mail directory. The standalone readiness
probe must use the same explicit absolute path as the running process.

```bash
./owlmail -disable-web -mail-directory /absolute/path/to/mail
# In a second terminal
./owlmail healthcheck --ready -disable-web -mail-directory /absolute/path/to/mail
```

The container probe reads the startup configuration snapshot. Use
`/app/owlmail healthcheck --ready --container` inside the running image.

### 3. Persistent Docker deployment

Choose one profile at a time. Reuse a named volume only after its previous
writer has stopped. The examples below share default ports and container names.

```bash
docker volume create owlmail-data
docker run -d \
  --name owlmail \
  -p 127.0.0.1:1025:1025 \
  -p 127.0.0.1:1080:1080 \
  -v owlmail-data:/app/mail \
  ghcr.io/soulteary/owlmail:0.17.0
```

The Docker examples pin the `0.17.0` release image. All commands and readiness checks in this guide are included in that release. The `main` tag follows development builds, while `latest` follows the newest stable release; pin a release or digest for repeatable deployment.

The image configures OwlMail to listen on `0.0.0.0` inside the container, which
is what lets the process accept connections from outside its network namespace.
Who may open those connections is decided by `-p` alone, so publish every port
with the `127.0.0.1:` prefix shown above. `-p 1080:1080` publishes on every host
interface, and the host-firewall rule most people have written does not contain
it: a published port is reached by forwarding, so an `INPUT`-chain rule such as
`ufw deny 1080` never applies to it. Filtering it takes a rule in Docker's
`DOCKER-USER` chain or the equivalent in your nftables or firewalld
configuration. The Dockerfile runs as a non-root user and
stores mail in `/app/mail`.

#### Persistent Compose alternative

Save this as `compose.yaml` in a new project directory. Compose creates
a project-specific volume. It will not import the quick-start inbox.

```yaml
services:
  owlmail:
    image: ghcr.io/soulteary/owlmail:0.17.0
    ports:
      - "127.0.0.1:1025:1025"
      - "127.0.0.1:1080:1080"
    volumes:
      - owlmail-data:/app/mail
    healthcheck:
      test: ["CMD", "/app/owlmail", "healthcheck", "--ready", "--container"]
      interval: 5s
      timeout: 3s
      retries: 12
volumes:
  owlmail-data:
```

Run `docker compose up -d --wait`. The probe runs inside the container. Before
sending mail from the host, also check the published port. Wait for HTTP 200.

```bash
curl --fail --silent --show-error --noproxy '*' --max-time 2 \
  --retry 10 --retry-all-errors --retry-delay 1 \
  --output /dev/null --write-out 'HTTP %{http_code}\n' http://127.0.0.1:1080/readyz
```

Use `127.0.0.1:1025` for SMTP on the host and `http://127.0.0.1:1080` for the inbox.
An app on the same Compose network uses `owlmail:1025`. Stop this project with
`docker compose stop` and resume it with the same `up` command. For disposable
tests, see the [CI Compose example](../../examples/testing/README.md).

### 4. Web UI protected with fixed credentials

```bash
docker run -d \
  --name owlmail \
  -p 127.0.0.1:1025:1025 \
  -p 127.0.0.1:1080:1080 \
  -e OWLMAIL_WEB_USER=admin \
  -e OWLMAIL_WEB_PASSWORD='replace-with-a-secret' \
  -v owlmail-data:/app/mail \
  ghcr.io/soulteary/owlmail:0.17.0
```

Configure both values for stable automation. A username alone causes OwlMail to
generate a new password at each process start and print it once to stderr. A
password alone uses `admin` as the username. Startup fails if a generated
password cannot be printed. Retrieve startup output with:

```bash
docker logs owlmail
```

Basic Auth protects the UI, API, assets, and WebSocket endpoints, but
`/healthz` and `/api/v1/health` intentionally remain public for probes. Use
HTTPS or a trusted reverse proxy when credentials cross a network.

When TLS terminates at that proxy, set `OWLMAIL_WEB_EXTERNAL_SCHEME=https` so
the HTTP and WebSocket origin checks use the browser-visible scheme. Configure
it explicitly instead of trusting client-supplied forwarded headers.

### 5. Docker behind an Nginx subpath

This Compose fragment assumes an existing Nginx service on the same private
network. Configure TLS and authentication at the proxy or enable fixed Web
credentials on OwlMail behind a TLS proxy. Keep the browser-visible host and
scheme consistent with the [Origin policy](#browser-origin-policy-for-the-web-ui-and-api).
Preserve the response headers that enforce the [preview CSP](./Security-Model.md#untrusted-message-content).

Keep OwlMail's container port private, configure the same external prefix in
OwlMail and the proxy, and preserve WebSocket upgrade headers:

```yaml
services:
  owlmail:
    image: ghcr.io/soulteary/owlmail:0.17.0
    environment:
      OWLMAIL_BASE_PATHNAME: /owlmail
      OWLMAIL_WEB_EXTERNAL_SCHEME: https
    volumes:
      - owlmail-data:/app/mail
    expose:
      - "1080"

volumes:
  owlmail-data:
```

```nginx
location = /owlmail {
    return 308 /owlmail/;
}

location /owlmail/ {
    proxy_pass http://owlmail:1080;
    proxy_http_version 1.1;
    proxy_set_header Host $host;
    proxy_set_header Upgrade $http_upgrade;
    proxy_set_header Connection "upgrade";
}
```

Open `https://example.com/owlmail/`. Do not strip `/owlmail` in `proxy_pass`:
OwlMail registers its UI, REST API, attachment, compatibility, and native
WebSocket routes below that prefix. The compatibility path
`/owlmail/socket.io` remains a native RFC 6455 WebSocket endpoint, not the
Socket.IO protocol. Health probes move to `/owlmail/healthz` or
`/owlmail/api/v1/health`, and the Service Worker is scoped to `/owlmail/`.

`OWLMAIL_BASE_PATHNAME=owlmail`, `/owlmail`, and `/owlmail/` normalize to the
same value. Empty or `/` retains the historical root deployment. Startup
rejects traversal segments, queries, fragments, schemes, backslashes, encoded
slashes, and empty internal segments. `MAILDEV_BASE_PATHNAME` is accepted as a
migration alias; as with other compatibility variables, an explicitly supplied
CLI flag has highest priority.

## Browser origin policy for the Web UI and API

OwlMail validates the browser `Origin` header on every surface it serves,
whether or not Basic Auth is configured. Enabling the check only with Basic Auth
protected the wrong deployment: authentication is off by default, and it is the
unauthenticated listener that has nothing else protecting the response body. A
page the developer happens to visit runs on the same machine, so
`fetch("http://127.0.0.1:1080/api/v1/emails")` reaches the listener no matter
what it is bound to; the only question is whether the browser hands the response
to that page.

A request without an `Origin` header is allowed by this guard; authentication
still applies. Non-browser clients such as `curl`, HTTP libraries, and CI
scripts typically omit this header, but its absence does not identify or trust
the caller. A request that carries one is allowed when the origin matches the request's own, matches
one of the listener's origins (the configured Web host and the loopback names at
the Web port, on the scheme this listener serves, plus `-web-external-url` when
set), or is listed in `-web-allowed-origins`. Anything else is answered with
`403` before any handler runs.

The health, readiness and metrics endpoints are inside that boundary rather than
exempt from it. Standard Docker and Kubernetes probes, `curl`, and monitoring
clients typically omit `Origin` and are unaffected by this guard. A custom
probe that supplies it follows the same allow list. In the browser case, a page on an unrelated origin
that fetched `/healthz` previously learned that OwlMail was listening on a
loopback port, which is a fingerprinting oracle rather than a health check. A
browser status page that must read them cross-origin names its origin in
`-web-allowed-origins` like any other browser client.

Set `-web-allowed-origins` (or `OWLMAIL_WEB_ALLOWED_ORIGINS`) to a
comma-separated list when a browser on another origin must reach the API, for
example `-web-allowed-origins https://console.example`. Each value must be an
absolute `http` or `https` origin without a path, query, fragment, or
credentials; the values are canonicalized exactly as `-mcp-allowed-origins` is,
so a default or zero-padded port, an equivalent IP spelling, or an
internationalized name still matches what the browser sends. Startup fails on an
unparseable value rather than falling back to an open API, and the accepted
origins are logged once at startup so a `403` can be diagnosed without guessing.

A named origin is answered with `Access-Control-Allow-Origin` echoing it exactly
rather than with a wildcard, with `Access-Control-Allow-Credentials: true` so
Basic Auth works from it, and its preflight is answered without an
authentication challenge — a preflight carries no credentials, so a `401` there
would stop an allowed client before its first real request. Every response
varies by `Origin`.

The single value `*` disables validation and restores the wildcard CORS policy
unauthenticated deployments served before this check existed. It cannot be
combined with an explicit origin, because that combination can only be a typo
that silently opens a list its author meant to keep narrow. Under the opt-out
the response carries a plain `Access-Control-Allow-Origin: *` and no
credentials, so turning validation off never grants more than the wildcard did.

Browsers do not apply CORS to WebSockets, so the upgrade handshake enforces the
same policy directly; otherwise a disallowed page could still subscribe to the
live mail stream.

`/mcp` is excluded from this policy and keeps its own, stricter one below.

## MCP for test agents

The MCP server is opt-in and uses the official Go SDK's dual-era Streamable
HTTP transport. Modern `2026-07-28` requests are stateless while
`2025-11-25` and earlier clients retain stateful sessions on the same path.
Enable it with `-mcp-enabled` or
`OWLMAIL_MCP_ENABLED=true`. The endpoint is `/mcp` for a root deployment and
`<base-pathname>/mcp` when a base pathname is configured.

MCP is mounted inside the existing Web router rather than on a second listener.
Consequently it inherits all of these boundaries:

- By default MCP shares the UI and REST API's Web authentication settings.
  For independent agents, set both Web credentials, keep both Origin checks
  enabled and load [per-client permissions](MCP-Reference.md) with
  `-mcp-clients-file`. Then `/mcp` requires a client Bearer token on every
  request. Keep Web credentials out of the agents' configuration.
- `-https` protects MCP on the same HTTPS listener. If TLS terminates at a
  reverse proxy, that proxy must forward the MCP path and enforce the intended
  HTTPS policy; Basic Auth credentials must not be sent over untrusted HTTP.
- `-base-pathname` moves the endpoint. The unprefixed `/mcp` path remains 404,
  so a subpath deployment does not gain a root-level bypass.

One boundary is deliberately **not** inherited. Browser origin validation runs
on `/mcp` whether or not Basic Auth is configured, because an unauthenticated
MCP endpoint is exactly the one a browser can reach. The guard permits requests
without an `Origin` header, which non-browser clients typically omit; Basic
Auth still applies when configured. A request that carries one must name an
OwlMail origin (the configured Web host and the loopback names
at the Web port, on the scheme this listener itself serves, plus
`-web-external-url` when set) or an origin listed in `-mcp-allowed-origins`, and
is otherwise answered with `403`. When TLS terminates at a reverse proxy, the
listener still answers plain HTTP directly, so both that origin and the
browser-visible external one are accepted. The endpoint also owns its own CORS
policy rather than inheriting the Web one: an allowed origin is named exactly
and never with `Access-Control-Allow-Origin: *`, credentials are permitted so
Basic Auth works from it, the MCP session headers are exposed, and a preflight
is answered without an authentication challenge. Every response varies by
`Origin`. The `'*'` opt-out is the one case that returns a plain wildcard and no
credentials, so turning validation off never grants more than the wildcard CORS
the endpoint used to fall under. All of this applies to every spelling of the
path the router dispatches, including a trailing slash and a case variant.

On this path the check also replaces the global Web origin guard. That guard
accepts any `Origin` echoing the request's own `Host`, which is what a re-bound
hostname produces, so the MCP allow list is strictly narrower; routing `/mcp`
through it alone also keeps `-mcp-allowed-origins` meaningful instead of being
overruled before it is consulted, and keeps `-web-allowed-origins` from opening
the MCP endpoint by accident. Every other route keeps the Web guard.

Set `-mcp-allowed-origins` (or `OWLMAIL_MCP_ALLOWED_ORIGINS`) to a
comma-separated list when a browser on another origin must reach the endpoint,
for example `-mcp-allowed-origins https://inspector.example`. Each value must be
an absolute `http` or `https` origin without a path, query, fragment, or
credentials. The single value `*` disables validation and cannot be combined
with an explicit origin. Startup fails on an unparseable value rather than
falling back to an open endpoint.

By default, enabling MCP exposes seven read-only tools. A client policy can restrict this set further.

| Tool | Result boundary |
|---|---|
| `list_emails` | Paginated compact summaries; accepts `run_id` / exact `recipient` and returns a delivery `cursor` |
| `search_emails` | The same summaries filtered across subject, text, and HTML, with cursor and test-run selectors |
| `get_email` | One detached mailbox snapshot; sanitized HTML is opt-in |
| `get_email_source` | Raw RFC 5322 source as lossless base64; decoded bytes are limited to 1 MiB by default and 100 MiB maximum |
| `list_attachments` | Names, content types, sizes, hashes, and storage metadata; never bytes |
| `get_latest_email` | The newest one to 20 compact summaries, ordered by mailbox time |
| `wait_for_email` | Without `after`, waits for new matching delivery; `after` replays retained mail after a cursor and then waits |

**Optional HTTP tools.** On an isolated standalone HTTP instance, configure
both Web credentials, keep both Origin checks enabled and add just the required
names to `-mcp-extra-tools`. Start with `get_attachment,check_email`. Add
`mark_email_read` or `delete_email` only when the client needs that operation.
Restart, check `tools/list` and run the [agent tests](../../examples/testing/mcp/README.md)
on disposable mail. To revoke a tool, remove its grants before removing it from the instance list,
then restart. To rotate one client token, update its hash and restart. Keep
the client policy in place to retain Bearer authentication.
Directory stdio always keeps those seven tools.

Before deleting, display the preview and ask the operator to confirm the exact
ID. Cancellation must stop the client before it sends `dry_run: false`. A
preview reserves no lock. If a request fails, inspect the same ID and any
pending Relay job before retrying. Revocation cannot recover deleted mail.
See [MCP reference](MCP-Reference.md) for storage recovery behavior.

The default `get_email_source` can return raw MIME containing attachment data.
`list_emails` and `search_emails` reuse `QueryEmailPreviews`; `get_email` and
`list_attachments` use the mailbox's deep-copy `GetEmail` boundary rather than
maintaining a second index or returning internal pointers.

`wait_for_email` defaults to 30 seconds and has a hard two-minute maximum; a
shorter MCP session timeout is also an upper bound. At most four calls per
legacy or stdio session and 64 calls per process may wait concurrently. Each
modern HTTP request has an independent quota scope. Client cancellation,
modern response-stream closure, legacy session deletion or timeout, and
process shutdown remove waiters immediately.
The waiter registry is bounded and receives committed `new` events through one
mailbox listener. Capture the list/search cursor before triggering
application mail and pass it as `after`, with exact envelope `recipient` and
optional `run_id`. Do not combine `after` with substring `to`. This closes the
trigger/wait race and shares the mailbox's 64-wait quota. Without `after`, only
future deliveries match; search for mail that already exists. Neither HTTP
wait path polls the mailbox. See [delivery waits and test runs](./Delivery-Waits-and-Test-Runs.md).

The MCP result is one optional `email` summary with `matched`, `timed_out`, and
`waited_milliseconds`; the tool accepts no `count`. REST delivery waits instead
accept `count` and return `emails`. Check the appropriate response shape before
asserting success.

The same server provides `owlmail://inbox` and `owlmail://stats` resources plus
the `owlmail://email/{id}` resource template. Inbox content is capped at 50
summaries. Email resource text is capped at 32 KiB and reports truncation;
HTML, headers, source, and attachment bytes are omitted. The
`registration_verification_email`, `password_reset_email`, and
`wait_for_delivery` prompts compose only these read-only capabilities.

Compact summaries and email details include `web_url`. By default OwlMail
builds it from the Web listener, HTTPS or `OWLMAIL_WEB_EXTERNAL_SCHEME`, and
the normalized base pathname. For a public reverse-proxy address, set
`-web-external-url https://mail.example.com` or
`OWLMAIL_WEB_EXTERNAL_URL=https://mail.example.com`; the value must be an
HTTP(S) origin without credentials, query, fragment, or path. Continue to set
the proxy path with `-base-pathname`, for example `/owlmail`.

Legacy clients may hold independent sessions. Unknown IDs return HTTP 404,
client `DELETE` closes a session, and idle sessions close after
`-mcp-session-timeout` (default `30m`). Modern `2026-07-28` clients use
request-scoped stateless `POST` calls and do not send `GET`, `DELETE`, or
`Mcp-Session-Id`. Process shutdown rejects new MCP work, closes active legacy
sessions, cancels active waits, and waits up to `-mcp-shutdown-timeout`
(default `5s`).

`get_email_source` reports `encoding: "base64"`, `source_base64`, the number of
decoded `returned_bytes`, the full source `size`, and whether the read was
`truncated`. `max_bytes` applies to decoded source bytes, so the base64 JSON
representation is larger. This preserves arbitrary 8-bit MIME data and partial
UTF-8 sequences without JSON replacement.

Example for a protected local endpoint:

```bash
./owlmail \
  -mcp-enabled \
  -web-user agent \
  -web-password test-only-secret \
  -mcp-session-timeout 10m
```

Configure the MCP client URL as `http://localhost:1080/mcp` and send the Basic
Auth credentials above. For a remotely reachable endpoint, use HTTPS and
network access controls in addition to authentication.

For local agent clients that launch a subprocess, the same read-only surface is
available over stdio without opening an HTTP listener:

```json
{
  "mcpServers": {
    "owlmail": {
      "command": "/absolute/path/to/owlmail",
      "args": ["mcp-stdio", "-mail-directory", "/absolute/path/to/maildir"]
    }
  }
}
```

Protocol messages use stdout and OwlMail logs use stderr. The stdio command
ignores relay, webhook, and retention settings inherited from the environment,
so its MCP tools and process remain read-only. The mail directory must already
exist. The bridge rescans committed EML files every 500 ms using a read-only
loader; it never runs storage recovery, metadata migration, or quarantine, and
new captures become visible to queries and `wait_for_email`.

## HTTPS and TLS

Web HTTPS and SMTP TLS are separate settings:

- `-https`, `-https-cert`, and `-https-key` protect the Web UI/API.
- `-tls`, `-tls-cert`, and `-tls-key` enable SMTP STARTTLS and direct SMTPS.
- `-smtps-port` or `OWLMAIL_SMTPS_PORT` selects the direct SMTPS listener port.
  It defaults to 465, and `0` starts no SMTPS listener at all, which leaves
  STARTTLS on the SMTP port as the only encrypted path.

Example web HTTPS:

```bash
./owlmail \
  -https \
  -https-cert ./certs/web-cert.pem \
  -https-key ./certs/web-key.pem
```

The 0.17.0 image's built-in check runs `owlmail healthcheck --container`.
The original 0.10.1 image instead runs a fixed HTTP 1080 `/healthz` probe; if
that release uses HTTPS or another Web port, supply a matching Docker
healthcheck command. The 0.17.0 PID 1
server writes a private, credential-free startup record in `/tmp`, containing
its effective listener, mode, mail directory, base pathname and public HTTPS
certificate. The probe reads this immutable record and verifies the current
PID 1 process start time. Later edits or removal of configuration/certificate
files, or probe environment overrides, do not change the target or certificate
trust. Missing or mismatched records fail instead of falling back to defaults.
Provide writable `/tmp` when using a read-only root filesystem. HTTPS verifies
the startup certificate, including self-signed certificates; enabling HTTPS
does not require overriding the check.

Use an `exec` entrypoint so OwlMail is PID 1. For an init wrapper, override the
check with `owlmail healthcheck` and the same configuration flags/environment as
the server. Native deployments use that command as well. Non-server commands
such as `doctor`, `sendmail`, or `mcp-stdio` do not pass the container check.
The probe has a two-second request timeout and rejects redirects and non-200
responses. External reverse-proxy URLs do not change the local probe.

Publish the SMTPS port explicitly when direct SMTPS is needed:

```bash
docker run -d \
  -p 127.0.0.1:1025:1025 \
  -p 127.0.0.1:1080:1080 \
  -p 127.0.0.1:2465:2465 \
  -v owlmail-data:/app/mail \
  -v "$PWD/certs:/certs:ro" \
  -e OWLMAIL_TLS_ENABLED=true \
  -e OWLMAIL_SMTPS_PORT=2465 \
  -e OWLMAIL_TLS_CERT=/certs/smtp-cert.pem \
  -e OWLMAIL_TLS_KEY=/certs/smtp-key.pem \
  ghcr.io/soulteary/owlmail:0.17.0
```

The image runs as a non-root user, so the default port 465 is privileged and
binding it fails unless the runtime grants the bind-service capability. Grant
only that capability according to the runtime's security policy, or move the
listener with `-smtps-port 2465` and publish that port instead. A deployment
that only needs STARTTLS can pass `-smtps-port 0` and start no SMTPS listener.

A failed SMTPS bind stops startup and reports the address it could not bind.
OwlMail previously logged that failure and kept running with the SMTPS port
unserved, so clients discovered it only as a refused connection.

## SMTP ingress limits and authentication modes

The SMTP and SMTPS servers accept at most 100 MiB per message by default. Set
`-smtp-max-message-mb` or `OWLMAIL_SMTP_MAX_MESSAGE_MB` to a positive MiB value
to change the limit. The recipient limit defaults to 50 and can be changed with
`-smtp-max-recipients` or `OWLMAIL_SMTP_MAX_RECIPIENTS`. Read and write timeouts
default to 10 seconds and can be changed with `-smtp-read-timeout` /
`OWLMAIL_SMTP_READ_TIMEOUT` and `-smtp-write-timeout` /
`OWLMAIL_SMTP_WRITE_TIMEOUT`. Recipient limits must be positive, and timeout
values must be positive Go duration strings.

OwlMail also allows eight concurrent SMTP message-body transactions per process
by default. Configure the limit with `-smtp-max-concurrency` or
`OWLMAIL_SMTP_MAX_CONCURRENCY`; `0` explicitly restores unlimited concurrency.
One limiter is owned by the mail server and shared by ordinary SMTP, STARTTLS,
and direct SMTPS. Each replica applies its own limit; this is not a cluster-wide
or distributed quota.

A slot is acquired non-blockingly when the SMTP library enters its DATA handler
and is held through raw EML staging, MIME and body processing, attachment
streaming and digest calculation, S3 upload, and atomic commit or rollback. It
does not limit connections, sessions, AUTH, MAIL FROM, or RCPT TO. When all
slots are occupied, OwlMail drains the submitted message body without storing
it and returns `451 4.3.2 temporary resource limit reached; try again later`.
That temporary status tells compliant SMTP clients to retry; rejected messages
leave no EML, attachment, index, or S3 object behind.

Omitting both `-smtp-user` and `-smtp-password` selects NO AUTH mode. It accepts
mail without authentication and accepts arbitrary PLAIN/LOGIN credentials so
test clients that require credential fields can connect without OwlMail-side
setup. Setting both values requires SMTP AUTH: unauthenticated transactions are
rejected with `530 5.7.0`, and invalid credentials with `535 5.7.8`. Supplying
only one value fails startup.

For deployments that must not expose authentication payloads on a cleartext
connection, set `-smtp-auth-require-tls` or
`OWLMAIL_SMTP_AUTH_REQUIRE_TLS=true` and enable SMTP TLS. The plaintext listener
then rejects PLAIN/LOGIN, while both STARTTLS sessions and direct SMTPS accept
AUTH. NO AUTH still permits anonymous delivery. Enabling the policy without an
enabled TLS configuration fails startup before a listener is opened.

> [!WARNING]
> NO AUTH is intentionally open. OwlMail also permits PLAIN/LOGIN on a
> non-TLS connection for development compatibility. Keep the listener on a
> trusted interface and enable TLS before using real credentials.

For SMTP TLS, OwlMail uses the configured certificate only when both
`-tls-cert` and `-tls-key` are present; otherwise it generates a self-signed
certificate and logs a warning. Web HTTPS behaves differently: both
`-https-cert` and `-https-key` are required, and missing files prevent the Web
server from starting.

## Outgoing relay TLS and deadlines

Select one explicit outbound transport with `-outgoing-tls-mode` or
`OWLMAIL_OUTGOING_TLS_MODE`:

| Mode | Wire behavior | Credentials |
| --- | --- | --- |
| `plain` | SMTP remains cleartext | Rejected when user/password are configured |
| `starttls` | Requires the advertised STARTTLS extension and a successful verified handshake | Sent only after TLS |
| `smtps` | TLS handshake starts immediately after TCP connect | Sent only after TLS |

The default is `plain`. The MailDev-compatible `-outgoing-secure` and
`MAILDEV_OUTGOING_SECURE=true` aliases select `smtps`, not opportunistic
STARTTLS. Certificates and hostnames are verified by default. Use
`-outgoing-insecure-skip-verify` only for an explicitly accepted test-only
risk; it defaults to false.

Connect/greeting, TLS handshake, AUTH, MAIL/RCPT, DATA, and QUIT use independent
deadlines. Configure them with the corresponding
`-outgoing-{connect,tls-handshake,auth,envelope,data,quit}-timeout` flags or
`OWLMAIL_OUTGOING_*_TIMEOUT` variables. Defaults are 10 seconds for connect,
TLS, AUTH, and envelope, 30 seconds for DATA, and 5 seconds for QUIT. A caller
context deadline that expires sooner always wins and closes the connection.

### Recipient rules and job status

Configure `-outgoing-host`, port and TLS before the first test. Use an isolated
SMTP receiver. Start with manual relay, then enable `-auto-relay` only if every
matching new message should be forwarded. To filter original SMTP envelope
recipients, save a JSON array as `rules.json` and pass `-auto-relay-rules ./rules.json`
at startup.

```json
[{"deny":"*@example.test"},{"allow":"qa@example.test"}]
```

Only `qa@example.test` matches this example. With any `allow` rule, unmatched
recipients are excluded. OwlMail evaluates all `deny` patterns first, then
all `allow` patterns, regardless of file order. Matching ignores case and
supports a single `*` wildcard. An explicit manual destination or
`-auto-relay-addr` selects a replacement address directly. Review these targets
separately. See the [MailDev rule comparison](./Comparison-and-Migration.md#maildev-migration).

The native API returns HTTP 202 when it accepts a job. Follow `statusUrl` or
query `GET /api/v1/relay-jobs/:jobID`. A `succeeded` result confirms downstream
SMTP acceptance. Final inbox placement remains unknown. Keep the mail
directory persistent for [recovery](./Relay-Recovery.md) and reconcile receipts
before retrying a delivery with an uncertain outcome.

## Webhook capacity profiles

`-webhook-max-concurrency` is process-wide across all targets and messages and
is acquired for each individual target HTTP request. A finite limit bounds
active downstream requests while the local outbox absorbs accepted handoffs.

| Profile | Value | Use when |
|---|---:|---|
| recommended starting point | `8` | ordinary development and moderate downstream latency |
| conservative | `2`–`4` | fragile, rate-limited, or resource-constrained receivers |
| higher bounded throughput | `16`–`64` | load tests confirm downstream and file-descriptor capacity |
| unlimited | `0` | burst size is controlled and maximum machine utilization is intentional |

```bash
# Recommended bounded delivery
./owlmail \
  -webhook-config ./webhooks.json \
  -webhook-max-concurrency 8

# Explicitly unlimited
./owlmail \
  -webhook-config ./webhooks.json \
  -webhook-max-concurrency 0
```

The limit is not a queue size. SMTP `DATA` completion waits for the event to be
synced to `.owlmail-webhook-outbox`, not for a target slot, Redis append, or HTTP
response. Include target timeout and retry duration when estimating drain time,
and monitor receiver latency and error rate before raising the limit. Also
monitor free space on the mail volume because a prolonged downstream or Redis
outage can accumulate local outbox files.

## Shutdown and delivery guarantees

On `SIGINT` or `SIGTERM`, OwlMail stops SMTP intake and new webhook handoffs,
then drains the local outbox, queued work, and active webhook requests for up to
`-webhook-shutdown-timeout`. When the deadline expires, remaining operations
are canceled and shutdown reports an error. For deployments that require
stronger delivery guarantees:

1. Stop upstream SMTP traffic before terminating OwlMail.
2. Set the shutdown deadline to cover the expected queue and retry window.
3. Use Redis for restart-safe queued delivery and persist the complete mail
   directory so pre-queue outbox entries survive a restart.
4. Make receivers idempotent and deduplicate `X-OwlMail-Delivery-ID`.

Without Redis, only the handoff before the in-memory queue is durable; a job is
not restart-safe after it leaves the local outbox. Redis delivery is durable but
at least once, so duplicates remain possible around crashes.

Outgoing relay is also asynchronous. With a persistent mail directory, native
relay jobs are committed under `.owlmail-meta/relay-jobs` before enqueueing and
unfinished jobs are resubmitted at startup. Poll the returned status URL for a
terminal result. Connection and timeout failures receive up to three attempts
with exponential backoff and bounded jitter. Recovery is at least once, so a crash between downstream SMTP
acceptance and the status commit can produce a duplicate attempt.

All outgoing relay entry points use the same streaming SMTP transaction. OwlMail
opens the stored EML only when a worker begins delivery and copies it through a
fixed 32 KiB buffer into the writer returned by SMTP `DATA`; `net/smtp` remains
responsible for CRLF normalization and dot-stuffing. Manual relay, relay to an
explicit address, automatic relay, and the synchronous MailDev-compatible route
therefore do not create an additional message-sized byte slice. A context
cancellation, deadline, source read error, DATA write error, or downstream
disconnect closes the EML source and SMTP connection. If streaming fails after
`DATA` begins, the connection is aborted before the DATA writer is closed so the
downstream server cannot accept a truncated message.

Configuration is not yet validated by one uniform startup pass. S3 option shape
is checked when that backend is enabled, but reachability and credentials can
still fail when an object operation is first attempted. Other components may
normalize values or fail later during listener setup. Treat startup and operation
warnings as actionable, and verify both health endpoints, SMTP receipt, and
attachment download after configuration changes.

## Upgrading to 0.16.0 durable Relay

Read the [0.17.0 upgrade and rollback procedure](Release-0.17.0.md#upgrade-compatibility-and-rollback) before starting a newer binary against existing Relay state. Rehearse against an isolated copy with real outbound destinations disabled. Recovery can resume pending delivery, and delivery remains at least once. Rollback requires the pre-upgrade complete backup and reconciliation of downstream receipts; do not share writable state between versions.

## Backup and upgrade procedure

1. Stop new SMTP traffic.
2. Copy or snapshot the complete mail directory/volume.
3. Record the image tag or binary version and effective flags/environment.
4. Start the new version against a copy when the archive is important.
5. Check `/healthz`, open representative HTML messages and attachments, then
   send a new test message.
6. Keep the backup until rollback is no longer required.

Record and deploy the published `ghcr.io/soulteary/owlmail@sha256:<digest>` in
repeatable environments. Tags are aliases; `main`, `latest`, major, and minor
tags are intentionally moving.

## Troubleshooting

| Symptom | Checks and action |
|---|---|
| Web UI is unreachable | Verify `-web-ip`/`OWLMAIL_WEB_HOST`, port publication, and `/healthz`; inspect startup logs for bind or certificate errors |
| Browser repeatedly asks for credentials | Confirm the effective username/password; a generated password changes on restart; clear stale browser credentials if needed |
| SMTP returns `530 Authentication required` | Authenticate with the configured username/password, or remove both values to intentionally use NO AUTH mode |
| OwlMail fails after setting one SMTP credential | Configure both `-smtp-user` and `-smtp-password`, or remove both; partial credentials never fall back to NO AUTH |
| Container is unhealthy with HTTPS | For 0.17.0, inspect healthcheck output, startup configuration, certificate validity/read permissions and the PID 1/exec-entrypoint requirement |
| Browser notification does not appear | Enable it from the inbox, use HTTPS or localhost, and restore site permission in browser settings |
| Webhook delivery is slow | Check receiver latency, timeout and retry settings; lower retries or fix the receiver before raising concurrency |
| SMTP works but direct SMTPS does not | Publish the `-smtps-port` port, check certificate paths and runtime permission to bind a privileged port |
| Startup fails with an SMTPS bind error | The port is taken or privileged; choose another port with `-smtps-port`, or disable the listener with `-smtps-port 0` and use STARTTLS |
| Relay API returned success but no message arrived | The relay is asynchronous; inspect OwlMail logs, outgoing SMTP connectivity, recipient syntax, and receiver logs |
| Messages disappear after container recreation | Mount a volume at `/app/mail`; an unmounted container filesystem is disposable |
| API client breaks after MailDev migration | Adapt the `/api` versus `/api/v1` prefix, pagination envelope, explicit read operation, and native WebSocket protocol |

Useful checks:

```bash
docker logs --tail 200 owlmail
# OwlMail 0.17.0 includes this configuration-aware probe.
docker exec owlmail /app/owlmail healthcheck --container
curl --fail http://localhost:1080/healthz
curl -u admin:secret http://localhost:1080/api/v1/version
```

## OS-selected ports for parallel tests

OwlMail 0.17.0 accepts `-smtp 0` and `-web 0` to let the operating
system allocate independent listener ports. Omitted options still use 1025 and
1080. `-smtps-port 0` continues to disable the implicit TLS listener; outgoing
SMTP ports must remain between 1 and 65535.

```bash
./owlmail -smtp 0 -web 0 -ip 127.0.0.1 -web-ip 127.0.0.1 \
  -mail-directory ./mail -listen-info-file ./listeners.json
# In another shell, with the same listener and discovery settings:
./owlmail healthcheck -smtp 0 -web 0 -ip 127.0.0.1 -web-ip 127.0.0.1 \
  -mail-directory ./mail -listen-info-file ./listeners.json
```

Read `smtp.host` / `smtp.port` and `web.host` / `web.port` from the JSON to
configure clients. The file appears only after all required listeners have
bound; its presence describes addresses, not dependency readiness. Use
`healthcheck --ready` with the same options for readiness. SMTP-only mode omits
`web`. Wildcard bind addresses should be replaced with a reachable host when
constructing client URLs.

Each instance must own a different discovery path. OwlMail reserves a sibling
`.lock` file, atomically publishes credential-free JSON with owner/PID metadata,
and removes both files on normal shutdown. After a crash, confirm that the old
owner has exited before removing its stale `.lock` and JSON files. A probe checks
the matching owner lock, live PID, ports, bind hosts, base path, TLS mode and
explicit mail directory before using discovered ports. These local files are
not remote service identity or authentication; keep them in a trusted directory.
Unix files are private mode 0600; Windows inherits the directory's ACL.

HTTP settings, same-origin checks, MailDev's SMTP-port setting, and HTTP MCP
browser links use the actual bound port. A stdio MCP observer can reuse the same
configuration and discovery file; if a zero web port cannot be discovered,
browser links are omitted. An explicit `-web-external-url` still takes precedence.
Container probes use the actual listener ports captured at startup.

Go callers opt in with `mailserver.ServerOptions{AllowEphemeralPort: true}`.
The legacy constructors and zero-valued options retain `0 = default SMTP port`.
`BoundAddress()` reports the actual SMTP or HTTP listener address after binding
and before shutdown; `GetPort()` returns that port while bound, otherwise the
requested port. Do not find and release a free port before starting a test:
binding port zero directly avoids that race.
