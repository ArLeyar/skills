#!/usr/bin/env python3
"""Goal history from the hosts' own records: Claude Code transcripts and the Codex goals SQLite.

usage: history.py [--claude-root DIR]... [--codex-db PATH] [--rows] [--reasons]
  default --claude-root: $CLAUDE_CONFIG_DIR/projects, else ~/.claude/projects (symlinked config dirs resolve to one file set)
  default --codex-db:    $CODEX_HOME/goals_1.sqlite, else ~/.codex/goals_1.sqlite; with `sqlite_home` set in config.toml
                         pass the path. Read-only, no files made beside it; absent or unreadable = no Codex section
  --rows                 also print one metadata line per run (ids, lengths, outcome; never the text)
  --reasons              for every Claude run that was not achieved or was paused, print the evaluator's
                         last not-met reason and the reason it ended. This is transcript text: read it locally, never publish it

Prints counts only, unless --reasons is given. Exit 0 = parsed; 2 = Claude invocations found but no verdict matched any of
them, which means the record shapes below went stale: fix the parser, do not report zero runs.

Claude record shapes, as written by current Claude Code (check them again when this exits 2):
  invocation  message.content of a type=user record, or top-level content of a type=system,
              subtype=local_command record (where rejected invocations land), starting with
              "<command-name>/goal</command-name>"; the condition sits in <command-args>
  verdict     the first local-command output after it, in either envelope:
              type=user, message.content starts with "<local-command-stdout>"   (current)
              type=system, subtype=local_command, top-level content            (older, rejections)
              "Goal set" = the run started; "limited to 4000 characters" = it never did
  outcome     type=attachment, attachment.type=goal_status carrying durationMs:
              met=true -> achieved; met=true with unfinished=true -> own-limit (the condition's own cap
              or blocker exit ended it, the work may be unfinished); failed=true -> failed (the
              evaluator judged it impossible);
              iterations, tokens and durationMs give the run's turns, spend and wall time
              type=system local_command "Goal cleared" -> cleared by hand
              type=system, subtype=informational, "Goal cleared after an unrecoverable error" -> error
              a new accepted condition while a run is still open -> replaced
  close       attachment.type=goal_status, sentinel=true, met=true: cleared. On its own when the user
              typed the clear while a turn was running; an error notice after it names another cause
  start       attachment.type=goal_status, sentinel=true, met=false, with the condition: written just
              before the invocation when a goal starts, again for the same goal after a resume. A goal
              typed while a turn was running leaves this record and no invocation
  not met     attachment.type=goal_status, met=false, a reason, no durationMs and no sentinel: one verdict
  pause       type=system, subtype=informational, "Goal paused": the run stays open. "kept finding it
              unmet" is the block cap: repeated not-met verdicts with no tool call in between
Quoted copies of these strings inside assistant messages, tool results and attachments are not
records and are never counted: only the envelopes above are read.
"""
import argparse
import glob
import json
import mmap
import os
import re
import shutil
import sqlite3
import statistics
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor
from contextlib import closing, nullcontext
from pathlib import Path

# A line holding none of these is no record this parser reads, so json.loads never sees it. Claude Code
# writes them literally, never as JSON escapes.
MARKERS = ("/goal</command-name>", "local-command-stdout", "local_command", "informational", "goal_status")
CANCEL = {"clear", "stop", "off", "reset", "none", "cancel"}
INVOKE = "<command-name>/goal</command-name>"
ARGS_RE = re.compile(r"<command-args>(.*)</command-args>", re.S)   # greedy: a condition may quote the closing tag
POINTER_RE = re.compile(r"^pasted text file: ([^\n]+\.txt)\. Read this file before continuing\.?\s*$")
STDOUT = "<local-command-stdout>"


