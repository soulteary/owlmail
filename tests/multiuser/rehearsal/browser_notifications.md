# T16.2 · Browser observations for two personal inboxes

[简体中文](browser_notifications.zh-CN.md) · [Joint rehearsal](README.md) · [Personal API](personal_notifications.md) · [Playwright setup](../../browser/README.md)

Use an isolated local host and the two pinned ARM64 programs prepared in the joint rehearsal. Install the locked Playwright dependency under `tests/browser` and use Node.js. Set `CHROME_BIN` to the absolute path of a trusted local Chromium executable. Alternatively, set `PLAYWRIGHT_BROWSERS_PATH` to the matching Playwright browser cache. The runner creates a disposable home directory. For a separate dependency tree, set `NODE_PATH` to its absolute `node_modules` directory.

```sh
python3 -B tests/multiuser/rehearsal/run.py --candidate "$CANDIDATE" --gated "$GATED" --browser
```

Only the explicit `--browser` option starts headless Chromium. An unavailable browser or a mismatch fails that run. The offline model and Linux volume runner require no browser. A null `browser` field indicates that the observation was skipped. This test covers rendered snapshots. The [separate desktop checks](../browser/README.md) cover real background tabs and polling.

## Six snapshots

Inspect `loopback["T16.2"].browser`. Each snapshot uses a separate browser context per synthetic participant. Only GET requests to the temporary loopback origin are allowed. Only the personal API test performs the read and delete operations.

| Stage | Visible A/B | Read A/B | Calendar attachments A/B |
|---|---|---|---|
| `first_login` | 0/0 | 0/0 | 0/0 |
| `post` | 2/2 | 0/0 | 2/2 |
| `control` | 3/3 | 0/0 | 2/2 |
| `read` | 3/3 | 1/0 | 2/2 |
| `deleted` | 2/3 | 0/0 | 1/2 |
| `final` | 1/3 | 0/0 | 1/2 |

The [Playwright observer](../browser/notifications.cjs) checks both bound mailbox statuses, the preview totals, the complete set of rendered IDs, read styling, HTML, text and original source tabs. For each invitation the browser fetches the attachment URL shown in the detail view. It checks the ICS filename and bytes. The browser requests a full ZIP for each nonempty mailbox. The [local runner](browser_notifications.py) compares every ZIP member and its raw bytes with the expected personal copies. This tests the HTTP payloads in the page, without saving them through a native file dialog.

Public results contain counts and flags only. The temporary browser receives no SMTP account material. Identity assertions remain synthetic and `target_tested=false`.
