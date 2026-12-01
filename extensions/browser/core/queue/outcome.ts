/** Classify a complete response; no queue mutation or retry is performed here. */
export type BatchDisposition = {
  confirmed: number[];
  permanent: number[];
  unconfirmed: number[];
  conflicts: number[];
};

export function classifyOutcome(value: unknown, count: number): BatchDisposition | null {
  try {
    if (!Number.isSafeInteger(count) || count < 1 || count > 100 || value === null
      || typeof value !== "object" || Array.isArray(value) || Object.keys(value).sort().join(",") !== "codes,results") {
      return null;
    }
    const response = value as { results: unknown; codes: unknown };
    if (!Array.isArray(response.results) || !Array.isArray(response.codes)
      || response.results.length !== count || response.codes.length !== count) return null;
    const result: BatchDisposition = { confirmed: [], permanent: [], unconfirmed: [], conflicts: [] };
    for (let index = 0; index < count; index++) {
      const status: unknown = response.results[index], code: unknown = response.codes[index];
      if ((status === "accepted" || status === "duplicate") && code === null) result.confirmed.push(index);
      else if (status === "rejected" && (code === "invalid_event" || code === "not_permitted")) result.permanent.push(index);
      else if (status === "rejected" && code === "not_committed") result.unconfirmed.push(index);
      else if (status === "conflict" && code === "identity_conflict") result.conflicts.push(index);
      else return null;
    }
    return result;
  } catch {
    return null;
  }
}
