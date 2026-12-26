// Runs only in the disposable browser container on the two internal lab networks.
// The host runner sees phase names only. Every mailbox is a generated .test fixture.
const assert = require("node:assert/strict");
const http = require("node:http");
const readline = require("node:readline");
const puppeteer = require("puppeteer");
const app = "http://hello.test.localhost";
const auth = "http://auth.test.localhost";
const policies = ["explicit", "verified"];
const wait = ms => new Promise(resolve => setTimeout(resolve, ms));
const input = readline.createInterface({input: process.stdin});
let browser;

async function advance(label) {
  const reply = new Promise(resolve => input.once("line", resolve));
  console.log(label);
  assert.equal(await reply, "ok");
}

function inbox(path) {
  return new Promise((resolve, reject) => {
    const req = http.get("http://mailpit:8025/api/v1/" + path, res => {
      let data = "";
      res.on("data", chunk => { data += chunk; });
      res.on("end", () => {
        try { resolve(JSON.parse(data)); } catch { reject(new Error("test inbox unavailable")); }
      });
    });
    req.setTimeout(5000, () => req.destroy());
    req.on("error", reject);
  });
}

async function login(alias) {
  const address = alias + "@example.test";
  const previous = new Set((await inbox("messages")).messages.map(m => m.ID));
  const context = await browser.createIncognitoBrowserContext();
  const page = await context.newPage();
  page.setDefaultTimeout(18000);
  await page.setRequestInterception(true);
  page.on("request", req => [app, auth].includes(new URL(req.url()).origin) ? req.continue() : req.abort());
  await page.goto(app);
  assert.equal(new URL(page.url()).origin, auth);
  await page.waitForSelector("#mail");
  await page.type("#mail", address);
  await page.click("#sendCodeBtn");
  const deadline = Date.now() + 16000;
  for (;;) {
    assert.ok(Date.now() < deadline);
    await wait(450);
    const next = (await inbox("messages")).messages.find(m =>
      !previous.has(m.ID) && m.To.length === 1 && m.To[0].Address === address &&
      m.From.Address === "login@example.test");
    if (!next) continue;
    const testMail = await inbox("message/" + encodeURIComponent(next.ID));
    const match = (testMail.Text + " " + testMail.Subject).match(/\b\d{6}\b/);
    assert.ok(match);
    await page.type("#verify_code", match[0]);
    break;
  }
  await Promise.all([page.waitForNavigation({waitUntil: "networkidle2"}), page.click('#loginForm button[type="submit"]')]);
  assert.equal(new URL(page.url()).origin, app);
  return page;
}

const subjects = new Map();
async function get(page, user, policy, url, evidence = "stargate", expected = 200) {
  const result = await page.evaluate(async path => {
    const res = await fetch(path, {cache: "no-store", redirect: "error"});
    return {code: res.status, subject: res.headers.get("X-OwlMail-Identity"), body: await res.json()};
  }, "/" + policy + "-" + evidence + "/api/v1/" + url);
  assert.equal(result.code, expected);
  if (expected === 401) return;
  assert.ok(result.subject);
  if (!subjects.has(user)) subjects.set(user, result.subject);
  assert.equal(result.subject, subjects.get(user));
  if (subjects.size === 2) assert.notEqual(subjects.get("a"), subjects.get("b"));
  return result.body;
}

async function execute(matrix) {
  browser = await puppeteer.launch({
    executablePath: "/usr/bin/google-chrome", headless: true,
    args: ["--no-sandbox", "--disable-dev-shm-usage", "--no-proxy-server", "--disable-background-networking",
      "--host-resolver-rules=MAP hello.test.localhost:80 172.31.86.10:80,MAP auth.test.localhost:80 172.31.86.10:80"],
  });
  await matrix();
}

function runMatrix(matrix) {
  execute(matrix).catch(error => {
    const line = error.stack?.match(/\[eval\]:(\d+):/);
    console.log("failed-line-" + (line?.[1] ?? "unknown"));
    process.exitCode = 1;
  }).finally(async () => {
    input.close();
    await browser?.close();
  });
}
