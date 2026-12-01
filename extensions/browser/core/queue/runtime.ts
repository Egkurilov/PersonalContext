import type { QueueOptions } from "./storage.ts";

/** Local exclusion is supplementary to the durable IndexedDB state. */
export const active = new Set<string>();
export const blocked = new Set<string>();
export const devicePattern = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
export const tokenPattern = /^[A-Za-z0-9_-]{43}$/;
export type Options = {
  epoch: string; device: string; token: string; signal: AbortSignal;
  allowed: (signal: AbortSignal) => Promise<boolean>; limits: QueueOptions;
  clock: () => number;
};
export type Delivery = { kind: "empty" } | { kind: "applied"; confirmed: number; permanent: number;
  unconfirmed: number; conflicts: number; rejectedTotal: number };
