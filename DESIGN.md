# Decisions

SPEC V1.4 is the model. The V1.4 review settles the library shape where the spec left a choice. What follows is what the code does.

## Settled by the spec

- One record. A step is that record plus its place in order, `waiting_on`, `notes`, `since`, and `optional`. An initiative is that record plus a `done` line and ordered children.
- A free-range record becomes a step by gaining a `parent`. It is not copied.
- Statuses are `todo`, `doing`, `waiting`, `paused`, `blocked`, `done`. There is no dropped status.
- Whose move is the first step that is not done and not optional. If there is no such step, the initiative is ready to close.
- Nothing closes on its own. Closing sets the initiative to `done`, sets `done_on`, and stores the one-line outcome in `note`.
- Order is the dependency. The only other dependency is one plain-words `waiting_on`. It clears when the status leaves `waiting`. The library does not clear it by reading the phrase.
- `deliverable` is optional. Done means that named thing exists. The file is not stored.
- The current step ages from `since`, whatever its status. Other `doing`, `waiting`, and `blocked` steps age from their own `since`.
- Optional steps, later `todo` steps, and `done` steps do not go stale. A paused step does not age. A paused initiative stops every clock under it.
- `stale_days` is `[yellow, red]`. Defaults are 14 and 30, stored on the initiative.
- Color precedence is done, paused, blocked, yellow or red, then the owner: `blue` user, `gray` bot, `dark` external.
- `note` is the latest one-line note. `notes` are the sentences inside a step, not sub-steps.
- One owner. Ids are stable. Removing a done step is refused. Removing the only required step is refused.
- `started_by` is `user` or `bot`. `request` is the original ask.

## Settled by the review

- An initiative's status is only `doing`, `paused`, or `done`. `todo`, `waiting`, and `blocked` are rejected on an initiative. Steps still use all six.
- Timestamps inside the library are ISO-8601 with a numeric offset. The spec's sample `"2026-11-26 14:20"` is not accepted.
- The event-log phrase `Waiting on <person>` maps to `waiting`, with that person as owner and as `waiting_on`. It does not map to `doing`.
- `Unverified` in the source is a status. It becomes `todo` with `unverified` true. Other mapped rows are not unverified.
- Two owners in a source field (`Ada / Quinn`) keep the first. The rest go in the note. The source file is not rewritten.
- `Open` and `new` map to `todo`. `In progress` maps to `doing`. `Resolved`, `handled`, and `closed` map to `done` with `done_on`.
- Privacy rules are an `OwnerHook` the host passes in. The core returns every record.
- Pages, decision cards, copyable change lines, the morning brief, and `pending` / `log` stay out of the core. The spec shows them on the example object. The review keeps them as wrappers.
- Whose-move and the color are library results. Drawing the bar is not.

## Still a design call

The spec's example nests `steps` inside the initiative. The store is a flat list with `parent` and `order`, so grouping does not copy the record. `order` is the place in that list. It changes when a step is inserted. The id does not.

Removing a step clears `parent` and leaves the record in the store. The spec would also keep a log line. The log is not in the core, so the record itself is what remains.

A `doing`, `waiting`, or `blocked` record with no parent ages on the default 14 and 30 days. The spec states those thresholds per initiative.

Resuming a paused initiative sets `since` to now on the clocks that run, so the paused time does not count.

A record that is already past `todo` can join an initiative only at or before the first unfinished required step. That is how a bar starts mid-stream without a later step looking started.

An imported row's `owner_type` is `user` until someone changes it. A short source date such as `Nov 2` uses the year of `changed`, and the previous year if that date would fall after `changed`.

The file lock is POSIX `flock`, held across the read and the write. The replace is atomic.

`kind` is `initiative` or `record`, so a flat file can tell them apart. The spec's example uses structure instead of a tag.

## Still open

The exclusion list allows "one optional due date per step at most." The data model has no due field, and the review says the base item has no place for a log row's event time. V1 does not add a due field.

On a log row, `date` and `time` are when the event happened or when it comes due. For `doing`, `waiting`, and `done`, the adapter stores that instant on `since`. A due date in that position starts the staleness clock from the wrong moment. `todo` rows (open, new, unverified) leave `since` empty, so a due date on an open row is not stored.

"The last required step" is read as the only required step: an initiative always keeps one required step. It is not "the last step in the list."
