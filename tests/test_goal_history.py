#!/usr/bin/env python3
"""Synthetic-transcript tests for skills/goal-prompt/references/history.py.

Run: python3 tests/test_goal_history.py   -> prints OK, exits 0
"""
import json
import os
import shutil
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
    a = {"type": "goal_status", "met": met, "reason": "r",
         "durationMs": 60000, "iterations": 3, "tokens": 1000}
    if failed:
        a["failed"] = True
    return {"type": "attachment", "attachment": a}


def not_met(reason, **extra):
    return {"type": "attachment", "attachment": {"type": "goal_status", "met": False, "reason": reason, **extra}}


def notice(content):
    return {"type": "system", "subtype": "informational", "content": content}


def start(goal, uuid="u"):
    return [user(INV.format("/goal " + goal), uuid),
            user(f"<local-command-stdout>Goal set: /goal {goal}</local-command-stdout>")]


PAUSED = "Goal paused · goal checks kept finding it unmet this turn · send a message to continue"


def run(records, db=None, flags=()):
    with tempfile.TemporaryDirectory() as d:
        proj = os.path.join(d, "proj")
        os.makedirs(proj)
        with open(os.path.join(proj, "s.jsonl"), "w") as fh:
            for r in records:
                fh.write(json.dumps(r) + "\n")
        cmd = [sys.executable, "-I", SCRIPT, "--claude-root", d, "--codex-db", db or os.path.join(d, "none.sqlite"), *flags]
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
    {"type": "attachment", "attachment": {"type": "goal_status", "met": False, "reason": "not yet"}},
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

# a run ended by its own cap or blocker exit is not an achievement
own = status(True)
own["attachment"]["unfinished"] = True
rc, out, _ = run([*start("Goal: capped"), own])
check("achieved=0 own-limit=1" in out, f"unfinished run counted as achieved: {out}")
done = status(True)
done["attachment"]["unfinished"] = False
rc, out, _ = run([*start("Goal: finished"), done])
check("achieved=1 own-limit=0" in out, f"unfinished=false read as own-limit: {out}")

# the block cap pauses a run without ending it; sentinel records are not verdicts; other pauses do not count
rc, out, _ = run([*start("Goal: spin"), not_met("", sentinel=True), not_met("no proof"), not_met("no proof"),
                  notice(PAUSED), notice("Goal paused · usage limit reached · send a message after it resets"),
                  status(True)])
check("achieved=1" in out, f"pause ended the run: {out}")
check("paused by the block cap=1 of which achieved=1; not-met verdicts=2, in paused runs=2" in out, f"pause counts: {out}")

# a new accepted goal replaces the open one; a rejected one leaves it running
rc, out, _ = run([*start("Goal: one", "u1"), *start("Goal: two", "u2"), status(True)])
check("achieved=1" in out and "replaced=1 open=0" in out, f"replaced run: {out}")
rc, out, _ = run([
    *start("Goal: one", "u1"),
    sysrec(INV.format("/goal " + "x" * 4100)),
    sysrec("<local-command-stdout>Goal condition is limited to 4000 characters (got 4106)</local-command-stdout>"),
    status(True),
])
check("rejected=1" in out and "achieved=1" in out and "replaced=0 open=0" in out, f"rejected goal ended the active one: {out}")

# an unrecoverable error clears the goal
rc, out, _ = run([*start("Goal: auth"),
                  notice('Goal cleared after an unrecoverable error (authentication failed): "/goal Goal: auth"')])
check("error=1" in out and "open=0" in out, f"unrecoverable error: {out}")

# the host writes a start record just before the invocation: one run, not two
def started(goal):
    return not_met("", sentinel=True) | {"attachment": {"type": "goal_status", "met": False, "sentinel": True,
                                                        "condition": "/goal " + goal}}


rc, out, _ = run([started("Goal: one"), *start("Goal: one"), not_met("no"), started("Goal: one"), status(True)])
check("invocations=1 accepted=1" in out and "achieved=1" in out and "replaced=0" in out, f"start record doubled the run: {out}")

# a goal typed while a turn was running leaves only that start record
rc, out, _ = run([started("Goal: queued"), not_met("no proof"), status(True)])
check("invocations=1 accepted=1" in out and "achieved=1" in out, f"queued goal lost: {out}")
rc, out, _ = run([started("Goal: one"), *start("Goal: one"), started("Goal: queued"), status(False, failed=True)])
check("accepted=2" in out and "replaced=1" in out and "failed=1" in out, f"queued goal's verdict went to the old one: {out}")

# the active goal finishes while a new, later rejected, invocation is pending
rc, out, _ = run([
    *start("Goal: one", "u1"),
    sysrec(INV.format("/goal " + "x" * 4100)),
    status(True),
    sysrec("<local-command-stdout>Goal condition is limited to 4000 characters (got 4106)</local-command-stdout>"),
])
check("accepted=1 rejected=1" in out and "achieved=1" in out and "open=0" in out, f"verdict landed on the pending goal: {out}")

