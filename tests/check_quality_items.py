#!/usr/bin/env python3
"""Are the 8 quality improvements of 2026-12 in the consilium skill? Prints the evidence per item, then N/8 done.
Run: python3 tests/check_quality_items.py   (about a minute: item 6 waits out a real 60 s deadline)

Items 6 and 7 are behaviour: run.sh and collect.py run against the stubs of test_runner.py. The rest is instructions
to a model, so the check is that the text is there, in the step it belongs to, and the matched line is printed.
"""
import re
import sys
from pathlib import Path

import test_runner

SKILL = Path(__file__).resolve().parents[1] / "skills/consilium"
MAIN = (SKILL / "SKILL.md").read_text()
REVIEW = (SKILL / "references/review.md").read_text()
FACTS = (SKILL / "references/research-facts.md").read_text()


def step(title):
    """The body of one `### N. <title>` step, up to the next step or section."""
    m = re.search(rf"^### \d+\. {re.escape(title)}.*?$(.*?)(?=^### \d|^## (?:Notes|Modes)|\Z)", MAIN, re.M | re.S)
    return m.group(1) if m else ""


def has(text, *patterns):
    """Each pattern has to match; a line break in the prose counts as a space. Returns (ok, evidence)."""
    ok, out = True, []
    for p in patterns:
        m = re.search(p.replace(" ", r"\s+"), text)
        ok &= bool(m)
        if m:
            start, end = text.rfind("\n", 0, m.start()) + 1, text.find("\n", m.end())
            out.append("found: " + " ".join(text[start:end if end >= 0 else None].split()))
        else:
            out.append(f"MISSING: {p}")
    return ok, out


def lacks(name, text, *patterns):
    hits = [p for p in patterns if re.search(p.replace(" ", r"\s+"), text)]
    return not hits, [f"STILL THERE in {name}: {p}" for p in hits] or [f"gone from {name}: {', '.join(patterns)}"]


def both(*results):
    return all(ok for ok, _ in results), [line for _, lines in results for line in lines]


def cases(*names):
    ok, out = True, []
    for name, passed, detail in test_runner.run_tests(names):
        ok &= passed
        out.append(f"{'pass' if passed else 'FAIL'} {name}: {detail}")
    return ok, out


def in_order(*titles):
    at = [MAIN.find(f". {t}\n") for t in titles]
    ok = -1 not in at and at == sorted(at)
    return ok, [("in this order: " if ok else "WRONG ORDER: ") + " -> ".join(titles)]


BRIEF, FAN, CHECK = step("Write the brief"), step("Fan out"), step("Check what the verdict hangs on")
SYNTH, DELIVER = step("Synthesize"), step("Deliver")

ITEMS = [
    ("facts before the brief", lambda: has(
        BRIEF, r"Go through this conversation, memory and the project files", r"`## Known facts`, at most 200 words",
        r"options already rejected", r'"open to challenge"', r"marked `ASSUMED:`", r"own recommendation stays out of the brief",
        r"\n# Context\n## Known facts\n")),
    ("assumptions shown while the seats work", lambda: has(
        FAN, r"Right after the launch", r"up to 5 lines of facts and assumptions", r"at most one question", r"Do not wait for a reply",
        r"goes into step 5")),
    ("decisive claims checked before the synthesis", lambda: both(
        in_order("Collect", "Check what the verdict hangs on", "Synthesize — the whole point"),
        has(step("Collect"), r"without a verdict, plus the claims step 4 has to check", r"One usable seat → steps 4-6 all the same"),
        has(CHECK, r"`<DIR>/checks\.md`: up to 3 claims", r"unanimous ones included", r"6 tool calls at most",
            r"confirmed \| refuted \| not checkable"))),
    ("short answer built on the strongest one", lambda: has(
        SYNTH, r"Start from the strongest answer", r"contradicts a known fact is dropped even when it is unanimous",
        r"about 300 words, in the user's language, unfamiliar terms explained", r"the recommendation and the first step",
        r'"checked" \(step 4\) or "judgment"', r"the strongest objection", r"what would change the decision", r"needed from the user",
        r"review mode every material finding stays in the chat", r"`<DIR>/report\.md`: the full account")),
    ("what would flip it, not a confidence level", lambda: both(
        has(BRIEF, r"## Confidence — the weakest assumption .* the one fact that would flip it"),
        has(REVIEW, r"## Confidence — the weakest assumption .* the one fact that would flip it"),
        has(FACTS, r"## Confidence — the weakest assumption .* the one fact that would flip it"),
        *(lacks(n, t, r"low / medium / high") for n, t in (("SKILL.md", MAIN), ("review.md", REVIEW), ("research-facts.md", FACTS))))),
    ("runner: web counter, neon-high, retries", lambda: cases(
        "test_stubs_win_over_real_clis", "test_three_seats_answer", "test_web_counts_claude_searches", "test_high_tier_runs_neon_high",
        "test_agy_503_then_success", "test_agy_429_is_not_retried", "test_agy_404_is_not_retried",
        "test_agy_login_error_is_not_retried", "test_a_second_503_ends_the_seat_inside_the_deadline",
        "test_hung_retry_dies_at_the_original_deadline")),
    ("outcome log", lambda: both(
        cases("test_note_appends_an_outcome"),
        has(DELIVER, r"After the user's next message", r"--note .* <kind>",
            r"`missing-fact` .*`unclear`, `check-this`, `accepted`, `other`"))),
    ("two wrong promises removed", lambda: both(
        lacks("SKILL.md", MAIN, r"all three agree you are probably right", r"All three seats search the web"),
        has(MAIN, r"All three seats can search the web"))),
]


if __name__ == "__main__":
    done = 0
    for n, (title, check) in enumerate(ITEMS, 1):
        ok, evidence = check()
        done += ok
        print(f"{n}. {title}: {'done' if ok else 'NOT DONE'}")
        for line in evidence:
            print(f"     {line}")
    print(f"{done}/{len(ITEMS)} done")
    sys.exit(done != len(ITEMS))
