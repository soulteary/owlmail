# Two-user integration lab

[简体中文](README.zh-CN.md) · [Version pins](versions.json) · [Release criteria](../../../docs/en/Multiuser-Release-Readiness.md)

Use a disposable, single-operator machine. The lab checks two email logins through Warden, Herald and Stargate. It prepares a separate notification path for Phorge, Gorge and OwlMail. Those three services stay stopped and the multiuser release gate stays closed.

## Prepare and start the identity stack

Use Git, Python 3.9+, OpenSSL, htpasswd with bcrypt, Go, and Compose 2.24.4+ with `!override` support. Start in the OwlMail repository with a clean shell free of inherited Compose, SMTP and identity settings. Reserve the private subnet `172.31.86.0/24`. Change the loopback ports using `--port` and `--mailbox-port` if needed.

```sh
scratch=$(mktemp -d)
git clone --depth 1 --branch v1.8.5 https://github.com/soulteary/stargate.git "$scratch/stargate"
OWLMAIL_STARGATE_SOURCE="$scratch/stargate" go test -count=1 -tags multiuser_u0 \
  -run '^TestMultiuserPreparation$' ./cmd/owlmail
python3 examples/multiuser/u0/prepare.py --stargate "$scratch/stargate" \
  --out "$scratch/lab" --named-volumes
cd "$scratch/lab"
docker compose config --quiet
docker compose build stargate
COPYFILE_DISABLE=1 tar -C state -cf - users.json routes.yml provider-ca.pem \
  local-smtp/smtp-cert.pem local-smtp/smtp-key.pem | docker compose run --rm --no-deps -T stage
docker compose up -d --wait --wait-timeout 120
```

The generator checks the pinned clean checkout, refuses existing outputs, and writes `prepared.json` last. Use a fresh path outside both repositories after a failed attempt. CI runs the tagged Go test only. It checks both mount layouts, account matching, configuration, offline diagnostics against a temporary control database and the closed runtime gate.

The one-time, networkless stage service copies only the listed files into separate volumes mounted read-only by the consumers. On hosts with working bind mounts, omit both `--named-volumes` and the tar pipeline. Keep private directories at 0700 and private keys at 0600. Never share rendered configurations, `.env`, codes, mail, tokens or browser traces.

## Check A and B

Open [the protected page](http://hello.test.localhost:18088) in two separate browser profiles. Request email verification for `a@example.test` and `b@example.test`. Herald uses STARTTLS to reach [local Mailpit](http://127.0.0.1:18025). Complete each challenge in its original profile. This shared test sink cannot establish independent real-world ownership of either mailbox.

Expect `Verified A` and `Verified B`. Traefik removes client identity headers before forward auth. The check page requires the expected proxy peer and exactly one matching subject, address and positive email verification header. Mismatches yield 403. Record only A/B outcomes, dates, versions, runtime and access path. Report host forwarding separately from in-network checks.

## Prepare notifications and recovery

- On an isolated network, use `phorge/adapter-options.json` with the authorized Phorge Gorge adapter. Keep only this adapter, with recipient and content authorization in Phorge. Use `gorge/gorge.json` as `GORGE_MAILER_CONFIG_FILE` and mount `gorge/ca.pem` as `SSL_CERT_FILE`. Never publish `gorge:7080`. Its only SMTP target is `owlmail:1465`, using implicit TLS and a delivery-only account for `example.test`. The test certificate lasts seven days. Keep it out of system trust. No external delivery or provider fallback.
- For a separately reviewed candidate, mount `config/` read-only at `/run/owlmail`, `mail/` at `/data/mail` and `control/` at `/data/control`. Verify the non-root service UID has the required permissions. Restrict HTTP to the trusted proxy at `172.31.86.10/32`. Retain namespace `main`, policy `explicit-history`, and the original directory identities on restart. Follow the [identity contract](../../../docs/en/Stargate-Identity-Contract.md).
- Pause queues and stop every writer. Snapshot mail, attachments, control database including SQLite journals and identity mapping together into a new directory under `backup/`. Keep a separate protected copy and safeguard keys, configuration and upstream volumes. Restore into a fresh isolated directory, verify inventory, permissions and versions, run `owlmail doctor -config /run/owlmail/owlmail.yaml` offline, then check A/B ownership and isolation. On failure keep writers stopped and revert to the original snapshot. Never combine identities and control databases from different labs.
- Run `docker compose down` from this lab to retain volumes. Only for a disposable lab with no recovery needs, use `docker compose --profile stage down --volumes` before removing its private directory.

T02, T16 and T17 remain pending. These checks do not cover real mailbox ownership, historical claims, live business notifications or release-candidate recovery.
