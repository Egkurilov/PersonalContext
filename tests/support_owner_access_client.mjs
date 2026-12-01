/** Test-only HTTP adapter; all credentials and cookies belong to a synthetic profile. */
import { request } from "node:http";
import { loginOwner, logoutOwner, readOwnerState } from "../frontend/src/ownerAccessApi.ts";

let input = "";
for await (const chunk of process.stdin) input += chunk;
const { port, password } = JSON.parse(input);
let cookie = "";
globalThis.fetch = async (path, options = {}) => {
  const headers = new Headers(options.headers);
  headers.set("Host", "127.0.0.1:17890");
  headers.set("Origin", "http://127.0.0.1:17890");
  if (cookie) headers.set("Cookie", cookie);
  return new Promise((resolve, reject) => {
    const outgoing = request({ host: "127.0.0.1", port, path, method: options.method,
      signal: options.signal, headers: Object.fromEntries(headers) }, incoming => {
      const chunks = [];
      const session = incoming.headers["set-cookie"]?.find(item => item.startsWith("pc_session="));
      if (session) cookie = session.split(";")[0];
      incoming.on("data", chunk => chunks.push(chunk));
      incoming.on("end", () => resolve(new Response(incoming.statusCode === 204 ? null : Buffer.concat(chunks),
        { status: incoming.statusCode })));
      incoming.on("error", reject);
    });
    outgoing.on("error", reject);
    outgoing.end(options.body);
  });
};
if (await readOwnerState() !== "out") throw new Error("Synthetic session unexpectedly active");
if (await loginOwner(password) !== "accepted" || await readOwnerState() !== "in") throw new Error("Synthetic login failed");
if (await logoutOwner() !== "out" || await readOwnerState() !== "out") throw new Error("Synthetic logout failed");
process.stdout.write("Synthetic owner client passed\n");
