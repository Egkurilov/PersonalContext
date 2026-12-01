export type Settings = { address: string; hostname: string; port: number; peers: string[]; cert: string; key: string };
export type Config = { configured: boolean; revision: number; enabled: boolean; settings?: Settings };

export async function readConfig(): Promise<Config> {
  const response = await fetch("/api/v1/network/private/config", { cache: "no-store" });
  if (!response.ok) throw new Error("unavailable");
  return await response.json() as Config;
}

export async function mutate(path: string, body?: unknown, signal?: AbortSignal): Promise<Response> {
  signal?.throwIfAborted();
  const refresh = await fetch("/api/v1/auth/csrf", { method: "POST", cache: "no-store", signal });
  if (!refresh.ok) throw new Error("unauthorized");
  const token: unknown = await refresh.json();
  signal?.throwIfAborted();
  if (!token || typeof token !== "object" || !("csrf" in token) || typeof token.csrf !== "string") {
    throw new Error("unavailable");
  }
  const headers: Record<string, string> = { "X-CSRF-Token": token.csrf };
  if (body !== undefined) headers["Content-Type"] = "application/json";
  return fetch(`/api/v1/network/private/${path}`, {
    method: "POST", headers, body: body === undefined ? undefined : JSON.stringify(body), cache: "no-store", signal,
  });
}
