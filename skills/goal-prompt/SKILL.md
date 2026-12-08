---
name: goal-prompt
description: Turn the task at hand into a well-formed condition for the native /goal command in Claude Code or Codex, and learn from how past goals actually went. Defaults to the work just discussed in this conversation when invoked with no arguments; `review` records the one thing no machine logs — whether the work was any good; `analyze` mines the hosts' own goal history for what keeps going wrong. Use when the user says "/goal-prompt", "make this a goal", "turn this into a goal", "write me a goal prompt", "run this until it's done", "поставь цель", "сделай из этого goal", "напиши промпт для цели", or wants Claude to keep working autonomously until something is finished. Asks only for what the repo and the conversation cannot answer, then emits a paste-ready condition. Does NOT run the goal itself.
license: MIT
---

# goal-prompt

Produce one paste-ready `/goal` condition, plus at most two lines of caveat. Nothing else.

Work with no finish line — watching CI, babysitting a PR, reacting to new commits — is not a goal at all. There is no end state for an evaluator to confirm, so it belongs in `loop-prompt`, which covers `/loop` and event monitors. Hand it over and stop.

A bare invocation, or one whose argument describes work, means compose. The words `review` and `analyze` as the entire argument select those modes instead and skip the whole compose procedure: read `references/review.md` or `references/analyze.md` (next to this file) and follow it. Both read the run history described in `references/history.md`.

## Why conditions fail (the one mechanic that governs everything)

`/goal` is a session-scoped prompt-based Stop hook. After every turn Claude Code sends the condition plus the conversation to the configured small fast model (Haiku by default). It returns one of three verdicts with a short reason: not yet met (another turn starts, and the reason becomes guidance), met (the goal clears as achieved), or impossible (the goal clears as failed, with the reason).

**The evaluator runs no commands and reads no files. It sees the transcript only.**

Everything below follows from that:

- A condition is checkable only if the main model *prints the proof* during the run. "`src/api.ts` is under 200 lines" is unverifiable unless something printed the line count. Rewrite as "`wc -l src/api.ts` prints a number under 200".
- The evaluator's "no" reason steers the next turn. A condition whose failure mode is diagnostic ("which tests fail") outperforms one that just says no.
- The agent optimizes exactly what the condition measures. Anything unmeasured degrades freely.
- The host enforces no turn, time or token cap. A cap exists only as text the evaluator judges, so it has to be something the transcript can show.

**Codex has its own `/goal` built differently**: a durable background objective that runs until Codex judges itself done, not a small model re-reading the transcript each turn. An over-long objective becomes an attachment, a goal can carry a `token_budget` the host enforces, and a run can end `blocked`, `usage_limited` or `budget_limited` rather than merely met-or-not.

Write one condition that satisfies both: Claude's constraints are the stricter set. A Claude tool named here is an example of the capability, not a requirement.

## Where the goal comes from

The skill is usually invoked bare, right after the work was already discussed. Resolve the target in this order and stop at the first hit:

1. **Arguments passed to the skill.** `/goal-prompt migrate the payments module` → that is the goal.
2. **The task established earlier in this conversation** — the plan just approved, the spec just written, the failing tests just diagnosed, the issue just read, the todo list just built. This is the default case. Read back through the conversation and take the most recent piece of work that was agreed on but not finished.
3. **Work already in flight** — a plan-mode plan, an active todo list, a branch with uncommitted changes plus a stated intent.
4. **Nothing found** → ask what the goal is. One question, not an interview.

When the conversation holds more than one candidate and they are not the same job, ask which one, using whatever the host offers for a structured question (`AskUserQuestion` in Claude Code). Do not merge them: one goal per session, and a condition covering two jobs flips to "met" on partial work. A list of like items (N issues, N files) is one job only in the bounded-queue form of step 3.

The prior conversation is also the cheapest source of constraints: failing test names, files not to touch, decisions taken, the reproducing command all belong in the condition. Never re-ask for something already said in this session.

Restating the target back to the user is not a step. The emitted condition shows what was understood; if it is wrong, the user says so.

## Procedure

### 1. Gather from the repo before asking the user

