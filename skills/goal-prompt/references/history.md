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
python3 -I "<skill dir>/references/history.py" --reasons   # per troubled run: the last "not met" reason, and the one at the last pause if it differs
```

The Codex database is taken from `$CODEX_HOME`, else `~/.codex`. If `config.toml` there sets
`sqlite_home`, add `--codex-db "<sqlite_home>/goals_1.sqlite"`.

It prints counts only, except with `--reasons`: that is transcript text, so it stays on this machine
and is paraphrased without names, hosts or quotes anywhere it is published. Exit 2 means `/goal` invocations were found but no verdict record matched any
of them: the transcript format moved. Fix the shapes in `history.py` and run it again; never report
"zero runs" off a parser that matched nothing. The record shapes it reads are documented at the
top of `history.py`, which is the one copy of them.

## Claude Code

What the host records, per https://code.claude.com/docs/en/goal:

- **Met** → the goal clears. The entry is *achieved*, or, when only a limit or way out in the
  condition was met, "Goal ended by its own stop rule" with `unfinished: true`. The two are different
  outcomes: the second one may have left the work undone.
- **Impossible** → the goal clears and a *failed* entry is recorded with the reason.
- `/goal clear` (aliases `stop`, `off`, `reset`, `none`, `cancel`) and `/clear` remove the goal.
  In practice a clear leaves a `Goal cleared` local-command record.
- A goal can pause and stay set: after three automatic retries of a transient error, at a usage
  limit, or when the evaluator answered "not met" several times in a row with no tool call between
  (eight by default, `CLAUDE_CODE_STOP_HOOK_BLOCK_CAP`). The last kind means the run was waiting for
  a person or arguing with its condition; `history.py` counts it separately.
- An error the user has to fix (authentication, credits, a context overflow, a missing model) clears
  the goal. Setting a new goal replaces the active one.
- While a subagent or background command runs, evaluation is skipped for that turn.
- `--resume` / `--continue` restore an active goal but reset the turn count, timer and token
  baseline, so one run can span several segments and the recorded turns, time and tokens cover the last one only.
- The host enforces no time or token cap. A turn clause is judged by the evaluator against a turn
  count the host passes to it (seen in the evaluator prompt of 2.1.357; the docs do not mention it).

On disk the achieved and failed entries are `goal_status` attachments carrying `durationMs`,
`iterations` and `tokens`: turns, wall time and spend *are* recoverable for runs that ended.
A run with no such entry, no clear, no error notice and no newer goal in its place is open: still running, abandoned, or cut by a resume.
Treat it as censored, not as a failure.

Transcripts live in `~/.claude/projects/<slug>/<session>.jsonl` (under `$CLAUDE_CONFIG_DIR` when it is set); skip `subagents/`. Parse the JSON,
never grep the raw text: transcripts quote other transcripts, skill files and past errors, and a
text scan counts every quoted copy of a marker as a run.

## Codex

Goals live in SQLite (`~/.codex/goals_1.sqlite`, table `thread_goals`), one row per thread. Open it
read-only. `status` is one of `active`, `paused`, `blocked`, `usage_limited`, `budget_limited`,
`complete`; the first two are current state, not outcomes, and are excluded from any analysis of
how runs end. An objective reading `pasted text file: <path>` is a long paste that Codex turned into a file under
`~/.codex/attachments/` (a typed objective is limited to 4000 characters); its length and content are that file's, and `history.py` resolves it.

`thread_id` is the primary key, so a thread that ran several goals keeps only the last row: the
table under-counts runs and a later goal overwrites the earlier one. Identify a Codex run by
`goal_id` **and** `thread_id`, never `thread_id` alone. SQLite stores no reason for a block; the
reason is in the thread's last messages in the session rollout under `~/.codex/sessions/`.

## What neither source records

Whether the *work* was any good. That is the one thing worth asking a human, and the only reason
`review` exists.
