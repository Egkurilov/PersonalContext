/** Test-only Node client; input and cookies belong to a disposable synthetic profile. */
import { previewEventDeletion, confirmEventDeletion } from "../frontend/src/eventDeleteApi.ts";
import { request } from "node:http";

let input = "";
for await (const chunk of process.stdin) input += chunk;
const { port, session, eventId } = JSON.parse(input);
globalThis.fetch = async (path, options = {}) => {
  const headers = new Headers(options.headers);
  headers.set("Host", "127.0.0.1:17890");
  headers.set("Origin", "http://127.0.0.1:17890");
  headers.set("Cookie", `pc_session=${session}`);
  const response = await new Promise((resolve, reject) => {
    const outgoing = request({ host: "127.0.0.1", port, path, method: options.method,
      signal: options.signal, headers: Object.fromEntries(headers) }, incoming => {
      const chunks = [];
      incoming.on("data", chunk => chunks.push(chunk));
      incoming.on("end", () => resolve(new Response(incoming.statusCode === 204 ? null : Buffer.concat(chunks),
        { status: incoming.statusCode })));
      incoming.on("error", reject);
    });
    outgoing.on("error", reject);
    outgoing.end(options.body);
  });
  if (!response.ok) {
    const body = await response.clone().json().catch(() => ({}));
    process.stderr.write(`Synthetic request failed: ${response.status} ${body.detail === "Invalid host" ? "host" : "other"}\n`);
  }
  return response;
};
const preview = await previewEventDeletion(eventId, "event");
if (JSON.stringify(preview) !== JSON.stringify({ scope: "event", events: 1, contents: 0, jobs: 1 })) throw new Error("preview mismatch");
if (await confirmEventDeletion(preview, true) !== "deleted") throw new Error("deletion unconfirmed");
process.stdout.write("Synthetic deletion client passed\n");
