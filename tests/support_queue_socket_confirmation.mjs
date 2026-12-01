/** Test-only synthetic HTTP bridge; no real browser activity or profile. */
import assert from "node:assert/strict";
import http from "node:http";
import { indexedDB } from "../frontend/node_modules/fake-indexeddb/build/esm/index.js";
import { openQueue } from "../extensions/browser/core/queue/storageDb.ts";
import { authorizeQueue } from "../extensions/browser/core/queue/gate.ts";
import { enqueue, snapshot } from "../extensions/browser/core/queue/storage.ts";
import { deliverQueue } from "../extensions/browser/core/queue/delivery.ts";
import { confirmPending } from "../extensions/browser/core/queue/confirm.ts";
import { pendingBatch } from "../extensions/browser/core/queue/pending.ts";

let input = "";
for await (const chunk of process.stdin) input += chunk;
const { port, device, token, events } = JSON.parse(input);
const requests = [];
let batchObservation;
globalThis.fetch = (url, options) => new Promise((resolve, reject) => {
  const path = new URL(url).pathname;
  requests.push(path.endsWith("/batch") ? "batch" : path.endsWith("/confirm") ? "confirm" : "unexpected");
  const request = http.request({ host: "127.0.0.1", port, path, method: options.method,
    headers: { ...options.headers, Host: "127.0.0.1:17890" }, signal: options.signal }, (response) => {
    const chunks = [];
    response.on("data", (chunk) => chunks.push(chunk));
    response.on("end", () => {
      if (path.endsWith("/batch")) {
        batchObservation = { status: response.statusCode, body: Buffer.concat(chunks).toString() };
        reject(new Error("synthetic lost response after server completed"));
      } else resolve(new Response(Buffer.concat(chunks), { status: response.statusCode, headers: response.headers }));
    });
    response.on("error", reject);
  });
  request.on("error", reject);
  request.end(options.body);
});
const db = await openQueue(indexedDB, "synthetic-loopback-confirmation");
const limits = { maxBytes: 100_000, maxAgeMs: 60_000 }, clock = () => Date.now();
const epoch = await authorizeQueue(db, clock(), limits, 0);
for (const event of events) await enqueue(db, { id: event.event_id, payload: JSON.stringify(event) }, clock(), limits, epoch);
const options = { epoch, device, token, allowed: async () => true, signal: new AbortController().signal, limits, clock };
await assert.rejects(deliverQueue(db, options));
assert.equal(batchObservation.status, 200);
assert.deepEqual(JSON.parse(batchObservation.body).results.sort(), ["accepted", "rejected"]);
assert.deepEqual((await pendingBatch(db, clock(), limits, epoch, clock)).states, ["unknown", "unknown"]);
const result = await confirmPending(db, options);
assert.deepEqual(result, { confirmed: 1, unknown: 1 });
assert.deepEqual((await pendingBatch(db, clock(), limits, epoch, clock)).states, ["unknown"]);
assert.deepEqual((await snapshot(db, clock(), limits, epoch)).items.map((item) => item.id), [events[1].event_id]);
assert.deepEqual(requests, ["batch", "confirm"]);
db.close();
process.stdout.write(JSON.stringify({ ...result, requests }));
