# Consilium: seats, models, accounts

Read this before swapping a model, diagnosing a seat that fails, or running on a second account.

Panel and how each is reached (measured 2026-09-16, web reach re-measured 2026-11-23; transport lessons taken from the fleet's
`agy/bin/agy-roles` and `codex/bin/review-pr`):

| Seat | Model | Path | Reach |
|------|-------|------|-------|
| claude | Claude Opus 5.6 (`claude-opus-5-6`; effort medium, high, xhigh, max on the medium, high, max, ultra tiers); low tier `sonnet` | `claude -p`, brief on stdin | web search/fetch only; no file tools, no hooks, no user settings, no MCP, no skills, no saved transcript, spend capped (`CONSILIUM_CLAUDE_BUDGET`, default by tier) |
| codex | GPT-6.3 Astra (`gpt-6.3-astra`; medium tier `gpt-6.2-sol`) | `codex exec -s read-only --ephemeral -c web_search="live"`, brief on stdin | native web search; shell without network or writes; user config and rules ignored, effort set per tier |
| agy | Gemini 4 Neon (`gemini-4-neon-high` on medium and high, `gemini-4-neon-xhigh` on max and ultra; low tier Hydrogen, `gemini-4-hydrogen-low`) | `agy --print='' --input-format stream-json --mode plan`, brief as one NDJSON line on stdin | web search; read-only plan mode; briefs over 165 KB are refused for this seat (above that agy delivers part of the prompt and reports success) |
| grok | Grok 4.7 (`grok-4.7`; effort low, medium, high on the low, medium, high tiers, xhigh on max and ultra) | `grok -p - --output-format streaming-messages-json`, brief on stdin | web search and fetch only (read mode adds `read_file`, `grep`, `list_dir`); no shell or edit tools, no subagents, no memory; Claude Code and Cursor instructions, skills, hooks and MCP servers switched off by `GROK_*_ENABLED=0` |

Swap one seat of any tier with `CONSILIUM_CLAUDE_MODEL` / `CONSILIUM_CODEX_MODEL` /
`CONSILIUM_AGY_MODEL` / `CONSILIUM_GROK_MODEL` (effort: `CONSILIUM_CLAUDE_EFFORT`, `CONSILIUM_CODEX_EFFORT`, `CONSILIUM_GROK_EFFORT`), drop a seat with `CONSILIUM_SKIP="codex,agy"`. What actually ran, per seat,
is in `<DIR>/panel.txt` after the run.

**The claude seat can be answered by an older model.** When a safety classifier flags the brief,
Claude Code re-runs it on a fallback: from Opus 5.6 that is Opus 5.5 for cryptanalysis and LLM
research, Opus 5 for biology, Opus 4.8 for cybersecurity (code.claude.com/docs/en/model-config, read
2026-12-23). `panel.txt` then adds `answered=<model>` to the claude line; no such field means the
requested model wrote the answer.

The agy seat runs Gemini 4 Neon, the strongest Gemini that `agy models` listed when the seat was
chosen (2026-11-23, agy 1.5.14); Hydrogen is the fast cheap one. On 2026-12-23 the list also had
Carbon and Helium, not tried here. Neon at XHigh thinks for a long time and held up the whole panel:
on `high` its median was 376 s (42 runs) against about 155 s for the other two seats. Neon at High
took 160 s, but over 2 runs only, and nobody has compared the answers, so `high` uses it since
2026-12-23 as a trial; the way back is one id in the tier table of `run.sh`, or
`CONSILIUM_AGY_MODEL=gemini-4-neon-xhigh` for one run. Only an id that `agy models` prints is valid
here; on an account that does not list Neon, set `CONSILIUM_AGY_MODEL` to one it does.

The grok CLI also lists Claude, GPT and Gemini models (`grok models`). Keep this seat on a `grok-*` id:
another vendor's model here gives that vendor two votes. `grok usage` shows the plan's weekly limit.

After a CLI upgrade run `run.sh --probe`: it says per seat whether a file outside the folder was read
with `CONSILIUM_ISOLATED=1`, and whether rule files in a read tree were obeyed.

**When agy fails, the runner tries again only after a 503** (`agy_seat` in `run.sh`), inside the same
deadline:

| Error in `agy.err` | What happens | `panel.txt` |
|---|---|---|
| 503, no capacity | the same model once more after 10 s | `retry=503` |
| 429, quota reached | nothing, the panel goes on with the others | the seat's `exit:<n>` |
| 404, lost login, anything else | nothing: it would fail the same way | the seat's `exit:<n>` |

No other model stands in on a 429. All Gemini models share one five-hour and one weekly limit (`agy
usage`, 2026-12-23), so a second one meets the same empty quota: the six refusals of 2026-12-22 all
named one reset time. Outside Gemini agy offers only Claude models, and two seats from one vendor look
like a majority. `agy.err` and `agy usage` say when the quota resets.

**Accounts, when a machine has more than one.** Out of the box the seats are plain `claude` and
plain `codex` on whatever account those are logged into, and nothing is exported. A second
account is opt-in: `CONSILIUM_PROFILE=<name>` runs the claude and codex seats with
`CLAUDE_CONFIG_DIR=~/.claude-<name>` and `CODEX_HOME=~/.codex-<name>`, and is refused before any
seat starts if either directory is missing. `default` is the ordinary account; agy and grok have no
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
