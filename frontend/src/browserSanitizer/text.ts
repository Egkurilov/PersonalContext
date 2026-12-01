/** Bounded, conservative text filtering; never logs or persists input. */
import { decodeHTML } from "entities";

const controls = /[\p{Cc}\p{Cf}\p{Cs}]/u;
const encoded = /%[0-9a-f]{2}/i;
const keyValue = /(?<![\p{L}\p{N}_])(?:api[_-]?key|password|passwd|secret|access[_-]?token|refresh[_-]?token|session[_-]?id|authorization|cookie|пароль|секрет|токен|ключ[_ -]?доступа|код[_ -]?подтверждения)\s*[:=]/iu;
const bearer = /(?<![\p{L}\p{N}_])bearer\s+[a-z0-9._~+/-]{8,}/iu;
const jwt = /(?<![\p{L}\p{N}_])[a-z0-9_-]{8,}\.[a-z0-9_-]{8,}\.[a-z0-9_-]{8,}(?![\p{L}\p{N}_])/iu;
const digits = /(?<!\p{Nd})(?:\p{Nd}[ -]?){8,}(?!\p{Nd})/u;
const phone = /(?<![\p{L}\p{N}_])\+?\p{Nd}[\p{Nd}\s().-]{7,}\p{Nd}(?![\p{L}\p{N}_])/u;
const ipv4 = /(?<![\p{L}\p{N}_])(?:\p{Nd}{1,3}\.){3}\p{Nd}{1,3}(?![\p{L}\p{N}_])/u;
const ipv6 = /(?<![0-9a-f])(?:[0-9a-f]{1,4}:){2,}[0-9a-f:]{1,}(?![0-9a-z])/iu;
const markup = /<\s*\/?\s*[a-zA-Z][^>]*>/u;
const form = /<\s*\/?\s*(?:form|input|script|textarea|select|button|iframe|meta|link)\b/iu;
const long = /[a-z0-9_-]{32,}/iu;

export function decodePercent(value: string): string {
  return value.replace(/(?:%[0-9a-f]{2})+/gi, (part) => decodeURIComponent(part));
}

export function sanitizeText(value: unknown, maxBytes: number): string | null {
  try {
    if (typeof value !== "string" || !Number.isSafeInteger(maxBytes) || maxBytes < 1 || maxBytes > 16384
      || Array.from(value).length > maxBytes || /[\p{Cs}]/u.test(value)) return null;
    const text = decodeHTML(value).normalize("NFKC");
    if (new TextEncoder().encode(text).byteLength > maxBytes || controls.test(text)) return null;
    let view = text;
    for (let index = 0; index < 2; index++) view = decodeHTML(decodePercent(view)).normalize("NFKC");
    if (encoded.test(view) || decodeHTML(view) !== view || Array.from(view).length > 16384 || controls.test(view)) return null;
    const scan = view.replace(/[İıſK]/g, (char) => ({ "İ": "i", "ı": "i", "ſ": "s", "K": "k" })[char]!);
    if (scan.includes("@") || keyValue.test(scan) || bearer.test(scan) || jwt.test(scan) || digits.test(scan)
      || phone.test(scan) || ipv4.test(scan) || ipv6.test(scan) || markup.test(scan) || form.test(scan)
      || long.test(scan) || scan.toUpperCase().includes("PRIVATE KEY-----") || /https?:\/\//i.test(scan)) return null;
    return text;
  } catch { return null; }
}
