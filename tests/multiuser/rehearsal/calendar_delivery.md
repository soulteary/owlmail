# T16.2 · Two-person calendar delivery

[简体中文](calendar_delivery.zh-CN.md) · [Joint rehearsal](README.md) · [First delivery](delivery.md) · [Identity scope](scope.md)

Run from the repository root. Both commands use the fixed SIM-01 inventory and Python's standard library.

```sh
python3 -B tests/multiuser/rehearsal/run.py
python3 -B -m unittest discover -s tests/multiuser/rehearsal -p test_calendar_delivery.py
```

## Event series

The sender rechecks the current T02.3 review against all four inputs, including T16.1. It uses only the E series of the [archived notification model](../preflight/notifications_mock.py) under `explicit-history`. The new store starts empty. SIM-A receives on SIM-Route-A2 and SIM-B on SIM-Route-A. The blocked SIM-Route-B stays out of the recipient list.

| Phase | Events | Notifications | ICS files | Control copies |
|---|---:|---:|---:|---:|
| Before first login | A, B, AB | 4 | 4 | 0 |
| After first login | A, B, AB | 4 | 4 | 0 |
| To/Cc control | None | 0 | 0 | 2 |

Each private event goes only to its participant. A shared event has one publication and two separately addressed messages, each with a distinct delivery ID and its own copy of the same calendar. The To/Cc check submits one message for two envelope recipients with a single run ID and no attachment.

## Reading the delivery evidence

Read `offline.T16.2.calendar` and, for the optional local process run, `loopback.T16.2.calendar`. In these [sender records](calendar_delivery.py), follow `events[].delivery_ids` to the matching `receipts[].delivery_id` and `traces[delivery_id]`. Each notification links a mail, an outbox row, a leased worker task, one attempt, an accepted revision 2, a receipt and an expected personal copy ID. The consumer checks the committed audience, lease and exact MIME bytes before submitting. A new connection applies four pending results per phase, then confirms a second writeback pass finds zero pending results. A failed submission stops the run without automatic resubmission.

`copy_sha256` covers the complete original MIME bytes. `ics_sha256` covers the decoded attachment. The fixed event UID, filename, calendar contents, plain and HTML bodies and recipient must all match. The report uses route aliases and omits addresses, contents, paths and random storage IDs. The `deleted` field describes the expected disposition after subsequent personal actions. The receiver checks actual per-copy state separately.

The consumer, queue, lease and writeback use disposable SQLite data. Offline mode opens no sockets. In the optional local process run, the caller supplies the isolated transport and verifies the received copies. Neither path tests a deployed scheduler, directory or PHP application. `target_tested=false` and `public_gate=keep_closed`.