# a goal typed during a turn does not drop another one that is still pending
rc, out, _ = run([user(INV.format("/goal Goal: slow")), started("Goal: queued"),
                  user("<local-command-stdout>Goal set: /goal Goal: slow</local-command-stdout>"), status(True)])
check("accepted=2" in out and "no-verdict=0" in out, f"pending goal dropped: {out}")

# a late verdict that names the replaced goal does not end the new one
late = status(True)
late["attachment"]["condition"] = "/goal Goal: one"
mine = status(False, failed=True)
mine["attachment"]["condition"] = "/goal Goal: two"
rc, out, _ = run([*start("Goal: one"), *start("Goal: two"), late, mine])
check("achieved=0" in out and "failed=1" in out and "replaced=1" in out, f"late verdict closed the wrong goal: {out}")

# /goal clear typed during a turn leaves only a closing marker; an error notice after one names the cause
closed = {"type": "attachment", "attachment": {"type": "goal_status", "met": True, "sentinel": True,
                                               "condition": "/goal Goal: one"}}
rc, out, _ = run([started("Goal: one"), *start("Goal: one"), closed, *start("Goal: two"), status(True)])
check("cleared=1 replaced=0 open=0" in out and "achieved=1" in out, f"closing marker: {out}")
rc, out, _ = run([*start("Goal: one"), closed, notice("Goal cleared after an unrecoverable error (disk full)")],
                 flags=("--reasons",))
check("error=1 cleared=0" in out and "disk full" in out, f"error after a closing marker: {out}")

rc, out, _ = run([*start("Goal: one"), closed, status(True) | {"attachment": {**own["attachment"], "condition": "/goal Goal: one"}}])
check("own-limit=1" in out and "cleared=0" in out, f"verdict after a closing marker: {out}")

# malformed metrics and timestamps are left out of the medians, not fatal
odd = status(True)
odd["attachment"].update(durationMs="60000", iterations=10 ** 400, tokens=float("nan"))
undated = user(INV.format("/goal Goal: odd"))
undated["timestamp"] = None
rc, out, err = run([undated, user("<local-command-stdout>Goal set: /goal Goal: odd</local-command-stdout>"), odd,
                    *start("Goal: next"), status(False, failed=True)], flags=("--rows", "--reasons"))
check(rc == 0 and "achieved=1" in out and "minutes=1 " in out, f"malformed fields: rc={rc} {out} {err}")

# reasons are transcript text: printed only when asked for, and only for runs that went wrong
bad = [*start("Goal: spin"), not_met("the merge line was never printed"), notice(PAUSED)]
rc, out, _ = run(bad)
check("never printed" not in out, f"reason text leaked into the default output: {out}")
rc, out, _ = run(bad, flags=("--reasons",))
check("the merge line was never printed" in out, f"--reasons printed no reason: {out}")
rc, out, _ = run([*start("Goal: fine"), not_met("one more turn"), status(True)], flags=("--reasons",))
check("one more turn" not in out, f"--reasons listed a run that simply finished: {out}")
rc, out, _ = run([*start("Goal: both"), not_met("proof missing"), status(False, failed=True)], flags=("--reasons",))
check("last not met: proof missing" in out and "ended: r" in out, f"terminal reason hid the last not-met one: {out}")

rc, out, _ = run([*start("Goal: two reasons"), not_met("waiting for approval"), notice(PAUSED), not_met("typecheck not shown")],
                 flags=("--reasons",))
check("at the last pause: waiting for approval" in out and "last not met: typecheck not shown" in out, f"pause reason: {out}")
rc, out, err = run([*start("Goal: emoji"), not_met("cut \ud83d here"), notice(PAUSED)], flags=("--reasons",))
check(rc == 0 and "cut \\ud83d here" in out, f"lone surrogate: rc={rc} {out} {err}")

rc, out, _ = run([*start("Goal: pause only"), not_met("waiting for a click"), notice(PAUSED), not_met("")], flags=("--reasons",))
check("at the last pause: waiting for a click" in out, f"pause reason without a later one: {out}")

# a condition that quotes the wrapper's closing tag is still one run
quoted = "Goal: the parser keeps `</command-args>` in a condition"
rc, out, _ = run([started(quoted), *start(quoted), status(True) | {"attachment": {**status(True)["attachment"], "condition": "/goal " + quoted}}])
check("invocations=1 accepted=1" in out and "achieved=1" in out and "replaced=0 open=0" in out, f"quoted closing tag: {out}")

# fractional durations survive the median
rc, out, _ = run([
    user(INV.format("/goal Goal: quick")),
    user("<local-command-stdout>Goal set: /goal Goal: quick</local-command-stdout>"),
    {"type": "attachment", "attachment": {"type": "goal_status", "met": True, "reason": "r",
                                           "durationMs": 30000, "iterations": 1, "tokens": 10}},
])
check("minutes=0.5" in out, f"sub-minute duration lost: {out}")

