/** Preserve safe paths; reject encoded sensitive or ambiguous representations. */
import { decodeHTML } from "entities";
import { decodePercent, sanitizeText } from "./text.ts";

const sensitive = /(?:^|[/_.-])(?:auth(?:enticate|entication|orization)?|oauth2?|authorize|log[-_]?(?:in|out)|sign[-_]?(?:in|out|up)|register|registration|sso|oidc|openid|mfa|2fa|two[-_]?factor|multi[-_]?factor|webauthn|passkeys?|account|profile|credential|credentials|password|passcode|key|apikey|api-key|api_key|token|tokens|secret|session|reset|billing|payment|payments|bank|finance|medical|patient|private|work|messages|chat|вход|авторизация|кабинет|аккаунт|профиль|пароль|ключ|токен|банк|платеж|платёж|платежи|платёжи|финансы|здоровье|медицина|пациент|работа|сообщения|переписка)(?:$|[/_.-])/iu;
const bad = (value: string): boolean => value.includes("\\") || value.includes("//")
  || /[\p{Cc}\p{Cf}\p{Cs}]/u.test(value) || value.split("/").some((part) => part === "." || part === "..");

export function safePath(path: string): string | null {
  try {
    let decoded = path;
    for (let index = 0; index < 2; index++) {
      if (/%(?![0-9a-f]{2})/i.test(decoded)) return null;
      if (!/%[0-9a-f]{2}/i.test(decoded)) break;
      decoded = decodePercent(decoded);
    }
    if (/%[0-9a-f]{2}/i.test(decoded) || bad(decoded)) return null;
    const clean = sanitizeText(decoded, 8192);
    if (clean === null || decodeHTML(clean) !== clean || /%[0-9a-f]{2}/i.test(clean) || bad(clean)) return null;
    const scan = clean.replace(/[İıſK]/g, (char) => ({ "İ": "i", "ı": "i", "ſ": "s", "K": "k" })[char]!);
    if (sensitive.test(scan)) return null;
    return encodeURIComponent(clean).replace(/%2F/gi, "/").replace(/[!'()*]/g, (char) => `%${char.charCodeAt(0).toString(16).toUpperCase()}`);
  } catch { return null; }
}
