import { sendIngestBatch } from "../frontend/src/ingestClient.ts";
import http from "node:http";

let input = "";
for await (const chunk of process.stdin) input += chunk;
const { port, device, token, event } = JSON.parse(input);
globalThis.fetch = (path, options) => new Promise((resolve, reject) => {
  const request = http.request({ host: "127.0.0.1", port, path, method: options.method,
    headers: { ...options.headers, Host: "127.0.0.1:17890" }, signal: options.signal }, (response) => {
    const chunks = [];
    response.on("data", (chunk) => chunks.push(chunk));
    response.on("end", () => resolve(new Response(Buffer.concat(chunks), {
      status: response.statusCode, headers: response.headers,
    })));
    response.on("error", reject);
  });
  request.on("error", reject);
  request.end(options.body);
});
const result = await sendIngestBatch(device, token, [event]);
process.stdout.write(JSON.stringify(result));
