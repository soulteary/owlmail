# T16.2 · Two personal inboxes and the To/Cc control

[简体中文](personal_notifications.zh-CN.md) · [Joint rehearsal](README.md) · [Identity scope](scope.md)

Run these commands at the repository root. The first uses offline fixtures and test doubles. The second checks the personal API in fresh local storage with the pinned P04 review and P02 control programs from the joint rehearsal guide.

```sh
python3 -B -m unittest discover -s tests/multiuser/rehearsal -p test_personal_notifications.py
python3 -B tests/multiuser/rehearsal/run.py --candidate "$CANDIDATE" --gated "$GATED"
```

This run covers `explicit-history` only. Four notifications delivered before first login stay isolated. Each participant sees zero messages after verification, then two after the next four deliveries. The runner captures one private cursor per participant and sends one To/Cc control with run ID `SIM-Control-E`. Each user gets one copy. The control has no calendar and is counted separately.

## Reading the result

Inspect `loopback.T16.2.personal`. Each step in `stages` checks both lists, previews, read flags and statistics. The `read` row counts read messages. The other rows count visible messages.

| Stage | Action | SIM-A | SIM-B |
|---|---|---:|---:|
| `with_control` | Receive the control | 3 | 3 |
| `read` | A marks their shared event notification as read | 1 | 0 |
| `deleted` | A deletes that notification | 2 | 3 |
| `final` | A removes their control by run ID | 1 | 3 |

- `downloads` uses sample labels and SHA-256 digests. Each participant checks plain text, HTML, raw mail, source and two calendars. `zip_entries` counts three EML files per user, each checked by name and bytes. All three B copies are checked again after cleanup.
- The synthetic MIME To/Cc headers retain `orchard.test`. Delivery waits use the `example.test` SMTP envelope. Each personal cursor and recipient should match only its own control. Waiting for the other recipient should time out with no results.
- `isolation` requires HTTP 400 for the other mailbox's cursor and 404 for both invisible and absent copies. Mixed selections for marking read, deletion and ZIP export must fail in full and leave both mailboxes unchanged.

Native copy IDs and cursors remain in memory. The report omits them and the raw mail. Identity assertions and upstream business services remain simulated. Deployment approval and public release are still pending.
