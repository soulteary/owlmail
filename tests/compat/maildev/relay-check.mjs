#!/usr/bin/env node
// Offline verification for OwlMail 0.17.1 check-relay-rules. Node 22.16.0.
// Install the release's tests/compat/maildev lockfile with npm ci --ignore-scripts
// in an isolated directory. Pass the OwlMail executable and that node_modules
// directory. Optionally include the OwlMail source directory to check both guides.
// node relay-check.mjs ./owlmail ./node_modules ./source > relay-check.json
// The fixtures are synthetic. No listener, DNS lookup or outbound delivery is used.

import assert from "node:assert/strict"
import { createHash } from "node:crypto"
import { spawnSync } from "node:child_process"
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs"
import { createRequire } from "node:module"
import { tmpdir } from "node:os"
import { dirname, join, resolve } from "node:path"
import { Readable } from "node:stream"
import { fileURLToPath, pathToFileURL } from "node:url"

if (process.argv.length !== 4 && process.argv.length !== 5) {
  console.error("Usage: node relay-check.mjs OWLMAIL NODE_MODULES [OWLMAIL_SOURCE]")
  process.exit(2)
}
const binary = resolve(process.argv[2])
const modules = resolve(process.argv[3])
const src = process.argv[4] && resolve(process.argv[4])
const fileHash = path => createHash("sha256").update(readFileSync(path)).digest("hex")
const version = path => JSON.parse(readFileSync(join(path, "package.json"), "utf8")).version
const smtp = join(modules, "@maildev", "smtp")
const entry = join(smtp, "dist", "relay.js")
const matcher = createRequire(entry).resolve("wildstring")
assert.equal(version(join(modules, "maildev")), "3.0.1")
assert.equal(version(smtp), "3.0.1")
assert.equal(version(dirname(matcher)), "1.0.9")
assert.equal(fileHash(entry), "a051513bad042e477774d1902e671f69d196e5d35bb1fae6608bc6f6b119547d")
assert.equal(fileHash(matcher), "e2617deb8a9c7ce25f947c524dd51ba937ce9b9f07380145cf9de373cefd3a04")
const { RelayClient } = await import(pathToFileURL(entry).href)

// Keep the package's envelope extraction, fixed-address handling and complete
// rule evaluation. Substitute the transport alone to capture the final list.
class LocalRelay extends RelayClient {
  async connect() {}
  async send(_sender, recipients) { this.targets = [...recipients] }
}
const recipients = [
  "qa@example.test", "other@example.test", "QA@example.test", "other@ok.test",
  "a@b.c", "a+a@a.c", "a@aba.test", "ababab@aa.aaa", "a@localhost",
  "xy+tag@example.test", "aa@EXAMPLE.Test",
]
// Reviewed OwlMail exclusions, one-based sample indices for original recipients.
// For a fixed override OwlMail routes straight to that target on all samples.
const cases = [
  [[{allow:"*"},{deny:"*@example.test"}], []],
  [[{allow:"qa@example.test"}], [2,4,5,6,7,8,9,10,11]],
  [[{deny:"*"},{allow:"qa@example.test"}], [2,4,5,6,7,8,9,10,11]],
  [[{deny:"QA@example.test"}], [1,3]],
  [[{deny:"q*@example.test"}], [1,3]],
  [[{deny:"qa*qa@example.test"}], [1,3]],
  [[{deny:"*_x"}], []],
  [[{deny:"*Test"}], [1,2,3,4,7,10,11]],
  [[{deny:"qa@*"}], [1,3]],
  [[{deny:"a@*a.aaa"}], []],
  [[{deny:"ab*ab"}], []],
  [[{deny:"*a"}], [8]],
  [[{deny:"a*@localhost"}], [9]],
  [[], []],
]
const profiles = [
  ["envelope", null], ["override_1", recipients[0]], ["override_2", recipients[3]],
]
const summary = {
  scope: "synthetic_offline_decisions",
  node: process.version, platform: process.platform, architecture: process.arch,
  owlmail_binary_sha256: fileHash(binary), script_sha256: fileHash(fileURLToPath(import.meta.url)),
  maildev_smtp_version: version(smtp), maildev_relay_sha256: fileHash(entry),
  wildstring_version: version(dirname(matcher)), wildstring_sha256: fileHash(matcher),
  rule_sets: cases.length, samples_per_set: recipients.length, profiles: profiles.length,
  compared: 0, same: 0, newly_allowed: 0, newly_blocked: 0,
  observations: [], invalid_inputs_rejected: 0, guide_examples: [],
}
const work = mkdtempSync(join(tmpdir(), "owlmail-relay-"))
const write = (name, contents) => writeFileSync(join(work,name), contents, {mode:0o600})

function check(args, code) {
  const proc = spawnSync(binary, ["check-relay-rules", ...args], {
    cwd: work, encoding: "utf8", timeout: 15000,
    env: {HOME:work, TMPDIR:work, PATH:process.env.PATH},
  })
  if (proc.error) throw proc.error
  assert.equal(proc.status, code)
  assert.ok(!proc.stderr.includes("@") && !proc.stdout.includes("@"))
  if (code === 2 || args.includes("-help")) {
    assert.equal(proc.stdout, "")
    assert.ok(proc.stderr.length > 0)
    return
  }
  const data = JSON.parse(proc.stdout)
  assert.equal(data.maildev_version, "3.0.1")
  assert.equal(data.scope, "sampled_auto_relay")
  assert.equal(data.rules_sha256, fileHash(join(work, args[1])))
  const flag = args.indexOf("-owlmail-rules")
  assert.equal(data.owlmail_rules_sha256, fileHash(join(work, flag >= 0 ? args[flag+1] : args[1])))
  return data
}

