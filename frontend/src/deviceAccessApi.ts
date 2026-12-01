/** Owner-only device listing and revocation transport. */
import { boundedPrivacyRequest } from "./privacyRequest.ts";

export type Device = { device_id: string; revoked: boolean };
const deviceId = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;

export async function readDevices(signal?: AbortSignal): Promise<Device[]> {
  return signal ? readDeviceList(signal) : boundedPrivacyRequest("device-list", readDeviceList);
}

async function readDeviceList(signal: AbortSignal): Promise<Device[]> {
  const response = await fetch("/api/v1/devices", { cache: "no-store", signal });
  if (!response.ok) throw new Error("unavailable");
  const value: unknown = await response.json();
  signal.throwIfAborted();
  if (!value || typeof value !== "object" || !("devices" in value) || !Array.isArray(value.devices)) {
    throw new Error("unavailable");
  }
  const seen = new Set<string>();
  return value.devices.map((item: unknown) => {
    if (!item || typeof item !== "object" || !("device_id" in item) || !("revoked" in item)
        || typeof item.device_id !== "string" || !deviceId.test(item.device_id)
        || typeof item.revoked !== "boolean" || seen.has(item.device_id)) throw new Error("unavailable");
    seen.add(item.device_id);
    return { device_id: item.device_id, revoked: item.revoked };
  });
}

export async function revokeDevice(id: string): Promise<void> {
  if (!deviceId.test(id)) throw new Error("unavailable");
  return boundedPrivacyRequest("device-revoke", async (signal) => {
    const response = await fetch("/api/v1/auth/csrf", { method: "POST", cache: "no-store", signal });
    if (!response.ok) throw new Error("unavailable");
    const value: unknown = await response.json();
    signal.throwIfAborted();
    if (!value || typeof value !== "object" || !("csrf" in value)
        || typeof value.csrf !== "string" || !/^[A-Za-z0-9_-]{43}$/.test(value.csrf)) throw new Error("unavailable");
    const revoked = await fetch(`/api/v1/devices/${id}/revoke`, {
      method: "POST", headers: { "X-CSRF-Token": value.csrf }, cache: "no-store", signal,
    });
    signal.throwIfAborted();
    if (!revoked.ok || revoked.status !== 204) throw new Error("unavailable");
  });
}
