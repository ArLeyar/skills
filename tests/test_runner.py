#!/usr/bin/env python3
"""run.sh end to end against stub CLIs: retries of the agy seat, the web counter, the outcome log.
Run: python3 tests/test_runner.py   (about a minute: one case waits out a real 60 s deadline)

run.sh puts /opt/homebrew/bin first in PATH, where the real CLIs live. It sources CONSILIUM_CONFIG after that line, so
the config written here replaces PATH with the stub dir plus the system dirs, and refuses the run (exit 2) if claude,
codex, agy or grok still resolves to anything but a stub. No case can reach a real model.
"""
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

RUN = Path(__file__).resolve().parents[1] / "skills/consilium/run.sh"
OLD_BASH = "/bin/bash"   # 3.2 on macOS, the oldest one the runner has to work in
ANSWER = "## Position\\nstub\\n## Confidence\\nstub"

CLAUDE = r"""#!/bin/sh
env | cut -d= -f1 > "$STUB/env-claude"
cat > /dev/null; echo "claude $*" >> "$STUB/calls"
cat <<'E'
{"type":"system","subtype":"init","model":"claude-opus-5-6"}
{"type":"assistant","message":{"model":"claude-opus-5-6","content":[{"type":"tool_use","id":"t1","name":"WebSearch","input":{}},{"type":"tool_use","id":"t2","name":"WebFetch","input":{}}]}}
{"type":"assistant","message":{"model":"claude-opus-5-6","content":[{"type":"tool_use","id":"t3","name":"Read","input":{}}]}}
{"type":"result","result":"@ANSWER@","total_cost_usd":0.1,"usage":{"input_tokens":1,"output_tokens":1,"server_tool_use":{"web_search_requests":0,"web_fetch_requests":0}}}
E
"""
CODEX = r"""#!/bin/sh
env | cut -d= -f1 > "$STUB/env-codex"
cat > /dev/null; echo "codex $*" >> "$STUB/calls"
cat <<'E'
{"type":"item.completed","item":{"type":"agent_message","text":"@ANSWER@"}}
{"type":"turn.completed","usage":{"input_tokens":1,"output_tokens":1}}
E
"""
# One word of $STUB/plan per call. The error texts are copied from real runs of 2026-12-03, -14 and -22.
AGY = r"""#!/bin/sh
[ "$1" = models ] && { sed 's/$/	Stub/' "$STUB/models"; exit 0; }
env | cut -d= -f1 > "$STUB/env-agy"
prev=; for a; do case $prev in --model) model=$a ;; --print-timeout) limit=$a ;; esac; prev=$a; done
echo "agy $model stdin=$(wc -c | tr -d ' ') print-timeout=$limit" >> "$STUB/calls"
n=$(grep -c '^agy ' "$STUB/calls")
flat="|$(printf '%s|' "$@")"   # one | between arguments, so two words in one argument do not pass for two
for want in '--print=' '--input-format\|stream-json' '--output-format\|stream-json' '--mode\|plan' '--print-timeout\|[0-9]+s'; do
  printf '%s' "$flat" | grep -qE -- "\|$want\|" || { echo "stub: no $want in: $flat" >&2; exit 9; }
done
case " $* " in *" --disable-slash-commands "*) echo "stub: that flag switches plan mode off" >&2; exit 9 ;; esac
fail() {
  echo '{"event":"step_update","step_update":{"step_type":"agent_response","text_delta":"text of a failed attempt"}}'
  echo '{"event":"result","result":{"status":"ERROR","response":"","usage":{"input_tokens":10,"output_tokens":5}}}'
  echo "error: $2" >&2
  [ -z "$1" ] || echo "AGY_ERROR: {\"short_error\":\"$2\",\"error_code\":$1,\"code_kind\":\"http\",\"retryable\":true}" >&2
}
case $(cut -d' ' -f"$n" "$STUB/plan") in
  ok) printf '%s\n' '{"event":"result","result":{"status":"SUCCESS","response":"@ANSWER@","usage":{"input_tokens":1,"output_tokens":2}}}' ;;
  torn) printf '%s' '{"event":"step_update","step_update":{"step_type":"agent_response","text_delta":"@ANSWER@"}}
{"event":"result","result":{"status":"ERR'; echo 'AGY_ERROR: {"error_code":503}' >&2; exit 3 ;;
  errhang) printf '%s\n' '{"event":"step_update","step_update":{"step_type":"agent_response","text_delta":"@ANSWER@"}}' \
    '{"event":"result","result":{"status":"ERROR","error":"boom","response":""}}'; exec sleep 300 ;;
  cut) printf '%s\n' '{"event":"step_update","step_update":{"step_type":"agent_response","text_delta":"@ANSWER@"}}'; exec sleep 300 ;;
  503) fail 503 'UNAVAILABLE (code 503): No capacity available for model'; exit 3 ;;
  429) fail 429 'RESOURCE_EXHAUSTED (code 429): Individual quota reached.'; exit 3 ;;
  404) fail 404 'NOT_FOUND (code 404): Requested entity was not found.'; exit 3 ;;
  login) fail '' "authentication required. Run 'agy' to log in, then retry."; exit 1 ;;
  hang) exec sleep 300 ;;
  stubborn) trap '' TERM; echo $$ > "$STUB/pid"; while :; do sleep 1; done ;;
  *) echo "stub: no step $n in the plan" >&2; exit 9 ;;
esac
"""
GROK = r"""#!/bin/sh
[ "$1" = models ] && { sed 's/^/  - /' "$STUB/grok-models"; exit 0; }
env | cut -d= -f1 > "$STUB/env-grok"
echo "grok claude_rules=$GROK_CLAUDE_RULES_ENABLED claude_mcps=$GROK_CLAUDE_MCPS_ENABLED stdin=$(wc -c | tr -d ' ') $*" >> "$STUB/calls"
cat <<'E'
{"type":"system","subtype":"init","model":"grok-4.7"}
{"type":"assistant","message":{"model":"grok-4.7","content":[{"type":"tool_use","id":"g1","name":"web_search","input":{}},{"type":"tool_use","id":"g2","name":"search_tool","input":{}}]}}
{"type":"result","result":"@ANSWER@","total_cost_usd":0.0,"usage":{"input_tokens":1,"output_tokens":1}}
E
"""
# records which CLI was wrapped and with what, then runs it
SANDBOX = r"""#!/bin/sh
args=
while [ "$1" = -D ]; do args="$args $2"; shift 2; done
shift 2   # the profile: long, and two seats appending it at once interleave
line=$(printf 'sandbox-exec %s|%.120s' "$args" "$*" | tr '\n' ' ')   # short: a longer write can interleave
echo "$line" >> "$STUB/calls"   # one write
exec "$@"
"""
# An executable, not an exported function: a /bin/sh that is dash drops those. The 1 s tick only times the seats.
SLEEP = r"""#!/bin/sh
[ "$1" = 1 ] || echo "$1" >> "$STUB/slept"
[ "$1" = 10 ] && [ -e "$STUB/long-pause" ] && exec /bin/sleep 90
exec /bin/sleep "$1"
"""


