/** Pure bookkeeping only: the caller must establish trusted observations. */
export type Observation = {
  tabId: number;
  navigationId: number;
  focused: boolean;
  visible: boolean;
  active: boolean;
  unlocked: boolean;
  idle: boolean;
  allowed: boolean;
  private: boolean;
};

export type Interval = { tabId: number; navigationId: number; start: number; end: number };
export type State = { tabId: number; navigationId: number; start: number; observed: number };
export type Transition = { state: State | null; closed: Interval[] };

const MAX_GAP = 15_000;
const MAX_INTERVAL = 15 * 60 * 1000;

const validNumber = (value: unknown): value is number =>
  typeof value === "number" && Number.isSafeInteger(value) && value >= 0;

function eligible(value: Observation | null): value is Observation {
  return value !== null && typeof value === "object" && validNumber(value.tabId) && validNumber(value.navigationId)
    && value.focused === true && value.visible === true && value.active === true
    && value.unlocked === true && value.idle === false && value.allowed === true && value.private === false;
}

export function transition(previous: State | null, observation: Observation | null, now: number, maxGap: number): Transition {
  if (!validNumber(now) || !validNumber(maxGap) || maxGap === 0 || maxGap > MAX_GAP
    || (previous !== null && (!validNumber(previous.tabId) || !validNumber(previous.navigationId)
      || !validNumber(previous.start) || !validNumber(previous.observed) || previous.observed < previous.start
      || previous.observed - previous.start >= MAX_INTERVAL || now < previous.observed))) {
    return { state: null, closed: [] };
  }
  const gap = previous !== null && now - previous.observed > maxGap;
  if (!gap && previous !== null && eligible(observation) && previous.tabId === observation.tabId
      && previous.navigationId === observation.navigationId) {
    if (now - previous.start < MAX_INTERVAL) return { state: { ...previous, observed: now }, closed: [] };
    const end = previous.start + MAX_INTERVAL;
    return { state: { ...previous, start: end, observed: now },
      closed: [{ tabId: previous.tabId, navigationId: previous.navigationId, start: previous.start, end }] };
  }
  const end = previous !== null && gap ? previous.observed : now;
  const closed: Interval[] = [];
  if (previous !== null && end > previous.start) {
    const split = Math.min(end, previous.start + MAX_INTERVAL);
    closed.push({ tabId: previous.tabId, navigationId: previous.navigationId, start: previous.start, end: split });
    if (end > split) closed.push({ tabId: previous.tabId, navigationId: previous.navigationId, start: split, end });
  }
  const state = eligible(observation)
    ? { tabId: observation.tabId, navigationId: observation.navigationId, start: now, observed: now }
    : null;
  return { state, closed };
}
