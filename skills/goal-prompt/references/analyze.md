# Mode: `analyze`: turn the history into better conditions

Invoked as `/goal-prompt analyze`. Run `history.py` (see `references/history.md`), join with the
quality notes in `~/.claude/goal-quality.jsonl` where they exist, and report only what the data
carries. If `history.py` exits 2, stop and fix the parser first.

Keep the two hosts in separate columns. They answer different questions, and a table that mixes
them produces a correlation neither supports:

- **Codex** carries how runs ended (`complete` vs `blocked`, `usage_limited`, `budget_limited`) and
  what they cost. Ask: what do the `blocked` objectives share that the `complete` ones do not (a
  proof nothing printed, a missing cap, several jobs in one, a human step), and where cost ran away.
  Read the resolved attachment text, not the pointer; take a block's reason from the session
  rollout. Group repeated attempts at one task before counting them as separate runs.
- **Claude** carries acceptance (set vs rejected), exact length, how each run ended (achieved, by its
  own limit, failed, error, cleared by hand, replaced by a new goal), pauses by the eight-verdict block cap, and for finished runs
  turns, tokens and wall time since the last resume. Open runs are censored, not failures. **Read `--reasons` first**: the
  evaluator says in its own words what was missing, and grouping those sentences finds more than any
  count does. A run cleared or replaced after a pause is usually a failure of the condition.
- **Quality notes** carry the only human judgment: failure tags by frequency, each with the
  condition that produced it.

Split runs at the date of any rule change the analysis is judging (the English-only rule, a new
checklist item): runs written before a rule cannot show its effect. Codex runs older than the
current skill version say little about this version.

**A correlation needs at least three runs behind it.** Below that, say the data is thin and stop.
Give the denominator with every rate, and say when classes overlap.
Never invent a pattern to have something to say: "nine runs, no shared failure mode" is a valid
result.

Then the payoff: **concrete edits to `SKILL.md`**. A pattern hitting three times means a rule is
missing, wrong or ignored. Look first for a rule to reword or delete: a skill that only grows is a
skill nobody follows. Propose the edit in full text, name what it cuts, and apply it if the user
agrees. Each proposal names the runs it rests on and the date the edit lands, so the next
`analyze` can compare runs before and after it. A report nobody acts on is a diary.
