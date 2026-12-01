/** Synthetic local integration; the caller provides only a test pairing code on stdin. */
import { createPairing } from "../extensions/browser/pairing/worker.mjs";

let input = "";
for await (const chunk of process.stdin) input += chunk;
const code = input.trim(), origin = `chrome-extension://${"a".repeat(32)}`;
let values = {};
const session = { setAccessLevel: async ({ accessLevel }) => {
  if (accessLevel !== "TRUSTED_CONTEXTS") throw new Error();
}, get: async () => values, set: async (value) => { values = value; }, remove: async () => { values = {}; } };
const api = createPairing(session, (url, init) => fetch(url, { ...init, headers: { ...init.headers, Origin: origin } }));
if (!await api.enroll(code) || !await api.heartbeat() || !await api.configuration() || !await api.disconnect() || await api.heartbeat()) {
  throw new Error("Synthetic pairing integration failed");
}
process.stdout.write("Synthetic loopback pairing and heartbeat passed\n");