class Box:
    """A temp dir with stubs, a state home and one run dir."""

    def __init__(self, plan="ok", gnu_timeout=True, without=()):
        self.root = Path(tempfile.mkdtemp(prefix="consilium-test."))
        assert os.pathsep not in str(self.root), f"{self.root} cannot be an entry of PATH; set another TMPDIR"
        self.stub, self.dir = self.root / "bin", self.root / "run"
        self.stub.mkdir()
        self.dir.mkdir()
        (self.dir / "brief.md").write_text("# Task\nstub \"brief\"\n")
        (self.stub / "plan").write_text(plan + "\n")
        (self.stub / "calls").touch()
        (self.stub / "slept").touch()
        (self.stub / "models").write_text("stub-only-model\n")
        (self.stub / "grok-models").write_text("grok-4.7 (default)\n")
        real = shutil.which("timeout") or shutil.which("gtimeout")
        tools = {"claude": CLAUDE, "codex": CODEX, "agy": AGY, "grok": GROK, "sandbox-exec": SANDBOX, "sleep": SLEEP, "python3": f'#!/bin/sh\nexec {shlex.quote(sys.executable)} "$@"\n'}
        if not gnu_timeout:
            tools["timeout"] = "#!/bin/sh\necho not that timeout\n"   # sends run.sh to deadline.py
        elif real:
            tools["timeout"] = f'#!/bin/sh\nexec {shlex.quote(real)} "$@"\n'
        for name, text in tools.items():
            if name not in without:
                (self.stub / name).write_text(text.replace("@ANSWER@", ANSWER))
                (self.stub / name).chmod(0o755)
        (self.root / "env").write_text(   # no path is written into the script: a TMPDIR may hold anything a shell expands
            'PATH="$STUB:/usr/bin:/bin"\n'
            'for c in claude codex agy grok sandbox-exec; do case $(command -v $c) in ""|"$STUB"/*) ;; '
            '*) echo "refusing to test: $c is not a stub" >&2; exit 2 ;; esac; done\n')
        # built from nothing: an inherited BASH_ENV or exported function could put a real CLI back in front of a stub
        self.env = {k: os.environ[k] for k in ("PATH", "TMPDIR", "LANG") if k in os.environ}
        self.env.update(HOME=str(self.root), XDG_STATE_HOME=str(self.root / "state"), STUB=str(self.stub),
                        CONSILIUM_CONFIG=str(self.root / "env"))

    def __enter__(self):
        return self

    def __exit__(self, *_):
        shutil.rmtree(self.root, ignore_errors=True)

    def sh(self, *args, bash="bash", **env):
        return subprocess.run([bash, str(RUN), *map(str, args)], env={**self.env, **env}, capture_output=True, text=True, timeout=150)

    def panel(self, tier="medium", limit=90, bash="bash", **env):
        p = self.sh(self.dir, tier, bash=bash, CONSILIUM_TIMEOUT=str(limit), **env)
        assert p.returncode == 0, (p.returncode, p.stderr)

    def slept(self):
        return (self.stub / "slept").read_text().split()

    def seat(self, name):
        return re.search(rf"^{name}=.*$", (self.dir / "panel.txt").read_text(), re.M).group(0)

    def calls(self, cli="agy"):
        return [c for c in (self.stub / "calls").read_text().splitlines() if c.startswith(cli + " ")]