Cheap and usually sufficient: `package.json` scripts / `Makefile` / `pyproject.toml` / `justfile` for the real test, lint and build commands; `CLAUDE.md` / `AGENTS.md` for house rules; `git status` for the working tree. Never ask for something a single Read or Bash call answers.

**Check that the work can start.** Inputs the run depends on (a file, a branch, credentials, a service, a manual step by a person) are checked now. A dependency that is missing or needs a human becomes a question to the user, or the end state stops at a verified hand-off before that step. A goal launched against a missing input burns its budget discovering it.

**Procedural rules the repo already states do not get retyped into the condition.** Branch naming, merge flags, labels, the worktree requirement, commit style — if `CLAUDE.md` or `AGENTS.md` carries them, one line covers it: `Follow CLAUDE.md; it governs git, branches and merges.` The agent reads that file every turn. Repeating it burns the budget the actual task needs, and a paraphrase that drifts from the file is worse than the reference.

Three exceptions. The first two exist because **the evaluator cannot read that file** — it sees the transcript and nothing else; the third because the file's number was written for a run with a person in it:

- Anything destructive or outward-facing (force-push, `--admin` merge, deploy, migration, prod data, money, messages to real people) is named in the condition even when the repo already forbids it. A prohibition the evaluator cannot see cannot be enforced by it.
- A rule that narrows the repo default for this run (`this run merges nothing`, `stay on one branch`) is spelled out, since the file says otherwise.
- The review-round ceiling is the one repo default the condition widens: see the review budget under Compose. Only the count is replaced; an approval the file requires stays binding.

**Read the permission rules too — they decide what the run can physically do.** In Claude Code, the user, project and managed settings files carry `ask` and `deny` lists:

```bash
python3 -I -c "
import json,sys
for p in sys.argv[1:]:
    try: d=json.load(open(p))
    except FileNotFoundError: continue
    except (OSError, ValueError) as e: print(p, 'UNREADABLE:', e); continue
    pm=d.get('permissions',{})
    print(p, 'ask:', pm.get('ask',[]), 'deny:', pm.get('deny',[]))
" ~/.claude/settings.json ~/.claude/settings.local.json \
  "$(git rev-parse --show-toplevel 2>/dev/null || pwd)/.claude/settings.json" \
  "$(git rev-parse --show-toplevel 2>/dev/null || pwd)/.claude/settings.local.json" \
  "/Library/Application Support/ClaudeCode/managed-settings.json" /etc/claude-code/managed-settings.json
```

An `UNREADABLE` line means the effective permissions are unknown: say so in the caveat rather than assume the list is empty. Under Codex, read the sandbox mode and approval policy from `~/.codex/config.toml` and the active profile instead.

**An `ask` rule beats auto mode**: the run freezes on a prompt nobody answers. A `deny` rule means the command cannot run. Either way, a condition that requires such a command cannot be satisfied.

**The `ask` list is not the only prompt source — auto mode itself runs a classifier over every command, and its blocks kill unattended runs the same way.** Observed in real runs (Claude Code, autumn 2026; the numbers are observations, not documented mechanics):

- **Prompt-prone commands.** The classifier flags `git stash` (all subcommands), `git reflog`, and `cd` to a path outside the session's project dir — a sibling worktree, another repo. Bundling `cd` into a compound invites the classifier even inside the project tree. Worktree needed → the host's own tool (`isolation: "worktree"` on agents, `EnterWorktree`), never a raw `cd`; path needed → `git -C <path>` / absolute paths. In a workspace of several repos, `git -C <repo> worktree add` creates the worktree where the host tool cannot.
- **The block streak.** Blocks accumulate per agent: after a handful of consecutive blocks the harness gates that agent's every command, even `git status`. Retrying a blocked command or rephrasing it into a synonym digs the hole. So the condition says it outright: `a command blocked by policy is never retried or paraphrased — stop that line of work and report`. In multi-agent runs, add: an agent with 2+ blocks is finished and replaced by a fresh agent in the same worktree.
- **The classifier itself can fall over** (`Stage 2 classifier error`, `temporarily unavailable`). That is transport, not policy: it blocks safe commands too, and treating it as a policy block kills a healthy run. The condition allows exactly one retry after a pause for an error of that kind, and treats a second as a blocker.

