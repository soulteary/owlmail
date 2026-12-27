# Browser checks against a multiuser candidate

[简体中文](README.zh-CN.md) · [Existing Playwright suites](../../browser/README.md) · [P05 restricted checks](../Acceptance.md)

Add `--explicit-only` to the command below for P04. The runner binds future delivery routes for both users before sending test mail.

Use a trusted candidate that can start in multiuser mode on an isolated test
host. The ordinary release binary still rejects this configuration. The runner
never builds a binary or changes the release gate.

Install the locked dependencies from `tests/browser`. Use Python 3.10+, Node,
OpenSSL with `-addext`, Apache `htpasswd` with bcrypt and a desktop Chromium
executable. Run from the repository root on a desktop display as a regular
user. On Linux use a display such as Xvfb. The full browser must support
actual tab visibility changes. Do not use the headless shell.

```sh
(cd tests/browser && bun install --frozen-lockfile)
python3 -B tests/multiuser/browser/run.py \
  --binary /absolute/path/to/owlmail-candidate \
  --chrome /absolute/path/to/chrome
```

Pass `--browser-dir` to use a separate copy of `tests/browser` with installed
dependencies. Allow around three minutes for the real timers. Add
`--validation-failures` to run just the interrupted account-switch matrix. A failed check
or missing prerequisite exits unsuccessfully.

- [The owner](run.py) starts the supplied binary twice with fresh directories,
  private random loopback ports and no inherited OwlMail settings. It sends
  synthetic mail to the standalone instance and uses authenticated STARTTLS
  with a temporary, verified TLS certificate for personal mail.
- [The client](check.cjs) uses Playwright with a fresh native profile. Only
  its requests to the test instance carry synthetic trusted-proxy assertions.
  It checks verification before claim, the personal list and selected detail,
  actual tab visibility, polling and the switch to another identity on resume.
  Dropping the identity produces an actual HTTP 401. The client checks the
  cleared view and stopped polling. Standalone must update over WebSocket.
- Before each interruption, select an Alice message and switch to Bob.
  Cancel the first settings request on tab resume or the first mailbox
  status request during a scheduled poll, manual refresh or document reload.
  Also interrupt a preview after successful identity validation. Sample
  the view 1.5 seconds after each interruption and check that the previous
  list and detail are no longer visible. A fresh visit
  must show only Bob's message. Each case runs with a new page load.
  The client also holds the settings request for 400 ms on two foreground
  transitions. Neither the list nor the detail may be visible during the
  hold. Failure must clear the content. A successful check of the same user
  must restore the selection.
- The client also interrupts one scheduled preview in Playwright while the same
  user is signed in. It measures the default 15-second interval plus up to
  1.5 seconds of jitter and a longer retry delay. The checks allow scheduling
  overhead. No application clock or visibility state is overridden.
- Record the binary digest, browser version, elapsed intervals and result.
  The identity assertions and network interruptions are test inputs.
  This run does not certify a live identity provider, a browser's back-forward
  cache, or access controls outside the two loopback instances. Run the
  [identity lab](../README.md) and existing browser suites separately.