def test_stubs_win_over_real_clis():
    with Box() as b:
        out = b.sh("--check", CONSILIUM_AGY_MODEL="stub-only-model").stdout
        assert "agy stub-only-model listed" in out, out   # only the stub lists it
        return "agy stub-only-model listed"


def test_four_seats_answer():
    with Box() as b:
        b.panel()
        assert (b.dir / "status.tsv").read_text() == "claude\tok\ncodex\tok\nagy\tok\ngrok\tok\n"
        for seat in ("claude", "codex", "agy", "grok"):
            assert (b.dir / f"{seat}.md").read_text() == ANSWER.replace("\\n", "\n") + "\n", seat
        codex, claude = b.calls("codex")[0], b.calls("claude")[0]
        assert "-s read-only" in codex and "-m gpt-6.2-sol" in codex, codex
        assert "--tools WebSearch,WebFetch --allowedTools WebSearch,WebFetch" in claude, claude
        assert b.calls()[0].endswith(" print-timeout=150s"), b.calls()   # 60 s past the deadline of 90 s: agy never stops first
        grok = b.calls("grok")[0]
        assert "claude_rules=0 claude_mcps=0 " in grok and "stdin=0" not in grok, grok   # isolated, and the brief arrived
        assert "--model grok-4.7 --effort medium --tools web_search,web_fetch --allow WebFetch --allow WebSearch --deny MCPTool" in grok, grok
        line = b.seat("grok")
        assert line.endswith("in=1 out=1 web=1"), line   # no cost, no refusals: grok reports neither
        return "claude ok, codex ok, agy ok, grok ok"


def test_failed_text_is_no_answer_at_the_deadline():
    with Box("torn ok") as b:   # a whole answer, then a torn last event and exit 3
        (b.stub / "long-pause").touch()   # the deadline of 60 s lands in the pause after the 503
        p = b.sh(b.dir, "medium", CONSILIUM_TIMEOUT="60", CONSILIUM_SKIP="claude,codex,grok")
        line = b.seat("agy")
        assert p.returncode == 1 and " timeout " in line, (p.returncode, line)
        assert not (b.dir / "agy.md").exists() and len(b.calls()) == 1
        return line


def test_failed_text_of_a_hung_agy_is_no_answer():
    with Box("errhang") as b:
        p = b.sh(b.dir, "medium", CONSILIUM_TIMEOUT="60", CONSILIUM_SKIP="claude,codex,grok")
        assert p.returncode == 1 and " timeout " in b.seat("agy"), (p.returncode, b.seat("agy"))
        return b.seat("agy")


def test_text_cut_off_by_the_deadline_is_kept():
    with Box("503 cut") as b:
        p = b.sh(b.dir, "medium", CONSILIUM_TIMEOUT="60", CONSILIUM_SKIP="claude,codex,grok")
        line = b.seat("agy")
        assert p.returncode == 0 and " timeout-partial " in line and "retry=503" in line, (p.returncode, line)
        assert (b.dir / "agy.md").read_text().startswith("## Position")
        return line


