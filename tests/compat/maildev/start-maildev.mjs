// Start the published package without CLI config discovery. Both ports are
// picked by the OS and read back from this process before any test request.
import { writeFileSync, renameSync } from "node:fs";
import { pathToFileURL } from "node:url";

const [, , moduleFile, relayPort, rules, smtpPort = "0"] = process.argv;
const { MailDev, VERSION } = await import(pathToFileURL(moduleFile));
if (VERSION !== "3.0.1") throw new Error("Expected maildev@3.0.1");

const app = new MailDev({
  ip: "127.0.0.1", webIp: "127.0.0.1", smtp: Number(smtpPort), web: 0,
  mailDirectory: process.cwd() + "/mail",
  outgoingHost: "127.0.0.1", outgoingPort: Number(relayPort),
  autoRelay: Boolean(rules), autoRelayRules: rules,
  silent: true,
  mcp: process.env.TEST_MAILDEV_MCP === "1",
});
const { smtp, api } = await app.start();
process.once("SIGTERM", async () => {
  await app.stop();
  process.exit(0);
});
const info = { pid: process.pid, smtp: smtp.getAddress(), web: api.getAddress() };
writeFileSync("listeners.tmp", JSON.stringify(info));
renameSync("listeners.tmp", "listeners.json");
