# T17.2 · Local startup, directory and timeout checks

[简体中文](api_check.zh-CN.md) · [Joint rehearsal](README.md) · [Candidate checks](../candidate/README.md) · [Full browser checks](../browser/README.md)

First run `verify.py --explicit-only` and the headed browser checks in the isolated P04 review tree as described in the candidate instructions. This additional command requires the [pinned ARM64 pair](loopback.py). It uses disposable directories, certificates, synthetic identities and loopback listeners. Keep existing mail and deployment credentials outside the lab.

```sh
python3 -B tests/multiuser/rehearsal/api_check.py \
  --candidate "$CANDIDATE" --gated "$GATED" \
  --chrome "$CHROME_BIN" --browser-dir "$BROWSER_DIR"
```

- `doctor_read_only` compares exit status, readiness, individual diagnostic results, file contents and permissions for a valid configuration, the unsupported policy and a separate copy missing the authority. Only the first may pass. None may change the store.
- `cross_mode_refusals` opens each nonempty directory in the other mode. Both starts must fail on the directory type before publishing listener information. Check both mail trees and reopen the multiuser store with its original settings to verify each mailbox.
- `browser_timeout` runs headless Chromium. After switching the synthetic proxy identity, Playwright holds one manual refresh of `/me/mailbox` without fulfilling or aborting the request. Wait for the page's own ten-second timeout, verify that the previous list and detail disappeared, then refresh and confirm only the new user's mail appears. The measurement covers interception through the visible unavailable notice, with a local tolerance of 9 to 20 seconds.
- Omit `--chrome` to skip the browser and report `null`. For a browser run, point `BROWSER_DIR` to the directory containing dependencies installed from `tests/browser/bun.lock` and `CHROME_BIN` to local Chrome. Run offline tests with `python3 -B -m unittest discover -s tests/multiuser/rehearsal -p 'test_api_check.py'`.

The local process and inboxes are real. The proxy assertions, stalled request and scenario are synthetic. The headed suite separately covers foreground changes and HTTP 401. This check cannot approve a deployment or change the public gate.