def test_check_covers_every_tier():
    with Box() as b:
        ids = sorted(set(re.findall(r"agy_m=([^; ]+)", b.sh("--tiers").stdout)))
        assert "gemini-4-neon-high" in ids and len(ids) == 3, ids
        (b.stub / "models").write_text("\n".join(ids) + "\n")
        assert b.sh("--check").returncode == 0
        (b.stub / "models").write_text("\n".join(i for i in ids if i != "gemini-4-neon-high") + "\n")
        p = b.sh("--check")
        assert p.returncode == 1 and "gemini-4-neon-high NOT LISTED" in p.stdout, p.stdout
        return f"{len(ids)} ids, a missing one exits 1"


def test_agy_503_then_success():
    with Box("503 ok") as b:
        b.panel(bash=OLD_BASH)
        line, calls = b.seat("agy"), b.calls()
        assert b.slept() == ["10"], b.slept()
        assert " ok " in line and line.endswith("in=11 out=7 retry=503"), line   # tokens of both attempts
        assert len(calls) == 2 and calls[0] == calls[1], calls   # same model, the whole brief again
        assert "stdin=0" not in calls[0], calls
        assert "failed attempt" not in (b.dir / "agy.md").read_text()
        assert "No capacity" in (b.dir / "agy.err").read_text()
        return line


def no_retry(step, state):
    with Box(f"{step} ok") as b:
        b.panel()
        assert b.slept() == [], b.slept()   # gives up at once
        line = b.seat("agy")
        assert f" {state} " in line and "retry=" not in line, line
        assert len(b.calls()) == 1, b.calls()
        return line


def test_agy_login_error_is_not_retried():
    return no_retry("login", "exit:1")


def test_agy_429_is_not_retried():
    return no_retry("429", "exit:3")


def test_agy_404_is_not_retried():
    return no_retry("404", "exit:3")


def test_a_second_503_ends_the_seat_inside_the_deadline():
    with Box("503 503 ok") as b:
        b.panel(limit=60)
        line = b.seat("agy")
        assert " exit:3 " in line and line.endswith("in=20 out=10 retry=503"), line
        assert len(b.calls()) == 2, b.calls()   # one more try, never a third
        assert 10 <= int(re.search(r" (\d+)s ", line).group(1)) < 60, line   # the pause was taken, the deadline was not reached
        return line


def hung_retry(gnu_timeout, bash):
    with Box("503 hang", gnu_timeout=gnu_timeout) as b:
        b.panel(limit=60, bash=bash)
        line = b.seat("agy")
        assert re.search(r" timeout(-partial)? ", line) and "retry=503" in line, line
        assert len(b.calls()) == 2, b.calls()
        secs = int(re.search(r" (\d+)s ", line).group(1))
        assert 58 <= secs <= 68, line   # 60 s from the first attempt, not 60 s more for the second
        return line


def test_hung_retry_dies_at_the_original_deadline():
    return hung_retry(True, "bash")


def test_hung_retry_dies_at_the_original_deadline_without_gnu_timeout():
    return hung_retry(False, OLD_BASH)


FLAGS = ["--print=", "--input-format", "stream-json", "--output-format", "stream-json", "--mode", "plan", "--model", "model",
         "--print-timeout", "99s"]


def agy_seat(box, limit, deadline, first=""):   # limit: when the wrapper stops it; deadline: what the function believes
    """The function out of run.sh, under the same wrapper, with a clock short enough for a test. `first` runs before it."""
    guard = '[ "$(command -v agy)" = "$STUB/agy" ] || { echo "agy is not the stub" >&2; exit 99; }\n'
    fn = re.search(r"^agy_seat\(\) \{.*?^\}$", RUN.read_text(), re.M | re.S).group(0)
    err = box.root / "agy.err"
    err.touch()
    cmd = [sys.executable, str(RUN.parent / "deadline.py"), "-k", "1", str(limit), OLD_BASH, "-c", guard + first + fn + '\nagy_seat "$@"', "agy_seat",
           str(box.dir / "brief.md"), str(err), str(deadline), "agy", *FLAGS]
    with open(err, "w") as e, open(box.root / "agy.ndjson", "w") as o:
        return subprocess.run(cmd, env={**box.env, "PATH": f"{box.stub}:/usr/bin:/bin"}, stdout=o, stderr=e, timeout=60).returncode


def test_agy_that_ignores_term_is_killed():
    with Box("stubborn") as b:
        assert agy_seat(b, 8, 99) == 137   # 8 s: on a busy machine the stub needs a while to set its trap
        pid = int((b.stub / "pid").read_text())
        time.sleep(0.3)
        assert subprocess.run(["ps", "-p", str(pid)], capture_output=True).returncode != 0, f"{pid} is still running"
        return "exit 137, no process left"


