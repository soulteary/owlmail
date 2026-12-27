const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { test } = require("bun:test");

function triggerPaths(workflow, event, nextEvent) {
  const start = workflow.indexOf(`  ${event}:`);
  assert.notEqual(start, -1, `missing ${event} trigger`);
  const end = workflow.indexOf(`  ${nextEvent}:`, start + 1);
  const block = workflow.slice(start, end === -1 ? workflow.length : end);
  const pathsStart = block.indexOf("    paths:");
  assert.notEqual(pathsStart, -1, `${event} trigger is missing paths`);
  return [...block.slice(pathsStart).matchAll(/^      - '([^']+)'$/gm)].map((match) => match[1]);
}

test("CI runs polling and cursor examples in three languages against a live OwlMail binary", () => {
  const workflow = fs.readFileSync(
    path.resolve(__dirname, "../../.github/workflows/integration-examples.yml"),
    "utf8",
  );
  assert.ok(workflow.includes('go build -o "${RUNNER_TEMP}/owlmail" ./cmd/owlmail'));
  assert.ok(workflow.includes("http://127.0.0.1:1080/readyz"));
  assert.ok(workflow.includes("node examples/testing/javascript/email-test.mjs"));
  assert.ok(workflow.includes("node examples/testing/javascript/run-check.mjs"));
  assert.ok(workflow.includes("python3 examples/testing/python/email_test.py"));
  assert.ok(workflow.includes("python3 examples/testing/python/run_check.py"));
  assert.ok(workflow.includes("OWLMAIL_RUN_INTEGRATION_TEST=1 go test -count=1 ./examples/testing/go -v"));
  const runCheck = fs.readFileSync(path.resolve(__dirname, "../../examples/testing/go/run_check_test.go"), "utf8");
  assert.ok(runCheck.includes("func TestRunCheck("));
  assert.ok(runCheck.includes('os.Getenv("OWLMAIL_RUN_INTEGRATION_TEST") != "1"'));
  assert.ok(workflow.includes("trap cleanup EXIT"));
  assert.ok(workflow.includes('rm -rf -- "$scratch"'));
  assert.ok(workflow.includes("stage=%s exit=%s"));
  assert.ok(workflow.includes("if: failure()"));

  const expectedPaths = [
    "**/*.go",
    "go.mod",
    "go.sum",
    "examples/testing/**",
    "docs/en/AI-Agent-Testing.md",
    "docs/zh-CN/AI-Agent-Testing.md",
    "examples/multiuser/**",
    "tests/multiuser/**",
    "tests/browser/**",
    "tests/container/run-browser-linux.*",
    "scripts/release/**",
    "scripts/verify-binary-vcs.py",
    "Dockerfile",
    ".dockerignore",
    "openapi/multiuser.json",
    "openapi/multiuser.yaml",
    ".github/workflows/release.yml",
    ".github/workflows/multiuser-acceptance.yml",
    "VERSION",
    "tests/gorge/**",
    "tests/docs/integration-workflow.test.js",
    ".github/workflows/integration-examples.yml",
  ];
  assert.deepEqual(triggerPaths(workflow, "push", "pull_request"), expectedPaths);
  assert.deepEqual(triggerPaths(workflow, "pull_request", "workflow_dispatch"), expectedPaths);
  assert.match(workflow, /^  workflow_dispatch:\s*$/m);
});