Build the run's workflow out of the set that passes clean: package-manager scripts, `git add/commit/push/fetch/merge/diff/show/log/status`, `gh pr *`, `rg`, plain interpreters. `stash`, `reflog`, `reset --hard`, `clean`, `checkout -- .`, `restore .` and `rebase` are banned by name when agents are involved (in worktrees one `.git` means one shared stash: set work aside via a WIP commit). Any command whose approval needs a human is banned from the condition, whatever list it is or isn't on; the permission lists as read win over this paragraph.

**Force-push is never necessary**: a branch behind main is fixed by merging main into it, so the condition says `merge main into the branch`, never `rebase onto main`.

### 2. Ask only for what is genuinely unknowable

Ask at most 3 questions, and only for gaps that change the condition:

- **Done-signal** — when no test/lint/build command exists and success is judged some other way. Offer concrete candidates found in the repo.
- **Blast radius** — when the work could touch deploys, migrations, prod data, external sends, or paid APIs. Never guess this one. (Force-push and its neighbours are already settled by the permission lists above; they are out, not up for discussion.)
- **Off-limits** — when it is unclear which paths must stay untouched (tests? generated files? another package?).
- **Scope end** — when "all of them" is ambiguous (whole repo vs one directory vs one label), or when the set could grow while the run works (new issues arriving): freeze it to the items that exist now.

If the repo answers everything and no action is risky, ask nothing and emit the condition.

**Whatever stays unresolved at emit time gets resolved by the agent, silently and in its own favour**, and an unattended run has nobody to ask. So every ambiguity is either asked about here or written into the condition as a decision already taken.

### 3. Compose

**The condition is always written in English, whatever language the conversation is in.** The surrounding caveat lines follow the conversation; the condition does not. The cap is counted in characters and the same rule costs fewer of them in English, and the transcript-only evaluator matches the condition against command output, which is English. Keep verbatim, untranslated: file paths, commands, markers the run must print, section or heading names the agent has to find in a file, and quoted strings from the user or the repo.

```text
<measurable end state>, proven by <command whose output lands in the transcript>
and by <a check of a different kind>, both re-run after the last edit and printed.
<what must hold when something fails>, printed by <the check that covers it>.
Or: BLOCKED: <reason> was printed with the evidence, after <the blocker rule>.
Do not <hard limits>. A third identical command is a blocker.
Stop after <N> turns or <H> hours (print `date` at start and at each checkpoint).
```

Every condition carries four parts:

| Part | Rule |
|---|---|
| End state | Exactly one. Test result, exit code, file count, empty queue. Not an adjective. |
| Proof | A command the main model will run, whose output the evaluator can read. |
| Limits | What must not change, and every unauthorized risky action explicitly forbidden. |
| Cap | Written into the condition, in a form the transcript shows. An agent that cannot see its budget prioritises as if it had none. |

**Four items are mandatory in `Done when`, and each answers a measured failure mode of long unattended runs:**

- **Re-verification after the last edit.** Not `tests pass` but `after the final change, <check> was run again and printed exit 0`. On ultra-long-horizon benchmarks 99.6% of failed runs carried a validation signal the agent could have seen and never looked at, and 19% of unfinished runs ended in a self-declared finish with work still left. A green run from earlier in the session is the specific thing agents mistake for proof.
- **Two proofs of different kinds.** One command is one thing to game, and prompt-level prohibitions decay over hour-scale runs. Pair the test run with something of another nature: a typecheck, a lint, a behavioural check, a count. Where the delivered thing is a revision or a dataset, tie the proof to it (`git rev-parse HEAD` printed beside the result) so a pass on a stale tree does not count.
- **One failure-path item, proven the same way as the rest.** The agent optimises exactly what is measured, so a condition naming only the happy path gets the happy path. Name the behaviour on failure *and* the command that prints it: `the malformed-input case is covered — <test> names it and prints a pass`. An adjective about robustness is the failure mode this whole file exists to prevent. Read-only goals (an audit, a research report) take this as "every source or item that could not be checked is listed as such".
- **A blocker exit.** `On block` alone sits outside `Done when`, so an agent that hits a real blocker can only keep turning: the evaluator answers "not met" every time. Give it a legitimate end: `OR BLOCKED: <reason> was printed with the command output that shows it`. Without it the run burns turns until the cap or invents a workaround.