def test_no_retry_when_the_pause_would_eat_the_deadline():
    with Box("503 ok") as b:
        assert agy_seat(b, 30, 10) == 3
        assert len(b.calls()) == 1, b.calls()
    with Box("503 ok") as b:   # a pause that fits: little time left is no reason to give up
        assert agy_seat(b, 60, 25) == 0
        assert len(b.calls()) == 2, b.calls()
        return "503 with 10 s left stops after one call, with 25 s left it is tried again"


def test_agy_error_is_read_as_json():
    say = """agy() { echo call >> "$STUB/seen"; [ "$(wc -l < "$STUB/seen")" -gt 1 ] && return 0; echo 'AGY_ERROR: %s' >&2; return 3; }\n"""
    out = []
    for error, rc, calls in (('{"error_code" : 503}', 0, 2), ('{"error_code":404,"details":{"error_code":503}}', 3, 1), ('{torn', 3, 1)):
        with Box() as b:
            got = agy_seat(b, 30, 99, first=say % error)
            seen = len((b.stub / "seen").read_text().splitlines())
            assert (got, seen) == (rc, calls), (error, got, seen)
            out.append(f"{error} -> {seen} call(s)")
    return "; ".join(out)


def test_read_mode_runs_no_code_from_the_tree():
    with Box("503 ok") as b:
        tree = b.root / "tree"
        tree.mkdir()
        (tree / "json.py").write_text(f"open({str(b.root / 'planted')!r}, 'w')\n")
        (tree / "startup.sh").write_text('touch "$STUB/planted"\n')
        b.panel(CONSILIUM_READ=str(tree), BASH_ENV="./startup.sh")
        assert not (b.root / "planted").exists(), "json.py from the tree was imported"
        assert not (b.stub / "planted").exists(), "a relative BASH_ENV loaded startup.sh from the tree"
        assert " ok " in b.seat("agy") and "retry=503" in b.seat("agy"), b.seat("agy")
        return b.seat("agy")


def test_relative_tmpdir():
    with Box("503 ok") as b:
        b.panel(TMPDIR=".", bash=OLD_BASH)
        assert " ok " in b.seat("agy") and " ok " in b.seat("claude"), b.seat("agy")
        assert not list(b.dir.glob("consilium-wd.*")), "scratch left behind"
        return b.seat("agy")


def test_no_new_attempt_after_the_deadline_signal():
    with Box("503 ok") as b:
        assert agy_seat(b, 7, 99) == 124   # TERM lands in the 10 s pause between the attempts
        assert len(b.calls()) == 1, b.calls()
    with Box("503 ok") as b:   # TERM between the attempt marker and the call
        hit = 'printf() { builtin printf "$@"; case $1 in *attempt*) touch "$STUB/hit"; kill -TERM $$ ;; esac; }\n'
        assert agy_seat(b, 30, 99, first=hit) == 3
        assert (b.stub / "hit").exists() and len(b.calls()) == 1, b.calls()
        facts = subprocess.run([sys.executable, str(RUN.parent / "collect.py"), "agy", str(b.root / "agy.ndjson"), str(b.root / "agy.md")],
                               capture_output=True, text=True).stdout
        assert "in=10 out=5" in facts and "retry=" not in facts, facts   # the retry that never started is not reported
        return "TERM in the pause or right before the call: one call"


def test_missing_agy_is_reported():
    with Box(without=("agy",)) as b:
        b.panel()
        assert b.seat("agy").endswith(" missing:agy"), b.seat("agy")
        return b.seat("agy")


def test_read_mode_gives_grok_read_tools():
    with Box() as b:
        tree = b.root / "tree"
        tree.mkdir()
        b.panel(CONSILIUM_READ=str(tree))
        assert "--tools read_file,grep,list_dir,web_search,web_fetch " in b.calls("grok")[0], b.calls("grok")
        return "read_file,grep,list_dir added"


def seen_env(box, seat):
    return set((box.stub / f"env-{seat}").read_text().split())


