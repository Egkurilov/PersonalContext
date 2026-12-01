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
export type Transition = { state: State | null; closed: Interval | null };

const validNumber = (value: unknown): value is number =>
  typeof value === "number" && Number.isSafeInteger(value) && value >= 0;

function eligible(value: Observation | null): value is Observation {
  return value !== null && validNumber(value.tabId) && validNumber(value.navigationId)
    && value.focused === true && value.visible === true && value.active === true
    && value.unlocked === true && value.idle === false && value.allowed === true && value.private === false;
}

export function transition(previous: State | null, observation: Observation | null, now: number): Transition {
  if (!validNumber(now) || (previous !== null && now < previous.observed)) {
    return { state: null, closed: null };
  }
  if (previous !== null && eligible(observation) && previous.tabId === observation.tabId
      && previous.navigationId === observation.navigationId) {
    return { state: { ...previous, observed: now }, closed: null };
  }
  const closed = previous !== null && now > previous.start
    ? { tabId: previous.tabId, navigationId: previous.navigationId, start: previous.start, end: now }
    : null;
  const state = eligible(observation)
    ? { tabId: observation.tabId, navigationId: observation.navigationId, start: now, observed: now }
    : null;
  return { state, closed };
}
