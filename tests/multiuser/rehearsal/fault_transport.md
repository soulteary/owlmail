# T16.3 · Local delivery and simulated failures

[简体中文](fault_transport.zh-CN.md) · [Joint rehearsal](README.md) · [Two-recipient notices](calendar_delivery.md) · [Original model](../preflight/faults_mock.py)

Run from the repository root. The first two commands need only the fixed SIM-01 fixture and Python's standard library. For the third command, prepare both pinned programs for the same platform using the joint rehearsal guide. Use a dedicated, isolated local host.

```sh
python3 -B tests/multiuser/rehearsal/run.py
python3 -B -m unittest discover -s tests/multiuser/rehearsal -p test_fault_transport.py
python3 -B tests/multiuser/rehearsal/run.py --candidate "$CANDIDATE" --gated "$GATED"
```

## Reading observations

Read `offline.T16.3.transport` for the in-memory run or `loopback.T16.3.transport` for the local program run. Within each case, `signals` lists the observations in attempt order. In `mode=loopback`, the model still simulates the sender interruptions and missing replies.

| Case | Local execution | Ledger and receiver evidence |
|---|---|---|
| F01 Domain restriction | Authenticate over implicit TLS, submit an out-of-scope recipient, require RCPT 550 and skip DATA | Permanent rejection after one attempt |
| F02 TLS | Use an independent empty trust store with the temporary self-signed certificate. Both attempts must fail certificate validation before authentication | The original client's trust policy stays intact |
| F03 Unavailable service | Hold a private loopback port without listening and require refusal or timeout before SMTP on each connection. `receiver.connect_results` records the actual results. This does not apply to any timeout after DATA | The actual service keeps running and there is no fallback |
| F04–05 Retry and takeover | Simulate a temporary refusal before the first F04 submission, then submit on the second attempt. Only the replacement lease holder submits F05 | One receipt per case |
| F06–07 Interrupted submission or missing reply | Receive a real 250. Simulate a stopped worker or an unseen final reply in the sender model | Each original ledger stays `unknown`. A copy exists for each case |
| F08 Explicit rejection with no copy | Simulate a receiver rejection followed by a lost reply. Skip local submission | The original ledger stays `unknown`. A separate simulated record says `rejected` |
| F09–10 Interruptions after acceptance | Receive a real 250 before simulating a closing error or unavailable writeback | Both remain accepted without another submission |
| F11–12 Authorization and duplicate wakeup | F11 cannot enter the transport callback. F12 permits one submission | Zero and one copy respectively |
| F13 Isolated blocking control | Use a separate offline instance with no SMTP connection or receipt | Preserve `unknown`. An empty inbox alone cannot establish rejection. Isolate and block the decision |

The main matrix makes 14 logical attempts. Seven submit DATA to the local review program and receive a 250 response. The independent F13 control is excluded from those counts. Each stored message carries the original delivery label, fixed body and a single ICS attachment. A uses the new A2 address and B holds A's former route for future deliveries. Each platform can check the same MIME bytes. Reports keep synthetic labels, counts and body and attachment digests. They omit account material, temporary ports and raw mail.

The [transport check](fault_transport.py) leaves the server protocol and network settings unchanged. An unexpected transport failure aborts the run and prevents further submissions. A simulated rejection cannot establish what a deployed receiver did. Verify the actual scheduler, live failures, human dispositions and any separately approved replacement delivery in an authorized environment.