test("the read-only MCP job uses the compiled checkout without publishing mailbox data", () => {
  const read = (file) => fs.readFileSync(path.resolve(__dirname, "../..", file), "utf8");
  const workflow = read(".github/workflows/integration-examples.yml");
  const job = workflow.match(/^  mcp-readonly:\n([\s\S]*?)(?=^  [\w-]+:)/m)?.[1] || "";
  assert.ok(job.includes('go build -mod=readonly -o "${RUNNER_TEMP}/owlmail" ./cmd/owlmail'));
  assert.ok(job.includes("OWLMAIL_MCP_TEST_BINARY: ${{ runner.temp }}/owlmail"));
  assert.ok(job.includes("go test -race -count=1 -timeout=90s -run '^TestReadOnlyAgent$' -v ./examples/testing/mcp"));
  assert.ok(job.includes("MCPStdioStartsReadOnlyMailboxAndStopsAtEOF|RefreshReadOnlyMailboxObservesNewMailWithoutMutatingArtifacts"));
  assert.doesNotMatch(job, /upload-artifact|secrets\.|OWLMAIL_MCP_CONTROL_BINARY/);
  const example = read("examples/testing/mcp/agent_test.go");
  assert.ok(example.includes("func TestReadOnlyAgent("));
  for (const locale of ["en", "zh-CN"]) {
    const file = locale === "en" ? "README.md" : "README.zh-CN.md";
    const guide = read(`examples/testing/mcp/${file}`);
    assert.ok(read(`docs/${locale}/AI-Agent-Testing.md`).includes(`examples/testing/mcp/${file}`));
    for (const term of ["OWLMAIL_MCP_TEST_BINARY", "TestReadOnlyAgent", "mcp-stdio", "wait_for_email", "list_attachments"]) {
      assert.ok(guide.includes(term), `${file} omits ${term}`);
    }
  }
});

test("optional MCP actions run in a separate job with opt-in live and cleanup tests", () => {
  const read = (file) => fs.readFileSync(path.resolve(__dirname, "../..", file), "utf8");
  const workflow = read(".github/workflows/integration-examples.yml");
  const job = workflow.match(/^  mcp-controlled:\n([\s\S]*?)(?=^  [\w-]+:)/m)?.[1] || "";
  const agent = "go test -race -count=1 -timeout=120s -run '^TestControlledAgent$' -v ./examples/testing/mcp";
  const cleanup = "go test -race -tags integration_examples -count=1 -timeout=240s -run '^TestRunCleanupBoundaries$' ./internal/api";
  for (const term of [
    'go build -mod=readonly -o "${RUNNER_TEMP}/owlmail" ./cmd/owlmail',
    "git rev-parse HEAD",
    'sha256sum "${RUNNER_TEMP}/owlmail"',
    "OWLMAIL_MCP_CONTROL_BINARY: ${{ runner.temp }}/owlmail",
    agent,
    "go test -race -count=1 -timeout=90s -run '^TestIndependentAgents$' -v ./examples/testing/mcp",
    cleanup,
  ]) {
    assert.ok(job.includes(term), `controlled job omits ${term}`);
  }
  assert.doesNotMatch(job, /upload-artifact|secrets\.|OWLMAIL_MCP_TEST_BINARY|OWLMAIL_MCP_INTERACTIVE/);
  const example = read("examples/testing/mcp/controlled_test.go");
  assert.ok(example.includes("func TestControlledAgent("));
  assert.ok(example.includes('os.Getenv("OWLMAIL_MCP_CONTROL_BINARY")'));
  const limits = read("internal/api/api_run_cleanup_limits_test.go");
  assert.match(limits, /^\/\/go:build integration_examples\n/);
  assert.ok(limits.includes("func TestRunCleanupBoundaries("));
  for (const locale of ["en", "zh-CN"]) {
    const file = locale === "en" ? "README.md" : "README.zh-CN.md";
    const guide = read(`examples/testing/mcp/${file}`);
    const ai = read(`docs/${locale}/AI-Agent-Testing.md`);
    for (const term of ["get_attachment", "check_email", "mark_email_read", "delete_email", "dry_run", "2026-07-28", "2025-11-25"]) {
      assert.ok(guide.includes(term) && ai.includes(term), `${locale} omits ${term}`);
    }
    for (const term of ["OWLMAIL_MCP_CONTROL_BINARY", "OWLMAIL_MCP_INTERACTIVE", agent, cleanup]) {
      assert.ok(guide.includes(term), `${file} omits ${term}`);
    }
  }
});

