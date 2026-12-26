const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { test } = require("bun:test");
const readmeLocales = require("./readme-locales");

const read = (file) => fs.readFileSync(path.resolve(__dirname, "../..", file), "utf8");
const version = read("VERSION").trim();

test("integration commands and Compose pin the same release as VERSION", () => {
  const files = ["examples/testing/compose.yaml", ...readmeLocales.keys()];
  for (const locale of ["en", "zh-CN"]) {
    files.push(`docs/${locale}/Integration-Testing.md`, `docs/${locale}/CI-Quickstart.md`);
    const guide = read(`docs/${locale}/CI-Quickstart.md`);
    assert.ok(guide.includes(`Start OwlMail ${version}`));
    const readme = read(locale === "en" ? "examples/testing/README.md" : "examples/testing/README.zh-CN.md");
    assert.ok(readme.includes(`[OwlMail ${version}](../../docs/${locale}/Release-${version}.md)`));
    for (const command of [
      "node examples/testing/javascript/run-check.mjs",
      "python3 examples/testing/python/run_check.py",
      "OWLMAIL_RUN_INTEGRATION_TEST=1 go test ./examples/testing/go -v -count=1",
    ]) {
      assert.ok(guide.includes(command) && readme.includes(command), `${locale}: missing ${command}`);
    }
  }
  for (const file of files) {
    // Check runnable image references without rewriting historical release links.
    const tags = [...read(file).matchAll(/ghcr\.io\/soulteary\/owlmail:([\w.-]+)/g)].map((m) => m[1]);
    assert.ok(tags.length > 0, `missing image in ${file}`);
    assert.deepEqual([...new Set(tags)], [version], `stale image in ${file}`);
  }
});

test("README source install requirements and Go badges agree with go.mod", () => {
  const goVersion = read("go.mod").match(/^go\s+(\S+)$/m)?.[1];
  assert.ok(goVersion, "go.mod is missing its Go directive");
  for (const file of readmeLocales.keys()) {
    const markdown = read(file);
    const requirements = [...markdown.matchAll(/\bGo\s+(\d+\.\d+(?:\.\d+)?)/g)].map((m) => m[1]);
    assert.deepEqual([...new Set(requirements)], [goVersion], `${file} Go requirement differs from go.mod`);
    for (const [, badge] of markdown.matchAll(/\/badge\/Go-([^+?)-]+)/gi)) {
      assert.equal(badge, goVersion, `${file} Go badge differs from go.mod`);
    }
  }
});
