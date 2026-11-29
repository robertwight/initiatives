# Initiatives: a one-bar project framework for Grok Bots
**Spec V1.4** · Nov 27, 2026. Earlier versions are in `backups/` (V1.0–V1.3) and in `SPEC.v0.2-*.md`.

## The idea in one line
Every initiative is a goal, a done line, and one bar of owned steps. The bar tells you whose move it is.

That keeps what a Gantt chart gives you (order, and who owns each piece) and what a Kanban board gives you (status at a glance), and leaves out the rest.

## Core rule 1: a task stays a task
Most work is a task. Big project tools fall into a trap: everything becomes a project and gets complex at once, hard to read and hard to remember. This framework pushes the other way.

**Rule of thumb.** Start an initiative only when the user asks for one or approves a proposal, **and** all three are true:
1. **Hand-offs:** it needs more than one owner, or it passes between people, bots, or outside parties.
2. **Time:** it will take more than about a week.
3. **Done line:** you can say in one sentence what "done" looks like.

If any one fails, keep it a task.

**Grow by conversation; don't plan up front.** One ask starts a task ("write a short field guide"). The bot's answer creates the next move, often the user's ("list the chapters"). Each answer adds a step, and the done line often becomes clear after a few rounds. When a task turns into a back-and-forth with more than one owner, the bot asks: "This is turning into a project. Want me to track it?" After that, it adds the next step as the work reveals it.

## Core rule 2: compress, then compress again
- **About 3 to 5 broad steps.** Each step name is a short verb plus a noun: "Create docs", "Sign docs", "Scan docs", "Confirm set".
- **Detail lives inside a step,** as short notes (who to book, what to check), not as more steps.
- **Merge before you add.** Before the lead bot proposes a new step, it checks whether a note on an existing step will do.
- **Propose merges.** When a plan grows past 5 steps, the lead bot proposes merging steps (as a decision card).

Example of compression, before and after:
- Before (9 steps): pick a title, list the chapters, outline chapter 1, outline chapter 2, write the draft, find figures, ask for a review, apply the notes, publish the guide.
- After (4 steps): **Outline the guide → Write the draft → Review the draft → Publish the guide.** Chapter lists, figures, and review notes live inside the steps.

## Core rule 3: write like the bot already does
The framework rides on the assistant's existing concise style. It adds no new writing rules, so it needs no extra training.
- Plain, short sentences. No jargon.
- Lead with the answer: whose move it is, then the rest.
- Step names are a verb plus a noun.
- Decision cards offer at most 3 options plus a write-in, with the recommended one first. Each option gets one short line of explanation.
- Compress before adding: fewer steps, fewer words.

## Core rule 4: one record
Everything is the same record. Inspired by a team event log that already tracked the same fields.

**Base item** (every layer reuses it):
| Field | Means |
|---|---|
| `id` | Stable id; never renumbered |
| `name` | Short name (a step is a verb plus a noun) |
| `owner`, `owner_type` | Who has the move; user, bot, or external |
| `status` | todo, doing, waiting, paused, blocked, done |
| `note` | Latest note, one line |
| `by`, `changed` | Who changed it last, and when |
| `done_on` | Optional; date it was done |
| `unverified` | Optional flag; a fact not yet confirmed |

**Built from it:**
- **Step** = item + its place in order + `waiting_on` + `notes[]` (+ `since`, `optional`).
- **Initiative** = item + `done` line + ordered child items (its steps).
- **Event log row** = item. **Mail or inbox item** = item.

**One status set.** Other lists map onto it:
| Elsewhere | Here |
|---|---|
| Open / new | todo |
| In progress | doing |
| Waiting on the user | waiting or doing, with the user as owner (blue) |
| Resolved / handled / closed | done, with `done_on` |
| Unverified | any status, with `unverified: true` |

**One rule on one record.** "Whose move" and "don't alert if someone already owns it" are the same rule: read `owner` and `status` before you speak.

**Free-range records.** Any task or log record can already be a middle step. When related records pile up, the bot offers to group them under a done line. The initiative forms around the existing steps, so the bar can start mid-stream. The bot fills in only clearly missing steps before and after. A record stays the same record; it just gains a parent.

## Core rule 5: waiting is the only dependency
- **Order is the default dependency.** Each step follows the one before it. This is never written down.
- **One wait per step, in plain words:** an optional `waiting_on` line naming a person, a document, a date, or the previous step's deliverable. When it arrives, the wait clears.
- **Need two waits?** Split the step, or fold one wait into the step before.
- **Deliverable:** an optional one-line `deliverable` names what the step produces ("signed set"). Done means the deliverable exists. Usually present, never required.
- No links between steps, no lag, no dependency types, no graph.

