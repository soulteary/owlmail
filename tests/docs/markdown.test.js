const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { test } = require("bun:test");

const root = path.resolve(__dirname, "../..");
const currentVersion = fs.readFileSync(path.join(root, "VERSION"), "utf8").trim();
const releaseWorkflows = [".github/workflows/release.yml", "scripts/release/p03/release.yml"];
const currentTag = `v${currentVersion}`;
const currentReleaseNote = `Release-${currentVersion}.md`;
const currentVersionPattern = currentVersion.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
const readmeLocales = require("./readme-locales");
const translatedReadmes = [...readmeLocales.keys()];
const securityFiles = [
  "SECURITY.md",
  "SECURITY.zh-CN.md",
  "SECURITY.de.md",
  "SECURITY.fr.md",
  "SECURITY.it.md",
  "SECURITY.ja.md",
  "SECURITY.ko.md",
];
const securityPolicyURL = "https://github.com/soulteary/owlmail/security/policy";
const securityTranslationBaseURL = "https://github.com/soulteary/owlmail/blob/main/.github/";

test("current documentation version is a semantic version", () => {
  assert.match(
    currentVersion,
    /^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)(-[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?$/,
  );
});

test("Webhook demo publishes host ports on loopback only", () => {
  const compose = fs.readFileSync(
    path.join(root, "examples/webhooks/soulteary-webhook/compose.yaml"),
    "utf8",
  );
  for (const port of ["9000", "1025", "1080"]) {
    assert.match(compose, new RegExp(`127\\.0\\.0\\.1:${port}:${port}`));
  }
  assert.doesNotMatch(compose, /^\s*-\s*["']?(?:9000|1025|1080):/m);
  assert.ok(compose.includes(`image: ghcr.io/soulteary/owlmail:${currentVersion}`));
  assert.doesNotMatch(compose, /^\s*image:\s*soulteary\/owlmail/m);
});

test("Webhook walkthroughs use the Compose images and the same startup commands", () => {
  const directory = path.join(root, "examples/webhooks/soulteary-webhook");
  const { services } = Bun.YAML.parse(fs.readFileSync(path.join(directory, "compose.yaml"), "utf8"));
  const examples = (markdown) => fencedBlocks(markdown, ["bash"]).map(({ body }) => body.trim());
  const english = examples(fs.readFileSync(path.join(directory, "README.md"), "utf8"));
  const startup = english.find((cmd) => cmd.startsWith("cd examples/webhooks/soulteary-webhook"));
  assert.ok(startup && startup.includes("openssl rand -hex 32") && startup.endsWith("docker compose up"));
  const ready = english.findIndex((cmd) => cmd.includes("/readyz"));
  const send = english.findIndex((cmd) => cmd.includes("smtp://127.0.0.1:1025"));
  assert.ok(ready > english.indexOf(startup) && send > ready, "wait for the local stack before SMTP");
  for (const locale of ["en", "zh-CN"]) {
    const demo = fs.readFileSync(path.join(directory, locale === "en" ? "README.md" : "README.zh-CN.md"), "utf8");
    const guide = fs.readFileSync(path.join(root, "docs", locale, "Webhook-Forwarding.md"), "utf8");
    for (const { image } of Object.values(services)) {
      assert.ok(demo.includes(image) && guide.includes(image), `${locale} must use ${image}`);
    }
    assert.ok(demo.split("\n")[0].includes(currentVersion), `${locale} demo heading has the wrong version`);
    assert.ok(examples(guide).includes(startup), `${locale} startup differs from the demo`);
    assert.deepEqual(examples(demo), english, `${locale} demo commands differ from the English example`);
  }
});

test("Webhook demo distinguishes HTTP proxying from SMTP network controls", () => {
  const english = fs.readFileSync(
    path.join(root, "examples/webhooks/soulteary-webhook/README.md"),
    "utf8",
  );
  assert.match(english, /This does not\s+protect SMTP/);
  assert.ok(english.includes("network policy, a firewall, or a private tunnel"));

  const chinese = fs.readFileSync(
    path.join(root, "examples/webhooks/soulteary-webhook/README.zh-CN.md"),
    "utf8",
  );
  assert.ok(chinese.includes("不能保护 SMTP"));
  assert.ok(chinese.includes("网络策略、防火墙"));
  assert.ok(chinese.includes("私有隧道"));
});

function walkMarkdown(directory) {
  const files = [];
  for (const entry of fs.readdirSync(directory, { withFileTypes: true })) {
    if (entry.name === ".git" || entry.name === "node_modules") continue;
    const fullPath = path.join(directory, entry.name);
    if (entry.isDirectory()) files.push(...walkMarkdown(fullPath));
    if (entry.isFile() && entry.name.endsWith(".md")) files.push(fullPath);
  }
  return files;
}

function withoutFencedCode(markdown) {
  const output = [];
  let fence = null;

  for (const line of markdown.split(/\r?\n/)) {
    const match = line.match(/^\s*(`{3,}|~{3,})/);
    if (match) {
      const marker = match[1][0];
      if (fence === null) fence = marker;
      else if (fence === marker) fence = null;
      output.push("");
      continue;
    }
    output.push(fence === null ? line : "");
  }

  return { text: output.join("\n"), openFence: fence };
}

function localDestinations(markdown) {
  const destinations = [];
  const inlineLink = /!?\[[^\]]*\]\(([^)]+)\)/g;
  const referenceLink = /^\s*\[[^\]]+\]:\s*(\S+)/gm;
  const htmlLink = /\b(?:href|src)=["']([^"']+)["']/gi;

  for (const expression of [inlineLink, referenceLink, htmlLink]) {
    for (const match of markdown.matchAll(expression)) {
      let destination = match[1].trim();
      if (destination.startsWith("<") && destination.endsWith(">")) {
        destination = destination.slice(1, -1);
      } else {
        destination = destination.split(/\s+["']/)[0];
      }

      if (
        destination === "" ||
        destination.startsWith("/") ||
        destination.startsWith("//") ||
        /^[a-z][a-z\d+.-]*:/i.test(destination)
      ) {
        continue;
      }

      destinations.push(destination);
    }
  }

  return destinations;
}

function localPaths(markdown) {
  return new Set(localDestinations(withoutFencedCode(markdown).text)
    .map((link) => link.split(/[?#]/, 1)[0].replace(/^\.\//, "")));
}

function fencedBlocks(markdown, acceptedLanguages) {
  const blocks = [];
  const expression = /^```([^\r\n]*)\r?\n([\s\S]*?)^```\s*$/gm;
  for (const match of markdown.matchAll(expression)) {
    const language = match[1].trim().toLowerCase();
    if (acceptedLanguages === undefined || acceptedLanguages.includes(language)) {
      blocks.push({ language, body: match[2] });
    }
  }
  return blocks;
}

function shellCommands(markdown) {
  const commands = [];
  for (const { body } of fencedBlocks(markdown, ["bash", "sh", "shell"])) {
    let command = "";
    for (const sourceLine of body.split(/\r?\n/)) {
      const line = sourceLine.trim();
      if (line === "" || line.startsWith("#")) continue;
      command += `${command === "" ? "" : " "}${line.replace(/\\$/, "").trim()}`;
      if (!line.endsWith("\\")) {
        commands.push(command);
        command = "";
      }
    }
    if (command !== "") commands.push(command);
  }
  return commands;
}

function assertPrivateDockerPorts(command, label) {
  const published = [...command.matchAll(/(?:^|\s)-p\s+(\S+)/g)].map((match) => match[1]);
  assert.ok(published.length > 0, `${label} does not publish any ports`);
  for (const port of published) {
    assert.match(port, /^127\.0\.0\.1:\d+:\d+$/, `${label} publishes ${port} beyond loopback`);
  }
}

function githubHeadingAnchors(markdown) {
  const { text } = withoutFencedCode(markdown);
  const anchors = new Set();
  const counts = new Map();

  for (const line of text.split(/\r?\n/)) {
    const heading = line.match(/^\s{0,3}#{1,6}\s+(.+?)\s*#*\s*$/);
    if (heading) {
      const label = heading[1]
        .replace(/!\[([^\]]*)\]\([^)]+\)/g, "$1")
        .replace(/\[([^\]]+)\]\([^)]+\)/g, "$1")
        .replace(/<[^>]+>/g, "")
        .replace(/[`*_~]/g, "")
        .trim()
        .toLowerCase();
      const base = label
        .replace(/[^\p{L}\p{N}\s_-]/gu, "")
        .replace(/\s+/g, "-");
      const count = counts.get(base) || 0;
      anchors.add(count === 0 ? base : `${base}-${count}`);
      counts.set(base, count + 1);
    }

    for (const id of line.matchAll(/\bid=["']([^"']+)["']/gi)) {
      anchors.add(id[1]);
    }
  }

  return anchors;
}

function extractConfigContract() {
  const source = fs.readFileSync(path.join(root, "internal/config/config.go"), "utf8");
  const constants = new Map(
    [...source.matchAll(/^const\s+(\w+)\s*=\s*([^\n]+)$/gm)].map((match) => [match[1], match[2].trim()]),
  );
  const defaultStart = source.indexOf("func DefaultConfig()");
  const defaultEnd = source.indexOf("// FlagRefs holds", defaultStart);
  const defaultBlock = source.slice(defaultStart, defaultEnd);
  const defaults = new Map(
    [...defaultBlock.matchAll(/^\s*(\w+):\s*([^,\n]+),/gm)].map((match) => [match[1], match[2].trim()]),
  );
  // Secret flags use a separate registration helper so the CLI never prints
  // a preloaded secret as a default. They still belong in the reference.
  const flags = [...source.matchAll(/(?:fs\.(?:Bool|Int|String)\(|secretStringFlag\(fs,\s*)"([^"]+)",\s*cfg\.(\w+),/g)].map(
    (match) => ({ name: match[1], field: match[2] }),
  );
  const envByFlag = new Map([...source.matchAll(/resolve\w+WithFlag\(fs,\s*"([^"]+)",\s*"(OWLMAIL_\w+)"/g)]
    .map(([, name, key]) => [name, key]));
  // These settings have custom resolvers instead of the usual (flag, env) pair.
  envByFlag.set("smtp-max-concurrency", "OWLMAIL_SMTP_MAX_CONCURRENCY");
  envByFlag.set("smtp-max-recipients", "OWLMAIL_SMTP_MAX_RECIPIENTS");
  envByFlag.set("outgoing-tls-mode", "OWLMAIL_OUTGOING_TLS_MODE");
  envByFlag.set("outgoing-secure", "OWLMAIL_OUTGOING_SECURE");
  envByFlag.set("log-level", "OWLMAIL_LOG_LEVEL");
  const aliases = [...source.matchAll(/"(MAILDEV_\w+)":\s*"(OWLMAIL_\w+)"/g)];
  const environment = [
    ...new Set([...source.matchAll(/\b(?:OWLMAIL|MAILDEV)_[A-Z0-9_]+\b/g)].map((match) => match[0])),
  ].sort();

  function resolveLiteral(raw) {
    if (constants.has(raw)) return resolveLiteral(constants.get(raw));
    if (raw === "true" || raw === "false" || /^-?\d+$/.test(raw)) return raw;
    if (raw.startsWith('"')) return JSON.parse(raw);
    throw new Error(`unsupported default literal ${raw}`);
  }

  return {
    environment,
    flags: flags.map((flag) => {
      assert.ok(defaults.has(flag.field), `missing default for config field ${flag.field}`);
      const value = resolveLiteral(defaults.get(flag.field));
      const key = envByFlag.get(flag.name);
      assert.ok(key && environment.includes(key), `check environment mapping for -${flag.name}`);
      const keys = [key, ...aliases.filter(([, , target]) => target === key).map(([, alias]) => alias)];
      if (flag.name === "log-level") keys.push("MAILDEV_VERBOSE", "MAILDEV_SILENT");
      return { ...flag, defaultValue: value === "" ? "-" : value, keys: keys.sort() };
    }),
  };
}

function configRows(markdown, file) {
  const rows = new Map();
  for (const line of markdown.split(/\r?\n/)) {
    const match = line.match(/^\|\s*`-([^`]+)`\s*\|\s*([^|]*)\|\s*([^|]*)\|/);
    if (!match) continue;
    assert.ok(!rows.has(match[1]), `${file} repeats -${match[1]}`);
    const keys = match[2].match(/\b(?:OWLMAIL|MAILDEV)_\w+\b/g) || [];
    rows.set(match[1], { keys: keys.sort(), defaultValue: match[3].trim() });
  }
  return rows;
}

function extractAPIRoutes() {
  const source = fs.readFileSync(path.join(root, "internal/api/api.go"), "utf8");
  const mailDevCompatSource = fs.readFileSync(
    path.join(root, "internal/api/api_maildev_compat.go"),
    "utf8",
  );
  const mailCatcherCompatSource = fs.readFileSync(
    path.join(root, "internal/api/api_mailcatcher_compat.go"),
    "utf8",
  );
  const sections = [
    source.slice(source.indexOf("func (api *API) setupImprovedAPIRoutes"), source.indexOf("// Start starts the API server")),
    source.slice(source.indexOf("func (api *API) setupMailDevCompatibleRoutes")),
    mailDevCompatSource.slice(mailDevCompatSource.indexOf("func (api *API) setupMailDevRESTCompatRoutes")),
    mailCatcherCompatSource.slice(mailCatcherCompatSource.indexOf("func (api *API) setupMailCatcherRESTCompatRoutes")),
    source.slice(source.indexOf("api.setupImprovedAPIRoutes(app)"), source.indexOf("// Browser UI and local help.")),
  ];
  const routes = [];
  const allMethodContracts = new Map([
    ["/mcp", ["GET", "POST", "DELETE"]],
  ]);

  for (const section of sections) {
    const prefixes = new Map([["app", ""]]);
    for (const match of section.matchAll(/(\w+)\s*:=\s*(\w+)\.Group\((?:api\.route\()?"([^"]*)"\)?\)/g)) {
      const [, name, parent, segment] = match;
      assert.ok(prefixes.has(parent), `unknown API route group ${parent}`);
      prefixes.set(name, prefixes.get(parent) + segment);
    }
    for (const match of section.matchAll(/(\w+)\.(Get|Post|Put|Patch|Delete|All)\((?:api\.route\()?"([^"]*)"/g)) {
      const [, group, method, route] = match;
      assert.ok(prefixes.has(group), `unknown API route group ${group}`);
      const fullRoute = `${prefixes.get(group)}${route}`;
      const methods = method === "All" ? allMethodContracts.get(fullRoute) : [method.toUpperCase()];
      assert.ok(methods, `missing public HTTP method contract for All ${fullRoute}`);
      for (const publicMethod of methods) routes.push(`${publicMethod} ${fullRoute}`);
    }
  }

  return [...new Set(routes)].sort();
}

test("Markdown has balanced fences and valid local links", () => {
  const failures = [];
  const anchorCache = new Map();

  for (const file of walkMarkdown(root)) {
    const relative = path.relative(root, file);
    const markdown = fs.readFileSync(file, "utf8");
    const { text, openFence } = withoutFencedCode(markdown);
    if (openFence !== null) failures.push(`${relative}: unclosed ${openFence} fence`);

    for (const destination of localDestinations(text)) {
      const [beforeFragment, fragment = ""] = destination.split("#", 2);
      const filePart = beforeFragment.split("?", 1)[0];
      const decodedPath = decodeURIComponent(filePart);
      const resolved = decodedPath === "" ? file : path.resolve(path.dirname(file), decodedPath);
      if (!fs.existsSync(resolved)) {
        failures.push(`${relative}: missing ${decodedPath}`);
        continue;
      }

      if (fragment !== "" && path.extname(resolved).toLowerCase() === ".md") {
        if (!anchorCache.has(resolved)) {
          anchorCache.set(resolved, githubHeadingAnchors(fs.readFileSync(resolved, "utf8")));
        }
        const decodedFragment = decodeURIComponent(fragment);
        if (!anchorCache.get(resolved).has(decodedFragment)) {
          failures.push(`${relative}: missing anchor ${destination}`);
        }
      }
    }
  }

  assert.deepEqual(failures, []);
});

test("README and setup guides contain parseable JSON and YAML examples", () => {
  const files = [...translatedReadmes, "docs/en/Webhook-Forwarding.md", "docs/zh-CN/Webhook-Forwarding.md"];
  for (const locale of readmeLocales.values()) {
    files.push(`docs/${locale}/Configuration-Reference.md`, `docs/${locale}/Operations.md`);
  }
  for (const file of files) {
    const markdown = fs.readFileSync(path.join(root, file), "utf8");
    for (const [index, block] of fencedBlocks(markdown, ["json", "yaml", "yml"]).entries()) {
      const parser = block.language === "json" ? JSON : Bun.YAML;
      assert.doesNotThrow(() => parser.parse(block.body), `${file} example ${index + 1} is invalid ${block.language}`);
    }
  }
});

test("Operations guides retain the local mailbox settings and a private Compose example", () => {
  for (const [file, locale] of readmeLocales) {
    const guide = `docs/${locale}/Operations.md`;
    const source = fs.readFileSync(path.join(root, guide), "utf8");
    const yaml = fencedBlocks(source, ["yaml", "yml"]);
    const settings = yaml.find(({ body }) => /^mail-retention-days:/m.test(body));
    assert.ok(settings, `${guide} lacks a local mailbox example`);
    const config = Bun.YAML.parse(settings.body);
    assert.equal(config.smtp, 1025);
    assert.equal(config.web, 1080);
    assert.equal(config["mail-directory"], "./mail");
    assert.equal(config["mail-retention-days"], 7);
    if (locale !== "en" && locale !== "zh-CN") continue;

    const equivalent = fencedBlocks(source, ["json"]).find(({ body }) => body.includes('"mail-retention-days"'));
    assert.ok(equivalent, `${guide} lacks equivalent JSON settings`);
    assert.deepEqual(JSON.parse(equivalent.body), config, `${guide} YAML and JSON differ`);
    const compose = yaml.find(({ body }) => body.includes("owlmail-data:/app/mail") && body.includes("healthcheck:"));
    assert.ok(compose, `${guide} lacks the persistent Compose example`);
    const project = Bun.YAML.parse(compose.body);
    const { owlmail } = project.services;
    assert.equal(owlmail.image, `ghcr.io/soulteary/owlmail:${currentVersion}`);
    assert.deepEqual(owlmail.ports, ["127.0.0.1:1025:1025", "127.0.0.1:1080:1080"]);
    assert.ok(owlmail.volumes.includes("owlmail-data:/app/mail") && Object.hasOwn(project.volumes, "owlmail-data"));
    assert.deepEqual(owlmail.healthcheck.test, ["CMD", "/app/owlmail", "healthcheck", "--ready", "--container"]);
    const readme = fs.readFileSync(path.join(root, file), "utf8");
    const probe = shellCommands(readme).find((line) => line.startsWith("curl ") && line.endsWith("/readyz"));
    assert.ok(probe && shellCommands(source).includes(probe), `${guide} lacks the host readiness check`);
  }
});

test("All README translations share runnable commands and a local SMTP quick start", () => {
  const english = fs.readFileSync(path.join(root, "README.md"), "utf8");
  const examples = (source) => fencedBlocks(source, ["bash", "shell", "sh"])
    .map(({ body }) => body.replace(/\r\n/g, "\n").trim());
  const englishExamples = examples(english);
  for (const file of translatedReadmes) {
    const markdown = fs.readFileSync(path.join(root, file), "utf8");
    assert.deepEqual(examples(markdown), englishExamples, `${file} shell examples differ from README.md`);
    const quickStart = linkedReadmeSection(file, "docker run ");
    assert.equal(quickStart, markdown.split(/^## /m)[1], `${file} should open with the quick start`);
    linkedReadmeSection(file, "-mcp-extra-tools");
    const commands = shellCommands(quickStart);
    const explanation = withoutFencedCode(quickStart).text;
    for (const expected of ["Hello OwlMail", "developer@example.test", "Your test code is 123456."]) {
      assert.ok(commands.some((line) => line.includes(expected)) && explanation.includes(expected),
        `${file} must show the expected message in both the SMTP example and the inbox instructions: ${expected}`);
    }
    const docker = commands.find((line) => line.startsWith("docker run "));
    const ready = commands.find((line) => line.startsWith("curl ") && line.includes("/readyz"));
    const smtp = commands.find((line) => line.startsWith("curl ") && line.includes("smtp://"));
    assert.ok(docker && ready && smtp, `${file} must start, check readiness, and send mail`);
    assert.ok(commands.indexOf(docker) < commands.indexOf(ready) && commands.indexOf(ready) < commands.indexOf(smtp),
      `${file} must wait for readiness before delivery`);
    assert.ok(docker.endsWith(`ghcr.io/soulteary/owlmail:${currentVersion}`), `${file} uses the wrong image`);
    for (const port of [1025, 1080]) {
      assert.ok(docker.includes(`-p 127.0.0.1:${port}:${port} `), `${file} does not map ${port} to loopback`);
    }
    for (const curl of [ready, smtp]) {
      assert.match(curl, /--max-time\s+[1-9]\d*\b/, `${file} needs a bounded curl request`);
      assert.match(curl, /--noproxy\s+['"]\*['"]/, `${file} local curl must bypass proxies`);
    }
    // The published port can accept a connection before HTTP is ready.
    // Retry the GET on an empty reply, never replay an SMTP submission.
    assert.match(ready, /--retry\s+[1-9]\d*\b/, `${file} must retry a starting local server`);
    assert.match(ready, /--retry-all-errors\b/, `${file} must handle an empty readiness response`);
    assert.doesNotMatch(smtp, /--retry\b/, `${file} must not repeat an SMTP delivery`);
    assert.ok(ready.includes("--fail ") && ready.endsWith("http://127.0.0.1:1080/readyz"),
      `${file} must check local HTTP readiness`);
    for (const option of ["--url smtp://127.0.0.1:1025", "--mail-from sender@example.test",
      "--mail-rcpt developer@example.test", "--crlf", "--upload-file -"]) {
      assert.ok(` ${smtp} `.includes(` ${option} `), `${file} SMTP example lacks ${option}`);
    }
  }
});

// Locate a task by its example rather than by translated heading text.
function linkedReadmeSection(file, marker) {
  const markdown = fs.readFileSync(path.join(root, file), "utf8");
  const [intro, ...sections] = markdown.split(/^## /m);
  const section = sections.find((body) => body.includes(marker));
  assert.ok(section, `${file} lacks a section with ${marker}`);
  const [anchor] = githubHeadingAnchors(`## ${section.split("\n")[0]}`);
  assert.ok(localDestinations(intro).map(decodeURIComponent).includes(`#${anchor}`),
    `${file} should link to #${anchor} from the top`);
  return section;
}

test("README CI commands run the scoped examples from the integration guide", () => {
  for (const [file, locale] of readmeLocales) {
    const section = linkedReadmeSection(file, "X-OwlMail-Run-ID");
    const exampleFile = locale === "zh-CN" ? "README.zh-CN.md" : "README.md";
    const guide = fs.readFileSync(path.join(root, "examples/testing", exampleFile), "utf8");
    const block = fencedBlocks(guide, ["bash", "sh"]).find(({ body }) => body.includes("TestRunCheck"));
    assert.ok(block, `examples/testing/${exampleFile} lacks the scoped Go test`);
    const examples = block.body.trim().split(/\r?\n/);
    assert.equal(examples.length, 3, "expected the JavaScript, Python and Go run checks");
    assert.deepEqual(shellCommands(section), examples, `${file} differs from the runnable examples`);
    const links = localPaths(section);
    for (const target of ["javascript/run-check.mjs", "python/run_check.py", "go/", `mcp/${exampleFile}`]) {
      assert.ok(links.has(`examples/testing/${target}`), `${file} lacks a link to ${target}`);
    }
  }
});

test("README versions distinguish default MCP, optional HTTP tools and gated multiuser startup", () => {
  // Default tools use inline mcp.Tool literals. Additional tools take their
  // names from the registry passed to resolveExtraTools, not the default list.
  const directory = path.join(root, "internal/mcpserver");
  const source = fs.readdirSync(directory)
    .filter((file) => file.endsWith(".go") && !file.endsWith("_test.go"))
    .map((file) => fs.readFileSync(path.join(directory, file), "utf8")).join("\n");
  const defaults = [...source.matchAll(/addBaseTool\(\w+,\s*\w+,\s*&mcp\.Tool\{\s*Name:\s*"(\w+)"/g)].map((m) => m[1]);
  const registry = fs.readFileSync(path.join(directory, "extra_tools.go"), "utf8");
  const extras = [...registry.matchAll(/^\s*"(\w+)":\s*\{/gm)].map((m) => m[1]);
  assert.equal(defaults.length, 7, "review the documented default tool count");
  assert.equal(extras.length, 4, "review the optional HTTP tools");
  assert.equal(new Set([...defaults, ...extras]).size, defaults.length + extras.length);
  for (const locale of ["en", "zh-CN"]) {
    const guide = fs.readFileSync(path.join(root, `docs/${locale}/MCP-Reference.md`), "utf8");
    for (const tool of defaults) assert.ok(guide.includes(`| \`${tool}\` |`), `${locale} lacks default tool ${tool}`);
    for (const tool of extras) assert.ok(guide.includes(`### ${tool}`), `${locale} lacks optional tool ${tool}`);
  }

  // Check short local terms within one paragraph or table row. The order of
  // the terms, headings and surrounding explanations can vary by language.
  const terms = {
    en:    { seven: "seven", read: "read-only", off: " off ", gate: "refuse" },
    "zh-CN": { seven: "七", read: "只读", off: "关闭", gate: "拒绝" },
    de:    { seven: "sieben", read: "Nur-Lese", off: "deaktiviert", gate: "verweigert" },
    fr:    { seven: "sept", read: "lecture seule", off: "désactivé", gate: "refuse" },
    it:    { seven: "sette", read: "sola lettura", off: "disattivato", gate: "rifiuta" },
    ja:    { seven: "7 個", read: "読み取り専用", off: "無効", gate: "拒否" },
    ko:    { seven: "7개", read: "읽기 전용", off: "비활성화", gate: "거부" },
  };
  for (const [file, locale] of readmeLocales) {
    const { seven, read, off, gate } = terms[locale];
    const { text } = withoutFencedCode(fs.readFileSync(path.join(root, file), "utf8"));
    const blocks = text.split(/\n\s*\n|\n(?=[|>-])/)
      .map((block) => block.replace(/\s+/g, " "))
      .filter((block) => block.startsWith("|"));
    function claim(...markers) {
      const block = blocks.find((line) => markers.every((word) => line.includes(word)));
      assert.ok(block, `${file} lacks a statement covering ${markers.join(", ")}`);
      return block;
    }
    claim(currentVersion, "standalone");
    claim("multiuser", gate);
    const stable = claim(currentVersion, "MCP", off, seven, read);
    for (const name of ["-mcp-extra-tools", ...extras]) {
      assert.ok(!stable.includes(name), `${file} lists ${name} among the default tools`);
    }
    claim("stdio", seven, read);
    claim(currentVersion, "HTTP", "-mcp-extra-tools", ...extras);
    const section = linkedReadmeSection(file, "mcp-stdio");
    // Only the two tool columns count. Names in an example or the version
    // table must not hide a missing tool or a write tool in the default set.
    const rows = [...section.matchAll(/^\|[^|]+\|([^|]*)\|([^|]*)\|[^|]*\|$/gm)];
    const tools = (column) => rows.flatMap((row) =>
      [...row[column].matchAll(/`(\w+)`/g)].map((match) => match[1])).sort();
    assert.deepEqual(tools(1), [...defaults].sort(), `${file} default tools differ from the MCP server`);
    assert.deepEqual(tools(2), [...extras].sort(), `${file} optional HTTP tools differ from the registry`);
    const commands = shellCommands(section);
    assert.ok(commands.some((cmd) => cmd.includes("-mcp-enabled") && cmd.includes("-web-user") &&
      cmd.includes("OWLMAIL_WEB_PASSWORD")), `${file} lacks an authenticated HTTP example`);
  }
});

test("README local MCP examples reuse an isolated mailbox and match the Agent guides", () => {
  const command = shellCommands(linkedReadmeSection("README.md", "mcp-stdio"))
    .find((line) => line.includes("-mcp-enabled"));
  assert.ok(command && command.includes('OWLMAIL_WEB_PASSWORD="${OWLMAIL_WEB_PASSWORD:?}"'));
  assert.doesNotMatch(command, /\s-web-password\b/);
  for (const pair of ["-ip 127.0.0.1", "-web-ip 127.0.0.1", "-mail-directory ./mail"]) {
    assert.ok(` ${command} `.includes(` ${pair} `), `MCP example lacks ${pair}`);
  }
  for (const file of translatedReadmes) {
    const section = linkedReadmeSection(file, "mcp-stdio");
    assert.ok(shellCommands(section).includes(command), file);
    const prose = withoutFencedCode(section).text;
    for (const marker of ["Docker", "./mail", "Hello OwlMail"]) {
      assert.ok(prose.includes(marker), `${file} must explain the local mailbox switch (${marker})`);
    }
  }
  for (const locale of ["en", "zh-CN"]) {
    const guide = (file) => shellCommands(fs.readFileSync(path.join(root, "docs", locale, file), "utf8"));
    assert.ok(guide("AI-Agent-Testing.md").includes(command), `${locale} HTTP command differs from README`);
    assert.ok(guide("MCP-Reference.md").some((line) => line.startsWith(command + " -mcp-extra-tools ")));
  }
  for (const [file, pattern] of [[".gitignore", "/mail/"], [".dockerignore", "mail/"]]) {
    assert.ok(fs.readFileSync(path.join(root, file), "utf8").split(/\r?\n/).includes(pattern),
      `${file} must exclude the local example mailbox`);
  }
});

test("README source builds work without cloning over an existing checkout", () => {
  for (const file of translatedReadmes) {
    const section = linkedReadmeSection(file, "go build -o owlmail");
    const blocks = fencedBlocks(section, ["bash"]).map(({ body }) => body.trim());
    const build = blocks.find((cmd) => cmd.startsWith("go build -o owlmail ./cmd/owlmail"));
    assert.ok(build && !build.includes("git clone"), `${file} must separate building from cloning`);
    assert.ok(section.includes('go version -m "$(command -v owlmail)"'), `${file} lacks the installed module check`);
    assert.ok(section.includes("./owlmail -h") && section.includes("-mcp-extra-tools"),
      `${file} must explain how to check the build for optional tools`);
  }
});

test("README configuration references match flags, defaults, and environment aliases", () => {
  const contract = extractConfigContract();
  assert.ok(contract.flags.length > 0, "no configuration flags found");

  const directory = localPaths(fs.readFileSync(path.join(root, "docs/README.md"), "utf8"));
  for (const [readme, locale] of readmeLocales) {
    const reference = `docs/${locale}/Configuration-Reference.md`;
    const homepage = fs.readFileSync(path.join(root, readme), "utf8");
    assert.ok(localPaths(homepage).has(reference), `${readme} lacks its configuration reference`);
    assert.equal(configRows(homepage, readme).size, 0, `move flag tables from ${readme} to ${reference}`);
    const index = fs.readFileSync(path.join(root, "docs", locale, "README.md"), "utf8");
    assert.ok(localPaths(index).has("Configuration-Reference.md"), `${locale} does not index its configuration reference`);
    for (const guide of ["README", "Configuration-Reference", "Operations", "Sendmail", "Comparison-and-Migration"]) {
      const target = `${locale}/${guide}.md`;
      assert.ok(directory.has(target), `docs/README.md must link to ${target}`);
    }
    const markdown = fs.readFileSync(path.join(root, reference), "utf8");
    const rows = configRows(markdown, reference);
    for (const flag of contract.flags) {
      const row = rows.get(flag.name);
      assert.ok(row, `${reference} is missing -${flag.name}`);
      assert.equal(row.defaultValue, flag.defaultValue, `${reference} has the wrong default for -${flag.name}`);
      assert.deepEqual(row.keys, flag.keys, `${reference} has the wrong environment names for -${flag.name}`);
    }
    assert.equal(rows.size, contract.flags.length, `${reference} includes unknown flags`);
    // Environment-only options such as OWLMAIL_WEB_EXTERNAL_SCHEME live outside the table.
    const missingEnvironment = contract.environment.filter((name) => !markdown.includes(`\`${name}\``));
    assert.deepEqual(missingEnvironment, [], `${reference} is missing environment variables`);
  }
});

test("sendmail CLI documentation covers every locale and its stable contract", () => {
  const localeDocs = ["en", "zh-CN", "de", "fr", "it", "ja", "ko"].map(
    (locale) => `docs/${locale}/Sendmail.md`,
  );
  for (const document of localeDocs) {
    const markdown = fs.readFileSync(path.join(root, document), "utf8");
    for (const marker of [
      "owlmail sendmail -t -i",
      "sendmail_path",
      "OWLMAIL_SENDMAIL_HOST",
      "OWLMAIL_SENDMAIL_PORT",
      "OWLMAIL_SENDMAIL_STARTTLS",
      "OWLMAIL_SENDMAIL_SMTPS",
      "OWLMAIL_SENDMAIL_USERNAME",
      "OWLMAIL_SENDMAIL_PASSWORD",
      "OWLMAIL_SENDMAIL_TIMEOUT",
      "`64`",
      "`65`",
      "`69`",
      "`74`",
      "`75`",
    ]) {
      assert.ok(markdown.includes(marker), `${document} is missing ${marker}`);
    }
  }

  for (const [readme, locale] of readmeLocales) {
    const markdown = fs.readFileSync(path.join(root, readme), "utf8");
    assert.ok(localPaths(markdown).has(`docs/${locale}/Sendmail.md`), `${readme} does not link the sendmail guide`);
  }
});

test("security-sensitive SMTP authentication modes remain explicit", () => {
  for (const readme of translatedReadmes) {
    const markdown = fs.readFileSync(path.join(root, readme), "utf8");
    assert.ok(markdown.includes("NO AUTH"), `${readme} obscures the SMTP authentication modes`);
  }

  const references = [
    ["docs/en/API-Reference.md", ["OWLMAIL_WEB_USER", "OWLMAIL_WEB_PASSWORD", "Startup fails", "PLAIN/LOGIN", "NO AUTH"]],
    ["docs/zh-CN/API-Reference.md", ["OWLMAIL_WEB_USER", "OWLMAIL_WEB_PASSWORD", "启动失败", "PLAIN/LOGIN", "NO AUTH"]],
  ];
  for (const [reference, markers] of references) {
    const markdown = fs.readFileSync(path.join(root, reference), "utf8");
    for (const marker of markers) {
      assert.ok(markdown.includes(marker), `${reference} is missing security contract marker ${marker}`);
    }
  }

  const help = fs.readFileSync(path.join(root, "web/help.html"), "utf8");
  for (const marker of [
    "permits unauthenticated delivery",
    "允许不认证投递",
    "PLAIN/LOGIN",
    "NO AUTH",
    "100 MiB",
    "smtp-max-message-mb",
    "50 recipients",
    "50 个收件人",
    "smtp-read-timeout",
    "OWLMAIL_SMTP_READ_TIMEOUT",
    "smtp-write-timeout",
    "OWLMAIL_SMTP_WRITE_TIMEOUT",
    "smtp-max-recipients",
    "OWLMAIL_SMTP_MAX_RECIPIENTS",
    "OWLMAIL_SMTP_MAX_CONCURRENCY",
    "451 4.3.2",
  ]) {
    assert.ok(help.includes(marker), `web/help.html is missing SMTP ingress marker ${marker}`);
  }

  const capacityReferences = [
    ["docs/en/Webhook-Forwarding.md", ["SMTP `DATA` completion", ".owlmail-webhook-outbox", "drains the outbox", "100 UTF-8 bytes"]],
    ["docs/zh-CN/Webhook-Forwarding.md", ["SMTP `DATA` 命令", ".owlmail-webhook-outbox", "outbox、排队任务", "100 个 UTF-8 字节"]],
  ];
  for (const [reference, markers] of capacityReferences) {
    const markdown = fs.readFileSync(path.join(root, reference), "utf8");
    for (const marker of markers) {
      assert.ok(markdown.includes(marker), `${reference} is missing delivery boundary marker ${marker}`);
    }
  }
});

test("English and Chinese API references cover every registered machine-facing route", () => {
  const routes = extractAPIRoutes();
  assert.ok(routes.length > 0, "no API routes found");

  for (const reference of ["docs/en/API-Reference.md", "docs/zh-CN/API-Reference.md"]) {
    const markdown = fs.readFileSync(path.join(root, reference), "utf8");
    const missing = routes.filter((route) => !markdown.includes(`\`${route}\``));
    assert.deepEqual(missing, [], `${reference} is missing API routes`);
  }
});

test("OpenAPI contract is linked from every translated README", () => {
  const document = JSON.parse(fs.readFileSync(path.join(root, "openapi/openapi.json"), "utf8"));
  assert.equal(document.openapi, "3.1.0");
  assert.equal(document.info.version, currentVersion, "OpenAPI version differs from VERSION");
  assert.equal(document.jsonSchemaDialect, "https://json-schema.org/draft/2020-12/schema");

  const yaml = fs.readFileSync(path.join(root, "openapi/openapi.yaml"), "utf8");
  assert.ok(yaml.startsWith("openapi: 3.1.0\n"));
  assert.ok(yaml.includes("/emails/{id}/actions/relay:"));
  assert.ok(yaml.includes("/ws:"));

  for (const readme of translatedReadmes) {
    const markdown = fs.readFileSync(path.join(root, readme), "utf8");
    for (const marker of [
      "/api/v1/openapi.json",
      "/api/v1/openapi.yaml",
      "openapi/openapi.yaml",
    ]) {
      assert.ok(markdown.includes(marker), `${readme} is missing OpenAPI marker ${marker}`);
    }
  }
});

const comparisonBaselines = JSON.parse(fs.readFileSync(path.join(root, "docs/comparison-baselines.json"), "utf8"));

test("comparison baselines identify the local build, npm release and dated source snapshots", () => {
  assert.deepEqual(comparisonBaselines.map((item) => item.project), ["OwlMail", "MailDev", "MailCatcher", "Mailpit"]);
  const [owl, maildev] = comparisonBaselines;
  assert.equal(owl.version, currentVersion);
  assert.equal(owl.kind, "local-source");
  assert.match(owl.reviewedSourceID, /^src-sha256-[a-f0-9]{64}$/);
  assert.equal(owl.sourceID, "tests/compat/maildev/source_id.py");
  assert.ok(fs.statSync(path.join(root, owl.sourceID)).isFile());
  assert.equal(owl.sha, undefined);
  assert.equal(owl.release, undefined);
  assert.equal(maildev.version, "3.0.1");
  assert.equal(maildev.sha, "96db5ad2c3680c682d8e57c7c8834c83f8c0ee7a");
  assert.equal(maildev.release, `${maildev.source}/releases/tag/maildev%40${maildev.version}`);
  assert.match(maildev.postReleaseFix, /^[a-f0-9]{40}$/);
  assert.notEqual(maildev.postReleaseFix, maildev.sha);
  for (const { project, source, sha, version, reviewed } of comparisonBaselines) {
    assert.match(source, /^https:\/\/github\.com\/[\w.-]+\/[\w.-]+$/);
    assert.ok(source.endsWith(`/${project.toLowerCase()}`));
    if (project !== owl.project) assert.match(sha, /^[a-f0-9]{40}$/);
    assert.match(version, /\d+\.\d+\.\d+/);
    assert.equal(new Date(reviewed).toISOString().slice(0, 10), reviewed);
  }
});

test("all comparison guides cite the same project versions, commits and review dates", () => {
  const [owl, maildev] = comparisonBaselines;
  const navigation = localDestinations(fs.readFileSync(path.join(root, "docs/README.md"), "utf8"));
  const pins = comparisonBaselines.map(({ project, version, source, sha, reviewed }) => {
    const citation = project === owl.project ? "../../VERSION" : `${source}/tree/${sha}`;
    return `- [${project} ${version}](${citation}) · ${reviewed}`;
  });
  for (const locale of ["en", "zh-CN", "de", "fr", "it", "ja", "ko"]) {
    const document = `docs/${locale}/Comparison-and-Migration.md`;
    const markdown = fs.readFileSync(path.join(root, document), "utf8");
    assert.ok(navigation.includes(`./${locale}/Comparison-and-Migration.md`), `missing navigation to ${document}`);
    assert.ok(markdown.includes(pins.join("\n")), `${document} does not match the comparison manifest`);
    // A correct summary cannot compensate for a source link pointing to a moving branch.
    for (const [, source, revision] of markdown.matchAll(/(https:\/\/github\.com\/[\w.-]+\/[\w.-]+)\/blob\/([^/]+)\//g)) {
      const project = comparisonBaselines.find((item) => item.source === source);
      if (project) assert.equal(revision, project.sha, `${document} has a stale ${project.project} citation`);
    }
    assert.match(markdown, /\b16(?:\s|組|개)/u, `${document} lacks the route count`);
    for (const marker of [
      "OwlMail × MailDev × MailCatcher × Mailpit",
      "../../tests/compat/maildev/README.md",
      "../comparison-baselines.json", `../../${owl.sourceID}`, maildev.release, `${maildev.source}/commit/${maildev.postReleaseFix}`,
      "Streamable HTTP", "stdio", "wait_for_email", "X-OwlMail-Run-ID", "multiuser",
      "-maildev-rest-compat", "Socket.IO", "WebSocket", "deny", "allow", "check-relay-rules",
      "-mcp-clients-file", "-mcp-extra-tools", "X-OwlMail-Relay-Result", "unconfirmed", "failed",
      "Location", "source_protected",
    ]) {
      assert.ok(markdown.includes(marker), `${document} is missing ${marker}`);
    }
    assert.doesNotMatch(markdown, /0\.15\.6|0\.16\.0|v0\.6\.0|OwlMail 0\.10\.0|3\.0\.0-rc\.3|remains based on 0\.11\.1/);
    if (locale !== "en" && locale !== "zh-CN") {
      assert.match(markdown, /tests\/compat\/maildev\/README\.md\).*\b6(?:\s|개).*\b10(?:\s|개)/u,
        `${document} lacks the paired results`);
      for (const language of ["en", "zh-CN"]) {
        assert.ok(localDestinations(markdown).includes(`../${language}/Comparison-and-Migration.md`));
      }
    }
  }
});

const pairedDir = path.join(root, "tests/compat/maildev");
const paired = JSON.parse(fs.readFileSync(path.join(pairedDir, "expected.json"), "utf8"));

test("README migration instructions reflect the paired MailDev checks", () => {
  const observations = Object.values(paired.routes);
  const matches = observations.filter(({ status }) => status === "match").length;
  for (const file of translatedReadmes) {
    const section = linkedReadmeSection(file, "-maildev-rest-compat");
    for (const marker of [`MailDev ${paired.releases.MailDev}`, `OwlMail ${paired.releases.OwlMail}`,
      "OWLMAIL_MAILDEV_REST_COMPAT=true", "GET /api/email", "GET /api/v1/emails", "/api/v1/ws"]) {
      assert.ok(section.includes(marker), `${file} migration section lacks ${marker}`);
    }
    const evidence = section.split("\n").find((line) => line.includes("](tests/compat/maildev/README.md)"));
    assert.ok(evidence, `${file} must link to the paired observations`);
    assert.deepEqual(evidence.match(/\b\d+\b/g)?.map(Number),
      [observations.length, matches, observations.length - matches], `${file} has stale route counts`);
    assert.ok(shellCommands(section).some((cmd) => cmd.startsWith("curl ") &&
      cmd.endsWith("http://127.0.0.1:1080/api/healthz")), `${file} must check the compatibility endpoint`);
  }
});

test("MailDev observations cover all facade routes, protected sources, retries and SMTP rules", () => {
  const [owl, maildev] = comparisonBaselines;
  assert.deepEqual(paired.releases, { OwlMail: owl.version, MailDev: maildev.version });
  const lock = JSON.parse(fs.readFileSync(path.join(pairedDir, "package-lock.json"), "utf8"));
  assert.equal(lock.packages["node_modules/maildev"].version, maildev.version);
  const readme = fs.readFileSync(path.join(pairedDir, "README.md"), "utf8");
  assert.ok(readme.includes('commit=$(python3 -B "$suite/source_id.py")'));
  assert.ok(readme.includes(`version-kit/v4.Version=${owl.version}`));
  assert.ok(readme.includes("version-kit/v4.Commit=$commit"));
  for (const route of ["POST /api/email/:id/relay", "POST /api/email/:id/relay/:relayTo"]) {
    assert.deepEqual(paired.facade_controls[route], {
      delete_http: [409, 409, 409], duplicate_post: "already_pending",
      result_at_timeout: "unconfirmed", source_preserved: true,
    });
    const { delayed } = paired.routes[route].OwlMail;
    assert.equal(delayed.status, 500);
    assert.equal(delayed.returned_before_ack, true);
    assert.equal(delayed.after_ack.status, "succeeded");
    assert.equal(delayed.after_ack.attempts, 1);
  }
  const retry = paired.facade_controls.retry;
  assert.equal(retry.rejection, "failed");
  assert.equal(retry.failed.attempts, 1);
  assert.equal(retry.retry_status, 202);
  assert.deepEqual(retry.failed.recipients, retry.new_job.recipients);
  assert.equal(retry.new_job.status, "succeeded");
  assert.equal(retry.retry_successful_job, 409);
  assert.equal(retry.direct_post, "succeeded");
  assert.equal(retry.smtp_transactions, 3);
  const rows = [...readme.matchAll(/^\| `([^`]+ \/api\/[^`]+)` \| (match|known_difference) \|/gm)];
  assert.deepEqual(rows.map((row) => row[1]).sort(), Object.keys(paired.routes).sort());
  assert.equal(rows.filter((row) => row[2] === "match").length, 6);
  for (const [, route, result] of rows) {
    assert.equal(paired.routes[route].status, result, `${route} result differs from reviewed observations`);
  }
  assert.deepEqual(paired.disabled, Object.fromEntries(rows.map(([, route]) => [route, 404])));
  assert.deepEqual(Object.keys(paired.rules).sort(), ["allow_then_deny", "unmatched_allow"]);
  for (const [name, rule] of Object.entries(paired.rules)) {
    assert.equal(rule.status, "known_difference");
    assert.notEqual(rule.control, rule.target);
    const deliversTarget = name === "allow_then_deny" ? "OwlMail" : "MailDev";
    for (const product of ["MailDev", "OwlMail"]) {
      const delivered = rule[product].flat();
      assert.ok(delivered.includes(rule.control), `${name} lacks a ${product} control`);
      assert.equal(delivered.includes(rule.target), product === deliversTarget);
    }
  }
});

test(`four-way comparison reflects the ${currentVersion} contract and paired observations`, () => {
  const routes = extractAPIRoutes();
  const facade = routes.filter((route) => route.includes(" /api/") && !route.includes(" /api/v1/"));
  assert.equal(facade.length, 16, "review the MailDev compatibility route list");
  assert.deepEqual(Object.keys(paired.routes).sort(), facade);
  let englishMappings;
  for (const locale of ["en", "zh-CN"]) {
    const document = `docs/${locale}/Comparison-and-Migration.md`;
    const markdown = fs.readFileSync(path.join(root, document), "utf8");
    const chinese = locale === "zh-CN";
    const reference = fs.readFileSync(path.join(root, `docs/${locale}/API-Reference.md`), "utf8");
    for (const marker of ["X-OwlMail-Relay-Job-ID", "X-OwlMail-Relay-Result", "unconfirmed", "already_pending",
      "X-OwlMail-Delete-Conflict: source_protected", "GET /api/v1/relay-jobs?email_id=<id>",
      "POST /api/v1/relay-jobs/:jobID/retry", "Location", "failed", "succeeded"]) {
      assert.ok(markdown.includes(marker) && reference.includes(marker), `${locale} is missing ${marker}`);
    }
    for (const marker of [
      "--allowed-hosts", "Prometheus", "SQLite", "maildev_delete_email", "maildev_get_attachment",
      "/api/v1/emails/wait", "/api/v1/emails/:id/check", "/api/v1/test-runs/:runID/emails",
      "allow *", "deny *@example.test", "other@example.test", "MAILDEV_INCOMING_CERT", "MAILDEV_INCOMING_KEY",
      chinese ? "没有 Mailpit 兼容层" : "There is no Mailpit facade",
      "../../tests/compat/maildev/expected.json",
      chinese ? "静态路由覆盖" : "Static route coverage",
      chinese ? "6 组样本一致，10 组存在差异" : "6 matched, 10 differed",
      chinese ? "不会访问链接" : "without fetching the URLs",
    ]) {
      assert.ok(markdown.includes(marker), `${document} is missing ${marker}`);
    }

    // Check project names and versions in the headers, not just the column count.
    const headers = [...markdown.matchAll(/^\|(.+)\|\n\|---\|---\|---\|---\|---\|$/gm)]
      .map((match) => match[1].split("|").slice(1).map((cell) => cell.trim()));
    assert.deepEqual(headers, [
      comparisonBaselines.map(({ project, version }) => `${project} ${version}`),
      ["MailDev", "OwlMail", "MailCatcher", "Mailpit"],
    ], `${document} needs both four-project tables`);

    const mappings = [...markdown.matchAll(/^\| `([^`]+ \/api\/[^`]+)` \| `([^`]+ \/api\/v1\/[^`]+)` \| ([^|]+) \|/gm)];
    assert.deepEqual(mappings.map((match) => match[1]).sort(), facade, `${document} has stale facade routes`);
    const pairs = mappings.map((match) => match.slice(1, 3));
    if (chinese) assert.deepEqual(pairs, englishMappings, "translated migration routes differ");
    else englishMappings = pairs;
    const outcomes = chinese
      ? { match: "一致", known_difference: "已知差异" }
      : { match: "Match", known_difference: "Known difference" };
    for (const [, method, native, result] of mappings) {
      assert.ok(routes.includes(native), `${document} references missing route ${native}`);
      assert.equal(result, outcomes[paired.routes[method].status], `${document} has stale results for ${method}`);
    }
    const dockerRuns = shellCommands(markdown).filter((command) => command.startsWith("docker run "));
    assert.equal(dockerRuns.length, 1);
    assertPrivateDockerPorts(dockerRuns[0], document);
    assert.ok(dockerRuns[0].includes("OWLMAIL_MAILDEV_REST_COMPAT=true"));
    const image = `owlmail:${paired.releases.OwlMail}-local`;
    assert.ok(shellCommands(markdown).includes(`docker build --build-arg VERSION=${currentVersion} -t ${image} .`));
    assert.ok(dockerRuns[0].endsWith(image));
    assert.ok(markdown.includes(currentVersion) && markdown.includes("mark_email_read"));
    assert.ok(!markdown.includes("| MCP server | Current MailDev provides one | No |"));
    assert.ok(!markdown.includes("| MCP 服务 | 当前 MailDev 提供 | 不提供 |"));
    assert.ok(!markdown.includes("with five closed-world"));
    assert.ok(!markdown.includes("只包含五个封闭只读能力"));
    for (const obsolete of [
      "release 0.6.0",
      "正式版 0.6.0",
      "general application config file",
      "通用应用配置文件",
      "SMTP read/write timeouts and the recipient count are still fixed defaults",
      "SMTP 读写超时和收件人数仍使用固定默认值",
      "does not yet provide complete browser-history",
      "尚未提供完整浏览器历史",
      "The mailbox index remains in memory",
      "邮箱索引仍主要位于内存",
      "There is no Prometheus metrics endpoint",
      "没有 Prometheus 指标端点",
    ]) {
      assert.ok(!markdown.includes(obsolete), `${document} retains obsolete 0.6.0 claim ${obsolete}`);
    }
    assert.ok(markdown.includes("<base-pathname>/mcp"));
  }
});

test(`${currentVersion} release documentation and workflow stay connected`, () => {
  const changelog = fs.readFileSync(path.join(root, "CHANGELOG.md"), "utf8");
  const releaseHeading = `## [${currentVersion}]`;
  const releaseStart = changelog.indexOf(releaseHeading);
  const nextRelease = changelog.indexOf("\n## [", releaseStart + releaseHeading.length);
  const releaseEnd = nextRelease === -1 ? changelog.length : nextRelease;
  assert.ok(releaseStart >= 0 && releaseEnd > releaseStart, `CHANGELOG.md is missing the ${currentVersion} release section`);
  const releaseSection = changelog.slice(releaseStart, releaseEnd);
  // These protections belong to the historical security release, not every later patch.
  const securityStart = changelog.indexOf("## [0.10.0]");
  const securityEnd = changelog.indexOf("\n## [", securityStart + 1);
  const securitySection = changelog.slice(securityStart, securityEnd);
  for (const marker of [
    "browser `Origin` header",
    "world-listable",
    "`-smtps-port`",
    "Go fuzz targets",
  ]) {
    assert.ok(securitySection.includes(marker), `CHANGELOG.md 0.10.0 security section is missing ${marker}`);
  }
  assert.ok(changelog.includes(`[${currentVersion}]:`), `CHANGELOG.md is missing the ${currentVersion} comparison link`);
  assert.ok(
    !changelog.slice(changelog.indexOf("## [Unreleased]"), releaseStart).includes("browser `Origin` header"),
    `CHANGELOG.md still classifies ${currentVersion} work as unreleased`,
  );

  const releaseNotes = [
    [
      "docs/en/Release-0.10.0.md",
      ["Browser origin validation", "Storage permissions", "Configurable SMTPS port", "Known limitations", "owlmail-linux-amd64"],
    ],
    [
      "docs/zh-CN/Release-0.10.0.md",
      ["浏览器来源校验", "存储权限", "可配置的 SMTPS 端口", "已知限制", "owlmail-linux-amd64"],
    ],
  ];
  for (const [releaseNote, markers] of releaseNotes) {
    const markdown = fs.readFileSync(path.join(root, releaseNote), "utf8");
    for (const marker of markers) {
      assert.ok(markdown.includes(marker), `${releaseNote} is missing ${marker}`);
    }
  }

  // Navigation points to the previous complete release, skipping interrupted publication records.
  const previousRelease = [...changelog.slice(releaseEnd).matchAll(/^## \[(\d+\.\d+\.\d+)\]([^\n]*)$/gm)]
    .find(([, , status]) => !status.includes("incomplete publication"));
  assert.ok(previousRelease, "CHANGELOG.md does not identify the previous complete release");
  const previousReleaseNote = `Release-${previousRelease[1]}.md`;
  for (const navigation of [
    ...translatedReadmes,
    "docs/README.md",
    "docs/en/README.md",
    "docs/zh-CN/README.md",
    "docs/de/README.md",
    "docs/fr/README.md",
    "docs/it/README.md",
    "docs/ja/README.md",
    "docs/ko/README.md",
  ]) {
    const markdown = fs.readFileSync(path.join(root, navigation), "utf8");
    assert.ok(markdown.includes(currentReleaseNote), `${navigation} does not link the current release`);
    assert.ok(markdown.includes(previousReleaseNote), `${navigation} skips the previous release`);
  }

  for (const [readme, locale] of readmeLocales) {
    const markdown = fs.readFileSync(path.join(root, readme), "utf8");
    assert.ok(markdown.includes(`ghcr.io/soulteary/owlmail:${currentVersion}`), `${readme} does not pin the release image`);
    const links = localPaths(markdown);
    const releaseNotes = [...links].map((file) => path.basename(file)).filter((file) => file.startsWith("Release-"));
    assert.deepEqual(new Set(releaseNotes), new Set([currentReleaseNote, previousReleaseNote]),
      `${readme} must point to the current and previous complete releases`);
    assert.ok(links.has(`docs/${locale}/Comparison-and-Migration.md`), `${readme} lacks its comparison link`);
    // Release images use version tags. A checkout SHA does not prove a registry tag exists.
    assert.doesNotMatch(markdown, /ghcr\.io\/soulteary\/owlmail:sha-[a-f0-9]+/, `${readme} uses a source SHA as a release image`);
    assert.ok(markdown.includes(currentReleaseNote), `${readme} does not link the release notes`);
    assert.ok(markdown.includes("`/webhooks`"), `${readme} does not document the webhook configurator`);
    assert.ok(markdown.includes("Bun"), `${readme} does not distinguish the Bun build tool from runtime requirements`);
  }

  for (const operations of ["docs/en/Operations.md", "docs/zh-CN/Operations.md"]) {
    const markdown = fs.readFileSync(path.join(root, operations), "utf8");
    assert.ok(markdown.includes(`ghcr.io/soulteary/owlmail:${currentVersion}`), `${operations} does not pin ${currentVersion}`);
    assert.ok(!markdown.includes("ghcr.io/soulteary/owlmail:latest"), `${operations} uses a moving image`);
  }

  for (const reference of ["docs/en/API-Reference.md", "docs/zh-CN/API-Reference.md"]) {
    const markdown = fs.readFileSync(path.join(root, reference), "utf8");
    for (const field of ["version", "commit", "build_date", "branch", "go_version", "platform", "compiler"]) {
      assert.ok(markdown.includes(`"${field}"`), `${reference} is missing version field ${field}`);
    }
    assert.ok(markdown.includes(`"version": "${currentVersion}"`), `${reference} does not show the ${currentVersion} version`);
    assert.ok(markdown.includes(`"branch": "${currentTag}"`), `${reference} does not show the ${currentTag} tag`);
  }

  for (const file of releaseWorkflows) {
    const workflow = fs.readFileSync(path.join(root, file), "utf8");
    for (const marker of [
      "git rev-parse --verify",
      "git checkout --detach",
      'DOCUMENTED_VERSION="$(tr -d \'\\r\\n\' < VERSION)"',
      'NOTES="docs/en/Release-${VERSION#v}.md"',
      "github.com/soulteary/version-kit/v4.Version",
      "Verify embedded release metadata",
      "Run release preflight checks",
      "Scan for reachable Go vulnerabilities",
      "Verify browser assets and documentation",
      "govulncheck@${GOVULNCHECK_VERSION}",
      "body_path: ${{ steps.release.outputs.notes }}",
      "fail_on_unmatched_files: true",
      "git fetch --force --tags origin",
      "enable=${{ steps.moving-tags.outputs.enabled == 'true' }}",
      "group: release-${{ github.ref }}",
      "flavor: latest=false",
      "Refuse to overwrite exact release image tag",
      'scope=repository:${IMAGE_NAME}:pull',
      'Authorization: Bearer ${REGISTRY_TOKEN}',
      "Could not exchange the GitHub credential for a GHCR registry token",
      "Refusing to overwrite published release image",
      "Registry returned HTTP ${HTTP_STATUS}",
      "failing closed",
    ]) {
      assert.ok(workflow.includes(marker), `${file} is missing ${marker}`);
    }
    const movingTagCheck = workflow.indexOf("- name: Revalidate moving image tags");
    const imageMetadata = workflow.indexOf("- name: Extract release image metadata");
    const imagePush = workflow.indexOf("- name: Promote verified release image");
    assert.ok(movingTagCheck >= 0 && movingTagCheck < imageMetadata && imageMetadata < imagePush,
      "moving image tags must be revalidated immediately before metadata generation and image publication");
    assert.ok(!workflow.includes("group: release-publishing"),
      "workflow-wide release serialization can cancel an unrelated pending release");
    const exactTagGuard = workflow.indexOf("name: Refuse to overwrite exact release image tag");
    const goSetup = workflow.indexOf("- name: Set up Go");
    assert.ok(exactTagGuard >= 0 && exactTagGuard < goSetup,
      "exact release tags must be checked before expensive release builds");
    assert.ok(!workflow.includes("type=sha,prefix=sha-"),
      "the release workflow must not overwrite default-branch sha aliases");
  }

  for (const reference of [
    `docs/en/${currentReleaseNote}`,
    `docs/zh-CN/${currentReleaseNote}`,
    "docs/en/Operations.md",
    "docs/zh-CN/Operations.md",
  ]) {
    const markdown = fs.readFileSync(path.join(root, reference), "utf8");
    assert.ok(markdown.includes("ghcr.io/soulteary/owlmail@sha256:<digest>"),
      `${reference} does not recommend an immutable image digest`);
  }

  const dockerfile = fs.readFileSync(path.join(root, "Dockerfile"), "utf8");
  for (const marker of ["ARG VERSION=dev", "version-kit/v4.Version=${VERSION}", "version-kit/v4.Commit=${COMMIT}"]) {
    assert.ok(dockerfile.includes(marker), `Dockerfile is missing release metadata marker ${marker}`);
  }

  const dockerWorkflow = fs.readFileSync(path.join(root, ".github/workflows/docker.yml"), "utf8");
  for (const marker of [
    "build-args:",
    "VERSION=${{ steps.meta.outputs.version }}",
    "COMMIT=${{ github.sha }}",
    "BUILD_DATE=${{ steps.build-meta.outputs.build-date }}",
    "BRANCH=${{ github.ref_name }}",
  ]) {
    assert.ok(dockerWorkflow.includes(marker), `.github/workflows/docker.yml is missing ${marker}`);
  }
});

test("release workflow preserves supply-chain evidence", () => {
  for (const file of releaseWorkflows) {
    const workflow = fs.readFileSync(path.join(root, file), "utf8");
    for (const marker of [
      "id-token: write",
      "attestations: write",
      "anchore/sbom-action@dfcb83b97731532d72be422cbc51ee64adb6fd56",
      "actions/attest-build-provenance@4d101475d8b20a2381f78447822ac1eab6504dd8",
      "sigstore/cosign-installer@881c63bd87e38389154debd8331404ce7ca8a3ab",
      "subject-checksums: checksums.txt",
      "checksums.txt.sigstore.json",
      "sbom: true",
      "provenance: mode=max",
      "push-to-registry: true",
      "org.opencontainers.image.source",
      "org.opencontainers.image.revision",
      "org.opencontainers.image.version",
      "org.opencontainers.image.licenses=MIT",
      'cosign sign --yes "${REGISTRY}/${IMAGE_NAME}@${IMAGE_DIGEST}"',
      '"${GITHUB_REF}" != "refs/tags/${VERSION}"',
    ]) {
      assert.ok(workflow.includes(marker), `${file} is missing ${marker}`);
    }
  }

  for (const guide of ["docs/en/Releasing.md", "docs/zh-CN/Releasing.md"]) {
    const markdown = fs.readFileSync(path.join(root, guide), "utf8");
    for (const marker of [
      "`VERSION`",
      "checksums.txt.sigstore.json",
      "gh attestation verify",
      "cosign verify-blob",
      "cosign verify",
      `--ref ${currentTag}`,
    ]) {
      assert.ok(markdown.includes(marker), `${guide} is missing supply-chain marker ${marker}`);
    }
  }
});

test("integration and AI-first guides are complete, bilingual, and runnable", () => {
  const guideNames = [
    "Integration-Testing.md",
    "CI-Quickstart.md",
    "AI-Agent-Testing.md",
    "MCP-Reference.md",
    "Testing-Recipes.md",
    "Architecture.md",
    "Security-Model.md",
  ];
  for (const locale of ["en", "zh-CN"]) {
    const index = fs.readFileSync(path.join(root, `docs/${locale}/README.md`), "utf8");
    for (const name of guideNames) {
      const document = `docs/${locale}/${name}`;
      assert.ok(fs.existsSync(path.join(root, document)), `missing ${document}`);
      assert.ok(index.includes(name), `docs/${locale}/README.md does not link ${name}`);
    }
  }

  for (const [readme, locale] of readmeLocales) {
    const markdown = fs.readFileSync(path.join(root, readme), "utf8");
    const links = localPaths(markdown);
    const guides = ["API-Reference", "Integration-Testing", "MCP-Reference", "Security-Model",
      "CI-Quickstart", "AI-Agent-Testing", "Delivery-Waits-and-Test-Runs", "Webhook-Forwarding", "Operations"];
    const guideLocale = locale === "zh-CN" ? "zh-CN" : "en";
    assert.ok(links.has(`docs/${locale}/README.md`), `${readme} lacks its language index`);
    assert.ok(links.has(`docs/${locale}/Operations.md`), `${readme} lacks local setup instructions`);
    for (const name of guides) {
      const guide = `docs/${guideLocale}/${name}.md`;
      assert.ok(links.has(guide), `${readme} does not link ${guide}`);
    }
  }

  for (const example of [
    "examples/testing/compose.yaml",
    "examples/testing/javascript/email-test.mjs",
    "examples/testing/go/email_test.go",
    "examples/testing/python/email_test.py",
  ]) {
    assert.ok(fs.existsSync(path.join(root, example)), `missing ${example}`);
  }
  const compose = fs.readFileSync(path.join(root, "examples/testing/compose.yaml"), "utf8");
  assert.ok(compose.includes(`ghcr.io/soulteary/owlmail:${currentVersion}`));
  assert.match(compose, /127\.0\.0\.1:1025:1025/);
  assert.match(compose, /127\.0\.0\.1:1080:1080/);

  const goExample = fs.readFileSync(path.join(root, "examples/testing/go/email_test.go"), "utf8");
  assert.ok(goExample.includes('os.Getenv("OWLMAIL_RUN_INTEGRATION_TEST") != "1"'));
  for (const readme of ["examples/testing/README.md", "examples/testing/README.zh-CN.md"]) {
    const markdown = fs.readFileSync(path.join(root, readme), "utf8");
    assert.ok(markdown.includes("OWLMAIL_RUN_INTEGRATION_TEST=1 go test"));
  }

  const mcp = fs.readFileSync(path.join(root, "docs/en/MCP-Reference.md"), "utf8");
  for (const marker of [
    "list_emails",
    "search_emails",
    "get_email",
    "get_email_source",
    "list_attachments",
    "get_latest_email",
    "wait_for_email",
    "owlmail://inbox",
    "owlmail://stats",
    "owlmail://email/{id}",
    "2026-07-28",
    "2025-11-25",
    "dual-era",
  ]) {
    assert.ok(mcp.includes(marker), `MCP reference is missing ${marker}`);
  }
});

test("release verification uses the current minor image alias", () => {
  const minorAlias = currentVersion.split(".").slice(0, 2).join(".");
  for (const file of [
    "docs/en/Releasing.md", "docs/zh-CN/Releasing.md",
    ...translatedReadmes,
  ]) {
    const source = fs.readFileSync(path.join(root, file), "utf8");
    assert.ok(source.includes(`\`${minorAlias}\``), `${file} is missing the current minor image alias`);
  }
});

test("GitHub community files match repository features and supported conventions", () => {
  assert.ok(!fs.existsSync(path.join(root, ".github/ISSUE_TEMPLATE/config.zh-CN.yml")));
  assert.ok(!fs.existsSync(path.join(root, ".github/pull_request_template.zh-CN.md")));

  const issueConfig = fs.readFileSync(path.join(root, ".github/ISSUE_TEMPLATE/config.yml"), "utf8");
  assert.ok(!issueConfig.includes("/discussions"));
  assert.ok(issueConfig.includes("Question / 使用问题"));

  for (const template of ["bug_report.yml", "bug_report.zh-CN.yml"]) {
    const source = fs.readFileSync(path.join(root, `.github/ISSUE_TEMPLATE/${template}`), "utf8");
    for (const marker of [currentTag, "deployment", "component", "S3", "Webhook", "MCP"]) {
      assert.ok(source.includes(marker), `${template} is missing ${marker}`);
    }
    assert.ok(!source.includes("v1.0.0"), `${template} retains a future example version`);
    assert.ok(!source.includes("go1.24.0"), `${template} retains an obsolete Go example`);
  }

  for (const template of ["feature_request.yml", "feature_request.zh-CN.yml"]) {
    const source = fs.readFileSync(path.join(root, `.github/ISSUE_TEMPLATE/${template}`), "utf8");
    for (const marker of ["MCP / AI Agent", "Webhook", "Security", "Compatibility", "Migration"]) {
      assert.ok(source.includes(marker) || source.includes({ Security: "安全", Compatibility: "兼容性", Migration: "迁移" }[marker]),
        `${template} is missing ${marker}`);
    }
  }

  const pullRequest = fs.readFileSync(path.join(root, ".github/pull_request_template.md"), "utf8");
  for (const command of [
    "go test -race ./...",
    "go vet ./...",
    "bun build ./web/*.js --target=browser --outdir=./.bun-check",
    "bun test ./tests/web ./tests/docs",
  ]) {
    assert.ok(pullRequest.includes(command), `pull request template is missing ${command}`);
  }

  for (const security of securityFiles) {
    assert.ok(!fs.existsSync(path.join(root, security)), `${security} should not remain in the repository root`);
    const markdown = fs.readFileSync(path.join(root, ".github", security), "utf8");
    for (const translatedSecurity of securityFiles) {
      const destination = translatedSecurity === "SECURITY.md"
        ? securityPolicyURL
        : `${securityTranslationBaseURL}${translatedSecurity}`;
      assert.ok(markdown.includes(`](${destination})`), `${security} does not link ${destination}`);
    }
    const currentSeries = `${currentVersion.split(".").slice(0, 2).join(".")}.x`;
    for (const marker of new Set([currentSeries, "0.10.x", "0.9.x", "0.8.x"])) {
      assert.ok(markdown.includes(marker), `${security} is missing ${marker}`);
    }
  }

  for (const readme of translatedReadmes) {
    const markdown = fs.readFileSync(path.join(root, readme), "utf8");
    for (const translatedReadme of translatedReadmes) {
      assert.ok(markdown.includes(`](${translatedReadme})`), `${readme} does not link ${translatedReadme}`);
    }
  }

  for (const locale of ["de", "fr", "it", "ja", "ko"]) {
    const contributing = fs.readFileSync(path.join(root, `.github/CONTRIBUTING.${locale}.md`), "utf8");
    const conduct = fs.readFileSync(path.join(root, `.github/CODE_OF_CONDUCT.${locale}.md`), "utf8");
    assert.notEqual(contributing, fs.readFileSync(path.join(root, ".github/CONTRIBUTING.md"), "utf8"));
    assert.notEqual(conduct, fs.readFileSync(path.join(root, ".github/CODE_OF_CONDUCT.md"), "utf8"));
    assert.ok(contributing.includes("CONTRIBUTING.md"), `${locale} contribution summary lacks canonical link`);
    assert.ok(conduct.includes("CODE_OF_CONDUCT.md"), `${locale} conduct summary lacks canonical link`);

    const security = fs.readFileSync(path.join(root, `.github/SECURITY.${locale}.md`), "utf8");
    for (const marker of ["srcdoc", 'referrerpolicy="no-referrer"', "CSP", "CID"]) {
      assert.ok(security.includes(marker), `SECURITY.${locale}.md is missing ${marker}`);
    }
  }
});

test("release history and generated reports avoid stale documentation", () => {
  const changelog = fs.readFileSync(path.join(root, "CHANGELOG.md"), "utf8");
  assert.ok(changelog.includes("## [0.6.0] - 2026-09-01"));
  assert.ok(changelog.includes("## [0.5.0] - 2026-08-30"));
  const releaseVersions = [...changelog.matchAll(/^## \[(\d+\.\d+\.\d+(?:-[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?)\]/gm)].map(
    (match) => match[1],
  );
  assert.equal(releaseVersions[0], currentVersion, "current release is not first in CHANGELOG.md");
  for (const locale of ["en", "zh-CN"]) {
    const index = fs.readFileSync(path.join(root, "docs", locale, "README.md"), "utf8");
    const links = localPaths(index);
    for (const version of releaseVersions.filter((version) => version !== "0.4.0")) {
      const release = `docs/${locale}/Release-${version}.md`;
      assert.ok(fs.existsSync(path.join(root, release)), `missing ${release}`);
      assert.ok(links.has(path.basename(release)), `${release} is missing from the release history`);
    }
  }

  for (const locale of ["en", "zh-CN", "de", "fr", "it", "ja", "ko"]) {
    assert.ok(fs.existsSync(path.join(root, `docs/${locale}/Comparison-and-Migration.md`)));
  }
  assert.deepEqual(
    walkMarkdown(path.join(root, "docs")).filter((file) => path.basename(file).includes("Full Feature & API")),
    [],
  );

  const report = fs.readFileSync(path.join(root, ".github/goreportcard-report.md"), "utf8");
  assert.doesNotMatch(report, /\bLine \d+:/, "Go Report Card keeps stale source line numbers");
  assert.ok(report.includes("exact analyzed commit"));
  const workflow = fs.readFileSync(path.join(root, ".github/workflows/go-quality-reports.yml"), "utf8");
  assert.ok(workflow.includes("tags:"));
  assert.ok(workflow.includes("workflow_dispatch:"));
  assert.ok(!workflow.includes("branches:"));
  assert.ok(workflow.includes('report: "true"'));
  assert.ok(workflow.includes('commit: "false"'));
  assert.ok(workflow.includes('version: "v1.1.3"'));
  assert.ok(workflow.includes("needs.reports.outputs.source_sha"));
  assert.doesNotMatch(workflow, /git commit[^\n]*\[skip ci\]/);
  assert.ok(workflow.includes('git commit -m "chore: update Go quality reports"'));

  const ciWorkflow = fs.readFileSync(path.join(root, ".github/workflows/ci.yml"), "utf8");
  const pushTrigger = ciWorkflow.slice(ciWorkflow.indexOf("  push:"), ciWorkflow.indexOf("  pull_request:"));
  const pullRequestTrigger = ciWorkflow.slice(ciWorkflow.indexOf("  pull_request:"), ciWorkflow.indexOf("\nconcurrency:"));
  assert.ok(pushTrigger.includes("paths-ignore:"));
  assert.ok(pushTrigger.includes("'.github/goreportcard.svg'"));
  assert.ok(!pullRequestTrigger.includes("paths-ignore:"));
});

test(`${currentVersion} examples are pinned, private by default, persistent, and bounded`, () => {
  for (const readme of translatedReadmes) {
    const markdown = fs.readFileSync(path.join(root, readme), "utf8");
    const commands = shellCommands(markdown);
    // Optional tool configuration belongs in the linked MCP guide. The
    // copyable commands and configuration snippets here target normal builds.
    for (const { body } of fencedBlocks(markdown)) {
      assert.doesNotMatch(body, /\bmcp-extra-tools\b|\bOWLMAIL_MCP_EXTRA_TOOLS\b/,
        `${readme} enables optional MCP tools in an example`);
      assert.doesNotMatch(body, /\b(?:mode|OWLMAIL_MODE)[\s:=]+["']?multiuser\b/,
        `${readme} tries to launch the gated multiuser mode`);
    }
    const clones = commands.filter((command) => command.startsWith("git clone "));
    assert.ok(clones.length > 0, `${readme} has no source clone command`);
    for (const clone of clones) {
      const branch = clone.match(/(?:^|\s)--branch\s+(\S+)/)?.[1];
      assert.ok(branch === currentTag || branch === "main",
        `${readme} does not identify the source version`);
      assert.match(clone, /(?:^|\s)--depth\s+1(?:\s|$)/, `${readme} does not use a shallow clone`);
    }

    const installs = commands.filter((command) => command.startsWith("go install "));
    assert.deepEqual(
      installs,
      [`go install github.com/soulteary/owlmail/cmd/owlmail@${currentTag}`],
      `${readme} must contain exactly one release-pinned Go install`,
    );

    const dockerRuns = commands.filter((command) => command.startsWith("docker run "));
    assert.ok(dockerRuns.length > 0, `${readme} has no Docker run examples`);
    assert.ok(dockerRuns.some((command) => command.endsWith(`ghcr.io/soulteary/owlmail:${currentVersion}`)),
      `${readme} has no release-pinned Docker quick start`);
    const ports = new Set();
    const volumes = new Set();
    for (const [index, command] of dockerRuns.entries()) {
      assertPrivateDockerPorts(command, `${readme} docker run #${index + 1}`);
      const volume = command.match(/(?:^|\s)-v\s+([^\s:]+):\/app\/mail(?:\s|$)/)?.[1];
      assert.ok(volume, `${readme} docker run #${index + 1} omits mailbox persistence`);
      assert.ok(!volumes.has(volume), `${readme} examples share a writable mailbox volume`);
      volumes.add(volume);
      for (const match of command.matchAll(/(?:^|\s)-p\s+127\.0\.0\.1:(\d+):\d+/g)) {
        assert.ok(!ports.has(match[1]), `${readme} examples collide on host port ${match[1]}`);
        ports.add(match[1]);
      }
    }
  }

  for (const locale of ["en", "zh-CN"]) {
    const release = fs.readFileSync(path.join(root, `docs/${locale}/${currentReleaseNote}`), "utf8");
    const releaseCommands = shellCommands(release);
    const downloads = releaseCommands
      .filter((command) => command.startsWith("curl "))
      .map((command) => command.match(/\/([^/\s]+)$/)?.[1]);
    assert.deepEqual(downloads, [
      "owlmail-linux-amd64",
      "checksums.txt",
      "checksums.txt.sigstore.json",
      "owlmail-licenses.tar.gz",
    ]);
    const checksum = releaseCommands.find((command) => command.includes("sha256sum -c -"));
    assert.match(checksum || "", /grep ' owlmail-linux-amd64\$' checksums\.txt \| sha256sum -c -/);
    const licenseChecksum = releaseCommands.find((command) =>
      command.includes("owlmail-licenses.tar.gz") && command.includes("sha256sum -c -"));
    assert.match(licenseChecksum || "", /grep ' owlmail-licenses\.tar\.gz\$' checksums\.txt \| sha256sum -c -/);
    assert.ok(releaseCommands.includes("tar -xzf owlmail-licenses.tar.gz"));
    assert.ok(releaseCommands.includes("chmod +x owlmail-linux-amd64"));
    assert.ok(releaseCommands.includes("./owlmail-linux-amd64"));

    const operations = fs.readFileSync(path.join(root, `docs/${locale}/Operations.md`), "utf8");
    for (const [index, command] of shellCommands(operations).filter((item) => item.startsWith("docker run ")).entries()) {
      assertPrivateDockerPorts(command, `docs/${locale}/Operations.md docker run #${index + 1}`);
    }

    const ci = fs.readFileSync(path.join(root, `docs/${locale}/CI-Quickstart.md`), "utf8");
    const workflow = fencedBlocks(ci, ["yaml", "yml"])[0]?.body || "";
    const actionRefs = [...workflow.matchAll(/uses:\s+actions\/(checkout|setup-go|upload-artifact)@(\S+)/g)];
    assert.deepEqual(actionRefs.map((match) => match[1]).sort(), ["checkout", "setup-go", "upload-artifact"]);
    for (const [, action, ref] of actionRefs) {
      assert.match(ref, /^[0-9a-f]{40}$/, `actions/${action} is not pinned to a full commit SHA`);
    }
    assert.match(workflow, /for attempt in \$\(seq 1 30\); do/);
    assert.match(workflow, /curl .*--connect-timeout 2 --max-time 3/);
    assert.match(workflow, /OWLMAIL_RUN_INTEGRATION_TEST=1 go test \.\/examples\/testing\/go -v/);
    assert.doesNotMatch(workflow, /\.\/scripts\/test-integration/);

    const ai = fs.readFileSync(path.join(root, `docs/${locale}/AI-Agent-Testing.md`), "utf8");
    assert.ok(ai.includes("get_latest_email"));
  }

  const javascript = fs.readFileSync(path.join(root, "examples/testing/javascript/email-test.mjs"), "utf8");
  assert.ok(javascript.includes("socket.setTimeout"));
  const javascriptAPI = fs.readFileSync(path.join(root, "examples/testing/javascript/api.mjs"), "utf8");
  assert.ok(javascriptAPI.includes("AbortController"));
  const goExample = fs.readFileSync(path.join(root, "examples/testing/go/email_test.go"), "utf8");
  assert.ok(goExample.includes("net.Dialer{Timeout:"));
  assert.ok(goExample.includes("SetDeadline"));
});

test("browser and documentation tests use the pinned Bun runner", () => {
  const legacyRunner = `node:${"test"}`;
  for (const testFile of [
    "tests/web/app.test.js",
    "tests/web/webhooks.test.js",
    "tests/docs/markdown.test.js",
  ]) {
    const source = fs.readFileSync(path.join(root, testFile), "utf8");
    assert.ok(source.includes('require("bun:test")') || source.includes("require('bun:test')"), `${testFile} does not use bun:test`);
    assert.ok(
      !source.includes(`require("${legacyRunner}")`) && !source.includes(`require('${legacyRunner}')`),
      `${testFile} still uses ${legacyRunner}`,
    );
  }

  assert.equal(fs.readFileSync(path.join(root, ".bun-version"), "utf8").trim(), "1.4.5");
});