test("multiuser preflight pins the same sources as the integration examples", () => {
  const root = path.resolve(__dirname, "../..");
  const read = (file) => fs.readFileSync(path.join(root, file), "utf8");
  const workflow = read(".github/workflows/integration-examples.yml");
  const pins = JSON.parse(read("examples/multiuser/u0/versions.json"));
  for (const repo of ["gorge", "phorge", "stargate"]) {
    assert.match(pins[repo], /^[0-9a-f]{40}$/);
    assert.ok(workflow.includes(`repository: soulteary/${repo}\n          ref: ${pins[repo]}`));
  }
  for (const repo of ["herald", "warden"]) {
    assert.match(pins[repo], /@sha256:[0-9a-f]{64}$/);
  }
  assert.ok(workflow.includes("-tags multiuser_u0 -count=1 -run '^TestMultiuserPreparation$'"));
  const job = Bun.YAML.parse(workflow).jobs["multiuser-preflight"];
  assert.ok(job.steps.some(step => step["working-directory"] === "owlmail"
    && step.run === "python3 -B -m unittest discover -s tests/multiuser/preflight"));
  for (const [suite, script] of [["Rehearsal", "rehearse"], ["History", "history"], ["Signoff", "signoff"], ["Notifications", "dispatch"]]) {
    const name = "TestOrchard" + suite;
    const replay = `go test -race -tags multiuser_rehearsal -count=1 -timeout=90s -run '^${name}$' ./internal/api`;
    assert.ok(job.steps.some(step => step["working-directory"] === "owlmail" && step.run === replay));
    const fixture = read(`internal/api/orchard_${suite.toLowerCase()}_test.go`);
    assert.match(fixture, /^\/\/go:build multiuser_rehearsal\n/);
    assert.ok(fixture.includes(`func ${name}(`));
    for (const file of ["README.md", "README.zh-CN.md"]) {
      const instructions = read("tests/multiuser/preflight/" + file);
      assert.ok(instructions.includes(`python3 -B tests/multiuser/preflight/${script}.py`));
      assert.ok(instructions.includes(replay));
    }
  }
  assert.ok(job.steps.some(step => step["working-directory"] === "owlmail"
    && step.run === "python3 -B tests/multiuser/preflight/release_review.py > /dev/null"));
  assert.doesNotMatch(JSON.stringify(job), /upload-artifact|secrets\./);
});