async function runSet(index, rules, excluded, profile, override) {
  write("source.json", JSON.stringify(rules))
  const client = new LocalRelay({}, false)
  client.setAutoRelay({enabled:true, defaultRecipient:override, rules})
  const expected = []
  for (const [i, recipient] of recipients.entries()) {
    client.targets = []
    const stream = Readable.from([])
    const result = await client.relay({envelope:{to:[recipient]}}, stream, true)
    assert.ok(stream.destroyed)
    assert.ok(!result.error)
    assert.deepEqual(client.targets, result.success ? [override || recipient] : [])
    const maildev = result.success ? "allow" : "deny"
    const owlmail = !override && excluded.includes(i+1) ? "deny" : "allow"
    const change = maildev === owlmail ? "same" : owlmail === "allow" ? "newly_allowed" : "newly_blocked"
    expected.push({sample:i+1, maildev, owlmail, change})
    summary[change]++
    summary.compared++
  }
  const args = ["-auto-relay-rules","source.json", ...recipients.flatMap(r=>["-recipient",r])]
  if (override) args.push("-auto-relay-addr", override)
  const allowed = expected.filter(x=>x.change==="newly_allowed").length
  const blocked = expected.filter(x=>x.change==="newly_blocked").length
  const exit = allowed + blocked ? 1 : 0
  const got = check(args, exit)
  assert.equal(got.rule_count, rules.length)
  assert.equal(got.owlmail_rule_count, rules.length)
  assert.equal(got.override, !!override)
  assert.equal(got.newly_allowed, allowed)
  assert.equal(got.newly_blocked, blocked)
  assert.deepEqual(got.results, expected)
  summary.observations.push({rule_set:index+1,profile,exit,
    newly_allowed:allowed,newly_blocked:blocked})
}

function rejectInvalidInputs() {
  const base = ["-auto-relay-rules","source.json","-recipient",recipients[0]]
  for (const bad of [
    "null","{}","[null]","[] []","[{}]","[", '[{"allow":"*","deny":"*"}]',
    '[{"deny":"x","deny":"*"}]', '[{"ALLOW":"*"}]', '[{"deny":null}]', '[{"deny":"*","extra":true}]',
    '[{"deny":"**"}]', '[{"allow":"*@*"}]', '[{"deny":" "}]', '[{"deny":"非ASCII"}]',
  ]) {
    write("source.json", bad)
    check(base,2)
    summary.invalid_inputs_rejected++
  }
  write("source.json","[]")
  write("unsupported.json",'[{"deny":"*@*"}]')
  for (const args of [
    [...base, "-owlmail-rules", "unsupported.json"], [...base, "-auto-relay-addr", "invalid"],
    [...base, "-auto-relay-rules", "source.json"], [...base, "-recipient", "*@example.test"],
    ["-auto-relay-rules","source.json"], ["-recipient",recipients[0]],
  ]) {
    check(args,2)
    summary.invalid_inputs_rejected++
  }
}

// Only replay the two explicitly reviewed examples. No Markdown is executed.
function guideSamples(language) {
  const guide = join(src, "docs", language, "Relay-Rule-Migration.md")
  const content = readFileSync(guide,"utf8")
  const blocks = [...content.matchAll(/```sh\n([\s\S]*?)\n```/g)].map(m=>m[1].replace(/ \\\n +/g," "))
  const original = '[{"allow":"*"},{"deny":"*@example.test"}]'
  const revised = '[{"deny":"*@example.test"}]'
  const args = ["-auto-relay-rules","maildev.json"]
  const samples = ["-recipient",recipients[0],"-recipient","control@ok.test"]
  assert.deepEqual(blocks, [
    "printf '%s\\n' '"+original+"' > maildev.json\nowlmail check-relay-rules "+[...args,...samples].join(" "),
    "printf '%s\\n' '"+revised+"' > owlmail.json\nowlmail check-relay-rules "+[...args,"-owlmail-rules","owlmail.json",...samples].join(" "),
  ])
  write("maildev.json", original+"\n")
  assert.deepEqual(check([...args,...samples],1).results.map(x=>x.change),["newly_allowed","same"])
  write("owlmail.json", revised+"\n")
  const target = check([...args,"-owlmail-rules","owlmail.json",...samples],0)
  assert.deepEqual(target.results.map(x=>x.owlmail),["deny","allow"])
  assert.deepEqual(target.results.map(x=>x.change),["same","same"])
  summary.guide_examples.push({language, guide_sha256:fileHash(guide), original_exit:1, revised_exit:0})
}

try {
  check(["-help"],0)
  for (const [i,[rules, excluded]] of cases.entries()) {
    for (const [profile, override] of profiles) {
      await runSet(i,rules,excluded,profile,override)
    }
  }
  assert.equal(summary.compared,462)
  assert.equal(summary.compared, summary.same+summary.newly_allowed+summary.newly_blocked)
  rejectInvalidInputs()
  if (src) for (const language of ["en","zh-CN"]) guideSamples(language)
  assert.equal(fileHash(binary),summary.owlmail_binary_sha256)
  const output = JSON.stringify(summary,null,2)
  assert.ok(!output.includes("@"))
  console.log(output)
} finally {
  rmSync(work,{recursive:true,force:true})
}
