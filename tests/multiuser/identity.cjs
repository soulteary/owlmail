// Appended to browser.cjs by the isolated test runner.
const ids = new Map();
async function check(page, user, policy, labels, state, history, evidence = "stargate") {
  const status = await get(page, user, policy, "me/mailbox", evidence);
  assert.equal(status.delivery_state, state);
  if (history) assert.equal(status.history_state, history);
  const result = await get(page, user, policy, "emails", evidence);
  assert.equal(result.total, labels.length);
  assert.deepEqual(result.emails.map(item => item.subject).sort(), [...labels].sort());
  for (const item of result.emails) {
    assert.ok(item.id);
    const key = policy + "/" + item.subject;
    if (ids.has(key)) assert.equal(ids.get(key), item.id);
    else {
      assert.ok(!Array.from(ids.values()).includes(item.id));
      ids.set(key, item.id);
    }
  }
}

async function matrix() {
  const first = Date.now();
  const a = await login("a"), b = await login("b");
  const original = (p, u) => p === "verified" ? ["past-" + u] : [];
  const owned = (p, u) => [...original(p, u), "future-" + u];
  for (const p of policies) {
    await get(a, "a", p, "emails", "missing", 401);
    await check(a, "a", p, [], "verification_required", "none", "subject");
    await check(a, "a", p, original(p, "a"), "bound", p === "verified" ? "complete" : "retained");
    await check(b, "b", p, original(p, "b"), "bound", p === "verified" ? "none" : "retained");
  }
  for (const phase of ["future", "restart"]) {
    await advance(phase);
    for (const p of policies) {
      await check(a, "a", p, owned(p, "a"), "bound");
      await check(b, "b", p, owned(p, "b"), "bound");
      await check(a, "a", p, owned(p, "a"), "verification_required", "none", "subject");
      await get(b, "b", p, "emails/" + ids.get(p + "/future-a"), "stargate", 404);
    }
  }
  await advance("block");
  for (const p of policies) {
    await check(a, "a", p, owned(p, "a"), "conflict");
    await check(b, "b", p, owned(p, "b"), "conflict");
  }
  await advance("rotate");
  // Wait for Warden reload and Stargate directory refresh on the existing logins.
  const deadline = Date.now() + 110000;
  for (const [page, user] of [[a, "a"], [b, "b"]]) {
    // These users have email only. Once the directory no longer resolves
    // the original contact to the original subject, Stargate requires login.
    for (;;) {
      const state = await page.evaluate(async () => {
        const response = await fetch("/explicit-stargate/api/v1/me/mailbox", {cache: "no-store", redirect: "manual"});
        return [response.status, response.headers.get("X-OwlMail-Identity")];
      });
      if (state[0] === 401) {
        assert.equal(state[1], null);
        break;
      }
      assert.equal(state[0], 200);
      assert.equal(state[1], subjects.get(user));
      assert.ok(Date.now() < deadline);
      await wait(2000);
    }
    await page.browserContext().close();
  }
  // Respect the delivery cooldown on the address reused by B.
  await wait(Math.max(0, first + 70000 - Date.now()));
  const nextA = await login("new"), nextB = await login("a");
  const changed = p => p === "verified" ? [...owned(p, "a"), "past-new"] : owned(p, "a");
  for (const p of policies) {
    await check(nextA, "a", p, changed(p), "bound", p === "verified" ? "complete" : "retained");
    await check(nextB, "b", p, owned(p, "b"), "conflict");
  }
  for (const phase of ["reassign", "reopen"]) {
    await advance(phase);
    for (const p of policies) {
      await check(nextA, "a", p, [...changed(p), "future-new"], "bound");
      await check(nextB, "b", p, [...owned(p, "b"), "reassigned"], "bound");
      await get(nextB, "b", p, "emails/" + ids.get(p + "/future-a"), "stargate", 404);
      await get(nextA, "a", p, "emails/" + ids.get(p + "/reassigned"), "stargate", 404);
    }
  }
  await advance("finish");
}

runMatrix(matrix);
