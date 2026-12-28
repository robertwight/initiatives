# Initiatives for Grok Bots

A one-bar project framework for AI assistants. It distills Gantt charts and Kanban boards into one idea:

> Every initiative is a goal, a done line, and one bar of owned steps. The bar tells you whose move it is.

This repository is the V1 library: plain Python, JSON on disk, no runtime dependencies. Free to use, fork, and adapt under the [MIT License](LICENSE) (copyright 2026 Rob Wight). Source: <https://github.com/robertwight/initiatives>. The full model is in [SPEC.md](SPEC.md).

## Five core rules

1. **A task stays a task.** Start an initiative only when the work has more than one owner or hand-off, takes more than about a week, and has a one-sentence done line.
2. **Compress, then compress again.** Use about 3 to 5 broad steps, each a verb plus a noun ("Create docs → Sign docs → Scan docs → Confirm set"). Detail lives inside a step as short notes. Merge before you add.
3. **Write like the bot already does.** Plain, short sentences. Lead with whose move it is. At most 3 options plus a write-in, with the recommended one first. The library adds no writing rules.
4. **One record.** A step, an initiative, an event-log row, and an inbox item share one shape: `id`, `name`, `owner`, `owner_type`, `status`, `note`, `by`, `changed`, optional `done_on`, optional `unverified`. A step adds `parent`, `order`, `deliverable`, `waiting_on` (one at most), `notes`, `since`, and `optional`. An initiative adds `done`, `started_by`, `request`, and `stale_days`. A record may also hold `links` (`source` and `ref` only). "Whose move" is the first step that is not done and not optional.
5. **Waiting is the only dependency.** Order is the plan. A step may name one plain-words wait: a person, a document, a date, or the previous step's deliverable. No links, lag, types, or graphs.

## Why

Project tools ask people to maintain charts. With an assistant, you say what you want in chat. The bot drafts the steps, keeps the record current, and asks only when a decision is yours.

## How it works

1. **Start.** Work starts as a task. When it turns into a back-and-forth with more than one owner, the bot asks: "This is turning into a project. Want me to track it?"
2. **Define done.** One sentence on what it delivers. The field is `done`.
3. **Plan steps.** Steps grow as the work reveals them, about 3 to 5 broad ones, each with an owner (you, a bot, or an outside party). No full plan up front.
4. **Adjust.** Rename a step, insert one, take one off the initiative, or reopen one. Inserting, removing, changing the done line, and closing wait for the user. Routine status changes are just writes.
5. **Close.** When the last required step is done, whose-move says `confirm close`. You confirm. Nothing closes on its own. The outcome is the initiative's one-line `note`. On the command line, closing an initiative (`done` or `status ... done`) is refused unless you pass `--confirmed-by <name>`, the person who said yes; the name is added to the note. Steps need no flag.

An initiative's own status is only `doing` (active), `paused`, or `done` (closed). Steps use the full set: `todo`, `doing`, `waiting`, `paused`, `blocked`, `done`.

## Install

Python 3.10 or newer.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install .
```

From a checkout, without installing, `bin/initiatives` sets `PYTHONPATH` to `src` so the package imports:

```bash
bin/initiatives --help
```

## Quickstart

```bash
export INITIATIVES_STORE=./guide.json

initiatives create-initiative "Publish the field guide" \
  --owner Ada --owner-type user \
  --done-line "The guide is on the site and a colleague can follow it without asking." \
  --by Ada

initiatives add-step publish-the-field-guide "Write the draft" \
  --owner Ada --owner-type user --deliverable "Field guide" --by Ada

initiatives add-record "Collect figure sources" \
  --owner Quinn --owner-type external --status doing --by Ada

initiatives group collect-figure-sources \
  --initiative publish-the-field-guide --order 1 --by Ada

initiatives waiting collect-figure-sources --on "the photo archive" --by Quinn
initiatives move

initiatives done collect-figure-sources --by Quinn
initiatives move
```

Ids are slugs of the name. The first `move` is Quinn, waiting on the photo archive, because the in-progress record joined at position 1. The second is Ada, on "Write the draft". `--done` is the same flag as `--done-line`.

```python
from initiatives import Store

store = Store("guide.json")
guide = store.create_initiative(
    "Publish the field guide",
    owner="Ada",
    owner_type="user",
    done="The guide is on the site and a colleague can follow it without asking.",
    by="Ada",
)
for move in store.whose_move():
    print(move.whose, move.step_name, move.color, move.age_days)
