# T16.1 · First SIM-01 notification

[简体中文](delivery.zh-CN.md) · [Original scenario](../preflight/delivery.md) · [Checker](../native_delivery.py)

Run from the repository root with Python 3.9 or newer.

```sh
python3 -B tests/multiuser/rehearsal/run.py
python3 -BO -m unittest discover -s tests/multiuser/rehearsal -p test_delivery.py
```

The first command writes JSON. Read `offline.T16.1` for the self-contained SQLite
and MIME rehearsal. To exercise the local CLI as well, supply the two local
builds from the [joint rehearsal guide](README.md).

```sh
python3 -B tests/multiuser/rehearsal/run.py --candidate "$CANDIDATE" --gated "$GATED"
```

Read `loopback.T16.1` for the result with `transport=implicit_tls_loopback`.
The mock producer creates one event and commits its mail and outbox records
together. A separate thread polls the same temporary SQLite database, leases
the task, rechecks the recipient and policy, and records one attempt before
submission. The database under `upstream/metamta.sqlite` travels with the
T17.1 backup.

The fixture maps B's synthetic orchard address to `b@example.test` in the
CLI. The only transport uses the temporary `gorge` account over implicit TLS
to 127.0.0.1 with certificate and IP verification. The SMTP client has no
fallback. After acceptance, the consumer closes its connection with revision
2 pending and the simulated PHP view at 0. On reopen it applies one result.
A second pass applies zero. No SMTP client participates in reconciliation.

A must see zero copies and B exactly one. The receiver reads B's raw message
and separately downloads its attachment. It checks `SIM-Copy-B-01`,
`X-OwlMail-Delivery-ID: SIM-Delivery-01`, and the exact decoded body and ICS
bytes. Only hashes and synthetic references enter the trace. The
`native_delivery.verify` check joins producer, worker, ledger, receiver and
projection. Expect `verification.status=mock_consistent`, one attempt, one
copy, and no pending writeback. A mismatch stops the run. Use a fresh
temporary installation for each replay.

The scheduler and PHP projection are simulated. Only the loopback run sends
mail to a real local OwlMail process. Both results keep `live_delivery=false`
and `target_tested=false` because no deployed upstream, target, or production
recipient participates. Neither run approves a pilot or a public release.

Once the single receipt matches, continue in a fresh store with [two recipients in T16.2](calendar_delivery.md).
