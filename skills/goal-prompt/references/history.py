#!/usr/bin/env python3
"""Goal history from the hosts' own records: Claude Code transcripts and the Codex goals SQLite.

usage: history.py [--claude-root DIR]... [--codex-db PATH] [--rows]
  default --claude-root: ~/.claude/projects (symlinked config dirs resolve to one file set)
  default --codex-db:    ~/.codex/goals_1.sqlite (opened read-only; absent = no Codex section)
  --rows                 also print one metadata line per run (ids, lengths, outcome; never the text)

Prints counts only. Exit 0 = parsed; 2 = Claude invocations found but no verdict matched any of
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
              met=true -> achieved; failed=true -> failed (the evaluator judged it impossible);
              iterations, tokens and durationMs give the run's turns, spend and wall time
              type=system local_command "Goal cleared" -> cleared by hand
Quoted copies of these strings inside assistant messages, tool results and attachments are not
records and are never counted: only the envelopes above are read.
"""
import argparse
import glob
import json
import os
import re
import sqlite3
import statistics
import sys
from pathlib import Path

CANCEL = {"clear", "stop", "off", "reset", "none", "cancel"}
INVOKE = "<command-name>/goal</command-name>"
ARGS_RE = re.compile(r"<command-args>(.*?)</command-args>", re.S)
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


def parse_transcript(path):
    runs, cur, status_pending = [], None, False
    with open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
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
                word = arg.removeprefix("/goal").strip().lower()
                if not word:   # bare /goal is a status check: the active goal stays active,
                    status_pending = True   # and the output it prints is not a verdict or a clear
                    continue
                if word in CANCEL:
                    if cur and cur["outcome"] == "open":
                        cur["outcome"] = "cleared"
                    cur = None
                    continue
                status_pending = False
                cur = {"file": path, "uuid": rec.get("uuid"), "ts": rec.get("timestamp", ""),
                       "len": len(arg), "verdict": None, "outcome": "open",
                       "iterations": None, "tokens": None, "duration_ms": None}
                runs.append(cur)
                continue
            out = local_output(rec)
            if cur is None:
                if out is not None:
                    status_pending = False
                continue
            if out is not None:
                if status_pending:
                    status_pending = False
                    continue
                if cur["verdict"] is None:
                    if out.startswith("Goal set"):
                        cur["verdict"] = "set"
                    elif out.startswith("Goal condition is limited to 4000 characters"):
                        cur["verdict"] = "rejected"
                        cur["outcome"] = "never-ran"
                        cur = None
                elif out.startswith("Goal cleared") and cur["outcome"] == "open":
                    cur["outcome"] = "cleared"
                    cur = None
                continue
            att = rec.get("attachment") if rec.get("type") == "attachment" else None
            if isinstance(att, dict) and att.get("type") == "goal_status" and "durationMs" in att:
                cur["outcome"] = "achieved" if att.get("met") else ("failed" if att.get("failed") else "ended")
                cur["iterations"] = att.get("iterations")
                cur["tokens"] = att.get("tokens")
                cur["duration_ms"] = att.get("durationMs")
                cur = None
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


def med(xs):
    xs = [x for x in xs if isinstance(x, (int, float))]
    return f"{statistics.median(xs):.4g}" if xs else "-"


def report_claude(roots, rows):
    runs = [r for f in claude_files(roots) for r in parse_transcript(f)]
    verdicts = [r for r in runs if r["verdict"]]
    print(f"claude invocations={len(runs)} accepted={sum(r['verdict'] == 'set' for r in runs)} "
          f"rejected={sum(r['verdict'] == 'rejected' for r in runs)} no-verdict={len(runs) - len(verdicts)}")
    if runs and not verdicts:
        print("ERROR: /goal invocations found but no verdict record matched any of them; "
              "the transcript format changed, update the verdict shapes in history.py", file=sys.stderr)
        return 2
    started = [r for r in runs if r["verdict"] == "set"]
    by = {k: [r for r in started if r["outcome"] == k] for k in ("achieved", "failed", "ended", "cleared", "open")}
    print("claude outcomes " + " ".join(f"{k}={len(v)}" for k, v in by.items()))
    done = by["achieved"] + by["failed"]
    print(f"claude finished runs: median iterations={med([r['iterations'] for r in done])} "
          f"tokens={med([r['tokens'] for r in done])} minutes={med([(r['duration_ms'] or 0) / 60000 for r in done])}")
    print(f"claude condition length: median={med([r['len'] for r in runs])} "
          f">=3000: {sum(r['len'] >= 3000 for r in runs)} >=3700: {sum(r['len'] >= 3700 for r in runs)}")
    if rows:
        for r in runs:
            print(f"  {r['ts'][:16]} len={r['len']} verdict={r['verdict']} outcome={r['outcome']} "
                  f"iter={r['iterations']} tokens={r['tokens']} id={os.path.basename(r['file'])}#{r['uuid']}")
    return 0


def report_codex(db, rows):
    if not os.path.exists(db):
        print("codex: no goals database")
        return 0
    con = sqlite3.connect(Path(db).resolve().as_uri() + "?mode=ro", uri=True)
    data = con.execute("select thread_id, goal_id, status, tokens_used, time_used_seconds, objective "
                       "from thread_goals order by created_at_ms desc").fetchall()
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
    ap.add_argument("--codex-db", default="~/.codex/goals_1.sqlite")
    ap.add_argument("--rows", action="store_true")
    a = ap.parse_args()
    rc = report_claude(a.claude_root or ["~/.claude/projects"], a.rows)
    rc = max(rc, report_codex(os.path.expanduser(a.codex_db), a.rows))
    return rc


if __name__ == "__main__":
    sys.exit(main())
