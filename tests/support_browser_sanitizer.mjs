/** Test-only cross-language comparison; stdin contains synthetic fixtures only. */
import { sanitizeWeb } from "../frontend/src/browserSanitizer/web.ts";

let raw = "";
for await (const chunk of process.stdin) raw += chunk;
const cases = JSON.parse(raw);
const results = cases.map(({ input, allowed, denied, privateState, sensitivity }) => sanitizeWeb(input,
  { allowedDomains: allowed, deniedDomains: denied, private: privateState, sensitivity }));
process.stdout.write(JSON.stringify(results));