test("multiuser inventory stays offline and excludes publishing and candidate execution", () => {
  const root = path.resolve(__dirname, "../..");
  const read = file => fs.readFileSync(path.join(root, file), "utf8");
  const workflow = Bun.YAML.parse(read(".github/workflows/integration-examples.yml"));
  const job = workflow.jobs["multiuser-preflight"];
  for (const run of [
    "python3 -B -m unittest discover -s tests/multiuser/candidate",
    "python3 -B tests/multiuser/preflight/batch17.py > /dev/null",
    "python3 -B -m unittest discover -s tests/multiuser/rehearsal",
    "python3 -B tests/multiuser/rehearsal/run.py > /dev/null",
    "go test -race -count=1 -timeout=120s -run '^TestRouted(AtomicFailureAndCrashRecovery|Recovery|Data|AttemptBudgets)' ./internal/mailserver",
  ]) {
    assert.ok(job.steps.some(step => step["working-directory"] === "owlmail" && step.run === run));
  }
  assert.doesNotMatch(JSON.stringify(job), /--browser|--candidate|--gated|--pair|build_pair\.py|verify_history\.py|--inventory-sha256/);
  for (const locale of ["", ".zh-CN"]) {
    const guide = read("tests/multiuser/preflight/README" + locale + ".md");
    assert.ok(guide.includes("python3 -B tests/multiuser/preflight/batch17.py"));
    assert.ok(guide.includes("evidence" + locale + ".md"));
    assert.ok(guide.includes("build-pair" + locale + ".md"));
    const rehearsal = read("tests/multiuser/rehearsal/README" + locale + ".md");
    for (const section of ["policies", "copies", "routes"]) {
      const file = section + locale + ".md";
      assert.ok(rehearsal.includes("(" + file + ")"));
      assert.ok(read("tests/multiuser/rehearsal/" + file).includes("T02.2"));
    }
    for (const section of ["participants", "authority", "scope"]) {
      const file = section + locale + ".md";
      assert.ok(rehearsal.includes("(" + file + ")"));
      assert.ok(read("tests/multiuser/rehearsal/" + file).includes("T02.3"));
    }
    for (const section of ["calendar_delivery", "personal_notifications", "browser_notifications"]) {
      const file = section + locale + ".md";
      assert.ok(rehearsal.includes("(" + file + ")"));
      assert.ok(read("tests/multiuser/rehearsal/" + file).includes("T16.2"));
    }
    for (const section of ["fault_ledger", "fault_transport", "fault_review"]) {
      const file = section + locale + ".md";
      assert.ok(rehearsal.includes("(" + file + ")"));
      assert.ok(read("tests/multiuser/rehearsal/" + file).includes("T16.3"));
    }
    for (const section of ["withdrawal", "delivery_roles"]) {
      const file = section + locale + ".md";
      assert.ok(rehearsal.includes("(" + file + ")"));
      assert.ok(read("tests/multiuser/rehearsal/" + file).includes("T16.4"));
    }
    for (const section of ["api_check", "image_check", "standalone_check"]) {
      const file = section + locale + ".md";
      assert.ok(rehearsal.includes("(" + file + ")"));
      assert.ok(read("tests/multiuser/rehearsal/" + file).includes("T17.2"));
    }
    for (const section of ["cold_model", "cold_vault", "cold_delta"]) {
      const file = section + locale + ".md";
      assert.ok(rehearsal.includes("(" + file + ")"));
      assert.ok(read("tests/multiuser/rehearsal/" + file).includes("T17.3"));
    }
    for (const section of ["qa_identity", "qa_delivery", "qa_recovery"]) {
      const file = section + locale + ".md";
      assert.ok(rehearsal.includes("(" + file + ")"));
      assert.ok(read("tests/multiuser/rehearsal/" + file).includes("T17.4"));
    }
    for (const file of ["cross_review.py", "qa_packet.py"]) {
      assert.ok(rehearsal.includes("(" + file + ")"));
      assert.ok(read("tests/multiuser/rehearsal/" + file).includes("T17.4"));
    }
    for (const section of ["decision_input", "decision_paths", "decision_stop"]) {
      const file = section + locale + ".md";
      assert.ok(rehearsal.includes("(" + file + ")"));
      assert.ok(read("tests/multiuser/rehearsal/" + file).includes("T17.5"));
    }
    for (const file of ["maintainer.py", "decision_packet.py"]) {
      assert.ok(rehearsal.includes("(" + file + ")"));
      assert.ok(read("tests/multiuser/rehearsal/" + file).includes("T17.5"));
    }
    for (const marker of ["offline.T17.5", "loopback.T17.5", "written.choice=keep_closed",
      "written.authorization_records", "written.target_rechecks", "limited_pilot", "public_open",
      "OwlMail-Batch27-Packet.json", "OwlMail-Batch27.json"]) {
      assert.ok(rehearsal.includes(marker));
    }
    assert.ok(rehearsal.includes('decision_packet.py --manifest "$MANIFEST25" --previous "$REPORT26" --packet "$PACKET27" --report "$REPORT27" --darwin "$DARWIN_JSON" --linux "$LINUX_JSON"'));
    assert.ok(rehearsal.includes("offline.T17.4"));
    assert.ok(rehearsal.includes("loopback.T17.4"));
    assert.ok(rehearsal.includes('qa_packet.py --manifest "$MANIFEST25" --previous "$REPORT26" --darwin "$DARWIN_JSON" --linux "$LINUX_JSON"'));
    assert.ok(rehearsal.includes("(cold_checkpoint.py)"));
    assert.ok(read("tests/multiuser/rehearsal/cold_checkpoint.py").includes("T17.3"));
    assert.ok(rehearsal.includes("offline.T17.3.model"));
    assert.ok(rehearsal.includes("loopback.T17.3.lab"));
    assert.ok(rehearsal.includes("offline.T17.2.historical"));
    assert.ok(rehearsal.includes("loopback.T17.2.observed_program"));
    assert.ok(rehearsal.includes("offline.T16.4.drill"));
    assert.ok(rehearsal.includes("loopback.T16.4.roles"));
    assert.ok(rehearsal.includes("offline.T16.3.review"));
    assert.ok(rehearsal.includes("loopback.T16.3.receiver"));
    assert.ok(rehearsal.includes("offline.T16.2.calendar"));
    assert.ok(rehearsal.includes("loopback.T16.2.personal"));
    assert.ok(rehearsal.includes("loopback.T16.2.browser"));
    assert.ok(rehearsal.includes("offline.T02.3.scope"));
    assert.ok(rehearsal.includes("loopback.T02.3.scope"));
    assert.ok(rehearsal.includes("offline.T02.2.policies"));
    assert.ok(rehearsal.includes("loopback.T02.2.access"));
  }
});