```

## The bar

The library does not draw the bar. `Move.color` is the color a host should paint:

| Token | Means |
| --- | --- |
| `green` | Done |
| `blue` | A user's step, when nothing above applies |
| `gray` | A bot's step |
| `dark` | An outside party's step |
| `red` | Blocked, or past the red day (default 30) |
| `yellow` | Past the yellow day (default 14), and not red |
| `paused` | Paused. The clock stops |

Precedence is done, then paused, then blocked, then yellow or red, then the owner color. The current step is the tall one. Later steps fade. Optional steps are dashed, and they never go yellow or red from age. `stale_days` is `[yellow, red]`, default `[14, 30]`, set on the initiative. Age `0` reads as "started today".

## What's deliberately not here

Dependency links or types, lag, critical path, baselines, resource leveling, percent-complete estimates, sub-steps, a dates grid, and Kanban columns. Order is the plan, waiting is the only dependency, and color is the status.

Pages, decision cards, copyable change lines, and a morning brief are the host's. The library stores the record and answers whose move it is.

## Data model

See [SPEC.md](SPEC.md). On disk the store is one flat list, version 1, so a free-range record can gain a `parent` later without being copied. `order` is its place among siblings and starts at 1. Ids are never renumbered. `show` prints an initiative with its steps nested, as plain text by default or as the full record with `--json`; that nesting is a view, not the file.

Timestamps are ISO-8601 with a numeric offset. `Z` is stored as `+00:00`. A time with no zone is rejected when stored; the event-log importer assigns the host zone first. "Now" uses the host's local zone, unless the caller passes `zone`.

Dates are not stored, and **due dates come only from calendar events and routines**. `since` is when the status last changed. A record may link to a host row with `links`, and a display reads it at render time. Nothing it reads is written back.

- **Calendar or routine link** (`{"source": "calendar", "ref": "sign-docs"}` or `"source": "routine"`): `--dates FILE` reads a calendar export (`.ics`, or a JSON list of `{"id", "title", "due"}`) and prints `due Dec 9`. Urgency is red if that day has arrived, yellow for the next 7 days, and a step inherits the soonest date of a later required step. A recurring ICS item is skipped; export a routine's next run as JSON. The host can also pass its own `DateProvider`.
- **Key Events link** (`{"source": "key-events", "ref": "evt-review"}`): `--context events.json` makes `show` print the row's date and title as **context**. It is never a deadline and never turns yellow or red.

```bash
initiatives link proofread --source calendar --ref sign-docs --by Ada
initiatives link proofread --source key-events --ref evt-review --by Ada
initiatives show publish-the-field-guide --dates calendar.ics --context events.json
```

Set `INITIATIVES_DATES` and `INITIATIVES_CONTEXT` to avoid repeating the flags.

```bash
initiatives step add publish-the-field-guide "Collect figures" \
  --owner Quinn --owner-type external --by Ada --before write-the-draft
initiatives step promote sketch-a-cover --by Ada
initiatives step demote sketch-a-cover --by Ada
```

`step add` also takes `--after` or `--at N`. Orders are renumbered. Whose-move follows the new order. An optional step can be promoted. Demoting the last open required step is refused; done steps do not count.

`examples/eventlog.json` is a synthetic log. `initiatives import-eventlog` reads it and does not write it back. A `changed` time with no zone, such as `2026-11-26 02:08 PM` (the Key Events format), is read in this computer's local zone. Pass `--zone America/New_York` (or any IANA name) to override it.

Imported owners are `user` unless you name the bots: `--bot North` (repeat it), `--bots-file bots.txt` (one name per line, `#` comments, or a JSON list), or `INITIATIVES_BOTS=North,Other`. Matching ignores case. The Python call is `load_eventlog(path, bots=["North"])`.

```bash
initiatives import-eventlog examples/eventlog.json --bot North
```

Set `INITIATIVES_STORE` to pick the store file (the library's `Store()` reads it too). The default is `./initiatives.json`, so a command run from another folder would start a new store; the CLI prints `created a new store at <path>` the first time it makes one.

| Source status | Record |
| --- | --- |
| Open, new | `todo` |
| In progress | `doing` |
| Waiting on &lt;person&gt; | `waiting`, owner and `waiting_on` set to that person |
| Resolved, handled, closed | `done`, with `done_on` |
| Unverified | `todo`, `unverified` true |

A source owner written as `Ada / Quinn` keeps Ada and puts Quinn in the note. One owner per item.

## Building on Grok Bots

- Chat is the input.
- A Page is the view. This library is the file behind it.
- Decision widgets handle edits that change the plan's shape.
- A daily routine reads `color` and speaks up when it changes.
- The task list holds anything too small to be an initiative. Group those records later with `group`.

## Tests

```bash
python -m unittest discover -s tests -v
```

`DESIGN.md` says which choices the spec and the V1.4 review settled.

## Known issues

From the pilot:

- **Importer owner type.** With no bot list, every imported owner is `user`, including bots. Name the bots with `--bot`, `--bots-file`, or `INITIATIVES_BOTS` so those rows import as `bot`.
- **Close confirmation.** The command line refuses to close an initiative without `--confirmed-by`. The Python `Store` has no owner-OK gate: `mark_done` on an initiative closes it once every required step is done. A host calling the Store owns the close card.
- **Temp cleanup and bracket filenames.** Orphan cleanup used to match temp files with glob, so a store named `guide[1].json` could miss its own orphans and touch another store's. That nit is fixed: cleanup matches by literal prefix and suffix.
- **Write-side caveat.** In the pilot, `update`, `waiting`, and `done` were not exercised against a real moving initiative. Read paths (`show`, `move`, import) were. Treat a write on a live plan as less proven than a read.

## Contributing

Issues and pull requests are welcome. Please keep it simple: a new feature should remove more complexity than it adds. See [CONTRIBUTING.md](CONTRIBUTING.md).

## License

[MIT](LICENSE). Copyright 2026 Rob Wight.
<https://github.com/robertwight/initiatives>
