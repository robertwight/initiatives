# Decisions

These are the calls V1 makes where a smaller reading of the model was possible. The README is the contract.

**One flat record.** An initiative, a step, and a free-range record are the same JSON object. `kind` is `initiative` or `record`. A step is a record with `initiative_id` and `order`. Empty fields are null, not a second schema.

**Order is one sentence.** After the first required step that is not done, every later required step stays `todo`. Optional steps sit outside that line. To reopen an earlier step, put the later required steps back to `todo` first.

**`waiting_on` does not change the owner.** In the core, the step's owner still has the move, and `waiting_on` is one plain-words phrase. The event-log adapter is the exception: `Waiting on <person>` sets `owner` and `waiting_on` to that person, because that source uses the phrase to say who has the ball. The row's previous owner is not stored. One owner per item.

**A deliverable is a name.** Done means the named thing exists. The store does not keep the file.

**Nothing closes on its own.** When every required step is done, whose-move says `confirm close`. Someone marks the initiative done. An initiative with no required step cannot be marked done.

**Clocks.** Defaults are 14 days to slowing and 30 to stuck, overridable on the initiative. Whole days. A paused or done initiative stops every clock under it. Resume starts those clocks again, so the pause does not count. `blocked` is a status and still ages. Free-range `todo` records are listed (someone owns them) but the clock starts when work does.

**Timestamps keep their offset.** `Z` is stored as `+00:00`. A naive timestamp is rejected. The event-log adapter reads `date` and `time` in the offset of `changed`, and marks every mapped item `unverified`. Mapped `owner_type` is `user` until someone verifies it.

**Privacy is a hook.** If the hook hides any record in an initiative, the whole initiative is hidden. The core has no built-in filter.

**Last writer only.** `by` and `changed` are the last person and time. Renumbering sibling steps does not change their `by`. There is no audit log in V1.

**The lock is POSIX `flock`.** It is held across a read and its write. The file is replaced atomically. This is for a local Linux filesystem.

**Out of the model.** Proposals, due dates, cross-links between initiatives, health colors, and a UI are host behavior. The library returns whose move and a staleness word.
