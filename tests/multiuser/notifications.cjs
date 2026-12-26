// Appended to browser.cjs. Only the runner can supply the worker digests.
// The browser knows no SMTP, database or service credentials.
const {createHash} = require("node:crypto");
const {inflateRawSync} = require("node:zlib");
const digest = bytes => createHash("sha256").update(bytes).digest("hex");
const pathFor = id => "emails/" + encodeURIComponent(id);

async function request(ctx, path, method = "GET", body, expected = 200) {
  const result = await ctx.page.evaluate(async (url, verb, data) => {
    const response = await fetch(url, {
      cache: "no-store", redirect: "error", method: verb,
      headers: data ? {"Content-Type": "application/json"} : {},
      body: data ? JSON.stringify(data) : undefined,
      signal: AbortSignal.timeout(12000),
    });
    return {code: response.status, identity: response.headers.get("X-OwlMail-Identity"),
      bytes: Array.from(new Uint8Array(await response.arrayBuffer()))};
  }, "/" + ctx.policy + "-stargate/api/v1/" + path, method, body);
  assert.equal(result.identity, subjects.get(ctx.user));
  assert.equal(result.code, expected);
  return Buffer.from(result.bytes);
}

// The Go exporter writes small, deflated .eml entries without a ZIP comment.
// Match both the full member set and the bytes returned by each personal raw URL.
function checkArchive(zip, originals) {
  const end = zip.length - 22;
  assert.equal(zip.readUInt32LE(end), 0x06054b50);
  assert.equal(zip.readUInt16LE(end + 10), originals.size);
  let at = zip.readUInt32LE(end + 16);
  while (at < end) {
    assert.equal(zip.readUInt32LE(at), 0x02014b50);
    assert.equal(zip.readUInt16LE(at + 10), 8);
    const length = zip.readUInt16LE(at + 28);
    const name = zip.toString("utf8", at + 46, at + 46 + length);
    const local = zip.readUInt32LE(at + 42);
    assert.equal(zip.readUInt32LE(local), 0x04034b50);
    const start = local + 30 + zip.readUInt16LE(local + 26) + zip.readUInt16LE(local + 28);
    const eml = inflateRawSync(zip.subarray(start, start + zip.readUInt32LE(at + 20)), {maxOutputLength: 1048576});
    assert.deepEqual(eml, originals.get(name));
    assert.ok(originals.delete(name));
    at += 46 + length + zip.readUInt16LE(at + 30) + zip.readUInt16LE(at + 32);
  }
  assert.equal(at, end);
  assert.equal(originals.size, 0);
}

async function listing(ctx, count, read = 0) {
  const {page, user, policy} = ctx;
  const stats = await get(page, user, policy, "emails/stats");
  assert.deepEqual([stats.total, stats.read, stats.unread], [count, read, count - read]);
  const result = await get(page, user, policy, "emails");
  assert.equal(result.total, count);
  assert.equal(new Set(result.emails.map(e => e.id)).size, count);
  return result.emails;
}

async function inspect(ctx, reports) {
  const {user, policy, page} = ctx;
  const expected = new Map();
  const who = user.toUpperCase();
  for (const period of policy === "explicit" ? ["post"] : ["pre", "post"]) {
    const batch = period + "-" + policy;
    for (const group of [who, "AB"]) {
      const receipt = reports[batch][group][who];
      assert.equal(receipt.label, "U2-" + batch + "-" + group);
      expected.set(receipt.label, receipt);
    }
  }
  const messages = await listing(ctx, expected.size + 1);
  ctx.ids = messages.map(m => m.id).sort();
  const originals = new Map();
  for (const {id} of messages) {
    const path = pathFor(id);
    const msg = await get(page, user, policy, path);
    assert.equal(msg.id, id);
    assert.equal(msg.read, false);
    assert.deepEqual(msg.envelope.to, [user + "@example.test"]);
    const raw = await request(ctx, path + "/raw");
    const headers = raw.toString("utf8").split(/\r?\n\r?\n/, 1)[0];
    assert.ok(headers.includes("Subject:"));
    assert.deepEqual(await request(ctx, path + "/source"), raw);
    originals.set(id + ".eml", raw);
    const html = (await request(ctx, path + "/html")).toString();
    assert.equal(html, msg.html);
    if (msg.run_id === "u2-same") {
      assert.equal(msg.subject, "U2-control-shared");
      assert.ok(headers.includes("X-OwlMail-Run-ID: u2-same"));
      assert.ok(html.includes("Two recipients, one run"));
      ctx.run = id;
      continue;
    }
    const label = msg.subject.match(/U2-(?:pre|post)-(?:verified|explicit)-(?:AB|A|B)$/)?.[0];
    const receipt = expected.get(label);
    assert.ok(receipt && msg.text.includes(label));
    assert.equal(msg.attachments.length, 1);
    const file = msg.attachments[0];
    assert.equal(file.fileName, receipt.attachment);
    const suffix = "/attachments/" + encodeURIComponent(file.generatedFileName);
    const bytes = await request(ctx, path + suffix);
    assert.ok(bytes.includes(label));
    assert.equal(digest(bytes), receipt.sha256);
    assert.ok(raw.includes(bytes.toString("base64")));
    const recipients = headers.split(/\r?\n/).filter(line => /^(To|Cc):/i.test(line)).join(" ");
    assert.ok(recipients.includes(user + "@example.test"));
    assert.ok(!recipients.includes((user === "a" ? "b" : "a") + "@example.test"));
    const check = JSON.parse(await request(ctx, path + "/check", "POST", {
      subject_contains: [label], text_contains: [label], attachment_count: 1,
    }));
    assert.ok(check.passed);
    if (label === "U2-post-" + policy + "-AB") {
      ctx.shared = id;
      ctx.suffix = suffix;
      ctx.original = raw;
      ctx.attachment = bytes;
    }
    expected.delete(label);
  }
  assert.ok(ctx.run && ctx.shared && expected.size === 0);
  checkArchive(await request(ctx, "emails/export"), originals);
  const result = JSON.parse(await request(ctx, "emails/wait", "POST",
    {after: ctx.cursor, run_id: "u2-same", timeout_seconds: 2}));
  assert.equal(result.timed_out, false);
  assert.deepEqual(result.emails.map(e => e.id), [ctx.run]);
}

