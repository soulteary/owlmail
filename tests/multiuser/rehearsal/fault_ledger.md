# T16.3 · Scheduler ledger and recovery

[简体中文](fault_ledger.zh-CN.md) · [Joint rehearsal](README.md) · [Two recipients](calendar_delivery.md) · [Original fault model](../preflight/faults_mock.py)

Run from the repository root. The first command rehearses the fixed inventory offline with the Python standard library. The second runs just the ledger tests.

```sh
python3 -B tests/multiuser/rehearsal/run.py
python3 -B -m unittest discover -s tests/multiuser/rehearsal -p test_fault_ledger.py
```

Inspect `offline.T16.3.recovery`. When running the local pair in the [joint rehearsal](README.md), also inspect `loopback.T16.3.recovery`. Both paths use a simulated clock and SQLite ledger. Each case starts in a fresh private directory after the previous directory has been removed. F13 is a separate blocking control outside the twelve primary cases.

## Reading a case

For `SIM-F04`, `handoffs` shows two attempts at simulated seconds 0 and 30 with the same delivery identifier and matching body and ICS digests. The first attempt confirms nonacceptance. The second succeeds. If the handoff raises an exception, the rehearsal stops immediately without inferring nonacceptance.

| Cases | Expected ledger behavior |
|---|---|
| F01 | A domain rejection ends the delivery after one attempt |
| F02, F03 | TLS or service failure. Submission is refused at second 29, then allowed once at second 30 |
| F04, F05 | F04 retries after backoff. F05 transfers a prepared task to the standby consumer at second 15 for one submission |
| F06 | A reopened `submitting` attempt cannot be sent again by the replacement worker. It stays in flight at second 119 and becomes `unknown` at second 120 |
| F07, F08, F13 | A lost reply leaves one attempt and `unknown`. Record the disposition separately. Incomplete evidence keeps F13 isolated |
| F09, F10 | Failure during close or interruption during writeback preserves `accepted`. F10 resumes only the projection |
| F11, F12 | Changed authorization cancels the job before submission. A duplicate wakeup never creates another attempt |

`handoffs` reports committed attempts seen by a separate read-only connection before calling the observer. Each check covers delivery identity, body, calendar, lease, simulated authorization and backend. The primary matrix has 14 attempts. F13 adds one. Attempts include failures before acceptance, so count received copies separately.

`reopens` records the state at each connection restart. Across 13 cases the observer compares all task, attempt, ledger, projection and receiver tables at 32 reopens. After closing the writer in each case it checks the database and foreign keys again in read-only mode. `old_projection_ignored` confirms that replaying an earlier revision changed no records. `timeline_sha256` binds each case to its original timeline, with 160 observations overall. All times come from the simulated clock. Actual scheduling, leases, timing and human decisions require separate target evidence.
