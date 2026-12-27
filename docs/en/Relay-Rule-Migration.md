# Check automatic relay recipients before migrating

[中文](../zh-CN/Relay-Rule-Migration.md) · [Migration guide](Comparison-and-Migration.md) · [Relay delivery and recovery](Relay-Recovery.md)

Run `owlmail check-relay-rules` before enabling automatic relay. It compares MailDev 3.0.1 and OwlMail for the supplied **SMTP envelope recipients**. Each `-recipient` represents a separate one-recipient message. Use synthetic addresses, including a known recipient, a blocked recipient, an unrelated domain and mixed-case variants.

The command only reads the files you specify. It ignores server configuration and environment settings, opens no listener and sends no mail. The result covers these samples only. It cannot approve a deployment or predict downstream delivery.

## Check the original file

In a fresh working directory, create this sample MailDev file and run the check.

```sh
printf '%s\n' '[{"allow":"*"},{"deny":"*@example.test"}]' > maildev.json
owlmail check-relay-rules -auto-relay-rules maildev.json \
  -recipient qa@example.test -recipient control@ok.test
```

Expect **exit 1**. MailDev blocks the first recipient. OwlMail would forward to it. Both allow the control address. Leave automatic relay disabled while reviewing differences.

| Input | MailDev | OwlMail |
|---|---|---|
| `allow *` followed by `deny *@example.test`, sample `qa@example.test` | deny | allow |
| Only `allow qa@example.test`, sample `other@example.test` | allow | deny |
| Only `deny QA@example.test`, sample `qa@example.test` | allow | deny |
| Fixed target `sink@example.test` with `deny *` | deny | allow |

[MailDev](https://github.com/maildev/maildev/blob/96db5ad2c3680c682d8e57c7c8834c83f8c0ee7a/packages/smtp/src/relay.ts#L272-L297) starts with allow and applies the last matching rule in file order. Its `wildstring` 1.0.9 literal matches are case-sensitive while wildcard matches ignore case. [OwlMail](../../internal/outgoing/outgoing.go) applies deny patterns first and then allow patterns, ignoring case. Unmatched addresses are denied when there is an allow list. With an empty array both allow every address.

**Fixed destination.** If both services use the same override, pass `-auto-relay-addr sink@example.test`. MailDev filters that address. OwlMail uses it directly, even with `deny *`. Omitting the option compares the original recipients. Changes to the override itself and manual relay are outside this check.

## Verify a proposed rewrite

For the first example, removing the broad allow rule restores the intended behavior on the sample addresses. Leave the source file unchanged.

```sh
printf '%s\n' '[{"deny":"*@example.test"}]' > owlmail.json
owlmail check-relay-rules -auto-relay-rules maildev.json \
  -owlmail-rules owlmail.json \
  -recipient qa@example.test -recipient control@ok.test
```

Expect **exit 0**. Compare both sample decisions with your intended policy. Test the reviewed file and actual envelope targets against a private SMTP sink before enabling any real destination. Repeat whenever rules, overrides or recipient formats change. Use the reviewed OwlMail file as the server's `-auto-relay-rules`. The `-owlmail-rules` option belongs only to this offline comparison.

## CI contract

- **0** means all samples agree. **1** means at least one decision changed. **2** means invalid arguments, unsupported input or a failed check. Fail CI on either nonzero code. Help exits 0 without a report.
- Standard output contains one JSON report for completed checks. `results` preserves argument order, with one-based `sample`, `maildev` and `owlmail` decisions, and `change` set to `same`, `newly_allowed` or `newly_blocked`. The last two are also counts at the top level. `rules_sha256` identifies the MailDev file and `owlmail_rules_sha256` identifies the proposed OwlMail file, defaulting to the same bytes.
- Addresses are omitted from the report by default. `-show-addresses` adds `recipient` and `target`. Command arguments may be visible to other users or in logs.
- Supply 1 to 256 plain ASCII addresses without display names, quoted local parts or wildcards. Each regular JSON file may contain up to 1,000 rules within 1 MiB. Each object must contain exactly one lowercase `allow` or `deny` key. Patterns use 1 to 254 printable ASCII bytes without whitespace and at most one `*`. Duplicate keys and unsupported patterns fail the check. These limits apply to this comparator only.

See the [offline tests](../../cmd/owlmail/check_relay_rules_test.go) and the [two-service fixtures](../../tests/compat/maildev/README.md).
