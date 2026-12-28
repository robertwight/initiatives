# Decisions

SPEC V1.4 is the model. The V1.4 review settles the library shape where the spec left a choice. What follows is what the code does.

## Settled by the spec

- One record. A step is that record plus its place in order, `waiting_on`, `notes`, `since`, and `optional`. An initiative is that record plus a `done` line and ordered children.
- A free-range record becomes a step by gaining a `parent`. It is not copied.
- Statuses are `todo`, `doing`, `waiting`, `paused`, `blocked`, `done`. There is no dropped status.
- Whose move is the first step that is not done and not optional. If there is no such step, the initiative is ready to close.
- Nothing closes on its own. Closing sets the initiative to `done`, sets `done_on`, and stores the one-line outcome in `note`. The Store refuses to close an initiative until every required step is done. The CLI also refuses to close an initiative without `--confirmed-by <name>` and appends `close confirmed by <name>` to the note. The Python `Store` does not check that confirmation; a host calling it directly owns the close card.
- Order is the dependency. The only other dependency is one plain-words `waiting_on`. It clears when the status leaves `waiting`. The library does not clear it by reading the phrase.
- `deliverable` is optional. Done means that named thing exists. The file is not stored.
- The current step ages from `since`, whatever its status. Other `doing`, `waiting`, and `blocked` steps age from their own `since`. Age is the calendar-day count in America/New_York, not floored elapsed seconds.
- Optional steps, later `todo` steps, and `done` steps do not go stale. A paused step does not age. A paused initiative stops every clock under it.
- `stale_days` is `[yellow, red]`. Defaults are 14 and 30, stored on the initiative.
- Color precedence is done, paused, blocked, yellow or red, then the owner: `blue` user, `gray` bot, `dark` external.
- `note` is the latest one-line note. `notes` are the sentences inside a step, not sub-steps.
- One owner. Ids are stable. Removing a done step is refused. Removing the only required step is refused.
- `started_by` is `user` or `bot`. `request` is the original ask.

## Settled by the review

- An initiative's status is only `doing`, `paused`, or `done`. `todo`, `waiting`, and `blocked` are rejected on an initiative. Steps still use all six.
- Timestamps inside the library are ISO-8601 with a numeric offset. The spec samples carry an offset.
- The event-log phrase `Waiting on <person>` maps to `waiting`, with that person as owner and as `waiting_on`. It does not map to `doing`.
- `Unverified` in the source is a status. It becomes `todo` with `unverified` true. Other mapped rows are not unverified.
- Two owners in a source field (`Ada / Quinn`) keep the first. The rest go in the note. The source file is not rewritten.
- `Open` and `new` map to `todo`. `In progress` maps to `doing`. `Resolved`, `handled`, and `closed` map to `done` with `done_on`.
- Privacy rules are an `OwnerHook` the host passes in. The core returns every record.
- Whose-move and the color are library results. Drawing the bar is not.

## Display, don't store

Dates belong to the host calendar and its routines. The framework links and displays. It does not copy a date onto the record.

- There is no due field.
- An optional `links` list holds plain refs, `{"source": "key-events", "ref": "evt-outline"}` or `{"source": "calendar", "ref": "sign-docs"}`. A link that carries a date is rejected.
- `since` is when the status last changed inside the framework. The event-log adapter sets it from the row's `changed` time, not from `date` and `time`.
- **Due dates come only from calendar events and routines.** Links with source `calendar` or `routine` are read by a `DateProvider`. `DateProvider.linked_date` is read-only. `annotate` calls it at render time. `show`, `list`, and `move` print the label (for example `due Dec 9`) and an urgency color. Nothing from that read is written back.
- **Key Events links are context.** A `ContextProvider` reads the linked row's date and title and `show` prints them. It never supplies a due date or urgency, because a log row's `date` is when something was logged or opened, not a deadline. (Linking one Key Events row as a due date turned a whole plan red in the dry run.)
- Urgency is red on the due day or after it, and yellow for the next 7 days. A step with no date of its own inherits the soonest date of a later required step that is not done, because that later step is waiting on it. Optional later steps do not pass urgency backward. This is computed when drawing, not stored.
- `CalendarFileProvider` is the simple file-based due-date provider: an `.ics` export or a JSON list of `{"id", "title", "due"}`, passed with `--dates` or `INITIATIVES_DATES`. It skips recurring ICS items, because a series' first `DTSTART` is not its next run; a host that owns routines exports the next run as JSON. A host with a live calendar implements `DateProvider` itself.
- `KeyEventsContext` is the context provider for a key-events JSON file, passed with `--context` or `INITIATIVES_CONTEXT`. Both readers open files read-only.

## Time zone

Stored timestamps stay timezone-aware ISO-8601. `now` and the local zone come from the host: `datetime.now().astimezone()`, unless the caller passes `zone`. There is no timezone setting in the store. The event-log importer reads a zone-less `changed` time (the Key Events format is `2026-11-26 02:08 PM`) in that same host zone, or in `--zone`, and stores it with an offset.

## Left out on purpose

`pending` and `log` stay out of the library. Proposals and the change list are host concerns. Removing a step clears `parent` and leaves the record in the store. There is no dropped status.

## Still a design call

The spec's example nests `steps` inside the initiative. The store is a flat list with `parent` and `order`, so grouping does not copy the record. `order` is the place in that list. It changes when a step is inserted. The id does not.

A `doing`, `waiting`, or `blocked` record with no parent ages on the default 14 and 30 days.

Resuming a paused initiative sets `since` to now on the clocks that run, so the paused time does not count.

A record that is already past `todo` can join an initiative only at or before the first unfinished required step.

An imported row's `owner_type` is `user` unless its owner is on the host's bot list (`bots=`, `--bot`, `--bots-file`, or `INITIATIVES_BOTS`), which makes it `bot`. A short `resolved` value such as `Nov 2` becomes `done_on`, using the year of `changed`. That is the framework's done time, not a due date.

The file lock is POSIX `flock`, held across the read and the write. The replace is atomic.

`kind` is `initiative` or `record`. The yellow window for a linked date is 7 days.

Demote and `update --optional` refuse the last **open** required step: done steps do not count, so an initiative cannot become closable while work is open. A done step can be demoted while another required step remains. An initiative always keeps at least one required step. Demoting the current step hands the move to the next owner, and the CLI warns on stderr. `remove` and `group` follow the same open-step rule. Promote and demote record `by` and `changed`. Whose-move is recomputed from the new order and the required steps.
