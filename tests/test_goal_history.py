#!/usr/bin/env python3
"""Synthetic-transcript tests for skills/goal-prompt/references/history.py.

Run: python3 tests/test_goal_history.py   -> prints OK, exits 0
"""
import json
import os
import sqlite3
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "skills", "goal-prompt", "references", "history.py")
INV = "<command-name>/goal</command-name>\n<command-message>goal</command-message>\n<command-args>{}</command-args>"


def user(content, uuid="u"):
    return {"type": "user", "uuid": uuid, "timestamp": "2026-11-28T00:00:00Z", "message": {"content": content}}


def sysrec(content):
    return {"type": "system", "subtype": "local_command", "content": content}


def status(met, failed=False):
    a = {"type": "goal_status", "met": met, "condition": "x", "reason": "r",
         "durationMs": 60000, "iterations": 3, "tokens": 1000}
    if failed:
        a["failed"] = True
    return {"type": "attachment", "attachment": a}


def run(records, db=None):
    with tempfile.TemporaryDirectory() as d:
        proj = os.path.join(d, "proj")
        os.makedirs(proj)
        with open(os.path.join(proj, "s.jsonl"), "w") as fh:
            for r in records:
                fh.write(json.dumps(r) + "\n")
        cmd = [sys.executable, "-I", SCRIPT, "--claude-root", d, "--codex-db", db or os.path.join(d, "none.sqlite")]
        p = subprocess.run(cmd, capture_output=True, text=True)
        return p.returncode, p.stdout, p.stderr


def check(cond, msg):
    if not cond:
        print("FAIL:", msg)
        sys.exit(1)


# current envelope: verdict as a user <local-command-stdout> record, then an achieved outcome
rc, out, _ = run([
    user(INV.format("/goal Goal: tests pass")),
    user("<local-command-stdout>Goal set: /goal Goal: tests pass</local-command-stdout>"),
    {"type": "attachment", "attachment": {"type": "goal_status", "met": False, "condition": "x", "reason": "not yet"}},
    status(True),
])
check(rc == 0, f"current envelope exit {rc}")
check("invocations=1 accepted=1 rejected=0" in out, f"current envelope counts: {out}")
check("achieved=1" in out, f"achieved outcome: {out}")

# older envelope: invocation and rejection both as system local_command records
rc, out, _ = run([
    sysrec(INV.format("/goal " + "x" * 4100)),
    sysrec("<local-command-stdout>Goal condition is limited to 4000 characters (got 4106)</local-command-stdout>"),
])
check(rc == 0, f"system envelope exit {rc}")
check("invocations=1 accepted=0 rejected=1" in out, f"system envelope counts: {out}")

# failed outcome, and a quoted copy of the marker inside an assistant message must not count
rc, out, _ = run([
    {"type": "assistant", "message": {"content": [{"type": "text", "text": INV.format("/goal quoted") +
                                                   " Goal condition is limited to 4000 characters"}]}},
    user([{"type": "tool_result", "content": "Goal set: /goal quoted"}]),
    user(INV.format("/goal Goal: deploy")),
    user("<local-command-stdout>Goal set: /goal Goal: deploy</local-command-stdout>"),
    status(False, failed=True),
])
check(rc == 0, f"quoted copy exit {rc}")
check("invocations=1 accepted=1 rejected=0" in out, f"quoted copy counted: {out}")
check("failed=1" in out, f"failed outcome: {out}")

# bare /goal is a status check, /goal clear ends the run as cleared
rc, out, _ = run([
    user(INV.format("/goal Goal: refactor")),
    user("<local-command-stdout>Goal set: /goal Goal: refactor</local-command-stdout>"),
    user(INV.format("")),
    user(INV.format("clear")),
])
check("invocations=1" in out and "cleared=1" in out, f"status check / clear: {out}")

# a status check whose output quotes "Goal cleared" inside the condition must not cancel the run
rc, out, _ = run([
    user(INV.format("/goal Goal: note says Goal cleared is a marker")),
    user("<local-command-stdout>Goal set: /goal Goal: note says Goal cleared is a marker</local-command-stdout>"),
    user(INV.format("")),
    user("<local-command-stdout>Goal active: /goal Goal: note says\nGoal cleared is a marker</local-command-stdout>"),
    status(True),
])
check("achieved=1" in out and "cleared=0" in out, f"status output read as a clear: {out}")

# valid JSON of an odd shape is skipped, not fatal
rc, out, _ = run([
    None, [], {"type": "user", "message": None}, {"type": "user", "message": {"content": [{"text": None}]}},
    user(INV.format("/goal Goal: survive")),
    user("<local-command-stdout>Goal set: /goal Goal: survive</local-command-stdout>"),
])
check(rc == 0 and "invocations=1 accepted=1" in out, f"odd records crashed or miscounted: rc={rc} {out}")

# fractional durations survive the median
rc, out, _ = run([
    user(INV.format("/goal Goal: quick")),
    user("<local-command-stdout>Goal set: /goal Goal: quick</local-command-stdout>"),
    {"type": "attachment", "attachment": {"type": "goal_status", "met": True, "condition": "x", "reason": "r",
                                           "durationMs": 30000, "iterations": 1, "tokens": 10}},
])
check("minutes=0.5" in out, f"sub-minute duration lost: {out}")

# failure path: invocations with no verdict record of any known shape -> nonzero exit, message
rc, out, err = run([
    user(INV.format("/goal Goal: one")),
    {"type": "system", "subtype": "future_shape", "content": "Goal set: /goal Goal: one"},
])
check(rc == 2, f"no-verdict exit should be 2, got {rc}")
check("format changed" in err, f"no-verdict message missing: {err}")

# Codex: pointer objectives are resolved to the attachment's length
with tempfile.TemporaryDirectory() as d:
    sub = os.path.join(d, "dir with space.txt")
    os.makedirs(sub)
    att = os.path.join(sub, "pasted-text-1.txt")
    with open(att, "w") as fh:
        fh.write("y" * 500)
    db = os.path.join(d, "goals#1%?.sqlite")
    con = sqlite3.connect(db)
    con.execute("create table thread_goals (thread_id text primary key, goal_id text, objective text, status text,"
                " token_budget integer, tokens_used integer, time_used_seconds integer,"
                " created_at_ms integer, updated_at_ms integer)")
    con.execute("insert into thread_goals values ('t1','g1',?,'blocked',null,10,20,1,2)",
                (f"pasted text file: {att}. Read this file before continuing.",))
    con.execute("insert into thread_goals values ('t2','g2','quote: pasted text file: /tmp/example.txt. done',"
                "'complete',null,30,5400,3,4)")
    con.execute("insert into thread_goals values ('t3','g3',?,'complete',null,1,5400,5,6)",
                ("pasted text file: /tmp/a.txt. Read this file before continuing.\n"
                 "Goal: compare against /tmp/b.txt. Read this file before continuing.",))
    con.execute("insert into thread_goals values ('t4','g4',?,'complete',null,1,5400,7,8)",
                ("Goal: see the note. pasted text file: /tmp/c.txt. Read this file before continuing.",))
    con.commit()
    con.close()
    before = set(os.listdir(d))
    rc, out, _ = run([], db=db)
    check(rc == 0, f"codex exit {rc}")
    check(set(os.listdir(d)) == before, "read-only open created a file")
    check("codex rows=4 pointers=1 resolved=1" in out, f"codex counts (multiline or quoted pointer must not count): {out}")
    check("codex blocked=1" in out and "length=500" in out, f"pointer length not resolved: {out}")
    check("codex complete=3" in out and "hours=1.5" in out, f"fractional hours lost: {out}")

print("OK")
