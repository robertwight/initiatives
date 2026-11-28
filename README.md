# Initiatives

A deliberately small project-tracking model for assistant bots.

An initiative is a name, one owner, a done line, and an ordered list of steps. Order is the only dependency. The question the model answers is: whose move is it, and is that clock fresh, slowing, or stuck?

It is MIT licensed and has no runtime dependencies. A host installs it, points it at a JSON file, and shares that file between bots.

## Install

Python 3.10 or newer.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install .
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

Ids are slugs of the name: lowercase, punctuation turned into hyphens. The first `move` is Quinn, waiting on the photo archive. Grouping the in-progress record at position 1 put the ball there. The second `move` is Ada, on "Write the draft".

The same calls exist on `Store`:

```python
from initiatives import Store

store = Store("guide.json")
guide = store.create_initiative(
    "Publish the field guide",
    owner="Ada",
    owner_type="user",
    done_line="The guide is on the site and a colleague can follow it without asking.",
    by="Ada",
)
store.add_step(
    guide.id,
    "Write the draft",
    owner="Ada",
    owner_type="user",
    deliverable="Field guide",
    by="Ada",
)
for move in store.whose_move():
    print(move.whose, move.step_name, move.staleness)
```

`initiatives --json` prints the record instead of the id. `initiatives show <id>` prints one record. For an initiative, that view also includes its steps in order. The file itself stays a flat list.

## The record

Every row in the file is one record.

| Field | Meaning |
| --- | --- |
| `id`, `name` | Stable id, and a single-line name |
| `kind` | `initiative` or `record` |
| `owner`, `owner_type` | One owner. Type is `user`, `bot`, or `external` |
| `status` | `todo`, `doing`, `waiting`, `paused`, `blocked`, `done` |
| `note` | One-line summary. `notes` is a list of sentences, not sub-steps |
| `by`, `changed` | Who last changed it, and when |
| `done_on` | Set only when status is `done` |
| `unverified` | The host has not checked this row. Imports set it |
| `initiative_id`, `order` | Set together when a record is a step. Order starts at 1 |
| `waiting_on` | One plain-words phrase, and only while status is `waiting` |
| `since` | When the current clock started |
| `optional` | An optional step does not hold the ball |
| `deliverable` | The name of what the step produces. Done means it exists |
| `done_line` | Initiatives only. The sentence that says it is finished |
| `slowing_days`, `stuck_days` | Initiatives only. Default 14 and 30 |

A free-range record has no `initiative_id`. Group it later, including while it is already `doing`.

```json
{
  "version": 1,
  "items": []
}
```

## Rules

- After the first required step that is not done, later required steps stay `todo`. That is the whole dependency model.
- `waiting` needs one phrase. Leaving `waiting` clears it. The owner does not change.
- An initiative does not close itself. When the required steps are done, whose-move is `confirm close`. Mark the initiative done yourself.
- A paused or done initiative stops every clock under it. Resume starts them again, so the pause does not count.
- `blocked` still ages. It is a status, not a kind of staleness.
- Timestamps are ISO-8601 with an offset. `Z` is stored as `+00:00`. Naive times are rejected. The offset you wrote is the offset that is stored.

Whose-move returns one `Move` per open initiative, plus free-range records that are not done. `staleness` is `fresh`, `slowing`, `stuck`, or null when the clock is stopped. Fourteen whole days is slowing. Thirty is stuck. Set a different pair on the initiative.

## Store

`Store` keeps one JSON file. Mutations take a POSIX `flock` for the whole read-modify-write, then replace the file atomically. A crashed process releases the lock. Several bots can share one file on a local Linux filesystem.

```python
with store.exclusive():
    current = store.get(item_id)
    store.update(item_id, by="Ada", note="Counted")
```

Hold `exclusive()` when one bot's decision is a read followed by a write. Do not take it from inside a privacy hook.

## Privacy

Filters are not part of the model. Pass a hook. If any record in an initiative is hidden, the whole initiative is hidden, so a filter cannot leak whose move by omission.

```python
class HideExternal:
    def visible(self, item, viewer):
        return item.owner_type != "external"

store.whose_move(viewer="Ada", hook=HideExternal())
```

## Event-log adapter

`initiatives import-eventlog events.json` reads a JSON list and inserts free-range records. It opens the source read-only and does not write it back.

| Source status | Record |
| --- | --- |
| `Open` | `todo` |
| `In progress` | `doing` |
| `Waiting on <person>` | `waiting`, owner and `waiting_on` set to that person |
| `Resolved` | `done` |

`date` and `time` have no zone. They are read in the offset of `changed`. Every imported row is `unverified`, with `owner_type` `user`, until someone runs `initiatives verify <id> --by <name>`. See `examples/eventlog.json`.

## Not in this framework

Dependency graphs and dependency types, lag, critical path, baselines, percent complete, sub-steps, Kanban, and Gantt. Also not in V1: proposals, due dates, and a UI. Those belong to the host.

## Tests

```bash
python -m unittest discover -s tests -v
```

`DESIGN.md` records the calls V1 made. `CONTRIBUTING.md` says what not to add.
