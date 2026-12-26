import { randomUUID } from "node:crypto";
import { normalizeAPIBase, requestJSON } from "./api.mjs";
import { sendMessage } from "./email-test.mjs";

const base = normalizeAPIBase(process.env.TEST_MAIL_API || "http://127.0.0.1:1080") + "/api/v1";
const subject = "Verify your account";
const batch = randomUUID();
const recipient = `signup+${batch}@example.test`;
const runA = `${batch}-a`;
const runB = `${batch}-b`;

class RunCheckError extends Error {}

async function api(method, path, data) {
  const { response, body } = await requestJSON(base, path, {
    method,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(data),
    redirect: "error",
  }, { timeoutMs: 15_000 });
  if (response.status !== 200) throw new RunCheckError(`Unexpected HTTP status ${response.status}`);
  return body;
}

function wait(after, runID, count = 1, timeoutSeconds = 10) {
  return api("POST", "/emails/wait", {
    after, recipient, run_id: runID, count, timeout_seconds: timeoutSeconds,
  });
}

async function check(id, marker) {
  const report = await api("POST", `/emails/${encodeURIComponent(id)}/check`, {
    subject_contains: [subject],
    text_contains: [marker],
    attachment_count: 0,
  });
  return report.passed;
}

async function cleanup(runID, id) {
  const result = await api("DELETE", `/test-runs/${runID}/emails`);
  if (result.run_id !== runID || result.failed.length !== 0 || result.more_possible !== false ||
      result.deleted.length !== 1 || result.deleted[0] !== id) {
    throw new RunCheckError("Run cleanup was incomplete or removed unexpected mail");
  }
}

async function main() {
  // Capture once before either delivery. Both messages can arrive before wait.
  const { cursor } = await api("GET", "/emails/cursor");
  const runs = [[runA, "sample-a"], [runB, "sample-b"]];
  for (const [runID, token] of runs) {
    await sendMessage({ recipient, subject, token, runID });
  }
  const ids = new Map();
  for (const [runID, marker] of runs) {
    const result = await wait(cursor, runID);
    if (result.timed_out !== false || result.emails.length !== 1) {
      throw new RunCheckError("Expected one delivery before the deadline");
    }
    const [email] = result.emails;
    if (email.run_id !== runID || !email.id) throw new RunCheckError("Wrong run or missing ID");
    ids.set(runID, email.id);
    if (await check(email.id, marker) !== true) throw new RunCheckError("Content check failed");
  }

  // Both negative controls return HTTP 200, even the partial timeout.
  const partial = await wait(cursor, runA, 2, 1);
  if (partial.timed_out !== true || partial.emails.length !== 1 || partial.emails[0].id !== ids.get(runA)) {
    throw new RunCheckError("Expected a timeout with only the first run's message");
  }
  if (await check(ids.get(runA), "sample-b") !== false) {
    throw new RunCheckError("The wrong content unexpectedly passed");
  }

  await cleanup(runA, ids.get(runA));
  if (await check(ids.get(runB), "sample-b") !== true) {
    throw new RunCheckError("Cleaning the first run affected the second");
  }
  await cleanup(runB, ids.get(runB));
  console.log("PASS JavaScript: scoped waits, partial timeout, checks and cleanup");
}

try {
  await main();
} catch (error) {
  // Never print the response, SMTP transcript or message body in CI.
  console.error(error instanceof RunCheckError ? error.message : `Run check failed (${error.name})`);
  process.exitCode = 1;
}
