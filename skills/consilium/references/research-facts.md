# Consilium: fact search (propose, merge, verify)

For a task whose answer is a list of real-world things that must be true today: companies hiring,
open vacancies, prices, tools that support a feature. A plain panel is the wrong shape for it.
Three top models each search the same facts, each returns a different half-checked list, and the
lead then pays for a fourth search to find out which entries are real. Measured 2026-11-23 on a
company search: one usable seat out of three, 9 of its 14 companies failed verification, and the
verification alone cost about 400 thousand tokens.

Judgment questions ("which of these should I pick, and why") stay on the plain flow. Split a mixed
task: fact search here first, then a plain panel on the verified list.

## Step 1. Propose, at `low` or `medium`

The seats nominate, they do not prove. Brief as in the main flow, with this return block:

```
# Return exactly these sections
## Position     — one line: how many candidates and how sure you are of the list as a whole
## Candidates   — a Markdown table, one row each, at most <N> rows, best first:
                  | name | domain | source URL | which hard condition is confirmed by that URL | which is NOT confirmed |
                  The domain is the bare site (example.com), no scheme and no path.
                  A candidate with no source URL you opened yourself is left out, not marked "unverified".
## Confidence   — low / medium / high, one sentence
```

Put the hard conditions in `# Task` as a numbered list, so the last two columns can cite them by
number. Name what is already known and must not be repeated.

## Step 2. Merge by domain

Read the three tables and build one: a row per domain, with which seats named it. Names differ
between seats (a product, a legal entity, a rebrand); the domain is the key. A domain named by two
or three seats goes first, but agreement here means only that the name is easy to find.

## Step 3. Verify once

One verifier, not three: a single subagent with web access, or one seat
(`CONSILIUM_SKIP="codex,agy"` at `high`). It gets the merged table and the numbered conditions and
returns, per row, each condition as `yes` / `no` / `unknown` with the URL it read and the date on
the page. A row with a `no` on a hard condition is dropped; `unknown` stays, marked.

## Deliver

The verified table, then what was dropped and why in one line each. Say how many candidates were
proposed and how many survived: that ratio is the honest measure of the list.
