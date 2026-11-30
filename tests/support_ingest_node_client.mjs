import { sendIngestBatch } from "../frontend/src/ingestClient.ts";
import { IngestError } from "../frontend/src/ingestClientError.ts";
import { sendIngestBatchWithRetry } from "../frontend/src/ingestRetry.ts";
import http from "node:http";

let input = "";
for await (const chunk of process.stdin) input += chunk;
const { port, device, token, event, expectError, expectRetry } = JSON.parse(input);
globalThis.fetch = (path, options) => new Promise((resolve, reject) => {
  const request = http.request({ host: "127.0.0.1", port, path, method: options.method,
    headers: { ...options.headers, Host: "127.0.0.1:17890" }, signal: options.signal }, (response) => {
    const chunks = [];
    response.on("data", (chunk) => chunks.push(chunk));
    response.on("end", () => {
      if (expectRetry && response.statusCode === 503) process.stdout.write("overloaded\n");
      resolve(new Response(Buffer.concat(chunks), { status: response.statusCode, headers: response.headers }));
    });
    response.on("error", reject);
  });
  request.on("error", reject);
  request.end(options.body);
});
try {
  const result = expectRetry
    ? await sendIngestBatchWithRetry(device, token, [event], { signal: new AbortController().signal,
        allowed: async () => true, maxElapsedMs: 5000 })
    : await sendIngestBatch(device, token, [event]);
  if (expectError) throw new Error("Expected synthetic failure");
  process.stdout.write(JSON.stringify(result));
} catch (error) {
  if (!expectError || !(error instanceof IngestError)) throw error;
  process.stdout.write(JSON.stringify({ kind: error.kind, delivery: error.delivery,
                                        status: error.status, retryAfter: error.retryAfter }));
}
