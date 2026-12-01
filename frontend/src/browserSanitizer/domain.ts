/** Validate exact owner domain rules; no suffix expansion for allows. */
import tr46 from "tr46";
import { sanitizeText } from "./text.ts";

const label = /^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/;
const numeric = /^(?:[0-9]+|0x[0-9a-f]*)$/;
const options = { transitionalProcessing: true, checkBidi: true, checkJoiners: true,
  useSTD3ASCIIRules: true, verifyDNSLength: true };
const blocked = new Set(["auth", "bank", "banking", "billing", "chat", "finance", "health", "login", "mail",
  "medical", "messages", "patient", "private", "signin", "work", "банк", "финансы", "медицина", "здоровье",
  "пациент", "работа", "почта", "сообщения"]);

export function validDomain(value: unknown): value is string {
  try {
    if (typeof value !== "string" || !value || value.length > 253 || value !== value.toLowerCase()
      || sanitizeText(value, 253) === null) return false;
    const labels = value.split(".");
    if (labels.length < 2 || labels.some((part) => !label.test(part)) || numeric.test(labels[labels.length - 1])) return false;
    if (new URL(`https://${value}/`).hostname !== value) return false;
    const decoded = tr46.toUnicode(value);
    return !decoded.error && !/[\p{Cc}\p{Cf}\p{Cs}]/u.test(decoded.domain)
      && tr46.toASCII(decoded.domain, options) === value;
  } catch { return false; }
}

function rules(value: unknown): string[] | null {
  if (!Array.isArray(value)) return null;
  const items: string[] = [], length: unknown = value.length;
  if (typeof length !== "number" || !Number.isSafeInteger(length) || length < 0 || length > 128) return null;
  for (let index = 0; index < length; index++) {
    if (!Object.hasOwn(value, index)) return null;
    const entry: unknown = value[index];
    if (!validDomain(entry)) return null;
    items.push(entry);
  }
  return items;
}

export type DomainRules = { allows: string[]; denies: string[] };

export function domainRules(allowed: unknown, denied: unknown): DomainRules | null {
  try {
    const allows = rules(allowed), denies = rules(denied);
    return allows?.length && denies ? { allows, denies } : null;
  } catch { return null; }
}

export function domainAllowed(host: string, policy: DomainRules): boolean {
  try {
    if (!validDomain(host) || !policy.allows.includes(host)) return false;
    if (policy.denies.some((value) => host === value || host.endsWith("." + value))) return false;
    const decoded = tr46.toUnicode(host);
    return !decoded.error && !decoded.domain.toLowerCase().split(".").some((part) => blocked.has(part) || part.startsWith("bank") || part.startsWith("банк"));
  } catch { return false; }
}

export function canonicalHost(value: string): string | null {
  try {
    if (!value || value.includes("%")) return null;
    const host = tr46.toASCII(value.endsWith(".") ? value.slice(0, -1) : value, options);
    return host && validDomain(host) ? host : null;
  } catch { return null; }
}