# a large history is read by worker processes; files without an invocation and empty files are skipped
with tempfile.TemporaryDirectory() as d:
    proj = os.path.join(d, "proj")
    os.makedirs(proj)
    for i in range(60):
        with open(os.path.join(proj, f"s{i}.jsonl"), "w") as fh:
            if i % 3 == 0:
                for r in [*start(f"Goal: {i}"), status(True)]:
                    fh.write(json.dumps(r) + "\n")
            elif i % 3 == 1:
                fh.write(json.dumps(user("no goal here")) + "\n")
    p = subprocess.run([sys.executable, "-I", SCRIPT, "--claude-root", d, "--codex-db", os.path.join(d, "none")],
                       capture_output=True, text=True)
    check(p.returncode == 0 and "invocations=20 accepted=20" in p.stdout and "achieved=20" in p.stdout,
          f"parallel read: rc={p.returncode} {p.stdout} {p.stderr}")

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

    # Codex uses WAL: closed cleanly in a directory nobody can write to, it is still read, with no sidecars made
    ro = os.path.join(d, "ro")
    os.makedirs(ro)
    wal = os.path.join(ro, "goals.sqlite")
    shutil.copy(db, wal)
    con = sqlite3.connect(wal)
    check(con.execute("pragma journal_mode=wal").fetchone()[0] == "wal", "no WAL here")
    con.execute("update thread_goals set tokens_used=2")
    con.commit()
    con.close()
    os.chmod(ro, 0o555)
    rc, out, err = run([], db=wal)
    left = os.listdir(ro)
    os.chmod(ro, 0o755)
    check(rc == 0 and "codex rows=4" in out and left == ["goals.sqlite"], f"WAL database: {left} {out} {err}")
    con = sqlite3.connect(wal)   # Codex is running: rows still in the -wal file count
    con.execute("insert into thread_goals values ('t5','g5','Goal: live','active',null,1,1,9,9)")
    con.commit()
    crashed = os.path.join(d, "crashed")   # the same rows with no -shm, as after a crash: nothing appears beside them
    os.makedirs(crashed)
    for name in ("goals.sqlite", "goals.sqlite-wal"):
        shutil.copy(os.path.join(ro, name), crashed)
    before = sorted(os.listdir(ro))
    for path in (wal, os.path.join(crashed, "goals.sqlite")):
        rc, out, err = run([], db=path)
        check("codex rows=5" in out, f"rows in the WAL of {path}: {out} {err}")
    check(sorted(os.listdir(ro)) == before and len(os.listdir(crashed)) == 2, "reading a WAL database left files")
    con.execute("pragma wal_checkpoint(truncate)")   # Codex still running, everything moved to the main file
    con.execute("insert into thread_goals values ('t6','g6','Goal: later','active',null,1,1,9,9)")
    con.commit()
    os.chmod(ro, 0o555)   # the live files are read where nothing can be written
    rc, out, err = run([], db=wal)
    os.chmod(ro, 0o755)
    check("codex rows=6" in out, f"live WAL after a checkpoint: {out} {err}")
    con.close()
    with open(wal, "w") as fh:
        fh.write("not a database, " * 99)
    rc, out, _ = run([*start("Goal: kept"), status(True)], db=wal)
    check(rc == 0 and "achieved=1" in out and "codex: history unavailable" in out, f"broken database: {rc} {out}")

# the default root follows CLAUDE_CONFIG_DIR
with tempfile.TemporaryDirectory() as d:
    for base, goals in ((".claude", 1), ("work", 2)):
        proj = os.path.join(d, base, "projects", "p")
        os.makedirs(proj)
        with open(os.path.join(proj, "s.jsonl"), "w") as fh:
            fh.write("".join(json.dumps(r) + "\n" for _ in range(goals) for r in [*start("Goal: x"), status(True)]))
    env = {k: v for k, v in os.environ.items() if k != "CLAUDE_CONFIG_DIR"} | {"HOME": d}
    for extra, want in (({}, 1), ({"CLAUDE_CONFIG_DIR": os.path.join(d, "work")}, 2)):
        out = subprocess.run([sys.executable, "-I", SCRIPT], capture_output=True, text=True, env=env | extra).stdout
        check(f"invocations={want} " in out, f"default root with {extra}: {out}")
    home = os.path.join(d, "codex")
    os.makedirs(home)
    con = sqlite3.connect(os.path.join(home, "goals_1.sqlite"))
    con.execute("create table thread_goals (thread_id, goal_id, objective, status, tokens_used, time_used_seconds, created_at_ms)")
    con.commit()
    con.close()
    out = subprocess.run([sys.executable, "-I", SCRIPT], capture_output=True, text=True, env=env | {"CODEX_HOME": home}).stdout
    check("codex rows=0" in out, f"CODEX_HOME ignored: {out}")

print("OK")
