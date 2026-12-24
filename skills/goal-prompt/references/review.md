# Mode: `review`: the one field no machine has

Invoked as `/goal-prompt review` after a run ends. Optional: skipping it costs the quality note,
nothing else, because everything mechanical is recoverable later (`references/history.md`).

Never invoke this from inside a running goal. It asks a question, and an unattended final turn has
nobody to answer it.

1. **Locate the run** with `history.py --rows` and take its identity from there:
   - Codex: `goal_id` and `thread_id`, both. A later goal in the same thread overwrites the row, so
     `thread_id` alone can attach the note to a different objective.
   - Claude: the transcript file name and the `uuid` after `#`, both as `--rows` prints them.
   Without an identifier the note attaches to whichever run looks similar, and templated goals in
   one directory look identical for their first several hundred characters.
2. **Ask one question**: was the work good: good / met the letter but the result was wrong / wrong
   end state entirely. Only when the answer is not `good`, ask what the condition failed to measure,
   and derive the tag from that answer.
3. **Append one line** to `~/.claude/goal-quality.jsonl` (a Codex sandbox without write access to
   `~/.claude` reports the line to the user instead of failing):

```json
{"ts": "...", "host": "claude|codex", "cwd": "...",
 "codex_goal_id": null, "codex_thread_id": null, "claude_transcript": null, "claude_uuid": null,
 "quality": "good|letter-only|wrong-target", "gap": null, "tag": null}
```

Fill the identity fields of the run's host and leave the other host's `null`. `gap` and `tag` stay
`null` when the work was good: a tag invented to fill the field is what makes the history
unreadable later. Reuse an existing tag before inventing one: `unverifiable-proof`,
`self-attested`, `no-cap`, `missing-prohibition`, `wrong-tree`, `multi-goal`, `too-vague`,
`cheatable`, `no-blocker-exit`, `scattered-proof`, `exit-rejected`, `human-wait`, `scope-changed`,
`impossible-check`.

Build the JSON in Python; never string-concatenate shell. Read the condition from the source that
has it (SQLite or the transcript), never retype it.

Reply with one line confirming what was recorded. Nothing else.