def text_of(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(p["text"] for p in content if isinstance(p, dict) and isinstance(p.get("text"), str))
    return ""


def message_content(rec):
    msg = rec.get("message")
    return msg.get("content") if isinstance(msg, dict) else None


def local_output(rec):
    """Text of a local-command output record in either envelope, else None."""
    if rec.get("type") == "system" and rec.get("subtype") == "local_command":
        c = rec.get("content")
    elif rec.get("type") == "user":
        c = message_content(rec)
        if not (isinstance(c, str) and c.startswith(STDOUT)):
            return None
    else:
        return None
    if not isinstance(c, str):
        return None
    return c.removeprefix(STDOUT).strip()   # the response itself, so a prefix match is exact


def has_goal(path):
    """No goal marker in the raw bytes means no run in the file: most of the history is skipped here."""
    try:
        with open(path, "rb") as fh, mmap.mmap(fh.fileno(), 0, access=mmap.ACCESS_READ) as raw:
            return any(raw.find(m.encode()) != -1 for m in ("/goal</command-name>", "goal_status"))
    except ValueError:   # an empty file cannot be mapped
        return False


def parse_file(path):
    return parse_transcript(path) if has_goal(path) else []


def bare(condition):
    return condition.strip().removeprefix("/goal").strip() if isinstance(condition, str) else ""


def new_run(path, rec, condition):
    ts = rec.get("timestamp")
    return {"file": path, "uuid": rec.get("uuid"), "ts": ts if isinstance(ts, str) else "",
            "cond": bare(condition), "typed": True, "len": len(condition.strip()), "verdict": None, "outcome": "open",
            "iterations": None, "tokens": None, "duration_ms": None,
            "not_met": 0, "paused": 0, "reason": None, "pause_reason": None, "end_reason": None}


def parse_transcript(path):
    # active: the goal the host is running. pending: typed, not yet accepted or rejected.
    # marked: the goal closed by the host's bare closing marker; a notice right after may say why.
    runs, active, pending, marked, status_pending = [], None, None, None, False

    def accept(run):
        nonlocal active, pending, marked
        if active and active["outcome"] == "open":
            active["outcome"] = "replaced"
        run["verdict"] = "set"
        active, marked = run, None
        pending = None if pending is run else pending

    with open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            if not any(m in line for m in MARKERS):
                continue
            try:
                rec = json.loads(line)
            except ValueError:
                continue
            if not isinstance(rec, dict):
                continue
            body = ""
            if rec.get("type") == "user":
                body = text_of(message_content(rec))
            elif rec.get("type") == "system" and rec.get("subtype") == "local_command":
                body = text_of(rec.get("content"))
            if body.startswith(INVOKE):
                m = ARGS_RE.search(body)
                arg = (m.group(1) if m else "").strip()
                word = bare(arg).lower()
                if not word:   # bare /goal is a status check: the active goal stays active,
                    status_pending = True   # and the output it prints is not a verdict or a clear
                    continue
                if word in CANCEL:
                    if active and active["outcome"] == "open":
                        active["outcome"] = "cleared"
                    active = None
                    continue
                status_pending = False
                if active and not active["typed"] and active["cond"] == bare(arg) and not active["not_met"]:
                    active.update(uuid=rec.get("uuid"), len=len(arg), typed=True)   # its own start record
                    continue
                pending = new_run(path, rec, arg)
                runs.append(pending)
                continue
            out = local_output(rec)
            if out is not None:
                if status_pending:
                    status_pending = False
                elif pending and out.startswith("Goal set"):
                    accept(pending)
                elif pending and out.startswith("Goal condition is limited to 4000 characters"):
                    pending["verdict"], pending["outcome"] = "rejected", "never-ran"
                    pending = None   # a rejected condition leaves the active goal running
                elif active and out.startswith("Goal cleared"):
                    active["outcome"] = "cleared"
                    active = None
                continue
            if rec.get("type") == "system" and rec.get("subtype") == "informational":
                note = text_of(rec.get("content"))
                if active and note.startswith("Goal paused") and "kept finding it unmet" in note:
                    active["paused"] += 1
                    active["pause_reason"] = active["reason"]
                elif (active or marked) and note.startswith("Goal cleared after an unrecoverable error"):
                    (active or marked).update(outcome="error", end_reason=note)
                    active = marked = None
                continue
            att = rec.get("attachment") if rec.get("type") == "attachment" else None
            if not isinstance(att, dict) or att.get("type") != "goal_status":
                continue
            if att.get("sentinel"):
                # met=false marks a start. It comes just before the invocation record, repeats for the
                # active goal after a resume, and is all that a goal typed during a turn leaves here.
                cond = bare(att.get("condition"))
                if att.get("met") is True and active and active["cond"] == cond:
                    active["outcome"], marked, active = "cleared", active, None
                if att.get("met") is not False or not cond:
                    continue
                if pending and pending["cond"] == cond:
                    accept(pending)
                elif not active or active["cond"] != cond:
                    runs.append(new_run(path, rec, att["condition"]))
                    accept(runs[-1])
                    runs[-1]["typed"] = False
                continue
            if active is None and marked and "durationMs" in att and bare(att.get("condition")) == marked["cond"]:
                active, marked = marked, None   # the verdict explains the closing marker before it
            if active is None or (att.get("condition") and bare(att["condition"]) != active["cond"]):
                continue   # a late verdict for a goal that was already replaced
            if "durationMs" not in att:
                if att.get("met") is False:
                    active["not_met"] += 1
                    active["reason"] = att.get("reason")
                continue
            if att.get("met"):
                active["outcome"] = "own-limit" if att.get("unfinished") else "achieved"
            else:
                active["outcome"] = "failed" if att.get("failed") else "ended"
            active["end_reason"] = att.get("reason")
            active["iterations"] = att.get("iterations")
            active["tokens"] = att.get("tokens")
            active["duration_ms"] = att.get("durationMs")
            active = None
    return runs


def claude_files(roots):
    seen, files = set(), []
    for root in roots:
        for f in glob.glob(os.path.join(os.path.expanduser(root), "*", "*.jsonl")):
            real = os.path.realpath(f)
            if real not in seen:
                seen.add(real)
                files.append(real)
    return sorted(files)


def is_number(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and abs(x) < 1e15


def med(xs):
    xs = [x for x in xs if is_number(x)]
    return f"{statistics.median(xs):.4g}" if xs else "-"


OUTCOMES = ("achieved", "own-limit", "failed", "ended", "error", "cleared", "replaced", "open")


def report_claude(roots, rows, reasons=False):
    files = claude_files(roots)
    if len(files) > 50:   # the scan is mostly waiting for the disk; four readers do not load the machine
        with ProcessPoolExecutor(max_workers=4) as pool:
            parsed = list(pool.map(parse_file, files, chunksize=8))
    else:
        parsed = [parse_file(f) for f in files]
    runs = [r for rs in parsed for r in rs]
    verdicts = [r for r in runs if r["verdict"]]
    print(f"claude invocations={len(runs)} accepted={sum(r['verdict'] == 'set' for r in runs)} "
          f"rejected={sum(r['verdict'] == 'rejected' for r in runs)} no-verdict={len(runs) - len(verdicts)}")
    if runs and not verdicts:
        print("ERROR: /goal invocations found but no verdict record matched any of them; "
              "the transcript format changed, update the verdict shapes in history.py", file=sys.stderr)
        return 2
    started = [r for r in runs if r["verdict"] == "set"]
    by = {k: [r for r in started if r["outcome"] == k] for k in OUTCOMES}
    print("claude outcomes " + " ".join(f"{k}={len(v)}" for k, v in by.items()))
    paused = [r for r in started if r["paused"]]
    print(f"claude paused by the block cap={len(paused)} of which achieved={sum(r['outcome'] == 'achieved' for r in paused)}; "
          f"not-met verdicts={sum(r['not_met'] for r in started)}, in paused runs={sum(r['not_met'] for r in paused)}")
    done = by["achieved"] + by["own-limit"] + by["failed"]
    print(f"claude finished runs: median iterations={med([r['iterations'] for r in done])} "
          f"tokens={med([r['tokens'] for r in done])} minutes={med([r['duration_ms'] / 60000 for r in done if is_number(r['duration_ms'])])}"
          f" (since the last resume, which resets the host's counters)")
    print(f"claude condition length: median={med([r['len'] for r in runs])} "
          f">=3000: {sum(r['len'] >= 3000 for r in runs)} >=3700: {sum(r['len'] >= 3700 for r in runs)}")
    if rows:
        for r in runs:
            print(f"  {r['ts'][:16]} len={r['len']} verdict={r['verdict']} outcome={r['outcome']} "
                  f"iter={r['iterations']} tokens={r['tokens']} not-met={r['not_met']} block-cap-pauses={r['paused']} id={os.path.basename(r['file'])}#{r['uuid']}")
    if reasons:
        for r in sorted(started, key=lambda r: r["ts"]):
            if (r["reason"] or r["pause_reason"] or r["end_reason"]) and (r["outcome"] != "achieved" or r["paused"]):
                print(f"\n{r['ts'][:16]} {r['outcome']} not-met={r['not_met']} block-cap-pauses={r['paused']} "
                      f"id={os.path.basename(r['file'])}#{r['uuid']}")
                if r["pause_reason"] and r["pause_reason"] != r["reason"]:
                    print(f"  at the last pause: {' '.join(str(r['pause_reason']).split())}")
                for label in ("reason", "end_reason"):
                    if r[label]:
                        print(f"  {'last not met' if label == 'reason' else 'ended'}: {' '.join(str(r[label]).split())}")
    return 0


def report_codex(db, rows):
    if not os.path.exists(db):
        print("codex: no goals database")
        return 0
    path = Path(db).resolve()
    # Codex keeps the database in WAL mode, where a read-only open creates -shm if it is missing. Both files
    # there: SQLite reads through its own locks and adds nothing. A -wal with rows but no -shm is left by a
    # crash, so nobody is writing and a private copy is consistent. No rows in -wal: the main file is complete.
    wal, shm = f"{path}-wal", f"{path}-shm"
    try:   # Codex may start or quit meanwhile: a file that vanishes here is reported, and the next run reads it
        has_rows = os.path.exists(wal) and os.path.getsize(wal) > 0
        with tempfile.TemporaryDirectory() if has_rows and not os.path.exists(shm) else nullcontext() as tmp:
            if tmp:
                shutil.copy(wal, os.path.join(tmp, "goals.sqlite-wal"))
                path = Path(shutil.copy(path, os.path.join(tmp, "goals.sqlite")))
            mode = "mode=rw" if tmp else "mode=ro" if os.path.exists(wal) and os.path.exists(shm) else "immutable=1"
            with closing(sqlite3.connect(f"{path.as_uri()}?{mode}", uri=True)) as con:
                data = con.execute("select thread_id, goal_id, status, tokens_used, time_used_seconds, objective "
                                   "from thread_goals order by created_at_ms desc").fetchall()
    except (OSError, sqlite3.Error) as e:
        print(f"codex: history unavailable, {e}")
        return 0
    pointers = resolved = 0   # unresolved pointers keep length None, never the pointer's own length
    out = []
    for thread, goal, status, tok, secs, obj in data:
        m = POINTER_RE.match(obj.strip())
        length = len(obj)
        if m:
            pointers += 1
            try:
                with open(os.path.expanduser(m.group(1)), encoding="utf-8", errors="replace") as fh:
                    length = len(fh.read())
                resolved += 1
            except OSError:
                length = None
        out.append((thread, goal, status, tok, secs, length))
    print(f"codex rows={len(data)} pointers={pointers} resolved={resolved}")
    for st in ("complete", "blocked", "usage_limited", "budget_limited", "active", "paused"):
        grp = [o for o in out if o[2] == st]
        if grp:
            print(f"codex {st}={len(grp)} median tokens={med([o[3] for o in grp])} "
                  f"hours={med([o[4] / 3600 for o in grp])} length={med([o[5] for o in grp])}")
    if rows:
        for thread, goal, status, tok, secs, length in out:
            print(f"  goal={goal} thread={thread} status={status} tokens={tok} s={secs} len={length}")
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--claude-root", action="append")
    ap.add_argument("--codex-db", default=os.path.join(os.environ.get("CODEX_HOME") or "~/.codex", "goals_1.sqlite"))
    ap.add_argument("--rows", action="store_true")
    ap.add_argument("--reasons", action="store_true")
    a = ap.parse_args()
    sys.stdout.reconfigure(errors="backslashreplace")   # a reason can hold half of an emoji
    rc = report_claude(a.claude_root or [os.path.join(os.environ.get("CLAUDE_CONFIG_DIR") or "~/.claude", "projects")], a.rows, a.reasons)
    rc = max(rc, report_codex(os.path.expanduser(a.codex_db), a.rows))
    return rc


if __name__ == "__main__":
    sys.exit(main())
