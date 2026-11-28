# Where the goal history lives

Read by `review` and `analyze`. Compose never needs it.

Two sources, both on disk, both retroactive: no hook, no daemon, no bookkeeping during the run.
Write nothing at emit time. An entry written when the condition is handed over records what was
*offered*, which is not what ran: the abandoned `~/.claude/goal-log.jsonl` held conditions the CLI
had rejected, summaries in place of the text, and no outcomes. That file is dead; do not append to it.

**Run the parser instead of reading records by hand:**

```bash
python3 -I "<skill dir>/references/history.py"          # counts per host
python3 -I "<skill dir>/references/history.py" --rows   # plus one metadata line per run, never the text
```

It prints counts only. Exit 2 means `/goal` invocations were found but no verdict record matched any
of them: the transcript format moved. Fix the shapes in `history.py` and run it again; never report
"zero runs" off a parser that matched nothing. The record shapes it reads are documented at the
top of `history.py`, which is the one copy of them.

## Claude Code

What the host records, per https://code.claude.com/docs/en/goal:

- The evaluator is the configured small fast model. It sees the condition and the conversation,
  calls no tools, and returns one of three verdicts: not yet met, met, or impossible.
- **Met** → the goal clears and an *achieved* entry is recorded in the transcript; `/goal` alone
  then shows the condition with its duration, turn count and token spend.
- **Impossible** → the goal clears and a *failed* entry is recorded with the reason.
- `/goal clear` (aliases `stop`, `off`, `reset`, `none`, `cancel`) and `/clear` remove the goal.
  The docs do not say whether a manual clear is written to the transcript; in practice a
  `Goal cleared` local-command record appears.
- A goal can pause ("Goal paused …", after three automatic retries) or stop after several turns
  without tool use; in both cases the goal stays set.
- `--resume` / `--continue` restore an active goal but reset the turn count, timer and token
  baseline, so one run can span several segments.
- The host enforces no turn, time or token cap. A clause such as "stop after 20 turns" is judged by
  the evaluator like any other text.

On disk the achieved and failed entries are `goal_status` attachments carrying `durationMs`,
`iterations` and `tokens`: turns, wall time and spend *are* recoverable for runs that ended.
A run with no such entry and no clear is open: still running, abandoned, or cut by a resume.
Treat it as censored, not as a failure.

Transcripts live in `~/.claude/projects/<slug>/<session>.jsonl`; skip `subagents/`. Parse the JSON,
never grep the raw text: transcripts quote other transcripts, skill files and past errors, and a
text scan counts every quoted copy of a marker as a run.

## Codex

Goals live in SQLite (`~/.codex/goals_1.sqlite`, table `thread_goals`), one row per thread. Open it
read-only. `status` is one of `active`, `paused`, `blocked`, `usage_limited`, `budget_limited`,
`complete`; the first two are current state, not outcomes, and are excluded from any analysis of
how runs end. An objective reading `pasted text file: <path>` is a pointer to a file under
`~/.codex/attachments/`; its length and content are that file's, and `history.py` resolves it.

`thread_id` is the primary key, so a thread that ran several goals keeps only the last row: the
table under-counts runs and a later goal overwrites the earlier one. Identify a Codex run by
`goal_id` **and** `thread_id`, never `thread_id` alone. SQLite stores no reason for a block; the
reason is in the thread's last messages in the session rollout under `~/.codex/sessions/`.

## What neither source records

Whether the *work* was any good. That is the one thing worth asking a human, and the only reason
`review` exists.
