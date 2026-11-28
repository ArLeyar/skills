# Consilium: seats, models, accounts

Read this before swapping a model, diagnosing a seat that fails, or running on a second account.

Panel and how each is reached (measured 2026-09-16, web reach re-measured 2026-11-23; transport lessons taken from the fleet's
`agy/bin/agy-roles` and `codex/bin/review-pr`):

| Seat | Model | Path | Reach |
|------|-------|------|-------|
| claude | Claude Opus 5.5 at high and medium, Claude Fable 5.2 at max and ultra | `claude -p`, brief on stdin | web search/fetch only; no file tools, no hooks, no user settings, no MCP, no skills, no saved transcript, spend capped (`CONSILIUM_CLAUDE_BUDGET`, default by tier) |
| codex | GPT-6.2 Astra (`gpt-6.2-astra`; medium tier `gpt-6.2-sol`) | `codex exec -s read-only --ephemeral -c web_search="live"`, brief on stdin | native web search; shell without network or writes; user config and rules ignored, effort set per tier |
| agy | Gemini 4 Neon (`gemini-4-neon-xhigh`; medium tier `gemini-4-neon-high`; low tier Hydrogen, `gemini-4-hydrogen-low`) | `agy --print='' --input-format stream-json --mode plan`, brief as one NDJSON line on stdin | web search; read-only plan mode; briefs over 165 KB are refused for this seat (above that agy delivers part of the prompt and reports success) |

Swap one seat of any tier with `CONSILIUM_CLAUDE_MODEL` / `CONSILIUM_CODEX_MODEL` /
`CONSILIUM_AGY_MODEL` (effort: `CONSILIUM_CLAUDE_EFFORT`, `CONSILIUM_CODEX_EFFORT`), drop a seat with `CONSILIUM_SKIP="codex,agy"`. What actually ran, per seat,
is in `<DIR>/panel.txt` after the run.

The agy seat runs Gemini 4 Neon, the strongest Gemini that `agy models` listed on 2026-11-23
(agy 1.5.14): Neon has an XHigh level, Argon stops at High, Hydrogen is the fast cheap one, and
Carbon, the top of the family, is not offered through agy. Neon at XHigh thinks for a long time:
on a search-heavy brief it hit the then 540 s deadline while the same seat answered a strategy
brief in 430 s, which is why `high` now allows 900 s. A seat that keeps timing out is swapped per run with `CONSILIUM_AGY_MODEL=gemini-4-neon-high`
or `gemini-4-hydrogen-high`. Only an id that `agy models` prints is valid here; on an account that
does not list Neon, set `CONSILIUM_AGY_MODEL` to one it does.

**Accounts, when a machine has more than one.** Out of the box the seats are plain `claude` and
plain `codex` on whatever account those are logged into, and nothing is exported. A second
account is opt-in: `CONSILIUM_PROFILE=<name>` runs the claude and codex seats with
`CLAUDE_CONFIG_DIR=~/.claude-<name>` and `CODEX_HOME=~/.codex-<name>`, and is refused before any
seat starts if either directory is missing. `default` is the ordinary account, and agy has no
profiles at all.

Per machine, the choice can follow the working directory instead of being typed: set
`CONSILIUM_PROFILE_ROOT` and `CONSILIUM_PROFILE_NAME` in
`${XDG_CONFIG_HOME:-~/.config}/consilium.env` (or wherever `CONSILIUM_CONFIG` points), and a run
started inside that tree uses that account. Neither variable has a built-in value — a machine
that sets nothing always gets the ordinary account, and no directory or account name is baked
into this skill. A variable passed on the call wins over the same variable in the file, so one
run can always be forced back onto the ordinary account.

Two things make this worth reading rather than skipping. An interactive `claude-<name>` wrapper
is usually a **shell function**, so `command -v` answers with the bare name, nothing on `PATH`
matches it, and a seat can never be launched that way from a script — the account is set by
variable or not at all. And the symptom of the wrong account is not a wrong answer: the seat
exits with something like "organization has disabled access", which reads in `status.tsv` as one
model failing. `panel.txt` prints `profile=` for exactly that moment.
