/** Test-only lifecycle driver for a temporary Edge extension and profile. */
import { spawn, spawnSync } from "node:child_process";
import { readFile, unlink } from "node:fs/promises";
import { join } from "node:path";
import { connect } from "./synthetic_edge_cdp.mjs";

let raw = "";
for await (const chunk of process.stdin) raw += chunk;
const { executable, extension, extensionId, profile, fixture } = JSON.parse(raw);
const url = `chrome-extension://${extensionId}/synthetic.html`;
const pause = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

async function openBrowser() {
  try { await unlink(join(profile, "DevToolsActivePort")); } catch (error) { if (error.code !== "ENOENT") throw error; }
  const browser = spawn(executable, ["--headless=new", "--disable-gpu", "--disable-background-networking",
    "--no-first-run", "--no-default-browser-check", "--remote-debugging-port=0", "--remote-allow-origins=*",
    `--user-data-dir=${profile}`, `--load-extension=${extension}`, url], { windowsHide: true, stdio: "ignore" });
  const deadline = Date.now() + 30000;
  try {
    let port;
    while (Date.now() < deadline && !port) {
      try { port = Number((await readFile(join(profile, "DevToolsActivePort"), "utf8")).split("\n")[0]); }
      catch { await pause(100); }
    }
    let target;
    while (Date.now() < deadline && !target) {
      try { target = (await (await fetch(`http://127.0.0.1:${port}/json/list`)).json()).find((item) => item.url === url); }
      catch { /* Wait for the isolated browser. */ }
      if (!target) await pause(100);
    }
    if (!target?.webSocketDebuggerUrl) throw new Error("Synthetic extension page unavailable");
    const cdp = await connect(target.webSocketDebuggerUrl);
    await pause(2000);
    await cdp.command("Page.navigate", { url });
    await pause(1000);
    return { browser, cdp };
  } catch (error) {
    await stopFailed(browser);
    throw error;
  }
}

async function stopFailed(browser) {
  if (browser.exitCode !== null) return;
  if (process.platform === "win32") spawnSync("taskkill", ["/PID", String(browser.pid), "/T", "/F"], { windowsHide: true, stdio: "ignore" });
  else browser.kill();
  await Promise.race([new Promise((resolve) => browser.once("exit", resolve)), pause(3000)]);
  await pause(500);
}

async function evaluate(cdp, action) {
  const expression = `chrome.runtime.sendMessage(${JSON.stringify({ action, fixture: action === "setup" ? fixture : undefined })})`;
  const reply = await cdp.command("Runtime.evaluate", { expression, awaitPromise: true, returnByValue: true });
  if (reply.exceptionDetails || reply.result?.value !== "PASS") throw new Error(`Synthetic queue ${action} failed: ${String(reply.result?.value).slice(0, 100)}`);
}

async function closeBrowser(session) {
  try { await session.cdp.command("Browser.close"); } catch { /* Browser may close before replying. */ }
  session.cdp.close();
  if (session.browser.exitCode === null) await Promise.race([new Promise((resolve) => session.browser.once("exit", resolve)), pause(5000)]);
  if (session.browser.exitCode === null) { await stopFailed(session.browser); throw new Error("Synthetic browser failed to exit"); }
  await pause(500);
}

let session;
try {
  session = await openBrowser();
  await evaluate(session.cdp, "setup");
  const workers = async () => (await session.cdp.command("Target.getTargets")).targetInfos
    .filter((item) => item.type === "service_worker" && item.url === `chrome-extension://${extensionId}/synthetic-worker.js`);
  const current = await workers();
  if (current.length !== 1 || !(await session.cdp.command("Target.closeTarget", { targetId: current[0].targetId })).success) throw new Error("Worker stop failed");
  for (let i = 0; i < 50 && (await workers()).length; i++) await pause(100);
  if ((await workers()).length) throw new Error("Worker did not stop");
  await evaluate(session.cdp, "probe");
  if ((await workers()).length !== 1) throw new Error("Worker did not restart");
  await closeBrowser(session);
  session = await openBrowser();
  await evaluate(session.cdp, "probe");
  await evaluate(session.cdp, "finish");
  await closeBrowser(session);
  session = undefined;
  process.stdout.write("Synthetic Edge queue lifecycle passed\n");
} finally {
  if (session) { session.cdp.close(); await stopFailed(session.browser); }
}
