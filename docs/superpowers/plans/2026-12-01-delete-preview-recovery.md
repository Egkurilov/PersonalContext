# PC-003 deletion preview during recovery

FR-07 requires affected data to be hidden immediately. A marker can be durable
while reconciliation has failed and the original row remains. The owner preview
must not return a stale count or start a new confirmed deletion while recovery
is pending. Fail closed without exposing whether the row exists.

1. Reproduce a synthetic marker followed by reconciliation failure and assert
   preview and confirmation return unavailable; no second marker is appended.
2. Capture and recheck a latch generation only while no protected recovery is
   pending, both inside the writer and immediately before the HTTP response.
   Recheck after the preflight of confirmed deletion as well.
3. Exercise interruption between snapshot and response, normal paused state,
   existing deletion/retention tests, and document remaining race boundaries.
4. Reject expired target events and content, then recheck the nearest expiry
   after the writer snapshot; test expiry at both preview and confirmation.
5. Exercise marker reconciliation through a restarted synthetic application
   lifespan; this is not a process-kill or installed-app recovery test.