test("public CI exercises U3 and native mocks without any restricted inputs", () => {
  const read = file => fs.readFileSync(path.join(__dirname, "../..", file), "utf8");
  const workflow = Bun.YAML.parse(read(".github/workflows/integration-examples.yml"));
  const preflight = workflow.jobs["multiuser-preflight"];
  for (const run of [
    "python3 -B -m unittest discover -s tests/multiuser -p 'test_u3.py'",
    "python3 -B -m unittest discover -s tests/multiuser -p 'test_native*.py'",
    "python3 -B tests/multiuser/native_delivery.py --mock",
    "python3 -B -m unittest discover -s scripts/release",
  ]) {
    assert.ok(preflight.steps.some(s => s.run === run && s["working-directory"] === "owlmail"));
  }
  assert.doesNotMatch(JSON.stringify(preflight), /--candidate|--inventory|--evidence|--image|self-hosted|vars\./);
});

test("standalone releases probe the candidate digest before signing and tagging", () => {
  const read = file => fs.readFileSync(path.join(__dirname, "../..", file), "utf8");
  const source = read(".github/workflows/release.yml");
  const { image, native_probe: probe, release } = Bun.YAML.parse(source).jobs;
  const step = (job, name) => {
    const found = job.steps.find(s => s.name === name);
    assert.ok(found, `missing release step ${name}`);
    assert.ok(!found["continue-on-error"], name);
    return found;
  };
  assert.ok(image && probe && release, "build, native probes and release must be separate jobs");
  const dependsOn = (job, name) => assert.ok([job.needs].flat().includes(name), `missing dependency on ${name}`);
  dependsOn(probe, "image");
  dependsOn(release, "image");
  dependsOn(release, "native_probe");
  assert.ok(!probe["continue-on-error"]);
  assert.equal(probe["runs-on"], "${{ matrix.runner }}");
  assert.deepEqual(probe.strategy.matrix.include.map(m => m.arch).sort(), ["amd64", "arm64"]);
  assert.equal(new Set(probe.strategy.matrix.include.map(m => m.runner)).size, 2);
  assert.equal(probe.permissions.packages, "read");
  const build = step(image, "Build and push release image by digest");
  assert.match(build.with.outputs, /push-by-digest=true/);
  assert.ok(!build.with.tags, "the candidate cannot carry release tags before the probes");
  assert.deepEqual(build.with.platforms.split(",").map(p => p.trim()).sort(), ["linux/amd64", "linux/arm64"]);
  const run = step(probe, "Verify native release image");
  assert.ok(run.run.includes("scripts/release/native-probe.sh"));
  assert.equal(run.env.IMAGE_DIGEST, "${{ needs.image.outputs.digest }}");
  assert.equal(run.env.COMMIT, "${{ needs.image.outputs.commit }}");
  assert.equal(run.env.ARCH, "${{ matrix.arch }}");
  const script = read("scripts/release/native-probe.sh");
  const health = read("Dockerfile").match(/^HEALTHCHECK .*\n\s+CMD (.+)$/m);
  assert.ok(health, "check the packaged shell-form health command");
  assert.equal(health[1], "/app/owlmail healthcheck --container");
  assert.ok(script.includes(`.Config.Healthcheck.Test == ["CMD-SHELL", "${health[1]}"]`));
  assert.ok(script.includes(".State.Health.Status"));
  assert.ok(script.includes('[[ "$state" == healthy ]]'));
  assert.ok(script.includes('[[ "$pid1" == /app/owlmail ]]'));
  assert.ok(script.includes("healthcheck --container --ready"));
  assert.doesNotMatch(script, /--(?:no-healthcheck|health-[a-z-]+|entrypoint)\b/);
  const ordered = [
    "Attest release image", "Sign release image with Sigstore",
    "Revalidate moving image tags", "Extract release image metadata",
    "Promote verified release image", "Create release",
  ].map(name => step(release, name));
  const indexes = ordered.map(s => release.steps.indexOf(s));
  assert.deepEqual(indexes, [...indexes].sort((a, b) => a - b));
  const digest = "${{ needs.image.outputs.digest }}";
  assert.equal(ordered[0].with["subject-digest"], digest);
  assert.equal(ordered[1].env.IMAGE_DIGEST, digest);
  assert.equal(ordered[4].env.IMAGE_DIGEST, digest);
  assert.doesNotMatch(source, /STAGE_(?:GET|PUT)_URL|QA_ACCEPTED_SHA256|RELEASE_APPROVED_SHA256|scripts\/release\/p03/);
  const template = read("scripts/release/p03/release.yml");
  for (const env of ["release-stage", "release-review", "release-publish"]) {
    assert.ok(template.includes(`environment: ${env}`));
  }
});

