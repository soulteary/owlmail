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
    "tests/multiuser/preflight/**",
    "tests/multiuser/review.json",
    "openapi/multiuser.json",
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