**All of these attach to the same end state, not to new ones.** Two proofs mean two lenses on one outcome, not two outcomes joined by "and": `tests pass and the API returns 400 on bad input` is the stitched form that fails on partial work. Write one end state, then the checks that see it from different angles.

Their characters come out of the repo boilerplate the condition should never have carried: a minimal condition with all of them, the cap and the prohibitions measures near 1000 characters.

**Idle spin is a blocker, and catching it is cheaper than the cap.** Repeated identical tool calls are the strongest observed predictor of a run dying by timeout — one measured harness produced 63 of its 83 timeouts, and pass rate fell from 41.9% to 3.2% as consecutive identical calls accumulated. One line covers it: `the same command with the same arguments a third time, with nothing changed in between, is a blocker`. Polling a job that is verifiably still running, and re-running checks after an edit, are not repeats: the state changed.

**The cap is in turns and wall-clock, and both are printed.** Claude Code counts no turns the evaluator can see, so `Stop after N turns` alone is advisory; `print date at start and at each checkpoint; stop after H hours` is something the transcript shows. Under Codex, also give the goal a `token_budget`: a turn cap in the objective did not stop a single run from spending millions of tokens over half a day, and the budget is the one limit Codex itself enforces.

**For N like items — issues, files, modules — use the bounded queue, not a long "and" list.** Real conditions most often look like "these 13 issues, each merged after a review PASS", and the one-end-state rule reads that quantifier as a single end state while it is N jobs with N failure points:

```text
Goal: every item in <manifest: a file or a fixed list of IDs, frozen now> is done, and
`<one command>` prints N/N done.
Per item: at most <k> attempts and up to 10 review rounds (this run's count, replacing a lower
round count in repo instructions; approvals those instructions require still hold). A round with
no blocker/high finding ends review. A blocker/high finding is fixed or closed in one line. A round
returning the same blocker/high findings as the previous one, with no edit made in between, is a blocker.
An item that hits its limit is marked blocked with the reason printed; the queue moves on.
Done when N/N done, OR BLOCKED: the command prints every item's state and each blocked reason.
Stop after <H> hours or <T> tokens (Codex: token_budget).
```

A blocked item ends the run through the blocker exit, never as success. Write "done or skipped" as the end state only when the user said partial completion is acceptable, and name which items may be skipped. The manifest command is the proof; per-item review is a bounded step inside the work, never the end state. Above roughly ten items, or across repos, split into several goals: one evaluator reading one transcript stops keeping track.

**The review budget is 10 rounds, written as a number, in every condition that has a review gate — single-item goals included.** Ten is a policy choice by the skill's owner, made after goals composed with a three-round limit kept ending unachieved. Repo instructions may carry a lower round count written for work with a person in it, and a condition that copies that count, or names no number so the agent falls back to it, hits the limit while review is still converging: the item goes `blocked` and the goal ends with nobody there to receive the findings. So the condition states `up to 10 review rounds` and says outright that this count replaces a lower round count from repo instructions for this run; without that sentence the agent obeys the stricter file. **Only the count is replaced.** Where the repo requires a person's approval at some point (to merge, to continue past a failed review), that requirement stays binding under the Safety section, and the end state stops at a verified hand-off before it. Use a lower number only when the user names one, and then write that number instead. Ten is a ceiling, not a quota, and a clean round wins over every other rule: review ends at the first round without a blocker/high finding, whatever lower-severity findings repeat. What stops a review that is not converging is the stall rule, not a small count: the same blocker/high findings returned by two consecutive rounds with no edit to the reviewed work between them is a blocker. Progress means an edit, committed or not. Size the wall-clock and token cap for the rounds the condition allows.

**Hard cap: 4000 characters in Claude Code, counted, not eyeballed.** `/goal` rejects anything longer outright (`Goal condition is limited to 4000 characters`) and the whole emission is wasted. Codex stores an over-long objective as an attachment instead. Write to the Claude cap regardless, so one condition serves both.

