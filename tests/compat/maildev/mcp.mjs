// One child per disposable mailbox. Use only the SDK installed by the suite lock.
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { join } from "node:path";
import { pathToFileURL } from "node:url";

const [, , product, profile, port, owlmail, modules] = process.argv;
const sdk = (file) => import(pathToFileURL(join(modules, "@modelcontextprotocol/sdk/dist/esm/client", file)));
const { Client } = await sdk("index.js");
const { StreamableHTTPClientTransport } = await sdk("streamableHttp.js");
const { StdioClientTransport } = await sdk("stdio.js");

const maildev = product === "MailDev";
const stdio = profile === "stdio";
const url = "http://127.0.0.1:" + Number(port);
const headers = maildev ? {} : {
  Authorization: "Basic " + Buffer.from("test:" + process.env.TEST_PASSWORD).toString("base64"),
};
const command = maildev
  ? { command: process.execPath, args: [join(modules, "@maildev/mcp/dist/cli.js"), "--url", url + "/api"] }
  : { command: owlmail, args: ["mcp-stdio", "-mail-directory", join(process.cwd(), "mail"), "-web-external-url", url] };
const transport = stdio
  ? new StdioClientTransport({ ...command, env: { HOME: process.cwd() } })
  : new StreamableHTTPClientTransport(new URL(url + "/mcp"), { requestInit: { headers, redirect: "error" } });
const client = new Client({ name: "owlmail-comparison", version: "1.0.0" });

async function get(path) {
  const response = await fetch(url + path, { headers, redirect: "error" });
  assert.equal(response.status, 200);
  return response.json();
}

async function inbox() {
  const page = await get(maildev ? "/api/email" : "/api/v1/emails");
  return maildev ? page : page.emails;
}

async function call(name, args) {
  const reply = await client.callTool({ name, arguments: args });
  assert.ok(!reply.isError, name);
  if (maildev) return reply.content[0].text;
  return reply.structuredContent ?? JSON.parse(reply.content[0].text);
}

async function checkExtensions(row, id) {
  const { attachments } = await call("list_attachments", { id });
  const gif = attachments.find((a) => a.generated_file_name.endsWith(".gif"));
  const part = await call("get_attachment", { id, generated_file_name: gif.generated_file_name });
  const bytes = Buffer.from(part.content_base64, "base64");
  assert.equal(bytes.length, part.size);
  assert.equal(part.sha256, createHash("sha256").update(bytes).digest("hex"));
  row.attachment_bytes = bytes.length;
  row.attachment_sha256 = part.sha256;
  row.assertion_results = [];
  for (const term of ["你好", "absent-subject-555"]) {
    const check = await call("check_email", { id, assertions: { subject_contains: [term] } });
    row.assertion_results.push(check.passed);
  }
  assert.deepEqual(row.assertion_results, [true, false]);
  assert.equal((await inbox())[0].read, false);
  const mark = await call("mark_email_read", { id });
  assert.equal(mark.read, true);
  row.explicit_mark_read = (await inbox())[0].read;
  assert.equal(row.explicit_mark_read, true);
  const preview = await call("delete_email", { id });
  assert.equal(preview.dry_run, true);
  assert.equal(preview.deleted, false);
  row.count_after_id_only_delete = (await inbox()).length;
  assert.equal(row.count_after_id_only_delete, 1);
  const deletion = await call("delete_email", { id, dry_run: false });
  assert.equal(deletion.deleted, true);
  row.count_after_explicit_delete = (await inbox()).length;
  assert.equal(row.count_after_explicit_delete, 0);
}

const result = { product, profile, transport: stdio ? "stdio" : "Streamable HTTP" };
try {
  const info = await get(maildev ? "/api/config" : "/api/v1/version");
  assert.equal(info.version.replace(/^v/, ""), process.env.TEST_VERSION);
  if (!maildev) assert.equal(info.commit, process.env.TEST_BUILD);
  await client.connect(transport);
  result.tools = (await client.listTools()).tools.map((t) => t.name).sort();
  result.prompts = (await client.listPrompts()).prompts.map((p) => p.name).sort();
  result.resources = (await client.listResources()).resources.map((r) => r.uri).sort();
  const initial = await inbox();
  assert.equal(initial.length, 1);
  const { id, read } = initial[0];
  assert.ok(id);
  assert.equal(read, false);
  const detail = await call(maildev ? "maildev_get_email" : "get_email", { id });
  assert.ok(JSON.stringify(detail).includes("你好"));
  const [after] = await inbox();
  assert.equal(after.id, id);
  assert.equal(typeof after.read, "boolean");
  result.detail_preserves_unread = !after.read;
  if (!maildev) {
    result.cursor_returned = Boolean((await call("list_emails", { limit: 1 })).cursor);
  }
  if (profile === "extra") await checkExtensions(result, id);
  if (maildev && !stdio) {
    await call("maildev_delete_email", { id });
    result.count_after_id_only_delete = (await inbox()).length;
    assert.equal(result.count_after_id_only_delete, 0);
  }
  console.log(JSON.stringify(result));
} finally {
  await client.close();
}
