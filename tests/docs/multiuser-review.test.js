const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { test } = require("bun:test");

const read = file => fs.readFileSync(path.resolve(__dirname, "../..", file), "utf8");
const review = JSON.parse(read("tests/multiuser/review.json"));

test("both review guides identify the same gated and candidate builds", () => {
  const docs = ["en", "zh-CN"].map(lang => read(`docs/${lang}/Multiuser-Candidate.md`));
  const commits = new Set();
  for (const round of [review.initial, review.updated]) {
    for (const artifact of [round.gated, round.candidate]) {
      assert.match(artifact.commit, /^[0-9a-f]{40}$/);
      assert.match(artifact.tree, /^[0-9a-f]{40}$/);
      commits.add(artifact.commit);
      for (const doc of docs) assert.ok(doc.includes(artifact.commit));
      for (const digest of [artifact.linux_arm64_sha256, artifact.darwin_arm64_sha256,
        artifact.linux_arm64_image.binary_sha256]) assert.match(digest, /^[0-9a-f]{64}$/);
      assert.match(artifact.linux_arm64_image.id, /^sha256:[0-9a-f]{64}$/);
    }
    assert.notEqual(round.gated.linux_arm64_image.id, round.candidate.linux_arm64_image.id);
    assert.notEqual(round.gated.linux_arm64_image.binary_sha256, round.candidate.linux_arm64_image.binary_sha256);
  }
  assert.equal(commits.size, 4);
  // The second round packaged the exact previously verified Linux files.
  for (const artifact of [review.updated.gated, review.updated.candidate]) {
    assert.equal(artifact.linux_arm64_sha256, artifact.linux_arm64_image.binary_sha256);
  }
});

test("personal API review counts cover the documented contract", () => {
  const { paths } = JSON.parse(read("openapi/multiuser.json"));
  const methods = new Set(["get", "put", "post", "delete", "options", "head", "patch", "trace"]);
  const operations = Object.values(paths).flatMap(entry => Object.keys(entry).filter(k => methods.has(k)));
  assert.equal(review.checks.startup.supported_paths, Object.keys(paths).length);
  assert.equal(review.checks.startup.operations, operations.length);
});