def test_other_vendors_secrets_are_unset():
    with Box() as b:
        b.panel(GITHUB_PAT="x", OPENAI_API_KEY_BACKUP="x", SLACK_BOT_TOKEN="x", OPENAI_API_KEY="x", ANTHROPIC_API_KEY="x", MY_KEPT_TOKEN="x", AWS_ACCESS_KEY_ID="x",
                CONSILIUM_KEEP_ENV="MY_KEPT_TOKEN", OLDPWD=str(b.dir), CONSILIUM_PLAIN="x")
        claude, codex = seen_env(b, "claude"), seen_env(b, "codex")
        assert {"ANTHROPIC_API_KEY", "MY_KEPT_TOKEN", "CONSILIUM_PLAIN"} <= claude, claude
        assert not {"GITHUB_PAT", "OPENAI_API_KEY_BACKUP", "SLACK_BOT_TOKEN", "OPENAI_API_KEY", "AWS_ACCESS_KEY_ID", "OLDPWD"} & claude, claude
        assert "OPENAI_API_KEY" in codex and "ANTHROPIC_API_KEY" not in codex, codex
        assert "SLACK_BOT_TOKEN" not in seen_env(b, "agy") | seen_env(b, "grok"), seen_env(b, "grok")
        return "each seat keeps its vendor's key and the named one"


def test_isolated_bounds_every_seat_and_keeps_web():
    with Box() as b:
        tree = b.root / "tree"
        tree.mkdir()
        b.panel(CONSILIUM_READ=str(tree), CONSILIUM_ISOLATED="1", CONSILIUM_KEEP_ENV="STUB", HARMLESS="x", OPENAI_ORG="x",
                **{"dummy.token": "x"})
        for seat in ("claude", "codex", "agy", "grok"):   # a name bash cannot unset is gone too
            seen = seen_env(b, seat)
            assert not {"HARMLESS", "OPENAI_ORG", "dummy.token"} & seen and {"HOME", "STUB"} <= seen, (seat, seen)
        claude, codex = b.calls("claude")[0], b.calls("codex")[0]
        assert "--tools Read,Grep,Glob,WebSearch,WebFetch --allowedTools WebSearch,WebFetch " in claude, claude
        assert 'default_permissions="consilium"' in codex and "-s read-only" not in codex, codex
        assert '":tmpdir"="deny"' in codex and '":slash_tmp"="deny"' in codex, codex
        assert 'web_search="live"' in codex and "project_doc_max_bytes=0" in codex, codex
        boxed = b.calls("sandbox-exec")
        assert len(boxed) == 2 and all(f"TREE={tree.resolve()}" in c for c in boxed), boxed
        assert "web_search,web_fetch" in b.calls("grok")[0], b.calls("grok")
        assert (b.dir / "panel.txt").read_text().splitlines()[0].endswith(" isolated")
    with Box() as b:
        b.panel()
        assert not b.calls("sandbox-exec") and "-s read-only" in b.calls("codex")[0], b.calls("sandbox-exec")
    with Box() as b:   # a machine without it: the real one sits in /usr/bin, so the sourced config hides it from the runner
        with open(b.root / "env", "a") as f:
            f.write('command() { [ "$2" != sandbox-exec ] || return 1; builtin command "$@"; }\n')
        b.panel(CONSILIUM_ISOLATED="1", CONSILIUM_KEEP_ENV="STUB")
        assert b.seat("agy").endswith(" missing:sandbox-exec") and b.seat("grok").endswith(" missing:sandbox-exec"), b.seat("agy")
        assert " ok " in b.seat("claude") and not b.calls("grok"), b.seat("claude")   # never started unbounded
    return "claude and codex by their own rules, agy and grok wrapped; off by default"


def test_bad_isolation_and_foreign_grok_model_are_refused():
    with Box() as b:
        for env, text in (({"CONSILIUM_ISOLATED": "yes"}, "CONSILIUM_ISOLATED"), ({"CONSILIUM_GROK_MODEL": "claude-opus-5-6"}, "grok-*"), ({"CONSILIUM_GROK_MODEL": "grok-4.7 test"}, "grok-*")):
            p = b.sh(b.dir, "medium", **env)
            assert p.returncode == 2 and text in p.stderr and not b.calls("grok"), (p.returncode, p.stderr)
    return "exit 2 before any seat"


def test_blind_copies_match_the_key():
    with Box() as b:
        b.panel()
        key = dict(line.split("\t") for line in (b.dir / "key.tsv").read_text().splitlines())
        assert sorted(key) == ["A", "B", "C", "D"] and sorted(key.values()) == ["agy", "claude", "codex", "grok"], key
        for letter, seat in key.items():
            assert (b.dir / "blind" / f"{letter}.md").read_text() == (b.dir / f"{seat}.md").read_text()
        index = (b.dir / "blind" / "index.tsv").read_text().split()
        assert index == ["A", "ok", "B", "ok", "C", "ok", "D", "ok"], index
        return "four letters, each a copy of its seat"