Measure by writing the condition to a session-unique scratch file (`goal-<topic>.txt` in the host's scratch directory, never a shared folder) with the host's file-writing tool, never a heredoc (a condition may contain a line reading `EOF`), and reading it back:

```bash
python3 -I -c "import sys;print(len(open(sys.argv[1]).read().rstrip('\n')))" "/abs/path/goal-<topic>.txt"
```

Count without the leading `/goal ` and keep 100 characters of headroom.

**Check the length against 3000, not 3900.** The aim is 2500–3000. A condition between 3000 and 3900 is allowed only with a one-line reason in the caveat saying what the extra length buys. Without that check conditions drift to the cap: the hard limit becomes the target, and nothing is kept in reserve. A condition that needs 3900 characters is usually carrying repo boilerplate.

Over the limit → cut, in this order, until it fits: repeated rationale, examples inside `Context`, prohibitions already covered by a broader one, per-item wording collapsed into one rule. Never cut `Done when`, the cap, the idle-spin line, the blocker exit, or a risky-action prohibition. Long recipes belong in a file the condition points at, not in the condition. **After any cut, re-read the result**: the text starts with `/goal `, the `Goal:` sentence is complete, and no clause ends mid-sentence. A cut that severs the end-state sentence leaves the evaluator judging half a goal.

**No scaffolding.** XML tagging, role preambles and `think step by step` buy nothing on current models and cost characters. Plain declarative sentences, one per rule.

For large work, use the five-block form:

```text
Goal: <one verifiable outcome>
Context: <facts the agent cannot derive: paths, source of truth, decisions>
Constraints: <hard limits, out of scope>
Done when: 1) <binary check, a shell command> 2) <a check of a different kind>
          3) <the checks re-run after the last edit, printing their result>
          4) <what must hold when something fails>, printed by the check that covers it
          OR: BLOCKED: <reason> was printed with the output that shows it.
On block: a command blocked by policy is never retried or paraphrased; a transient classifier
          error gets one retry after a pause. The same command with the same arguments a third
          time, nothing changed in between, is a blocker.
Stop after <N> turns or <H> hours; print `date` at start and at each checkpoint.
```

**The condition carries no bookkeeping at all.** No "log the outcome", no `Done when` item about filing a note: that is a second end state, the evaluator cannot read a log file, and both hosts already record the run themselves (`references/history.md`).

Above all, **never make the condition invoke a tool that asks the user a question** — `/goal-prompt review`, or anything else that opens a prompt. A question has no timeout; the final turn of an unattended run has nobody to answer it.

### 4. Self-check before emitting

Every question below is answered yes by a draft that is ready. Reject the draft on any no:

1. Is there exactly one measurable end state (a bounded queue counts as one), with no second outcome stitched on with "and also"?
2. Will the proof actually be printed during the run?
3. Does `Done when` require the checks re-run *after the last edit*, rather than accepting a green run from earlier in the session?
4. Are there two proofs of different kinds, both attached to the same end state?
5. Is there a failure-path item with a command that prints it, not an adjective about robustness?
6. Is there a blocker exit inside `Done when`, so a real blocker ends the run instead of spinning it?
7. Would a lazy-but-literal agent fail this while doing bad work? If it could pass, add the quality anchor (a reference doc, a mockup, an example output), not an adjective.
8. Are the obvious cheats blocked: editing tests instead of code, deleting the failing case, weakening the assertion, fitting a known test manifest rather than the requirement, a cached or stale run, reaching around the check through the environment?
9. Is there a cap in a form the transcript shows (wall-clock printed, turns), and for Codex a `token_budget`?
10. Is the idle-spin rule present, with polling and post-edit re-runs excluded? If the work has a review gate: does the condition give the round limit as a number (10, or the lower one the user named), state that it replaces a lower repo round count while required approvals still hold, and carry the stall rule?
11. Is every unauthorized risky action forbidden by name, and every authorized one scoped to its exact target and bound?
12. Is the condition free of everything on an `ask` or `deny` list and everything the classifier flags (`stash`, `reflog`, `cd` into another worktree or repo), with the no-retry rule for policy blocks stated?
13. Were the run's inputs checked to exist, with any human step either asked about or left outside the end state?
14. Is the measured length at or under 3000, or under 3900 with a one-line reason in the caveat — and after any cut, does the text start with `/goal ` and end every sentence whole?
15. Is this worth a goal at all, rather than a task finishing in one or two turns that should stay a normal prompt?
16. Is the condition in English, with only paths, commands, markers and quoted strings left in their original language?

### 5. Emit

Output, in this order, nothing more:

1. The condition in a `text` code block, starting with `/goal `, ready to paste.
2. One line: whether the run needs permissions raised. Setting a goal does not change them — in Claude Code that means auto mode, in Codex a sandbox and approval policy wide enough for the work. For Codex, also the `token_budget` to set.
3. One line only if something is genuinely at stake: what was forbidden and why, or why the length passed 3000.

Do not explain the framework. The user pastes it themselves: in Claude Code `/goal` is a built-in local command that installs a Stop hook, not a skill and not a tool, so nothing the model can call sets it. (Codex does expose goal creation to the model, but this skill stays draft-only on both hosts: the user decides when a run starts. `loop-prompt` is the opposite case and arms its own watch; do not carry that habit over here.)

Only when the user asks to hand the run off: `claude -p '/goal …'` runs the loop to completion in a separate non-interactive session (`--output-format stream-json --verbose` shows progress), with a permission mode wide enough for the work. Say plainly that this conversation will not be the one working.

## Safety

Any condition touching deploys, releases, force-push, schema or data migrations, production data, money, or outbound messages to real people gets an explicit prohibition in the text, even when the user did not raise it. Repo rules (`CLAUDE.md`) that require human approval for an action mean that action is forbidden inside a goal, not merely gated — an unattended loop cannot hold an approval.

**When the risky action *is* the end state** — "the release is deployed", "the message is sent" — a blanket prohibition would make the condition unsatisfiable. Instead the user authorizes exactly that action and nothing wider: name the one thing permitted, its target, and its bound (`deploy to staging only`, `send to the one address named here`), and forbid everything adjacent. If the user has not authorized it in this conversation, ask — this is the blast-radius question, and it is the one thing never worth guessing.

## Anti-patterns

| Bad | Why | Fix |
|---|---|---|
| `improve the dashboard` | nothing to evaluate | name the tests and a size or perf budget |
| `the app is production-ready` | no observable proof | list the specific checks that stand for readiness |
| `all tests pass` (no limits) | agent edits the tests | forbid touching test files |
| `On block` with no exit in `Done when` | the evaluator says "not met" to an honest blocker every turn | `OR BLOCKED: <reason>` printed with evidence |
| `stop after 100 turns` as the only limit | nothing on the transcript counts turns; spend runs into millions | printed wall-clock cap; Codex `token_budget` |
| a long list of issues joined by "and" | N jobs read as one end state; the evaluator flips on partial work or never | bounded queue with a manifest command printing N/N |
| "a review panel returns no blocker/high" as the end state | every round finds new highs; the run never ends | review is one bounded step per item (up to 10 rounds, stall = blocker); the end state is the checks |
| review capped at 2–3 rounds, copied from the repo's interactive default | review is still converging when the limit hits; items go blocked and the goal ends unachieved | `up to 10 review rounds` unless the user named fewer, stated as replacing the lower count only; the stall rule ends a non-converging review |
| a set that grows while the run works (new issues) | the end state moves away as the agent approaches it | freeze the set to the items that exist now |
| proof that is a Read of an image, or lines the evaluator must match by eye | the run loops on paperwork | one command that prints everything at once; visual review stays out of `Done when` |
| an end state that needs a human click or a business choice nobody made | the run can only stop and ask, every turn | ask the choice before emitting; end at a verified hand-off before the click |
| retry a policy-blocked command / find a synonym | each attempt extends the block streak | one block = stop that line, report; 2+ blocks on an agent = replace the agent |

## Reference

Claude Code: https://code.claude.com/docs/en/goal. Codex: https://learn.chatgpt.com/use-cases/follow-goals. What each host records about a run, and the parser for it: `references/history.md`.
