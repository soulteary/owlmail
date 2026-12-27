const { test } = require("bun:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const readmeLocales = require("./readme-locales");

const read = (file) => fs.readFileSync(path.resolve(__dirname, "../..", file), "utf8");

test("release guides identify the platform and link both migration and client controls", () => {
  const version = read("VERSION").trim();
  const pins = JSON.parse(read("docs/comparison-baselines.json"));
  assert.equal(pins.find(({ project }) => project === "OwlMail").version, version);
  const maildev = JSON.parse(read("tests/compat/maildev/package.json")).dependencies.maildev;
  assert.equal(pins.find(({ project }) => project === "MailDev").version, maildev);
  const positioning = "面向开发者、CI 和 AI Agent 的自托管邮件测试与投递验证平台。";
  assert.ok(read("README.zh-CN.md").split("\n")[2].includes(positioning));
  assert.ok(read(`docs/zh-CN/Release-${version}.md`).includes(positioning));
  for (const [file, locale] of readmeLocales) {
    const guide = read(file);
    const intro = guide.split("\n")[2];
    assert.match(intro, /CI/);
    assert.match(intro, /agent|エージェント|에이전트/i);
    for (const term of [`owlmail:${version}`, `MailDev ${maildev}`, "-mcp-clients-file",
      "Bearer", "check-relay-rules", "Relay-Rule-Migration.md"]) {
      assert.ok(guide.includes(term), `${file} lacks ${term}`);
    }
    const config = read(`docs/${locale}/Configuration-Reference.md`);
    assert.ok(config.includes("`-mcp-clients-file` | `OWLMAIL_MCP_CLIENTS_FILE`"), file);
  }
});

test("the MailDev workflow builds the reviewed source and runs both migration checks", () => {
  const workflow = read(".github/workflows/maildev-compat.yml");
  for (const term of ["contents: read", "npm ci", "--ignore-scripts", "source_id.py",
    "version-kit/v4.Commit=$source_id", "tests/compat/maildev/mcp.py", "relay-check.mjs", "tests/compat/maildev/run.py"]) {
    assert.ok(workflow.includes(term), `missing migration check ${term}`);
  }
  const guide = read("tests/compat/maildev/README.md");
  for (const term of ["source_id.py", "relay-check.mjs", "run.py", "mcp.py", "maildev-compat.yml"]) {
    assert.ok(guide.includes(term), `missing reproduction step ${term}`);
  }
});

test("all comparison guides link the recorded MCP results from both transports", () => {
  const report = JSON.parse(read("tests/compat/maildev/mcp-expected.json"));
  const pins = JSON.parse(read("docs/comparison-baselines.json"));
  const expected = {
    "MailDev enabled": [5, true, 0],
    "OwlMail enabled": [7, true, undefined],
    "OwlMail extra": [11, true, 1],
    "MailDev stdio": [5, false, undefined],
    "OwlMail stdio": [7, true, undefined],
  };
  for (const { project, version } of pins.slice(0, 2)) {
    assert.equal(report.releases[project], version);
  }
  assert.equal(report.observations.length, Object.keys(expected).length);
  for (const row of report.observations) {
    const key = [row.product, row.profile].join(" ");
    assert.deepEqual([row.tools.length, row.detail_preserves_unread, row.count_after_id_only_delete], expected[key], key);
    delete expected[key];
  }
  assert.deepEqual(expected, {});
  for (const locale of readmeLocales.values()) {
    const guide = read("docs/" + locale + "/Comparison-and-Migration.md");
    assert.ok(guide.includes("../../tests/compat/maildev/README.md#mcp-comparison"), locale);
  }
});