## Principles
1. **The five core rules above:** a task stays a task, compress, write like the bot already does, one record, waiting is the only dependency.
2. **Chat is the input; the card is the view.** People talk to the lead bot in plain words. The bot files the change. The card only shows the result.
3. **Whose move is it?** Every card answers that first, in one line, readable in two seconds. The rest stays folded until it's needed.
4. **One bar, not a chart.** No dates grid, no columns, no arrows.
5. **Every decision is a card.** It offers A (Recommended), then B and C, then D (write your own).
6. **The bot drafts; the user decides what matters.** Changes to the plan's shape wait for the user. Routine upkeep happens automatically and is logged.
7. **Quiet until it matters.** The bot speaks up only when a step stalls, is blocked, needs the user, or the initiative is ready to close.

## The five verbs (lifecycle)
| Verb | What happens | Who |
|---|---|---|
| Start | The user asks, or the bot proposes tracking a task that has grown, or grouping related records. The card records who started it and the original request. | The user starts it, or approves the bot's proposal |
| Define done | One sentence on what it delivers. | Bot drafts; the user confirms |
| Plan steps | Steps grow as the work reveals them, about 3 to 5 broad ones (verb + noun), each with an owner. Detail goes in step notes. No full plan up front. | Bot drafts; the user approves |
| Adjust | Steps change status as work happens, and they get renamed, inserted, removed, or reopened. | See "Who can do what" |
| Close | When the last required step is done, a "Close initiative?" card checks the done line and asks for a one-line outcome note. The user confirms; nothing closes on its own. | Bot proposes; the user confirms |

