/** Pure conversion only; samples do not establish consent, provenance or trusted time. */
export type ClockSample = { mono: number; wall: number };
export type UtcInterval = { started_at: string; ended_at: string; observed_at: string; duration_ms: number };

const MAX_DATE = 253_402_300_799_999;
const MAX_INTERVAL = 900_000;
const MAX_SAMPLE_GAP = 15_000;
const MAX_DRIFT = 2_000;
const whole = (value: unknown): value is number => typeof value === "number" && Number.isSafeInteger(value) && value >= 0;

export function toUtcInterval(interval: { start: number; end: number }, before: ClockSample, after: ClockSample): UtcInterval | null {
  try {
    if (!interval || !before || !after) return null;
    const { start: startMono, end: endMono } = interval;
    const { mono: firstMono, wall: firstWall } = before;
    const { mono: lastMono, wall: lastWall } = after;
    if (!whole(startMono) || !whole(endMono) || !whole(firstMono) || !whole(lastMono) || !whole(firstWall) || !whole(lastWall)
        || firstWall > MAX_DATE || lastWall > MAX_DATE || endMono <= startMono
        || endMono - startMono > MAX_INTERVAL || firstMono > startMono || lastMono < endMono
        || startMono - firstMono > MAX_SAMPLE_GAP || lastMono - endMono > MAX_SAMPLE_GAP
        || lastMono < firstMono || lastWall < firstWall) return null;
    const expected = firstWall + (lastMono - firstMono);
    const start = firstWall + (startMono - firstMono);
    const end = start + (endMono - startMono);
    if (!whole(expected) || !whole(start) || !whole(end) || end > MAX_DATE || lastWall < end
        || Math.abs(lastWall - expected) > MAX_DRIFT) return null;
    return { started_at: new Date(start).toISOString(), ended_at: new Date(end).toISOString(),
      observed_at: new Date(lastWall).toISOString(), duration_ms: endMono - startMono };
  } catch { return null; }
}
