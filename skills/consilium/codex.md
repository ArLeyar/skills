# Consilium on Codex

`SKILL.md` is the skill. This file is the host adapter: it says what each Claude Code tool
name in that document means here, and nothing else. Read `SKILL.md` first and follow it —
the brief, the isolation, the hunt lists, the synthesis order and the exit codes are
identical, because the panel is a plain shell script that does not know which host called it.

## Tool translation

| `SKILL.md` says | On Codex |
|---|---|
| `Write` the brief with the Write tool, never `echo`/heredoc | `apply_patch` with `*** Add File: <DIR>/brief.md`. The reason holds here too: a heredoc mangles quotes and backslashes in the artifact |
| `Read` a seat answer | `sed -n '1,400p' <DIR>/blind/<letter>.md` (step 3); with no `blind/`, `<DIR>/<seat>.md`. An event stream (`<seat>.log`) is read with `tail -n 30`, never whole |
| `${CLAUDE_SKILL_DIR}/run.sh` | `~/.codex/skills/consilium/run.sh` — expand it to the absolute path before running |
| `run_in_background: true`, do not poll, wait for the notification | Codex has no completion notification. Detach and poll: see below |
| `Artifact` publish (`--artifact`) | Not available. Degrade to `--save <path>` and say in the report that the artifact was written as a file instead |
| `Skill` tool (`artifact-design`) | Not applicable; only reachable from the `--artifact` path, which is gone |
| `WebSearch` / `WebFetch` to settle a decisive claim (step 4) | Codex web search where the session has it; otherwise write the claim into `checks.md` as `not checkable`, with that reason, rather than voting on it |
| memory, as a source of known facts (step 1) | whatever memory the session has, plus `AGENTS.md` and the project files; with none, say so in the lines shown after the launch |
| `run.sh --note` after the user's next message (step 6) | the same command by the absolute path of `run.sh`; it writes to `~/.local/state/consilium/`, so a read-only or workspace-only sandbox has to allow that |

## Fan-out and waiting

The seats take minutes and a shell call that blocks that long is at the mercy of the
command timeout. Detach the runner and poll its output file:

```bash
nohup bash -c 'bash ~/.codex/skills/consilium/run.sh "$1" "$2"; echo "runner exit $?"' _ "/absolute/run/dir" medium > "/absolute/run/dir/run.out" 2>&1 &
```

Show the facts and assumptions of step 2 right after the launch, before any waiting.

Then poll `run.out`: once after a few seconds, since a refused run ends at once, then spaced —
`sleep 60; tail -n 6 "/absolute/run/dir/run.out"`. The line `runner exit <n>` is the finish line, and
it comes for every outcome. With 0 or 1 every seat has finished or hit its deadline and
`status.tsv` is complete; with 2 the runner refused, there will be no `status.tsv`, and the reason
stands above that line.

`CONSILIUM_TIMEOUT` defaults by tier (180 s for low, 540 for medium, 900 for high, 1500 for max, 2400
for ultra) and is capped at 3600. Read mode (`CONSILIUM_READ=<dir>`, see SKILL.md) raises a
lower default to 1200 s, not a value you set: seats read a tree before answering. Poll accordingly — a `max` or `ultra` run is
tens of minutes, not nine.

## Network

Every seat is an outbound call. A Codex shell sandbox with network access off fails all four
within seconds — `exit:1` across the board, with a connection error in `<DIR>/<seat>.err`.
That reads exactly like four model failures and is not one. Check the `.err` tail before
reporting a dead panel, and re-run the session with network access if that is what it says.

## Accounts

Where the machine maps directories to accounts (`SKILL.md`, the `profile=` rule), the runner reads
the CALLER'S cwd. **Launch it from the directory the work belongs to and it is already right** — a
runner started from `/tmp` while the session works in a project picks the ordinary account
silently. A `cd` made for some unrelated reason is how that happens.

Never try to reach a second account by calling a `claude-<name>` wrapper: it is typically a shell
function and resolves to nothing from a script. Verify by reading `profile=` in `panel.txt`, not
by inspecting the command.

## The codex seat, called from Codex

`codex exec --ephemeral --ignore-user-config --ignore-rules` in its own empty directory is a
separate process with its own session: nesting it inside a Codex session is fine and it
inherits nothing from the caller. Two things do reach it, both by design and both worth
remembering: `CODEX_HOME` from the profile above, which is how it gets its account, and nothing
else. It is still a seat like any other and its answer gets no extra weight for having come from
the same vendor as the chair.
