/** Pure browser metadata sanitizer. Caller independently attests context and policy. */
import { canonicalHost, domainAllowed, domainRules } from "./domain.ts";
import { safePath } from "./path.ts";
import { sanitizeText } from "./text.ts";

type Context = { allowedDomains: unknown; deniedDomains: unknown; private: unknown; sensitivity: unknown };
type SafeWeb = { domain: string; url: string; title: string | null };

export function sanitizeWeb(input: unknown, context: Context): SafeWeb | null {
  try {
    if (!context || context.private !== false || context.sensitivity !== "ordinary" || !input || typeof input !== "object"
      || Array.isArray(input) || !Object.hasOwn(input, "url") || Object.keys(input).some((key) => key !== "url" && key !== "title")) return null;
    const policy = domainRules(context.allowedDomains, context.deniedDomains);
    if (!policy) return null;
    const value = input as Record<string, unknown>, raw = value.url;
    if (typeof raw !== "string" || !raw || Array.from(raw).length > 8192 || /[\s\p{Cc}\p{Cs}\\]/u.test(raw)) return null;
    const match = /^([a-z][a-z0-9+.-]*):\/\/([^/?#]*)([^?#]*)/i.exec(raw);
    const authority = match?.[2].split("@").at(-1);
    if (!match || !authority || /[\[\]]/.test(match[2]) || authority.endsWith(":") || authority.split(":").length > 2) return null;
    const scheme = match[1].toLowerCase(), [rawHost, rawPort] = authority.split(":"), host = canonicalHost(rawHost);
    if (!(scheme === "http" || scheme === "https") || (rawPort !== undefined
      && (rawPort.length > 4300 || !/^[0-9]+$/.test(rawPort) || !Number.isSafeInteger(Number(rawPort)) || Number(rawPort) < 1 || Number(rawPort) > 65535)) || host === null
      || !domainAllowed(host, policy)) return null;
    const port = rawPort === undefined || Number(rawPort) === (scheme === "http" ? 80 : 443) ? "" : `:${Number(rawPort)}`;
    const path = safePath(match[3] || "/");
    if (path === null) return null;
    const title = value.title;
    if (title !== undefined && title !== null && (typeof title !== "string" || Array.from(title).length > 512)) return null;
    const cleanedTitle = title === undefined || title === null ? null : sanitizeText(title, 2048);
    if (title !== undefined && title !== null && cleanedTitle === null) return null;
    return { domain: host, url: `${scheme}://${host}${port}${path}`, title: cleanedTitle };
  } catch { return null; }
}
