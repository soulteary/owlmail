# OwlMail Documentation

OwlMail is a self-hosted email testing and delivery verification platform for developers, CI and AI agents.

## 📸 Preview

![OwlMail Preview](../../.github/assets/preview.png)

## 🎥 Demo Video

![Demo Video](../../.github/assets/realtime.gif)

## 🌍 Languages / 语言 / Sprachen / Langues / Lingue / 言語 / 언어

- [English](../README.md#english) | [简体中文](../README.md#简体中文) | [Deutsch](../README.md#deutsch) | [Français](../README.md#français) | [Italiano](../README.md#italiano) | [日本語](../README.md#日本語) | [한국어](../README.md#한국어)

---

## 📚 Documentation Structure

### Main Documents

- **[Configuration Reference](./Configuration-Reference.md)**
  - Complete flags, defaults, environment aliases, and precedence.

- **[Reproducible Delivery Faults](./Fault-Injection.md)**
  - Loopback HTTP/SMTP receivers and recovery drills: [runnable receiver](../../examples/faults).
- **[Offline Configuration and Recovery Diagnostics](./Configuration-Doctor.md)**
  - Read-only startup checks and durable relay recovery inventory.

- **[Delivery Waits and Test Runs](./Delivery-Waits-and-Test-Runs.md)**
  - Capture a cursor before triggering mail, wait for exact run/recipient matches,
    and clean up one test run. Available in 0.17.1.
- **[Verification and Delivery Status](./Email-Verification-UI.md)**
  - Verify captured content and inspect or retry failed deliveries in the mailbox.
    Available in 0.17.1.
- **[Browser and Container Regression Checks](./Browser-Regression-Testing.md)**
  - Run the live browser suite and validate packaged healthcheck behavior.

- **[Integration Testing](./Integration-Testing.md)**
  - Deterministic SMTP capture, REST assertions, parallel isolation, and failure diagnosis.
  - **Runnable examples**: [JavaScript, Go, Python, and Compose](../../examples/testing/README.md)
  - **Other languages**: [简体中文](../zh-CN/Integration-Testing.md)

- **[CI Quickstart](./CI-Quickstart.md)**
  - Disposable sidecar lifecycle, readiness, log artifacts, timeouts, and digest pinning.
  - **Other languages**: [简体中文](../zh-CN/CI-Quickstart.md)

- **[AI Agent Testing](./AI-Agent-Testing.md)** and **[MCP Reference](./MCP-Reference.md)**
  - Streamable HTTP and stdio setup, tool limits and how to save a cursor before triggering mail and waiting for delivery.
  - **Other languages**: [AI Agent 测试](../zh-CN/AI-Agent-Testing.md) | [MCP 参考](../zh-CN/MCP-Reference.md)

- **[Testing Recipes](./Testing-Recipes.md)**
  - Registration, password reset, attachments, MIME source, negative delivery, recovery, webhook, and Relay recipes.
  - **Other languages**: [简体中文](../zh-CN/Testing-Recipes.md)

- **[Architecture](./Architecture.md)** and **[Security Model](./Security-Model.md)**
  - Component ownership, data flow, single-instance boundaries, trust model, and deployment checklist.
  - **Other languages**: [架构](../zh-CN/Architecture.md) | [安全模型](../zh-CN/Security-Model.md)

- **[API Reference](./API-Reference.md)**
  - Complete route inventory, request/response conventions, authentication,
    native WebSocket events, curl examples, and the current MailDev migration boundary.
  - **Machine-readable contract**: [OpenAPI 3.1 JSON](../../openapi/openapi.json) | [YAML](../../openapi/openapi.yaml)
  - **Other languages**: [简体中文](../zh-CN/API-Reference.md)

- **[Operations and Troubleshooting](./Operations.md)**
  - Local and Docker profiles, persistence, security defaults, TLS, readiness,
    webhook capacity, backup/upgrade, shutdown boundaries, and failure diagnosis.
  - **Other languages**: [简体中文](../zh-CN/Operations.md)

- **[Relay delivery and recovery](./Relay-Recovery.md)**
  - Check [recipient rules and TLS](./Operations.md#outgoing-relay-tls-and-deadlines), job status and the risk of duplicate delivery after a restart.

- **[Sendmail-compatible CLI](./Sendmail.md)**
  - PHP `sendmail_path`, cron and legacy-program usage, SMTP/TLS/AUTH options,
    envelope handling, stable exit statuses, and safety boundaries.
  - **Other languages**: [简体中文](../zh-CN/Sendmail.md) | [Deutsch](../de/Sendmail.md) | [Français](../fr/Sendmail.md) | [Italiano](../it/Sendmail.md) | [日本語](../ja/Sendmail.md) | [한국어](../ko/Sendmail.md)

- **[Check automatic relay rules before migrating from MailDev](./Relay-Rule-Migration.md)**

- **[Webhook Forwarding](./Webhook-Forwarding.md)**
  - Use the embedded `/webhooks` configurator, or configure filtering, custom
    payload templates, HMAC signatures, retries, and integration with `soulteary/webhook` manually.
  - **Runnable examples**: [minimal, filtered, custom, multi-target, plain text, and Compose](../../examples/webhooks/README.md)
  - **Other languages**: [简体中文](../zh-CN/Webhook-Forwarding.md)

- **[OwlMail × MailDev × MailCatcher × Mailpit - Feature, API, and Migration Guide](./Comparison-and-Migration.md)**
  - A source-checked comparison of capability differences, API incompatibilities,
    and the migration checklist, with every project pinned to a reviewed commit.
  - **Other languages**: [简体中文](../zh-CN/Comparison-and-Migration.md) | [Deutsch](../de/Comparison-and-Migration.md) | [Français](../fr/Comparison-and-Migration.md) | [Italiano](../it/Comparison-and-Migration.md) | [日本語](../ja/Comparison-and-Migration.md) | [한국어](../ko/Comparison-and-Migration.md)

### Release history

See the current release [0.17.1](./Release-0.17.1.md) and the previous release [0.17.0](./Release-0.17.0.md) for installation, verification, upgrade and rollback instructions. See also the [changelog](../../CHANGELOG.md) and [Chinese release history](../zh-CN/README.md#发布历史).

| Series | Earlier releases, newest first |
|---|---|
| 0.16.x | [0.16.0](./Release-0.16.0.md) |
| 0.15.x | [0.15.6](./Release-0.15.6.md) · [0.15.5](./Release-0.15.5.md) · [0.15.4](./Release-0.15.4.md) (incomplete publication) · [0.15.3](./Release-0.15.3.md) · [0.15.2](./Release-0.15.2.md) · [0.15.1](./Release-0.15.1.md) · [0.15.0](./Release-0.15.0.md) |
| 0.14.x – 0.12.x | [0.14.0](./Release-0.14.0.md) · [0.14.0-alpha.1](./Release-0.14.0-alpha.1.md) (prerelease) · [0.13.0](./Release-0.13.0.md) · [0.12.0](./Release-0.12.0.md) |
| 0.11.x | [0.11.4](./Release-0.11.4.md) · [0.11.3](./Release-0.11.3.md) · [0.11.2](./Release-0.11.2.md) · [0.11.1](./Release-0.11.1.md) · [0.11.0](./Release-0.11.0.md) (incomplete publication) |
| 0.10.x – 0.5.x | [0.10.1](./Release-0.10.1.md) · [0.10.0](./Release-0.10.0.md) · [0.9.0](./Release-0.9.0.md) · [0.8.0](./Release-0.8.0.md) · [0.7.0](./Release-0.7.0.md) · [0.6.0](./Release-0.6.0.md) · [0.5.0](./Release-0.5.0.md) |

### Historical Internal Documentation

- **[API Refactoring Record](./internal/API_Refactoring_Record.md)**
  - Historical implementation notes for the move from unversioned routes to `/api/v1/`.
    Use the API Reference above as the current contract.
  - **Other languages**: [简体中文](../zh-CN/internal/API_Refactoring_Record.md) | [Deutsch](../de/internal/API_Refactoring_Record.md) | [Français](../fr/internal/API_Refactoring_Record.md) | [Italiano](../it/internal/API_Refactoring_Record.md) | [日本語](../ja/internal/API_Refactoring_Record.md) | [한국어](../ko/internal/API_Refactoring_Record.md)

### Maintainer Documentation

- **[Release Process](./Releasing.md)**
  - Tagging, binary/checksum and container verification, smoke tests, and the
    pre/post-release checklist.
  - **Other languages**: [简体中文](../zh-CN/Releasing.md)

## Personal inboxes under review

Normal binaries only support standalone startup. These guides cover the isolated candidate.

- [Candidate results and recovery](Multiuser-Candidate.md) · [Outstanding deployment checks](Multiuser-Release-Readiness.md)
- [Stargate deployment preview](Stargate-Deployment.md) · [Identity contract](Stargate-Identity-Contract.md)
- [Recipient route operations](Recipient-Route-Operations.md) · [Control database writer lock](Control-Writer-Lock.md)

## 📖 How to Read Documentation

Documents are organized by language in separate directories. Each language directory contains:
- `README.md` - Documentation index for that language
- Main documents (e.g., the Comparison and Migration Guide)
- `internal/` subdirectory - Historical implementation records

To switch languages, use the language selector at the top of this page or visit the [main documentation index](../README.md).

## 🔄 Contributing

When adding new documentation:

1. Create the English version first in the `en/` directory.
2. Add translations in the corresponding language directories.
3. Update all language README files to include links to new documents.
4. Follow the existing directory structure (documents in language directories, no language suffix in filenames).

## 📝 Document Categories

- **Migration Guides**: Help users migrate from MailDev to OwlMail
- **Release Notes**: Summarize versioned changes, upgrade behavior, and known limitations
- **Operations**: Cover deployment, troubleshooting, and the maintainer release process
- **API Documentation**: Current technical contract and historical refactoring records
- **Internal Documentation**: Development notes and internal processes

---

For more information about OwlMail, please visit the [main README](../../README.md).