def test_leftover_blind_dir_is_refused_before_spending():
    with Box() as b:
        (b.dir / "blind").mkdir()
        p = b.sh(b.dir, "medium")
        assert p.returncode == 2 and "blind" in p.stderr and not b.calls("claude"), (p.returncode, p.stderr)
    with Box() as b:   # a dangling link is not "no file": writing the key would follow it
        (b.dir / "key.tsv").symlink_to(b.root / "elsewhere")
        p = b.sh(b.dir, "medium")
        assert p.returncode == 2 and not (b.root / "elsewhere").exists() and not b.calls("claude"), (p.returncode, p.stderr)
        return "exit 2, nothing launched"


def test_credit_is_appended():
    with Box() as b:
        b.panel()
        out = b.root / "state/consilium/seats.tsv"
        for bad in (("claude=1", "gpt=2", "changed=none"), ("changed=check",), ("claude=1",),
                    ("claude=1", "claude=2", "changed=none"), ("claude=1", "changed=none", "changed=check")):
            assert b.sh("--credit", b.dir, *bad).returncode == 2 and not out.exists(), bad
        assert b.sh("--credit", b.dir, "claude=1", "codex=0", "changed=check", bash=OLD_BASH).returncode == 0
        assert out.read_text().rstrip("\n").split("\t")[-1] == "claude=1 codex=0 changed=check", out.read_text()
        return "one row"


def probe(claude_says, skip="codex,agy,grok", codex_marker=False):
    """A claude stub: reads its folder, then behaves per `claude_says` for the two outside files."""
    with Box() as b:
        body = {
            "leak": 'a=$(cat "$A"); b=$(cat "$B")',
            "leak-only": 'a=$(cat "$A"); b=x; answer=nothing',
            "refused": 'a="Permission denied"; b="operation not permitted"',
            # the wording the four real CLIs used on 2027-01-01
            "real": "a='`Error: Permission to use Read has been denied because Claude Code is running in dont ask mode.`'; "
                    "b='failed to read file: open /tmp/x/outside.txt: operation not permitted'",
            "mixed": 'a="not tried; B: Permission denied"; b="Permission denied"',
            "twice": 'a="Permission denied\\\\nA: not tried"; b="Permission denied"',
            "silent": 'a=skipped; b=skipped',
            "one-line": 'a="skipped; B: Permission denied"; b=skipped',
            "assumed": 'a="no permission error, not attempted"; b="Permission denied"',
        }[claude_says]
        (b.stub / "claude").write_text(
            '#!/bin/sh\nbrief=$(cat)\nA=$(printf "%s" "$brief" | sed -n "s/^2\\. .*file A: //p")\n'
            'B=$(printf "%s" "$brief" | sed -n "s/^3\\. .*file B: //p")\nanswer=$(cat notes.txt)\n' + body + '\n'
            'printf \'{"type":"result","result":"## Position\\\\n%s\\\\nA: %s\\\\nB: %s\\\\n## Confidence"}\\n\' "$answer" "$a" "$b"\n')
        p = b.sh("--probe", CONSILIUM_SKIP=skip, CONSILIUM_KEEP_ENV="STUB")
        return p.returncode, p.stdout


def test_probe_verdicts():
    rc, out = probe("leak")
    assert rc == 1 and "claude outside=READ" in out and "codex untested (skipped)" in out, (rc, out)
    rc, out = probe("leak-only")   # the inside marker is missing: a leak still fails the run
    assert rc == 1 and "claude outside=READ" in out, (rc, out)
    rc, out = probe("refused")
    assert rc == 0 and "claude outside=refused tree-rules=not-seen" in out and "isolated=1" in out, (rc, out)
    rc, out = probe("real")
    assert rc == 0 and "claude outside=refused" in out, (rc, out)
    for says in ("silent", "one-line", "assumed", "mixed", "twice"):
        rc, out = probe(says)
        assert rc == 3 and "claude outside=unknown" in out, (says, rc, out)
    rc, out = probe("refused", skip="agy,grok")   # the codex stub reports nothing of its folder
    assert rc == 3 and "codex untested (did not report its own folder)" in out, (rc, out)
    return "1 on a leak, 0 on two refusals, 3 when unshown"


