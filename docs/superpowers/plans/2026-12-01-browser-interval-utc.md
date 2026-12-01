# PC-007 Browser Interval UTC Conversion Plan

**Goal:** Convert a completed monotonic browser interval to bounded UTC timestamps without inventing time across observed clock discontinuities.

**Architecture:** A pure function accepts one completed interval and two caller-supplied wall/monotonic samples bracketing it. It rejects invalid, reversed, distant or inconsistent samples, maps the interval from the first anchor, and reports the second wall sample as the observed time only if it does not precede the mapped end. No collector, storage, network or policy decision is registered. A future trusted adapter remains responsible for taking timely samples, session boundaries and authorization.

**Tests:** Synthetic exact UTC conversion, timezone-independent UTC boundary, bounded positive clock drift, rollback, forward jump, missing/remote anchors, invalid duration and representable dates. Validate exact millisecond duration and ISO UTC format, with no emitted result on failure.

**Checks:** Node tests, strict TypeScript and existing frontend tests. Record that jumps between samples, clocks that stop during sleep, actual DST grouping, MV3 lifecycle and production adapter trust are not established.