test("restricted CI uses the reviewed policy, native trace and browser without distribution", () => {
  const read = file => fs.readFileSync(path.join(__dirname, "../..", file), "utf8");
  const source = read(".github/workflows/multiuser-acceptance.yml");
  const workflow = Bun.YAML.parse(source);
  assert.deepEqual(Object.keys(workflow.on), ["workflow_dispatch"]);
  assert.deepEqual(workflow.permissions, {contents: "read"});
  const job = workflow.jobs.candidate;
  assert.equal(job.environment, "multiuser-acceptance");
  assert.ok(job["runs-on"].includes("owlmail-acceptance"));
  assert.equal(job.if, "github.event.repository.private && github.ref_protected && github.ref_type == 'branch'");
  const runs = job.steps.map(s => s.run).filter(Boolean);
  for (const script of ["candidate/verify.py", "browser/run.py", "u3.py"]) {
    assert.ok(runs.some(run => run.includes("tests/multiuser/" + script) && run.endsWith(" --explicit-only")));
  }
  assert.ok(runs.some(run => run.includes('native_delivery.py --evidence "$EVIDENCE" --inventory "$INVENTORY" --binary-sha256 "$IMAGE_BINARY_SHA256"')));
  assert.ok(runs.some(run => run.includes('native_probe.py --image "$IMAGE" --binary-sha256 "$IMAGE_BINARY_SHA256" --review-commit "$REVIEW_COMMIT"')));
  for (const program of ["$CLI", "$CANDIDATE"]) {
    assert.ok(runs.some(run => run.includes('candidate/verify.py --candidate "' + program + '" --gated "$GATED" --explicit-only')));
    assert.ok(runs.some(run => run.includes('browser/run.py --binary "' + program + '"') && run.endsWith("--explicit-only")));
  }
  assert.ok(runs[0].includes('scripts/verify-binary-vcs.py "$CLI"'));
  assert.ok(runs[0].includes('test "$GITHUB_SHA" = "$REVIEW_COMMIT"'));
  assert.ok(runs[0].includes('record["candidate_manifest_sha256"]'));
  for (const step of [runs[0], runs.at(-1)]) {
    assert.ok(step.includes('sha256sum < "$CLI"') && step.includes('sha256sum < "$CANDIDATE"') && step.includes('sha256sum < "$GATED"'));
  }
  assert.doesNotMatch(source, /--mock|upload-artifact|secrets\.|docker push|continue-on-error|build_pair\.py|--volumes/);
  const overlay = read("tests/multiuser/compose.explicit.yaml");
  assert.match(overlay, /verified:\n\s+profiles: \[negative-control\]\n\s+networks: !reset \{\}\n\s+network_mode: none/);
});
