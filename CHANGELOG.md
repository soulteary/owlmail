# Changelog

All notable changes to OwlMail are documented in this file. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and release tags use
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.17.1] - 2026-12-30

- Refresh cli-kit, health-kit, logger-kit, version-kit and the Go dependencies used by S3 and HTTP request handling.
- Update Bun, golangci-lint, the Go quality report actions and the release workflow.
- See the [0.17.1 release notes](docs/en/Release-0.17.1.md) for installation and rollback.

## [0.17.0] - 2026-12-27

- Configure separate HTTP MCP credentials and tool lists per client. The [two-agent example](examples/testing/mcp/README.md) checks both supported protocol generations. The mailbox stays shared.
- Compare automatic relay rules offline with MailDev 3.0.1 using [check-relay-rules](docs/en/Relay-Rule-Migration.md). Existing OwlMail rule evaluation stays unchanged.
- Refresh the [MailDev migration tests](tests/compat/maildev/README.md) and distinguish a relay still waiting for confirmation from a failed job. Document source protection on single-message deletion.
- Verify the standalone image by digest on native Linux amd64 and arm64 with Docker before assigning release tags. See the [signed image digest and Podman 5.8.3 health check settings](docs/en/Release-0.17.0.md#published-image-and-native-health-checks).
- Keep the [P03 private staging template](scripts/release/p03/release.yml) for future use. Extend SIM-01 rehearsals while normal builds continue to refuse multiuser startup.
- See the [0.17.0 release notes](docs/en/Release-0.17.0.md) for migration, verification and rollback.

## [0.16.0] - 2026-12-26

- Add four opt-in tools to standalone HTTP MCP. `get_attachment` and `check_email` inspect one message. `mark_email_read` updates its read state. `delete_email` previews by default and requires an exact ID and explicit `dry_run: false` to delete. The seven defaults and directory stdio stay read-only. See the [MCP reference](docs/en/MCP-Reference.md).
- Share single-message deletion checks across REST, the MailDev facade and MCP. Preserve sources in active use and pending Relay jobs. Single-message deletion logs omit the subject.
- Exercise delivery ordering, test-run isolation, attachment integrity, confirmation, cancellation, restart and revocation in the [integration examples](examples/testing/mcp/README.md).
- Hide the personal inbox during foreground identity checks and clear old messages if verification fails. A timed-out preview can no longer block future polls.
- Add [isolated CLI and recovery checks](docs/en/Multiuser-Candidate.md) for personal inboxes. The normal executable still rejects multiuser startup.
- Add repeatable, offline SIM-Orchard exercises for multiuser identity, notification delivery and recovery. See the [0.16.0 release notes](docs/en/Release-0.16.0.md).
- On Linux arm64, Podman 5.8.3 did not schedule the health check included in the published image. Set the [container health command explicitly](docs/en/Release-0.16.0.md#published-image-and-podman-health-checks) if no health status appears.

## [0.15.6] - 2026-12-16

- Refresh the Go dependency stack, including `golang.org/x/crypto` to v0.62.0, `golang.org/x/net` to v0.65.0, Fiber v3.8.0, the AWS SDK v2 modules, the MCP Go SDK, and the shared OwlMail support libraries.
- No service API, configuration key, persisted data format, or command-line flag changes.
- See the [0.15.6 release notes](docs/en/Release-0.15.6.md).

## [0.15.5] - 2026-12-12

- Update `golang.org/x/net` to v0.64.0 to fix [GO-2026-7051](https://pkg.go.dev/vuln/GO-2026-7051).
- Build the release binaries and container with Go 1.27.5.

## [0.15.4] - 2026-12-12 (incomplete publication)

- The release vulnerability check stopped publication before binaries or a container image were published.
- Update the release build toolchain to Go 1.27.5.

## [0.15.3] - 2026-12-05

- Add regression tests for canceling MCP cursor waits on shutdown and ignoring deliveries after the service closes.

## [0.15.2] - 2026-12-05

- Update health-kit to v4.0.11, logger-kit to v3.0.9 and version-kit to v4.0.8.
- Extend test coverage for mailbox recovery, relay restart and webhook delivery.

## [0.15.1] - 2026-11-26

Refresh SMTP, SQLite, S3/Redis and toolchain dependencies already on main, and include HTTP/SMTP listener error reporting and lifecycle regression coverage. Standalone remains supported; normal binaries retain the existing multiuser startup gate. No new production multiuser acceptance is claimed.

- github.com/soulteary/health-kit/v4 v4.0.9 → v4.0.10.
- github.com/soulteary/logger-kit/v3 v3.0.7 → v3.0.8.
- github.com/soulteary/version-kit/v4 v4.0.6 → v4.0.7.



## [0.15.0] - 2026-11-13

### Added

- Add `GET /api/v1/me/mailbox` to the multiuser API and a translated inbox notice that explain why a personal inbox is empty: an unverified email, a conflicting address route, or older mail retained under `explicit-history`. The status returns no addresses, owner IDs or message counts, and control-store failures return 503.
- Add the offline `recipient-route` command to inspect, block, reassign and resume future recipient routing. Applying a change requires the expected route revision, a reason, a stopped-writer declaration and the exact plan token, and records operator audit evidence in the same transaction. It adds no listener or online admin route, and does not create identities, change mailbox owners or move history.

### Security

- Block remote images and styles when an email's HTML API URL is opened directly, in the standalone, multiuser, MailDev and MailCatcher HTML views. Links open without an opener or referrer, CID attachment links still download, and the preview's explicit remote-content opt-in is unchanged.
- Keep message subjects and supplied content out of diagnostics when the server requires mailbox ownership: restore, deletion, invalid Date/MIME and routed SMTP errors log internal IDs and failure classifications only. Standalone logging is unchanged.

### Fixed

- Refuse a second control-store writer: every writable open holds an exclusive lock on a persistent `<database>.writer-lock` sidecar until close. Read-only inspection takes no lock. Earlier binaries and raw SQL do not honor the lock and must still be stopped before upgrades or offline changes.
- Encode control database paths as SQLite file URIs so path punctuation is not read as DSN query syntax and Windows drive paths open as absolute paths.
- Reject proxy login redirects, protected responses without the server identity marker, markerless 403 responses and non-JSON successful API responses in the multiuser UI. The private list, detail and status notice are cleared, polling stops, and the Refresh button becomes an explicit localized login reload. Same-identity 403 responses remain operation errors.
- Keep the latest search, filter or pagination change made during an active multiuser mailbox refresh instead of dropping it or rendering the previous response under the new query.
- Add 0–1500 ms of jitter to scheduled multiuser polling and failure backoff; manual refresh and standalone polling are unchanged.
- Translate the multiuser automatic-refresh control in all seven languages and keep its toggle state when the language changes.
- Limit the multiuser claim cache to 4,096 subjects with least-recently-used eviction; evicted subjects repeat the existing idempotent binding path.
- Advance live mailbox merge recovery only for the authenticated identity and in batches of at most 32 messages, so a large or failed merge for another mailbox no longer delays or fails an unrelated login. Startup recovery is unchanged.
- Process online pending-mailbox retention one mailbox and at most 32 expired messages per batch, releasing the control and storage locks between batches.
- Reserve message slots and raw-size lower bounds for every target inbox of a routed SMTP transaction before preparing any copy, and stop at the first quota refusal.
- Apply the 254-byte recipient address limit after IDNA normalization, so login no longer persists an address that SMTP delivery rejects.

### Changed

- Require Go 1.27.4; the build image is `golang:1.27.4-alpine3.24`.
- Update github.com/gofiber/fiber/v3 from v3.6.1 to v3.7.0, github.com/emersion/go-smtp from v0.25.0 to v0.25.1, modernc.org/sqlite from v1.61.1 to v1.62.0, github.com/soulteary/cli-kit from v1.9.3 to v1.9.4, health-kit/v4 from v4.0.5 to v4.0.7, logger-kit/v3 from v3.0.4 to v3.0.6, version-kit/v4 from v4.0.3 to v4.0.5, and the AWS SDK modules aws-sdk-go-v2 from v1.47.5 to v1.47.7, config from v1.33.12 to v1.33.15, credentials from v1.20.12 to v1.20.15 and service/s3 from v1.114.6 to v1.114.8.
- Document Stargate deployment and credential operations and recipient-route operations in English and Chinese, and the control-store writer lock in English.

### Tests

- Run the writer-lock and recipient-route safety tests natively on Linux, macOS and Windows in CI.
- Cover queued multiuser search, invalid proxy responses and direct HTML views in a real browser, and queued filters, pagination and session expiry in the web unit tests.

### Release scope

- Normal binaries retain the multiuser startup gate. The multiuser changes above apply to gated components and were validated with synthetic trusted identities; a deployed Stargate identity contract remains unaccepted.

## [0.14.0] - 2026-11-03

### Changed

- Support standalone operation while retaining the production multiuser startup gate. Synthetic fixtures are not compiled into normal release binaries/images; actual Stargate identity acceptance and multiuser notification deployment remain outside enabled support.
- Clarify published Alpha evidence and the remaining real-identity, notification-path and normal-binary gate acceptance without adding unrelated release prerequisites.

### Fixed

- Bound transient Chromium test-profile cleanup retries without rerunning browser assertions; persistent failures retain diagnostics.

### Tests

- Cover explicit-history isolation with real loopback SMTP/HTTP, including delivery across login and competing stable subjects.
- Exercise Gorge's existing SMTP transport against OwlMail in an isolated component test; this does not establish a real Stargate/Phorge deployment.
- Execute the pinned original Phorge PHP mail adapter through unchanged Gorge and OwlMail, with permanent-recipient rejection and isolated MIME checks; notification authorization, workers, databases and real Stargate claims remain unaccepted.

### Release scope

- Normal binaries retain the multiuser startup gate. Release artifact availability, digests and verification results are recorded from the release workflow, separately from these notes.

## [0.14.0-alpha.1] - 2026-11-02

### Added

- Preview isolated mailbox infrastructure: trusted recipient routing with system SMTP credentials, pending inbox claims, stable identity ownership, scoped APIs, polling UI, persistent quotas, and durable ingress/merge/retention recovery.
- Add mode-specific OpenAPI contracts, offline migration/doctor tooling, process-crash and immutable backup recovery tests, and isolated browser/storage/ACL lab verification.

### Fixed

- Drain a healthy Relay readiness probe before shutdown returns; report a bounded pending-shutdown error when filesystem IO remains blocked instead of silently allowing queue cleanup.
- Retry transient module-download failures in the isolated container fixture without retrying builds/tests or weakening checksum verification.
- Recognize prerelease versions in release-history documentation checks while retaining release ordering and file-existence validation.

### Compatibility and limitations

- This is an infrastructure Alpha preview. Standalone remains the default; production binaries still reject multiuser mode. No environment switch or published fixture bypass enables it.
- Stargate has not supplied a trusted verified-email declaration; real Phorge/Gorge integration and two-physical-host recovery remain unaccepted. Gorge is unchanged.
- Multiuser component contracts exclude MCP, WebSocket, shared spaces, outbound relay, and global mailbox operations. Test-only fixtures and NFS/RichACL server experiments are not production artifacts or supported production NFS deployments.
- Publication depends on the exact merged commit passing CI and the release workflow; this entry is not evidence that artifacts have been published.

## [0.13.0] - 2026-11-02

### Changed

- Share one durable Relay task owner across native API, automatic forwarding, historical routes, and MailDev compatibility calls, with frozen envelope recipients, retry status, source protection, and recovery in SMTP-only mode.
- Persist automatic forwarding through prepared intent, held task, and submitted acknowledgement so interrupted handoffs resume safely after restart.
- Refresh cli-kit v1.9.3, health-kit/v4 v4.0.5, logger-kit/v3 v3.0.4, and version-kit/v4 v4.0.3, including required SQLite/libc and checksum updates; retain Go 1.27.3.

### Added

- Preserve the last downstream SMTP DATA acceptance time and actual recipients in per-message metadata, native/MailDev/MCP details, and the inbox, independently of bounded Relay history.
- Repair successful-task summaries without resending SMTP, expose handoff and receipt repair state, and retain readiness failures until durable recovery succeeds.

## [0.12.0] - 2026-10-29

### Added

- Expose structured Reply-To destinations in native email details, the MailDev REST facade, read-only MCP details, and the inbox without changing In-Reply-To semantics.
- Support opt-in OS-selected SMTP and HTTP ports with bound-address discovery while retaining legacy SMTP constructor defaults and the SMTPS zero-port disable setting.

### Fixed

- Resolve inline CID references in both image sources and attachment links, including bracketed Content-IDs, encoded identifiers, and deployment base paths; preserve stored attachment filenames and unmatched references.
- Parse nested MIME alternatives and related inline attachments with bounded nesting and part counts, retaining streaming attachment storage and rollback on invalid messages.

### Changed

- Update health-kit/v4 from 4.0.2 to 4.0.4 and compatible shared HTTP dependencies; retain Go 1.27.3 and SQLite/libc 1.61.0/1.79.0.

## [0.11.4] - 2026-10-23

### Fixed

- Ignore known generated build outputs when determining checkout cleanliness, and verify every release and snapshot binary records the expected Git revision with `vcs.modified=false`.
- Restrict default-branch image publication to development tags; only formal releases update `latest` and stable SemVer aliases.
- Preserve existing published version tags and assets; issue corrected artifacts as a new patch release.

## [0.11.3] - 2026-10-23

### Changed

- Publish the merged kin-openapi dependency update from 0.149.0 to 0.151.0.
- Update the CodeQL Action to 4.39.0; retain Go 1.27.3.
- Align current-version documentation, examples, and OpenAPI metadata with this patch release.

## [0.11.2] - 2026-10-22

### Changed

- Require Go 1.27.3 and align build images and CI toolchains.
- Update compatible Go dependencies and published Kit versions; refresh module checksums.
- Preserve the project toolchain after quality report generation.


## [0.11.1] - 2026-10-13

Completes the 0.11 feature release after the 0.11.0 publication was interrupted.
Application behavior is unchanged from the 0.11.0 source tag. The feature
changes below are relative to 0.10.1.

### Added

- Process-scoped delivery cursors, bounded REST/MCP waits with replay, exact
  test-run and envelope-recipient selectors, and run-scoped mailbox cleanup.
- Read-only email checks for content, attachments, link hosts, and extraction,
  with Verify and Deliveries tabs, persisted delivery history, and manual
  retries for failed Relay and Webhook deliveries.
- Offline `doctor` diagnostics, SMTP-only operation with `-disable-web`, and a
  `healthcheck` command that follows the server's startup configuration.
- Mailbox command palette and live browser/container regression checks.
- License bundles for release binaries, main-branch snapshots, and containers,
  preserving exact dependency notices and Go toolchain legal texts.

### Changed

- Runtime readiness now checks SMTP, mailbox storage, Relay persistence, and
  configured outbound dependencies; recovery diagnostics expose durable work.
- Reorganized the English and Chinese README around setup and testing workflows.

### Fixed

- Corrected documentation about released versus unreleased features, SMTP AUTH,
  browser-origin boundaries, attachment responses, and HTTP/stdio wait behavior.
- Corrected temporary-storage, webhook handoff, and historical Relay comments,
  restored missing documentation links, and aligned Code of Conduct attribution
  with the Contributor Covenant 1.4 text in use.

## [0.11.0] - 2026-10-13 — incomplete publication

The source tag and container image were pushed, but publication was interrupted
before container signing and binary release creation. Use the complete 0.11.1
release. The original tag and image remain unchanged.

## [0.10.1] - 2026-10-11

### Changed

- Upgrade Go to 1.27.2 and refresh soulteary kits, SQLite/modernc, AWS SDK, and other dependencies.

### Fixed

- `Close` now closes the plain SMTP listener directly, rather than relying on
  the SMTP server to close it. `ListenWithReady` signals ready before handing
  the listener to `Serve`, and `smtp.Server.Close` only closes the listeners
  `Serve` has already registered -- so a shutdown arriving in that window
  closed nothing, and `Serve` then blocked in `Accept` on a listener with no
  owner, leaving the SMTP port bound and `Listen`/`ListenWithReady` never
  returning for the life of the process. This is the plain-listener twin of
  the implicit-TLS race already handled here, and the listener now goes
  through the same one-owner handoff, so startup and shutdown cannot both
  close it. A fast start-then-stop is the realistic way to hit it; in CI it
  surfaced as an intermittent `ListenWithReady did not return after Close`.
  The new test reaches the window deterministically by calling `Close` from
  inside the `ready` callback, which `ListenWithReady` invokes synchronously
  just before `Serve`.

## [0.10.0] - 2026-09-21

### Security

- The Web UI and REST API now validate the browser `Origin` header on every
  request, independently of Web Basic Auth. Validation used to be conditional on
  Basic Auth, which is off by default, so the default deployment answered every
  origin with `Access-Control-Allow-Origin: *`. Binding to loopback did not
  mitigate that: the browser running an unrelated page the developer visits is
  on the same host, so the page could read the whole mailbox including
  password-reset links and verification codes, repoint the outgoing SMTP relay
  at a server it controlled, forward captured mail to an address it chose, and
  empty the mailbox. Requests without an `Origin` header remain allowed and
  unchanged, because non-browser clients never send one: `curl`, HTTP
  libraries, CI scripts, and server-to-server callers are unaffected. The
  health, readiness, and metrics endpoints are inside the boundary rather than
  exempt from it, which is deliberate: every caller that actually probes them
  sends no `Origin` and is unaffected, while a browser page on an unrelated
  origin that used to read `/healthz` was using it as a fingerprinting oracle
  for a loopback service, not as a health check. A browser status page that must
  read them cross-origin names its origin in the new option below.
  New `-web-allowed-origins` and
  `OWLMAIL_WEB_ALLOWED_ORIGINS` list additional browser origins, canonicalized
  by the same parser as `-mcp-allowed-origins`, and an allowed origin is
  answered with a CORS policy naming it exactly, with credentials and an
  unchallenged preflight, so a browser client the operator allowed on purpose
  can read the response. A single `*` is the documented opt-out and restores the
  previous wildcard behavior; it cannot be combined with a named origin, in the
  configuration parser or in the setter, because that combination can only be a
  typo that silently widens a list meant to stay narrow. The WebSocket upgrade
  enforces the same policy, since browsers do not apply CORS to WebSockets and
  that stream carries the same mail bodies. `/mcp` keeps its own, stricter
  policy and is not affected by the Web allow list.
- The read-only MCP HTTP endpoint now validates the browser `Origin` header on
  every request, independently of Web Basic Auth, and owns its own CORS policy
  rather than inheriting the Web one.
  Requests without an `Origin` header remain allowed because non-browser
  clients never send one, so `curl`, MCP SDK HTTP clients, and server-to-server
  callers are unaffected. This closes cross-origin and DNS-rebinding reads of
  captured mail through `/mcp`. New `-mcp-allowed-origins` and
  `OWLMAIL_MCP_ALLOWED_ORIGINS` list additional browser origins, and a single
  `*` disables validation for deployments that control browser access
  elsewhere. An allowed origin is answered with a CORS policy naming it
  exactly, including credentials, the exposed MCP session headers, and an
  unchallenged preflight, so a permitted browser client can actually read the
  response. The `*` opt-out returns a plain wildcard without credentials, so
  disabling validation never grants more than the wildcard CORS the endpoint
  previously fell under. Origins are compared the way a browser serializes
  them: default and zero-padded ports, equivalent IP spellings, and
  internationalized domain names all match their canonical form.
- Captured mail is no longer written into a world-listable directory, and every
  artifact the storage layer commits now pins its own mode. The mail directory
  was created `0755`, so any other local account could list the mailbox: message
  identifiers, `.eml` filenames, sizes, timestamps, and which messages carried
  attachments. That listing is the exposure this closes, and the mail directory
  defaults to a path under the shared system temporary directory, so it was the
  out-of-the-box arrangement rather than an unusual one. Attachment files were
  additionally created `0644`; on the SMTP capture path their bytes stayed
  unreachable because the per-message directory holding them was `0700`, but a
  world-readable mode a directory happens to cover is a latent hole rather than
  a protection, and `saveAttachmentReaderInDirectory` created that directory
  `0755` on its own. The mail directory is now `0750`, per-message attachment
  directories `0700`, and attachment files `0600`. The message body, the
  metadata sidecar, and the staging file each message is committed through are
  now pinned with an explicit `chmod` as well, so none of them depends on
  `os.CreateTemp`'s default or on the umask OwlMail was started under.
- The tightened modes apply only to artifacts written after the upgrade.
  Nothing is chmod-ed retroactively, because silently rewriting the modes of an
  existing mail directory is a surprising side effect of a version bump and
  would break a deployment that deliberately shares the volume with another
  container. Operators who want an existing directory tightened can run
  `chmod 0750 "$MAIL_DIR"`, then
  `find "$MAIL_DIR" -mindepth 1 -type d -exec chmod 0700 {} +` and
  `find "$MAIL_DIR" -mindepth 1 -type f -exec chmod 0600 {} +`. No mode is
  widened: every change here is a tightening or pins a mode that was already
  correct by accident.

### Added

- Go fuzz targets now cover the four places where OwlMail parses fully
  attacker-controlled input: the MIME entry point every captured message goes
  through, the HTML sanitizer whose output the web UI preview renders, the
  `Date` header fallback that supplies a message's sort key and retention age,
  and the hand-written glob matcher that decides which webhook targets a
  message reaches. Each target asserts properties rather than absence of
  panics -- the sanitized body is re-parsed as a browser would read it and must
  hold no active element, event handler, or executable URL scheme; the message
  parser must never return a nil email with a nil error, because four of its
  five callers dereference the result immediately after checking only the
  error; and the
  webhook matcher is compared against `path.Match`, whose grammar it
  reimplements without the separator role. The seed corpora are built from the
  existing test fixtures plus truncated transfers, unterminated boundaries and
  quoted strings, and absurd transfer encodings. A CI job replays every seed
  and fuzzes each target for thirty seconds on each pull request, and uploads
  any failing input as the reproducer.
- The read-only MCP HTTP endpoint now serves the modern stateless `2026-07-28`
  protocol and legacy stateful protocol revisions concurrently on the same
  authenticated route, with request cancellation and waiter quotas adapted to
  the sessionless model.
- `-smtps-port` and `OWLMAIL_SMTPS_PORT` select the port of the implicit-TLS
  (SMTPS) listener that `-tls` starts, and `0` starts no SMTPS listener at all
  so a deployment can offer STARTTLS on the SMTP port without a second bind.
  The listener was fixed at the privileged port 465, so the published container
  image could never bind it as the non-root user it runs as, and two OwlMail
  instances on one host could not both enable TLS.
- `.golangci.yml` pins the lint rule set that CI has been running implicitly
  and extends it with fourteen linters that report zero issues on the current
  tree, so upgrading golangci-lint can no longer silently add or drop a check.
- `.github/dependabot.yml` schedules weekly Go module, GitHub Actions, and
  Docker base-image updates. Routine version updates are grouped by dependency
  family; security advisories stay ungrouped so each arrives with its own
  context.
- Pull requests that change the container image now build and run it. CI loads
  the single-architecture image into the runner's daemon, waits for the
  container's readiness probe, checks the release metadata that the build
  arguments embed through `-ldflags`, confirms the running binary reports the Go
  release the `Dockerfile` pins, and captures a message over SMTP that it reads
  back and deletes through the API. Every other pull request check builds
  with the toolchain in `go.mod`, so a change confined to the `Dockerfile` used
  to merge without anything having built it and first ran on `main`, where the
  same workflow moves the `latest` tag.
- A documentation test holds the builder image and `go.mod` to a single Go
  release, and both `Dockerfile` stages to a single Alpine release. The Go
  version is declared in two files that nothing connected before, so a base
  image bump could leave the published container and the released binaries of
  one tag on different toolchains, with `govulncheck` only ever seeing one of
  them.

### Changed

- Security policies now live with the other GitHub community health files in
  `.github`, provide navigation across all seven translations from both file
  views and GitHub's Security policy view, and document support for the current
  `0.9.x` and previous `0.8.x` release series.
- `.github/dependabot.yml` now ignores minor Go base-image updates as well as
  major ones, which is what its own comment already described. Only patch bumps
  arrive on their own, and each one has to carry the matching `go.mod` toolchain
  line before it can merge.
- The comparison and migration guide now covers Mailpit alongside MailDev and
  MailCatcher, pinned to the reviewed commit
  `0bbbb233db56b185035ec3d1730228506dbb8f04` the same way the other projects
  are. Mailpit is the closest widely used alternative in OwlMail's space — a
  single Go binary with SMTP capture, a Web UI, a REST API, webhooks, and a
  sendmail analogue — and a comparison that never named it invited the reader
  to assume it had been avoided rather than examined. Every Mailpit cell was
  read out of that checkout, cells the source could not settle say so instead
  of guessing, and the guide states plainly where Mailpit covers ground OwlMail
  does not: HTML, link, and SpamAssassin checks, POP3 retrieval, message
  tagging, SMTP fault injection, a send API, and a tenant-partitioned shared
  database. It also cross-references Mailpit's `--allowed-hosts` Host allowlist
  with OwlMail's MCP `Origin` validation, because both answer the same
  DNS-rebinding problem at different scopes. No Mailpit compatibility facade
  exists and none is claimed. The document title, executive summary, and
  navigation entries across both documentation indexes and all seven root
  READMEs were widened to match the new scope.
- A configuration whose SMTPS listener cannot bind now fails to start instead of
  starting without it. This is a deliberate behavior change. OwlMail logged
  "SMTPS Server running" before it attempted the bind and then discarded the
  bind error, so the common case of `-tls` inside the container image, where the
  non-root user cannot take the privileged port 465, produced a process that
  reported a successful start, passed readiness, and had nothing accepting
  SMTPS; clients could only discover it as a connection refused at send time.
  The startup error now names the address that could not be bound and points at
  `-smtps-port`. A deployment that has been running with a silently dead
  listener has to move it with `-smtps-port` or turn it off with
  `-smtps-port 0`, which keeps STARTTLS available on the SMTP port. A start
  rejected this way releases the plain SMTP listener it had already bound. The
  log line is written only after the listener is bound and reports the port
  that was actually bound.
- Upgraded three `soulteary` kit dependencies to their latest major versions:
  health-kit v2.2.0 to `github.com/soulteary/health-kit/v4` v4.0.0, logger-kit
  v2.2.0 to `github.com/soulteary/logger-kit/v3` v3.0.0, and version-kit v2.2.0
  to `github.com/soulteary/version-kit/v4` v4.0.0. Each of these majors exists
  only to move an optional dependency out of its root package, so a binary
  links what it actually serves; none of them changed a signature or a response
  byte that OwlMail relies on. The only call site that moved is the `/version`
  endpoint: version-kit v4 relocated the `net/http` handlers to a
  `httpadapter` subpackage, so the route now calls `httpadapter.Handler` with
  the same root-package `version.HandlerConfig{IncludeBuildDetails: true}` as
  before. health-kit's move only affects its Redis probe, which OwlMail does
  not use, and logger-kit's only affects its Fiber helpers, which OwlMail does
  not use either, so both are import-path changes. The `-ldflags -X` paths in
  `Dockerfile` and the release workflow were repointed at the v4 module path in
  the same change: a stale `-X` path is not a build error, it just leaves the
  linker with nothing to write to, and the release image would report `dev`
  while still passing CI. Routes, response bodies, response headers and log
  fields are unchanged.

### Fixed

- Shutdown now closes the implicit-TLS listener directly rather than relying on
  the SMTPS server to close it. Startup hands that listener to the serving
  goroutine, so a shutdown that arrived before the goroutine registered it left
  the SMTPS port bound for the remaining life of the process.
- A `Date` header of `Mon, 01 Jan 0001 00:00:00 +0000` no longer becomes a
  message's timestamp. That value parses cleanly against RFC 1123 with a
  numeric zone, the first layout OwlMail tries, so it was returned as the
  parsed date and bypassed the current-time fallback the function otherwise
  applies to anything it cannot read. The zero time is not a timestamp anywhere
  else in the storage layer: it is how "no time recorded" is spelled, the
  read-only loader substitutes a file's modification time when it sees one, and
  a message carrying it sorts ahead of every real message for as long as the
  mailbox lives. Because the value arrives in a header, any sender could choose
  it. A parsed date is now accepted only when it is non-zero, so a year-0001
  header takes the same fallback as any other unreadable one. The fuzz target
  added in this release found this on its first run, and both spellings are
  permanent seeds.
- The HTML sanitizer no longer discards a stylesheet `<link>` when a body is
  sanitized more than once. bluemonday appends its own `nofollow` and
  `noreferrer` tokens to the `rel` of every element carrying an `href`,
  `<link>` included, and the resulting `rel="stylesheet nofollow noreferrer"`
  no longer matched the policy that had just produced it: the second pass
  dropped the `rel`, the post-processing step then found no stylesheet token,
  and the element disappeared. The sanitizer's output is now accepted by its
  own policy. No shipping path sanitized a body twice, so no released version
  rendered a message wrongly because of this; what it means is that the
  sanitizer's output was outside the language its own policy accepts, which is
  the shape every mutation-XSS bug takes and the property any future re-render
  path would have depended on. A fuzz target found it on a seed taken verbatim
  from the existing test suite.

## [0.9.0] - 2026-09-03

### Added

- A live CI job now builds OwlMail and runs the dependency-free JavaScript,
  Python, and Go integration examples against the same server, including their
  mailbox cleanup paths.
- Documentation contract tests now cover every registered machine-facing API
  route, concrete MCP HTTP methods, complete MCP prompt arguments, executable
  command structure, and pinned GitHub Actions references.

### Changed

- The seven root READMEs and the English and Chinese documentation indexes now
  present OwlMail as an AI-native integration-testing gateway while keeping
  MCP default-off, bounded, read-only, and non-essential to the core server.
- `VERSION` is the single source for the current documentation release. The
  release workflow rejects a tag that does not match it, and documentation
  tests derive release paths, image tags, examples, and expected metadata from
  that value.
- The live integration-example workflow now runs only when Go sources,
  dependencies, runnable examples, or the workflow itself change; maintainers
  can still start it manually.

### Fixed

- Documentation examples now bind Docker ports to loopback, persist the default
  mail directory, pin the current release source, Go install, and source-commit
  image, and use executable CI commands with bounded network waits.
- Integration examples now preserve primary and cleanup failures, report
  cleanup errors, support IPv6 SMTP hosts, reject cleanup redirects, avoid
  buffering cleanup response bodies, drain bounded Go responses, and recover
  the captured message ID after SMTP acceptance when the initial lookup fails.
- The Go Report Card workflow no longer replaces its stable documentation page
  with line-number output. The CI push trigger explicitly excludes the generated
  badge so future token changes cannot repeat the full test, lint, vet, and build
  jobs, while pull request validation remains unchanged.
- Relay persistence documentation now states that it requires a configured mail
  directory and applies to native asynchronous relay jobs.

## [0.8.0] - 2026-09-03

### Security

- Outgoing SMTP relay now uses explicit `plain`, mandatory `starttls`, or
  implicit `smtps` transport. TLS and certificate failures stop delivery
  without plaintext fallback, hostname verification is enabled by default, and
  credentials are rejected on cleartext connections.
- Active attachment types such as HTML, SVG, XML, and JavaScript are forced to
  download with `nosniff` protection and sanitized filenames.

### Added

- Native asynchronous relay jobs use persistent status lookup, bounded retry,
  restart recovery, source-file leases, and at-least-once delivery semantics
  when a mail directory is configured; otherwise the job store is in memory.
- Flat layered YAML and JSON configuration with strict validation and explicit
  CLI, environment-alias, environment, file, and default precedence.
- Optional SQLite mailbox indexing while stored EML and sidecar files remain
  authoritative.
- Prometheus metrics and structured JSON logging.
- A default-off MailCatcher REST facade for message access and deletion without
  WebSocket-bus emulation.
- A read-only MCP stdio bridge that reuses the existing MCP tools, resources,
  prompts, limits, and mailbox store while keeping protocol frames on stdout.
- Inbox content tabs, browser history, keyboard navigation, and confirmation-
  guarded manual relay controls.
- Configurable SMTP greeting, command, recipient, size, read-timeout,
  write-timeout, and DATA-concurrency limits.
- A source-pinned OwlMail, MailDev, and MailCatcher comparison.

### Changed

- Relay DATA and raw-source responses stream from validated EML paths instead
  of allocating message-sized buffers; bounded exports use lightweight mailbox
  summaries.
- Runtime outgoing relay configuration uses immutable per-job snapshots and
  coordinates enable, disable, update, enqueue, drain, and idempotent shutdown.
- API list queries and bulk mutations reject malformed, unknown, negative, or
  oversized inputs rather than silently normalizing them.

### Fixed

- Relay recovery starts only after SMTP and the Web API bind successfully, and
  pending jobs protect their source EML from deletion and startup cleanup.
- Persistent relay queues deduplicate recovered work and retain envelope
  metadata across attachment migration and read-only MCP refreshes.

## [0.7.0] - 2026-09-02

### Added

- Read-only MCP testing workflows with compact latest-email lookup, bounded
  event-driven delivery waits, Web UI deep links, inbox/statistics/email
  resources, and verification/reset/delivery prompts. Waiters are limited per
  session and process and are removed on cancellation, timeout, session close,
  or shutdown; generated links support HTTPS, reverse-proxy base paths, and the
  explicit `OWLMAIL_WEB_EXTERNAL_URL` origin.
- An optional, default-off MailDev REST facade under `/api`, with independent
  MailDev-shaped full-email and summary DTOs, filtering and pagination,
  read-on-detail behavior, bulk deletion, content downloads, synchronous relay
  results, config, health, and directory reload routes. It shares OwlMail's
  storage, Basic Auth, HTTPS, and base pathname while explicitly excluding
  Socket.IO compatibility.
- A complete OpenAPI 3.1 contract for the native `/api/v1` API in JSON and
  YAML, including request/response examples, authentication and public probe
  boundaries, base-path-aware read-only specification endpoints, asynchronous
  relay semantics, WebSocket upgrade documentation, and CI route-drift checks.
- A sendmail-compatible `owlmail sendmail` subcommand for PHP, cron, and
  legacy programs. It submits stdin through the normal SMTP boundary, supports
  `-t`, `-f`, `-i`/`-oi`, explicit recipients, AUTH, STARTTLS, and SMTPS,
  removes Bcc and Resent-Bcc fields, negotiates SMTPUTF8, bounds the whole
  SMTP submission with a configurable timeout, and returns stable sysexits-style
  statuses for usage, message-data, permanent SMTP, local I/O, and temporary
  SMTP failures.
- A configurable per-process SMTP DATA concurrency limit shared by ordinary
  SMTP, STARTTLS, and SMTPS. The default of eight protects MIME parsing,
  transactional staging, attachment hashing, and S3 uploads; `0` preserves an
  explicit unlimited mode, while capacity returns retryable `451 4.3.2` after
  safely draining the rejected message without creating storage artifacts.
- An optional, default-off read-only MCP server using the official Go SDK's
  Streamable HTTP transport. It exposes compact list/search, detached email,
  lossless base64-encoded bounded raw source, and attachment-metadata tools;
  shares Web Basic Auth,
  HTTPS, and base-path routing; and bounds idle-session and shutdown cleanup.
- An idempotent `migrate-attachments` offline command for resumable local-to-S3
  attachment migration, with dry-run planning and read-only remote validation,
  bounded retries, per-attachment progress, exact filename/size/SHA-256
  verification, atomic metadata commits, and opt-in local deletion after remote
  verification.
- Responsive HTML email preview width presets for 100%, 1440, 1024, 768,
  425, 375, and 320 px without reloading the message or replacing its secure
  iframe.
- Configurable reverse-proxy subpath deployment with `-base-pathname`,
  `OWLMAIL_BASE_PATHNAME`, and the compatible `MAILDEV_BASE_PATHNAME` alias.
  The prefix covers embedded pages and assets, REST and compatibility routes,
  attachment downloads, native WebSockets, and the Service Worker scope while
  preserving the existing root-path default.
- Real inbound SMTP AUTH with PLAIN and LOGIN mechanisms, constant-time
  credential checks, and protocol-level rejection of unauthenticated mail
  transactions.
- Optional `-smtp-auth-require-tls` /
  `OWLMAIL_SMTP_AUTH_REQUIRE_TLS` policy that rejects PLAIN/LOGIN on cleartext
  connections while preserving STARTTLS, SMTPS, and anonymous NO AUTH delivery.
- Optional S3-compatible object storage for decoded attachments, including
  bounded transactional uploads and rollback, restart-safe metadata, bounded
  streaming downloads, recoverable deletion and quarantine cleanup,
  content-verified legacy attachment mapping, retention cleanup, and
  compatibility with existing local attachments.
- Cached S3 readiness checks using preferred read-only `HeadBucket` with a
  bounded prefix-scoped fallback for least-privilege policies, separate
  liveness and readiness endpoints, bounded probe timeouts, automatic recovery,
  and an opt-in strict startup check that preserves the non-strict default.

### Changed

- HTML email previews now combine server-side sanitization with a zero-permission
  iframe sandbox, a no-referrer policy, and a restrictive per-preview CSP.
  Remote images, fonts, stylesheets, and media are blocked by default and can
  be loaded only through an explicit, non-persistent per-message action. CID
  images continue to resolve through OwlMail's local attachment endpoint.
- Decoded MIME attachments now stream through a fixed-size buffer into private
  transaction staging files while size and SHA-256 are calculated. Large
  attachments no longer require an additional attachment-sized byte slice;
  body read, staging write, S3 upload, and rollback failures reject the message
  before it becomes visible.
- Mailbox list and preview queries now filter, sort, and paginate under a
  thread-safe store snapshot before cloning results. Full list responses clone
  only the selected page, while preview responses build lightweight summaries
  without cloning complete message bodies, headers, or attachments.
- The Web inbox now uses compact email previews for mailbox lists and only
  fetches complete message content after a message is selected.
- The zero-credential default is now documented as NO AUTH mode. It accepts
  unauthenticated delivery and arbitrary PLAIN/LOGIN credentials for test
  clients that require SMTP credentials. Configuring both inbound credentials
  enables required AUTH; configuring only one now fails startup.
- The SMTP and SMTPS message-size limit is configurable with
  `-smtp-max-message-mb` / `OWLMAIL_SMTP_MAX_MESSAGE_MB` and now defaults to
  100 MiB instead of 1 MiB.

## [0.6.0] - 2026-09-01

### Added

- Mailbox governance with independent age, message-count, and disk-usage
  limits, periodic cleanup metrics, atomic read-state sidecars, and bounded
  streaming ZIP exports.
- Optional Redis Streams-backed webhook delivery with restart recovery,
  dead-letter records, stable delivery IDs, active lease renewal, graceful
  drain, and replay-aware HMAC headers containing a timestamp and nonce.
- A local webhook outbox that durably records queue handoffs before Redis or
  the in-memory worker accepts them.
- Service-worker browser notifications with inbox-safe click routing and
  email deep links for mobile browsers.

### Changed

- The in-memory mail store now uses an ID map with ordered IDs and returns deep
  snapshots to API, WebSocket, webhook, and other event consumers.
- Webhook target concurrency is enforced per HTTP request, text globs match
  arbitrary strings including slashes, and shutdown drains queued and active
  deliveries up to the configured deadline.
- Authenticated HTTP and WebSocket origin checks can use an explicitly
  configured browser-facing scheme when TLS terminates at a trusted proxy.
- Locale initialization now renders translated empty-state content before the
  first API response and recognizes `zh-SG` as Simplified Chinese.

### Release engineering

- CI now runs the race-enabled coverage suite once and reuses its output for
  the Job Summary and a seven-day HTML artifact. The duplicate Codecov workflow
  and silently ignored external upload failures were removed.
- Pull requests now build once on Ubuntu, main cross-compiles snapshots on
  Ubuntu with seven-day retention, and only the release workflow handles tag
  binaries and versioned container images. Build workflows cancel superseded
  branch runs and skip documentation-only changes.
- Formal releases now publish per-binary SPDX SBOMs, GitHub provenance
  attestations, a keyless Sigstore signature for the checksum manifest, signed
  container manifests, BuildKit SBOM/provenance attestations, and explicit OCI
  source, revision, version, and license labels.
- Stable moving image aliases are disabled for older release retries and are
  revalidated against freshly fetched tags immediately before publication.

### Fixed

- Incoming messages and attachments are staged, synced, and atomically renamed
  before they become visible in memory. Startup recovery now quarantines
  incomplete, corrupt, and orphaned storage artifacts without deleting
  unrelated directories or previously quarantined evidence.
- Mail deletion, cleanup, startup restoration, and bulk read operations now
  surface persistence failures instead of reporting success after disk state
  diverges from memory.
- Redis webhook lease renewal verifies ownership atomically, webhook nonce
  expiry is exclusive at the validity boundary, and individual target
  schedules no longer block unrelated targets.
- Browser notifications wait for an active service worker and preserve the
  selected email when focusing or opening an inbox window.

## [0.5.0] - 2026-08-30

### Added

- An embedded English/Chinese Webhook Configurator at `/webhooks` for building,
  importing, validating, copying, and downloading version 1 forwarding rules.
  Configuration is processed locally in the browser and is not activated until
  the downloaded file is selected with `-webhook-config` and OwlMail is
  restarted.
- Generic outgoing webhook delivery for newly received email, including
  multiple targets, wildcard filters, JSON-safe and plain-text templates,
  environment-backed values, HMAC-SHA256 signatures, bounded retries, and
  per-target timeouts.
- Runnable webhook scenarios for a minimal receiver, filtered notifications,
  custom payloads, multiple targets, plain text, and an end-to-end
  `soulteary/webhook` Compose stack.
- An embedded English/Chinese help page available from the inbox and at
  `/help` without separate runtime assets.
- Opt-in browser notifications for messages received over the live WebSocket.
- A process-wide webhook concurrency setting with a recommended default of
  `8`; `0` explicitly selects unlimited delivery concurrency.
- Browser and documentation contract tests, including API-route, configuration,
  local-link, and notification checks.

### Changed

- Migrated the HTTP implementation to Fiber v3.
- A lone Web Basic Auth username now receives a generated 32-character
  temporary password printed once to stderr. A lone password now uses the
  default username `admin`; neither value still disables authentication.
- Authenticated browser API and WebSocket requests are restricted to OwlMail's
  own origin. Server-to-server clients without a browser `Origin` header are
  unaffected.
- Webhook capacity is acquired before starting a handler goroutine, preventing
  unbounded goroutine creation when a finite concurrency limit is configured.
- Source builds move to Go 1.27.0 and refresh the project's Go, container, and
  CI dependencies.
- Project documentation now distinguishes MailDev-style workflows from exact
  API compatibility and records the current SMTP-authentication limitation.

### Release engineering

- Browser and documentation checks now use the repository-pinned Bun 1.4.0
  toolchain, and the release workflow repeats those checks against the exact
  release tag before publishing assets.
- The release workflow also gates publication on dependency verification,
  formatting, `go vet`, race-enabled Go tests, and `govulncheck`.
- Release notes are versioned in the repository and prepended to GitHub's
  generated change list.
- Manual release workflow runs must reference an existing semantic-version tag
  and build that tag instead of the default branch.
- Release binaries and container images embed their version, commit, build
  timestamp, and source tag; the workflow smoke-tests the version endpoint.
- Go Report Card output is generated in the repository with
  `soulteary/goreportcard-action` rather than loaded from the external service.

## [0.4.0] - 2026-01-27

- Adopted `soulteary/cli-kit` for command-line and environment configuration.

Earlier release notes remain available on the
[GitHub Releases page](https://github.com/soulteary/owlmail/releases).

[Unreleased]: https://github.com/soulteary/owlmail/compare/v0.17.1...HEAD
[0.17.1]: https://github.com/soulteary/owlmail/compare/v0.17.0...v0.17.1
[0.17.0]: https://github.com/soulteary/owlmail/compare/v0.16.0...v0.17.0
[0.16.0]: https://github.com/soulteary/owlmail/compare/v0.15.6...v0.16.0
[0.15.6]: https://github.com/soulteary/owlmail/compare/v0.15.5...v0.15.6
[0.15.5]: https://github.com/soulteary/owlmail/compare/v0.15.3...v0.15.5
[0.15.4]: https://github.com/soulteary/owlmail/compare/v0.15.3...v0.15.4
[0.15.3]: https://github.com/soulteary/owlmail/compare/v0.15.2...v0.15.3
[0.15.2]: https://github.com/soulteary/owlmail/compare/v0.15.1...v0.15.2
[0.15.0]: https://github.com/soulteary/owlmail/compare/v0.14.0...v0.15.0
[0.14.0]: https://github.com/soulteary/owlmail/compare/v0.13.0...v0.14.0
[0.14.0-alpha.1]: https://github.com/soulteary/owlmail/compare/v0.13.0...v0.14.0-alpha.1
[0.13.0]: https://github.com/soulteary/owlmail/compare/v0.12.0...v0.13.0
[0.12.0]: https://github.com/soulteary/owlmail/compare/v0.11.4...v0.12.0
[0.11.4]: https://github.com/soulteary/owlmail/compare/v0.11.3...v0.11.4
[0.11.3]: https://github.com/soulteary/owlmail/compare/v0.11.2...v0.11.3
[0.11.1]: https://github.com/soulteary/owlmail/compare/v0.11.0...v0.11.1
[0.11.0]: https://github.com/soulteary/owlmail/compare/v0.10.1...v0.11.0
[0.10.1]: https://github.com/soulteary/owlmail/compare/v0.10.0...v0.10.1
[0.10.0]: https://github.com/soulteary/owlmail/compare/v0.9.0...v0.10.0
[0.9.0]: https://github.com/soulteary/owlmail/compare/v0.8.0...v0.9.0
[0.8.0]: https://github.com/soulteary/owlmail/compare/v0.7.0...v0.8.0
[0.7.0]: https://github.com/soulteary/owlmail/compare/v0.6.0...v0.7.0
[0.6.0]: https://github.com/soulteary/owlmail/compare/v0.5.0...v0.6.0
[0.5.0]: https://github.com/soulteary/owlmail/compare/v0.4.0...v0.5.0
[0.4.0]: https://github.com/soulteary/owlmail/releases/tag/v0.4.0

[0.11.2]: https://github.com/soulteary/owlmail/compare/v0.11.1...v0.11.2

[0.15.1]: https://github.com/soulteary/owlmail/compare/v0.15.0...v0.15.1
