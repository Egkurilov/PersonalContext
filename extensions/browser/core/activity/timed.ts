/** Pure composition only; callers must supply trusted, authorized observations. */
import { transition } from "./transition.ts";
import type { Observation, State } from "./transition.ts";
import { toUtcInterval } from "./utc.ts";
import type { ClockSample, UtcInterval } from "./utc.ts";

export type TimedState = { active: State; anchor: ClockSample; last: ClockSample };
export type TimedInterval = UtcInterval & { tabId: number; navigationId: number };
export type TimedResult = { state: TimedState | null; closed: TimedInterval[] };
const empty = (): TimedResult => ({ state: null, closed: [] });
const whole = (value: unknown): value is number => typeof value === "number" && Number.isSafeInteger(value) && value >= 0;
const valid = (sample: ClockSample): boolean => !!sample && whole(sample.mono) && whole(sample.wall) && sample.wall <= 253_402_300_799_999;

export function advance(previous: TimedState | null, observation: Observation | null, sample: ClockSample, maxGap: number): TimedResult {
  try {
    if (!sample || !whole(maxGap) || maxGap < 1 || maxGap > 15_000) return empty();
    const now = { mono: sample.mono, wall: sample.wall };
    if (!valid(now)) return empty();
    if (previous !== null) {
      const { active, anchor, last } = previous;
      if (!active || !valid(anchor) || !valid(last) || active.observed !== last.mono || anchor.mono > active.start
          || active.start - anchor.mono > 15_000 || now.mono < last.mono || now.wall < last.wall
          || Math.abs((now.wall - last.wall) - (now.mono - last.mono)) > 2_000
          || (active.observed > active.start && !toUtcInterval({ start: active.start, end: active.observed }, anchor, last))) return empty();
    }
    const changed = transition(previous?.active ?? null, observation, now.mono, maxGap);
    const closed: TimedInterval[] = [];
    if (previous !== null) {
      const gap = now.mono - previous.last.mono > maxGap;
      for (let index = 0; index < changed.closed.length; index++) {
        const item = changed.closed[index];
        const value = toUtcInterval(item, index === 0 ? previous.anchor : previous.last, gap ? previous.last : now);
        if (!value) return empty();
        closed.push({ tabId: item.tabId, navigationId: item.navigationId, ...value });
      }
    }
    if (!changed.state) return { state: null, closed };
    const continuing = previous !== null && changed.state.tabId === previous.active.tabId
      && changed.state.navigationId === previous.active.navigationId && now.mono - previous.last.mono <= maxGap;
    const anchor = continuing ? (changed.state.start === previous.active.start ? previous.anchor : previous.last) : now;
    if (changed.state.start < now.mono && !toUtcInterval({ start: changed.state.start, end: now.mono }, anchor, now)) return empty();
    return { state: { active: changed.state, anchor: { ...anchor }, last: now }, closed };
  } catch { return empty(); }
}
