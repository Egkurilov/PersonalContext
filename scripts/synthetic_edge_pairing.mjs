/** Test only: controls an isolated synthetic headless Edge profile. */
import { spawn } from "node:child_process";
import { access, readFile, writeFile } from "node:fs/promises";
import { join } from "node:path";
import { connect } from "./synthetic_edge_cdp.mjs";
import { selfRevoke } from "./synthetic_edge_self_revoke.mjs";

let raw = "";
for await (const chunk of process.stdin) raw += chunk;
const { executable, extension, profile, extensionId, code, mode } = JSON.parse(raw);
const url = `chrome-extension://${extensionId}/popup.html`;
const browser = spawn(executable, ["--headless=new", "--disable-gpu", "--disable-background-networking",
  "--no-first-run", "--no-default-browser-check", "--remote-debugging-port=0", "--remote-allow-origins=*",
  `--user-data-dir=${profile}`, `--load-extension=${extension}`, url], { windowsHide: true, stdio: "ignore" });
const pause = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
let cdp;
try {
  const deadline = Date.now() + 30000;
  let port;
  while (Date.now() < deadline && !port) {
    try { port = Number((await readFile(join(profile, "DevToolsActivePort"), "utf8")).split("\n")[0]); }
    catch { await pause(100); }
  }
  if (!port) throw new Error("Synthetic Edge debugging endpoint unavailable");
  let target;
  while (Date.now() < deadline && !target) {
    try { target = (await (await fetch(`http://127.0.0.1:${port}/json/list`)).json()).find((item) => item.url === url); }
    catch { /* Retry startup. */ }
    if (!target) await pause(100);
  }
  if (!target?.webSocketDebuggerUrl) throw new Error("Synthetic extension page unavailable");
  cdp = await connect(target.webSocketDebuggerUrl);
  await pause(3000);
  await cdp.command("Page.navigate", { url });
  await pause(1000);
  const expression = `(async () => {
    for (let i=0;i<100 && !document.getElementById('pair');i++) await new Promise(r=>setTimeout(r,100));
    if (!document.getElementById('pair')) return 'popup_unavailable';
    const status = document.getElementById('status');
    const wait = async (value) => { for (let i=0;i<200;i++) { if (status.textContent === value) return true;
      if (status.textContent.includes('не подтвержд')) return false; await new Promise(r=>setTimeout(r,100)); } return false; };
    document.getElementById('code').value = ${JSON.stringify(code)};
    document.getElementById('pair').requestSubmit();
    if (!await wait('Подключено на время сеанса браузера.')) return 'pair_failed';
    document.getElementById('heartbeat').click();
    if (!await wait('Связь подтверждена.')) return 'heartbeat_failed';
    document.getElementById('configuration').click();
    if (!await wait('На момент проверки сервер сообщает: сбор выключен.')) return 'configuration_failed';
    return 'PASS';
  })()`;
  const evaluate = async (value) => {
    const reply = await cdp.command("Runtime.evaluate", { expression: value, awaitPromise: true, returnByValue: true });
    return reply.exceptionDetails ? "evaluation_exception" : reply.result?.value ?? "execution_failed";
  };
  const result = await evaluate(expression);
  if (result !== "PASS") throw new Error(`Synthetic Edge pairing failed: ${typeof result} ${JSON.stringify(result)}`);
  await cdp.command("Page.navigate", { url });
  await pause(1000);
  const localState = `(async () => { for (let i=0;i<100;i++) {
    if (document.getElementById('status')?.textContent === 'Сопряжение сохранено в текущем сеансе. Связь с сервером не проверена.') return 'PASS';
    await new Promise(r=>setTimeout(r,100)); } return 'timeout'; })()`;
  if (await evaluate(localState) !== "PASS") throw new Error("Synthetic local pairing state unavailable");
  const workerUrl = `chrome-extension://${extensionId}/pairing/background.mjs`;
  const workers = async () => (await cdp.command("Target.getTargets")).targetInfos.filter((item) => item.type === "service_worker" && item.url === workerUrl);
  const current = await workers();
  if (current.length !== 1 || !(await cdp.command("Target.closeTarget", { targetId: current[0].targetId })).success) throw new Error("Synthetic worker stop failed");
  for (let i = 0; i < 50 && (await workers()).length; i++) await pause(100);
  if ((await workers()).length) throw new Error("Synthetic worker remained active");
  const again = `(async () => { const status = document.getElementById('status'); status.textContent = '';
    document.getElementById('heartbeat').click();
    for (let i=0;i<200;i++) { if (status.textContent === 'Связь подтверждена.') return 'PASS';
      if (status.textContent.includes('не подтвержд')) return 'denied'; await new Promise(r=>setTimeout(r,100)); } return 'timeout'; })()`;
  if (await evaluate(again) !== "PASS") throw new Error("Synthetic worker restart heartbeat failed");
  if ((await workers()).length !== 1) throw new Error("Synthetic worker did not restart");
  if (mode === "self") {
    await selfRevoke(evaluate);
  } else {
  await writeFile(join(profile, "synthetic-ready"), "ready");
  let revoked = false;
  for (let i = 0; i < 200 && !revoked; i++) {
    try { await access(join(profile, "synthetic-revoked")); revoked = true; }
    catch { await pause(100); }
  }
  if (!revoked) throw new Error("Synthetic revocation not received");
  const denied = `(async () => { const status = document.getElementById('status'); status.textContent = '';
    document.getElementById('heartbeat').click();
    for (let i=0;i<200;i++) { if (status.textContent.includes('Связь не подтверждена.')) return 'PASS';
      if (status.textContent === 'Связь подтверждена.') return 'unexpected_success'; await new Promise(r=>setTimeout(r,100)); } return 'timeout'; })()`;
  if (await evaluate(denied) !== "PASS") throw new Error("Synthetic revoked heartbeat was not denied");
  const deniedConfig = `(async () => { const status = document.getElementById('status'); status.textContent = '';
    document.getElementById('configuration').click();
    for (let i=0;i<200;i++) { if (status.textContent.includes('Не удалось подтвердить настройки сбора.')) return 'PASS';
      if (status.textContent.includes('сервер сообщает: сбор выключен')) return 'unexpected_success'; await new Promise(r=>setTimeout(r,100)); } return 'timeout'; })()`;
  if (await evaluate(deniedConfig) !== "PASS") throw new Error("Synthetic revoked config was not denied");
  const forget = `(async () => { const status = document.getElementById('status'); status.textContent = '';
    document.getElementById('disconnect').click();
    for (let i=0;i<200;i++) { if (status.textContent === 'Подключение забыто на этом браузере; доступ на сервере не отозван.') return 'PASS';
      await new Promise(r=>setTimeout(r,100)); } return 'timeout'; })()`;
  if (await evaluate(forget) !== "PASS") throw new Error("Synthetic local forget failed");
  }
  process.stdout.write("Synthetic Edge pairing and heartbeat passed\n");
} finally {
  cdp?.close();
  browser.kill();
  await Promise.race([new Promise((resolve) => browser.once("exit", resolve)), pause(3000)]);
}
