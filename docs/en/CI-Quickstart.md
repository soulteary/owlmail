# CI quickstart

This job runs the OwlMail 0.17.1 image once published in a disposable container.
Pin its verified manifest digest for exact reproducibility. The repository's
[Integration Examples workflow](../../.github/workflows/integration-examples.yml)
builds the current checkout and runs both cursor and polling examples.

## GitHub Actions

```yaml
name: integration
on: [push, pull_request]

jobs:
  email:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
      - uses: actions/setup-go@924ae3a1cded613372ab5595356fb5720e22ba16 # v6
        with:
          go-version-file: go.mod
      - name: Start OwlMail 0.17.1
        run: |
          docker run -d --name owlmail-ci \
            -p 127.0.0.1:1025:1025 \
            -p 127.0.0.1:1080:1080 \
            ghcr.io/soulteary/owlmail:0.17.1
          for attempt in $(seq 1 30); do
            curl --fail --silent --connect-timeout 2 --max-time 3 \
              http://127.0.0.1:1080/readyz && exit 0
            sleep 1
          done
          exit 1
      - name: Run cursor and polling tests
        env:
          TEST_SMTP_HOST: 127.0.0.1
          TEST_SMTP_PORT: "1025"
          TEST_MAIL_API: http://127.0.0.1:1080
        run: |
          node examples/testing/javascript/run-check.mjs
          python3 examples/testing/python/run_check.py
          OWLMAIL_RUN_INTEGRATION_TEST=1 go test ./examples/testing/go -v -count=1
      - name: Preserve container status
        if: failure()
        run: docker inspect --format '{{.State.Status}} {{.State.ExitCode}}' owlmail-ci > owlmail.log
      - uses: actions/upload-artifact@b7c566a772e6b6bfb58ed0dc250532a479d7789f # v6
        if: failure()
        with:
          name: owlmail-log
          path: owlmail.log
      - name: Stop OwlMail
        if: always()
        run: docker rm --force owlmail-ci || true
```

Pin third-party actions to full commit SHAs in security-sensitive repositories.
If the job runs inside another container, `127.0.0.1` is not the Docker host;
place both containers on one network and use the OwlMail service name.

## CI contract

| Boundary | Recommended check |
|---|---|
| Process alive | `GET /healthz` |
| Dependencies ready | `GET /readyz` |
| SMTP ingress | Two run IDs with the same envelope recipient on port 1025 |
| Message assertion | `/wait` returns `timed_out: false` and `/check` returns `passed: true` |
| Failure evidence | Failing test step and container status, excluding message content |

The cursor examples also require a partial timeout and a failed assertion
to be recognized even when HTTP returns 200. Every wait has a deadline.

## Parallel jobs and cleanup

- Prefer one disposable OwlMail per CI job.
- Generate recipients from the job and worker IDs.
- Do not share a writable mail directory between OwlMail processes.
- Do not expose SMTP or the Web API on a public runner interface.
- Delete the container after each job; use a volume only when the test is
  specifically exercising restart recovery.

The ready-to-run local Compose profile and three language examples are in
[examples/testing](../../examples/testing/README.md). See
[Integration testing](./Integration-Testing.md) for the assertion lifecycle and
[Operations](./Operations.md) for persistent, authenticated, TLS, and S3
profiles.
