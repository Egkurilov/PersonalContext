/** Test only: controls an isolated synthetic headless Edge profile. */
import { spawn } from "node:child_process";
import { readFile } from "node:fs/promises";
import { join } from "node:path";

let raw = "";
for await (const chunk of process.stdin) raw += chunk;
const { executable, extension, profile, extensionId, code } = JSON.parse(raw);
const url = `chrome-extension://${extensionId}/popup.html`;
const browser = spawn(executable, ["--headless=new", "--disable-gpu", "--disable-background-networking",
  "--no-first-run", "--no-default-browser-check", "--remote-debugging-port=0", "--remote-allow-origins=*",
  `--user-data-dir=${profile}`, `--load-extension=${extension}`, url], { windowsHide: true, stdio: "ignore" });
const pause = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
let ws;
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
  ws = new WebSocket(target.webSocketDebuggerUrl);
  await new Promise((resolve, reject) => { ws.addEventListener("open", resolve, { once: true }); ws.addEventListener("error", reject, { once: true }); });
  await pause(3000);
  ws.send(JSON.stringify({ id: 2, method: "Page.navigate", params: { url } }));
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
    document.getElementById('disconnect').click();
    return await wait('Подключение забыто на этом браузере; доступ на сервере не отозван.') ? 'PASS' : 'disconnect_failed';
  })()`;
  const response = new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error("Synthetic Edge operation timed out")), 30000);
    ws.addEventListener("message", (event) => {
      const message = JSON.parse(event.data);
      if (message.id !== 1) return;
      clearTimeout(timer); resolve(message.result?.exceptionDetails?.exception?.description ?? message.result?.result?.value ?? "execution_failed");
    });
  });
  ws.send(JSON.stringify({ id: 1, method: "Runtime.evaluate", params: { expression, awaitPromise: true, returnByValue: true } }));
  const result = await response;
  if (result !== "PASS") throw new Error(`Synthetic Edge pairing failed: ${typeof result} ${JSON.stringify(result)}`);
  process.stdout.write("Synthetic Edge pairing and heartbeat passed\n");
} finally {
  ws?.close();
  browser.kill();
  await Promise.race([new Promise((resolve) => browser.once("exit", resolve)), pause(3000)]);
}