async function isolation(ctx, other) {
  assert.ok(ctx.ids.every(id => !other.ids.includes(id)));
  const wait = {after: other.cursor, run_id: "u2-same", timeout_seconds: 1};
  await request(ctx, "emails/wait", "POST", wait, 400);
  const result = JSON.parse(await request(ctx, "emails/wait", "POST",
    {...wait, after: ctx.cursor, recipient: other.user + "@example.test"}));
  assert.ok(result.timed_out && result.emails.length === 0);
  async function denied(id) {
    const path = pathFor(id);
    const batch = {ids: [ctx.shared, id]};
    const errors = [];
    for (const suffix of ["", "/raw", "/source", "/html", other.suffix]) {
      errors.push(await request(ctx, path + suffix, "GET", undefined, 404));
    }
    errors.push(await request(ctx, "emails/export?ids=" + batch.ids.join(","), "GET", undefined, 404));
    errors.push(await request(ctx, "emails/batch/read", "PATCH", batch, 404));
    errors.push(await request(ctx, "emails/batch", "DELETE", batch, 404));
    errors.push(await request(ctx, path + "/check", "POST", {}, 404));
    errors.push(await request(ctx, path + "/read", "PATCH", undefined, 404));
    errors.push(await request(ctx, path, "DELETE", undefined, 404));
    return errors;
  }
  assert.deepEqual(await denied(other.shared), await denied("absent-u2"));
  for (const owner of [ctx, other]) {
    const current = await listing(owner, owner.ids.length);
    assert.deepEqual(current.map(e => e.id).sort(), owner.ids);
  }
}

async function matrix() {
  const pairs = [];
  const pages = [await login("a"), await login("b")];
  for (const policy of policies) {
    const pair = [];
    for (const [i, user] of ["a", "b"].entries()) {
      const page = pages[i];
      const state = await get(page, user, policy, "me/mailbox");
      assert.equal(state.delivery_state, "bound");
      assert.equal(state.history_state, policy === "verified" ? "none" : "retained");
      const ctx = {page, user, policy};
      await listing(ctx, policy === "verified" ? 2 : 0);
      ctx.cursor = (await get(page, user, policy, "emails/cursor")).cursor;
      assert.ok(ctx.cursor);
      pair.push(ctx);
    }
    pairs.push(pair);
  }
  const line = new Promise(resolve => input.once("line", resolve));
  console.log("post");
  const reports = JSON.parse(await line);
  for (const [a, b] of pairs) {
    await inspect(a, reports);
    await inspect(b, reports);
    await isolation(a, b);
    await isolation(b, a);
    const marked = JSON.parse(await request(a, "emails/batch/read", "PATCH", {ids: [a.shared, a.shared]}));
    assert.equal(marked.success, 1);
    await request(a, pathFor(a.shared) + "/read", "PATCH");
    await listing(a, a.ids.length, 1);
    assert.equal((await get(a.page, "a", a.policy, pathFor(a.shared))).read, true);
    await listing(b, b.ids.length);
    await request(a, pathFor(a.shared), "DELETE");
    await request(a, pathFor(a.shared), "GET", undefined, 404);
    const result = JSON.parse(await request(a, "test-runs/u2-same/emails", "DELETE"));
    assert.deepEqual(result.deleted, [a.run]);
    assert.deepEqual(result.failed, []);
    assert.equal(result.more_possible, false);
    const remaining = await listing(a, a.ids.length - 2);
    assert.deepEqual(remaining.map(e => e.id).sort(), a.ids.filter(id => id !== a.shared && id !== a.run));
    const intact = await listing(b, b.ids.length);
    assert.deepEqual(intact.map(e => e.id).sort(), b.ids);
    assert.deepEqual(await request(b, pathFor(b.shared) + "/raw"), b.original);
    assert.deepEqual(await request(b, pathFor(b.shared) + b.suffix), b.attachment);
    assert.equal((await get(b.page, "b", b.policy, pathFor(b.shared))).read, false);
  }
  await advance("finish");
}

runMatrix(matrix);
