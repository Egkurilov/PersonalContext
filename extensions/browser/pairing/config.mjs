/** Only the currently supported, capture-disabled configuration is accepted. */
const uuid = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
const whole = (value, min) => Number.isSafeInteger(value) && value >= min;

export function disabledConfiguration(value) {
  if (!value || typeof value !== "object" || Array.isArray(value)
      || Object.keys(value).sort().join(",") !== "collection_enabled,expires_at,paused,policy_version,sources"
      || !whole(value.policy_version, 1) || !whole(value.expires_at, 0) || typeof value.paused !== "boolean"
      || value.collection_enabled !== false || !Array.isArray(value.sources) || value.sources.length > 16) return false;
  const seen = new Set();
  for (const item of value.sources) {
    if (!item || typeof item !== "object" || Array.isArray(item)
        || Object.keys(item).sort().join(",") !== "capability,kind,owner_paused,paused,revision,scopes,source_id"
        || typeof item.source_id !== "string" || !uuid.test(item.source_id) || seen.has(item.source_id)
        || !["browser", "windows"].includes(item.kind) || !whole(item.revision, 1)
        || typeof item.owner_paused !== "boolean" || item.paused !== true || item.capability !== "unverified"
        || !Array.isArray(item.scopes) || item.scopes.length !== 0) return false;
    seen.add(item.source_id);
  }
  return true;
}
