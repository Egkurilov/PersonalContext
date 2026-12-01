/** Owner-triggered pairing only; no activity collector is registered. */
import { disabledConfiguration } from "./config.mjs";
const base = "http://127.0.0.1:17890";
const secret = /^[A-Za-z0-9_-]{43}$/;
const uuid = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;

function validCredential(value) {
  return value && typeof value === "object" && !Array.isArray(value)
    && Object.keys(value).sort().join(",") === "device_id,token"
    && typeof value.device_id === "string" && uuid.test(value.device_id)
    && typeof value.token === "string" && secret.test(value.token);
}

async function boundedJson(response) {
  if (response.status !== 200 || response.headers.get("content-type")?.split(";", 1)[0].trim().toLowerCase() !== "application/json"
      || !response.body) throw new Error();
  const reader = response.body.getReader(), chunks = [];
  let length = 0;
  try {
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      length += value.byteLength;
      if (length > 4096) throw new Error();
      chunks.push(value);
    }
  } finally { try { await reader.cancel(); } catch { /* discard stream errors */ } }
  const bytes = new Uint8Array(length);
  let offset = 0;
  for (const chunk of chunks) { bytes.set(chunk, offset); offset += chunk.byteLength; }
  return JSON.parse(new TextDecoder("utf-8", { fatal: true }).decode(bytes));
}

export function createPairing(session, fetcher) {
  let busy = false;
  async function run(operation) {
    if (busy) return false;
    busy = true;
    try { await session.setAccessLevel({ accessLevel: "TRUSTED_CONTEXTS" }); return await operation(); }
    catch { return false; }
    finally { busy = false; }
  }
  const post = (path, body, token) => fetcher(base + path, { method: "POST", cache: "no-store", credentials: "omit",
    redirect: "error", signal: AbortSignal.timeout(10_000), headers: { "Content-Type": "application/json",
      ...(token ? { Authorization: `Bearer ${token}` } : {}) }, body: JSON.stringify(body) });
  return {
    state: async () => {
      try {
        await session.setAccessLevel({ accessLevel: "TRUSTED_CONTEXTS" });
        const { credential } = await session.get("credential");
        return credential === undefined ? "unpaired" : validCredential(credential) ? "paired" : "unavailable";
      } catch { return "unavailable"; }
    },
    enroll: (code) => run(async () => {
      if (typeof code !== "string" || !secret.test(code) || (await session.get("credential")).credential !== undefined) return false;
      const value = await boundedJson(await post("/api/v1/devices/enroll", { code }));
      if (!validCredential(value)) return false;
      await session.set({ credential: value });
      return true;
    }),
    heartbeat: () => run(async () => {
      const { credential } = await session.get("credential");
      if (!validCredential(credential)) return false;
      const response = await post("/api/v1/device/heartbeat", { device_id: credential.device_id }, credential.token);
      try { await response.body?.cancel(); } catch { /* discard stream errors */ }
      return response.status === 204;
    }),
    configuration: () => run(async () => {
      const { credential } = await session.get("credential");
      if (!validCredential(credential)) return false;
      const response = await fetcher(base + "/api/v1/device/config", { method: "POST", cache: "no-store", credentials: "omit",
        redirect: "error", signal: AbortSignal.timeout(10_000),
        headers: { Authorization: `Bearer ${credential.token}`, "X-Device-Id": credential.device_id,
          "Content-Type": "application/json" }, body: "{}" });
      return disabledConfiguration(await boundedJson(response));
    }),
    revoke: () => run(async () => {
      const { credential } = await session.get("credential");
      if (!validCredential(credential)) return false;
      const response = await post("/api/v1/device/revoke", { device_id: credential.device_id }, credential.token);
      try { await response.body?.cancel(); } catch { /* discard stream errors */ }
      if (response.status !== 204) return false;
      await session.remove("credential");
      return true;
    }),
    disconnect: () => run(async () => { await session.remove("credential"); return true; }),
  };
}