## Data model
Every object below is a base item (see "One record"); only the extra fields are new.
```json
{
  "id": "publish-the-field-guide",
  "name": "Publish the field guide",
  "owner": "North", "owner_type": "bot",
  "status": "doing",                    // doing = active; paused; done = closed
  "note": "Review booked for next week",
  "by": "North", "changed": "2026-11-26T14:20:00-05:00",
  "done_on": null,

  "done": "The guide is on the site and a colleague can follow it without asking",   // initiative extra
  "started_by": "user",                 // user | bot (bot = an approved proposal)
  "request": "Write a short field guide a colleague can follow without asking",
  "stale_days": [14, 30],               // yellow, red; defaults shown, set per initiative
  "steps": [
    {
      "id": "review", "name": "Review the draft",
      "owner": "Ada", "owner_type": "user",
      "status": "waiting", "note": "Draft sent; figures still open",
      "by": "Ada", "changed": "2026-11-23T09:10:00-05:00",

      "deliverable": "Field guide",      // step extras; optional; done = this exists
      "waiting_on": "the reviewer's reply",  // optional; one wait only, plain words
      "since": "2026-11-23T09:10:00-05:00",  // when it became current, or its status last changed
      "links": [ {"source": "calendar", "ref": "review-draft"} ],  // pointer only; no date stored
      "optional": false,
      "notes": ["Send one PDF", "Ask for comments in the margin"]
    }
  ],
  "pending": [ { "by": "North", "op": "insert", "after": "review", "options": ["...", "...", "..."], "route": "chat" } ],
  "log": [ { "date": "2026-11-26", "by": "North", "auto": true, "change": "renamed step [review] ..." } ]
}
```
Rules:
- The order of `steps[]` is the plan. The only other dependency is a step's single `waiting_on` line.
- **Ids are stable.** Numbers ("step 3") are for display only. Every log line and change line names the step by id.
- **The last open required step cannot be demoted** (done steps don't count), so an initiative cannot be made closable while work is still open. Demoting the current step hands the move to the next owner; the CLI warns.
- **Whose move** is the first step that is not done and not optional (the current step). If there isn't one, the initiative is ready to close.
- **Dates are not stored.** The host calendar owns dates, and **due dates come only from calendar events and routines**. A record may hold `links` (`source` and `ref` only). A display asks the host for a calendar or routine link's date at render time. A link to a Key Events row (or any other log) is **context**: the display shows that row's date and title, never a deadline and never urgency. `since` is when the status last changed, not a due date. Stored timestamps are ISO-8601 with an offset; "now" and the local zone come from the host. An importer reading a zone-less host time (such as `2026-11-26 02:08 PM`) assigns the host's local zone, or an explicit override, before storing.
- **`pending` and `log`** in the picture above are host concerns (proposals and the change list). A library store does not keep them.
- **Closing** sets the initiative to done, with `done_on`; its `note` is the one-line outcome.
- **Dropped steps:** removing a step takes it out of `steps[]` and keeps it in `log`. There is no "dropped" status.

## Statuses
| Status | Means |
|---|---|
| todo | Not started |
| doing | In progress |
| waiting | The owner is waiting on something; `waiting_on` says what, and the headline shows it |
| paused | Set aside on purpose; the staleness clock stops |
| blocked | Can't move until something changes |
| done | Finished |

## Colors
| Color | Means | Rule |
|---|---|---|
| Green | Done | status = done |
| Red | Blocked or stuck | status = blocked, or past the red threshold |
| Yellow | Slowing | past the yellow threshold |
| Blue | The user's step | owner_type = user (every step the user owns) |
| Dark gray | An outside party's step | owner_type = external (every step they own) |
| Mid gray | A bot's step | owner_type = bot |
| Split segment ‖ | Paused | status = paused (drawn in gray as two halves, like a pause sign) |
| Dashed outline | Optional | optional = true |

Precedence: done, then paused, then blocked, then red or yellow, then the owner color. The current step draws taller, and later steps draw faded. Colors must read in both light and dark mode, so bot gray uses a text-strength token, not a border token.

## The card (first impression)
Shown at once:
1. **Whose move**, in one bold line. Examples: "Your move: Write the draft · 3 days". "Quinn's move: Collect figure sources · waiting on the photo archive · 17 days". "started today" replaces "0 days".
2. **The bar**: tap a segment to focus it and open its edit card right under the bar.
3. One quiet line: "1 of 8 done · Details ⌄".

Folded until opened: all steps, the color key, proposals, logged changes, how it started, and settings.

## Who can do what
| Change | User | Lead bot |
|---|---|---|
| Status of any step (done, waiting, paused, blocked) | Applies right away | Bot-owned steps: automatic, logged. User and outside-party steps: recorded from what it hears, logged. |
| Rename a step | Applies right away | Automatic, logged |
| Reopen a step | Applies right away | Its own steps: automatic, logged. Others' steps: asks. |
| Give a step to the user | Applies right away | Automatic, logged |
| Insert a step | Applies right away | **Waits for the user's tap** |
| Remove a step | Applies right away | **Waits for the user's tap** |
| Change the done line | Applies right away | **Waits for the user's tap** |
| Close the initiative | Confirms on the close card | **Proposes; waits for the user's tap** |

Logged changes show in the morning brief under "What changed", and in the folded "Logged changes" list on the card. Helper bots report status to the lead bot. Outside parties never edit.

## How proposals reach the user
- **By scope and assignment.** A proposal that touches the user's own steps or the done line comes as a decision card in chat. A minor proposal (bot or outside-party steps only) waits on the card and in the morning brief.
- **Batched.** One card per initiative at a time, and about 3 proposal cards a day at most across all initiatives (default; adjustable). The rest queue.
- Each proposal card shows A (Recommended), B, C, and D (write your own), plus Approve and Decline. A write-in step's owner is guessed from its words (a name at the start), or else it goes to the owner of the step it follows, and the card shows the owner before Approve.

## Step edits (the card pattern)
| Edit | Allowed when | Options |
|---|---|---|
| Mark done, waiting (with a reason), paused, blocked; resume | any step not done | a single tap (waiting asks "waiting on what?") |
| Rename | any step | A: a clearer name. B: a shorter name. C: a name that includes the owner. D: write in. |
| Insert after | open initiative | A: usually a note on an existing step instead (keeps the plan short). B and C: new steps. D: write in. |
| Remove | not done; never the last required step | A: mark it optional instead. B: remove it. C: keep it. D: write a reason. |
| Reopen | done steps | A: reopen, same owner. B: reopen and give it to the user. C: keep it done and add a follow-up. D: write in. |

## Closing
The "Close initiative?" card:
- **A (Recommended):** close, with a short note prefilled: "Done line met: <short summary>". The note is editable.
- **B:** keep it open; something is missing.
- **C:** pause the initiative. Its status becomes paused, and every clock stops until it's resumed.
- **D:** close with your own note.

Keep the note to a few words, like a project-tool outcome note.

## Staleness
- The current step ages from when it became current (`since`), whatever its status. Other in-progress, waiting, or blocked steps age from their own `since`.
- Paused steps and a paused initiative don't age. Not-started later steps, optional steps, and done steps never go stale.
- Thresholds are 14 days (yellow) and 30 days (red) by default, and set per initiative.
- A daily routine runs the check and only speaks up when a color changes. When a step turns red, the lead bot asks whether to nudge, reassign, pause, or mark it optional.

## The copyable change line
A Page can't save, so every change made on the Page becomes one line to paste into chat with the lead bot. Each line names the initiative id, the step id, who made the change, and the date:
`North, initiative publish-the-field-guide, step [review] "Review the draft" marked done by Ada, 2026-11-26.`

## Not in this framework
Project tools drift toward managing minutiae. These are out on purpose:
- Dependency links or types, lag, and a dependency graph (waiting covers it)
- Critical path and baselines
- Resource leveling, effort points, and percent-complete estimates
- Sub-sub-steps (detail lives in step notes)
- A dates grid, a stored due date, or Kanban columns (the host calendar owns dates; the record may link to one)

## How it maps onto Grok Bot primitives
| Need | Grok Bot primitive |
|---|---|
| Input | Chat with the lead bot |
| View | A Page that shows the card, plus copyable change lines (Pages can't save) |
| Decisions | Decision widgets (A Recommended / B / C / D write-in) for proposals that touch the user's steps or the done line, and for closing |
| Upkeep | A daily routine for staleness, plus the morning brief's "What changed" for logged automatic changes and minor proposals |
| Small work | The bot's task list. A task stays a task unless it passes the rule of thumb. |
| Storage | One JSON file per workspace, or the bot's memory in a native version |

## Later (not in V1)
- Promote a step to its own initiative.
- Saving edits from a Page directly.
- A one-line overview of every initiative and whose move each one is.