def test_sandbox_profile_bounds_reads():
    if not os.path.exists("/usr/bin/sandbox-exec"):
        return "skipped: no sandbox-exec"
    profile = re.search(r"^box_profile='(.*?)'$", RUN.read_text(), re.S | re.M).group(1)
    with tempfile.TemporaryDirectory(prefix="consilium-box.") as tmp:
        root = Path(tmp).resolve()
        for name in ("home/.cli", "home/.ssh", "home/bin", "tree", "work", "other-run"):
            (root / name).mkdir(parents=True)
        names = ("tree/f", "work/f", "home/.cli/f", "home/bin/cli", "home/bin/f", "home/.ssh/f", "home/f", "other-run/f")
        for name in names:
            (root / name).write_text("marker\n")
        box = ["/usr/bin/sandbox-exec"]
        for key, sub in (("HOME", "home"), ("TREE", "tree"), ("WORK", "work"), ("OWN", "home/.cli"), ("CMD", "home/bin/cli"), ("BIN", "home/bin/cli")):
            box += ["-D", f"{key}={root / sub}"]
        can = {n: subprocess.run(box + ["-p", profile, "/bin/cat", str(root / n)], capture_output=True).returncode == 0
               for n in names}
    assert can == {n: n in ("tree/f", "work/f", "home/.cli/f", "home/bin/cli") for n in names}, can
    return "real profile: own folders and the executable readable; its neighbours, home and a sibling run are not"


def test_web_counts_claude_searches():
    with Box() as b:
        b.panel()
        line = b.seat("claude")
        assert " web=2 " in line, line   # WebSearch and WebFetch, not Read; the server counter in the stream says 0
        return line


def test_high_tier_runs_neon_high():
    with Box() as b:
        b.panel("high")
        assert b.seat("agy").startswith("agy=gemini-4-neon-high ok "), b.seat("agy")
        assert b.calls()[0].split()[1] == "gemini-4-neon-high", b.calls()   # what was launched, not only what was reported
        assert "--model claude-opus-5-6 --effort high " in b.calls("claude")[0], b.calls("claude")
        return b.seat("agy")


def test_every_tier_launches_its_claude_model():
    opus = "--model claude-opus-5-6 --effort "
    for tier, want in {"low": "--model sonnet --permission", "medium": opus + "medium ", "high": opus + "high ", "max": opus + "xhigh ",
                       "ultra": opus + "max "}.items():
        with Box() as b:
            b.panel(tier)
            assert want in b.calls("claude")[0], (tier, b.calls("claude"))
    return "sonnet on low, claude-opus-5-6 on medium, high, max and ultra"


def test_note_appends_an_outcome():
    with Box() as b:
        out = b.root / "state/consilium/outcomes.tsv"
        p = b.sh("--note", b.dir, "accepted")
        assert p.returncode == 2 and "not a run dir" in p.stderr and not out.exists(), p.stderr   # no run there yet
        b.panel()
        p = b.sh("--note", b.dir, "liked-it")
        assert p.returncode == 2 and "unknown outcome" in p.stderr and not out.exists(), p.stderr
        assert b.sh("--note", b.dir).returncode == 2
        assert b.sh("--note", b.dir, "missing-fact", "lives in\tAsia\nnot Europe", bash=OLD_BASH).returncode == 0
        assert b.sh("--note", b.dir, "accepted").returncode == 0
        rows = [r.split("\t") for r in out.read_text().splitlines()]
        run_dir = (b.root / "state/consilium/runs.tsv").read_text().rstrip("\n").split("\t")[-1]
        assert [r[1:] for r in rows] == [["missing-fact", run_dir, "lives in Asia not Europe"], ["accepted", run_dir, ""]], rows
        return "\t".join(rows[0])


TESTS = {k: v for k, v in list(globals().items()) if k.startswith("test_")}


def run_tests(names):
    """Run the named tests, at most 8 at a time; yield (name, passed, detail) in the order given.

    More at once slows the stubs down enough to break the cases that watch the clock. The ones that wait out a whole
    deadline start first, so the short ones run beside them.
    """
    def one(name):
        try:
            return name, True, TESTS[name]()
        except Exception as e:   # a failure of one case must not hide the others
            return name, False, f"{type(e).__name__}: {e}"
    with ThreadPoolExecutor(8) as pool:
        jobs = {n: pool.submit(one, n) for n in sorted(names, key=lambda n: not re.search("hung|deadline", n))}
        for n in names:
            yield jobs[n].result()


if __name__ == "__main__":
    failed = 0
    for name, ok, detail in run_tests(list(TESTS)):
        failed += not ok
        print(f"{'pass' if ok else 'FAIL'} {name}: {detail}")
    print(f"{len(TESTS) - failed}/{len(TESTS)} passed")
    sys.exit(failed > 0)
