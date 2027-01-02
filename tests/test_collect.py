"""collect.py: final answer, partial answer at a deadline, nothing. Run: python3 tests/test_collect.py"""
import json
import pathlib
import subprocess
import sys
import tempfile

COLLECT = pathlib.Path(__file__).resolve().parent.parent / "skills/consilium/collect.py"


def run(seat, events, torn=""):
    with tempfile.TemporaryDirectory() as d:
        log, out = pathlib.Path(d, "s.log"), pathlib.Path(d, "s.md")
        log.write_text("".join(json.dumps(e) + "\n" for e in events) + torn, encoding="utf-8")
        p = subprocess.run([sys.executable, str(COLLECT), seat, str(log), str(out)], capture_output=True, text=True)
        return p.returncode, (out.read_text(encoding="utf-8") if out.exists() else None), p.stdout.strip()


def test_collect():
    a = {"type": "assistant", "message": {"content": [{"type": "text", "text": "draft"}]}}
    r = {"type": "result", "result": "final", "total_cost_usd": 0.126, "permission_denials": [{}],
         "usage": {"input_tokens": 2, "cache_read_input_tokens": 8, "output_tokens": 5}}
    assert run("claude", [a, r]) == (0, "final\n", "in=10 out=5 usd=0.126 web=0 denied=1")
    assert run("claude", [a], torn='{"type":"assi')[:2] == (3, "draft\n")
    assert run("claude", [])[:2] == (1, None)
    nulls = {"type": "result", "result": "final", "total_cost_usd": None, "usage": {"input_tokens": None, "server_tool_use": None}}
    assert run("claude", [{"type": "assistant", "message": None}, nulls])[:2] == (0, "final\n")
    blank = [{"type": "stream_event", "event": {"type": "message_start"}},
             {"type": "stream_event", "event": {"type": "content_block_delta", "delta": {"type": "text_delta", "text": "\n"}}}]
    assert run("claude", [a] + blank)[:2] == (3, "draft\n")
    fly = [{"type": "stream_event", "event": {"type": "message_start"}},
           {"type": "stream_event", "event": {"type": "content_block_delta", "delta": {"type": "text_delta", "text": "half"}}}]
    assert run("claude", [a] + fly)[:2] == (3, "half\n")

    init = {"type": "system", "subtype": "init", "model": "claude-opus-5-6[1m]"}
    by = lambda model: {"type": "assistant", "message": {"model": model, "content": [{"type": "text", "text": "x"}]}}
    assert "answered" not in run("claude", [init, by("claude-opus-5-6"), r])[2]
    assert run("claude", [init, by("claude-opus-5-6"), by("claude-opus-5-5"), r])[2].endswith(" answered=claude-opus-5-5")
    assert "answered" not in run("claude", [init, by("<synthetic>"), r])[2]
    cut = [{"type": "stream_event", "event": {"type": "message_start", "message": {"model": "claude-opus-5-5"}}}, fly[1]]
    assert run("claude", [init] + cut) == (3, "half\n", "answered=claude-opus-5-5")

    call = lambda i, name: {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": i, "name": name}]}}
    web = [call("1", "WebSearch"), call("1", "WebSearch"), call("2", "WebFetch"), call("3", "Read"), r]
    assert " web=2 " in run("claude", web)[2]   # by call id, so an event sent twice counts once

    for name, n in (("WebSearch", 1), ("WebFetch", 1), ("Read", 0)):
        assert f" web={n} " in run("claude", [call("1", name), r])[2], name

    assert run("claude", web[:-1] + [a])[2] == "web=2"   # cut off before the result event
    empty = [cut[0], {"type": "stream_event", "event": {"type": "content_block_delta", "delta": {"type": "text_delta", "text": "\n"}}}]
    assert run("claude", [init, by("claude-opus-5-6")] + empty) == (3, "x\n", "")   # the older model wrote nothing yet

    old, res = [init, by("claude-opus-5-6")] + cut, {**r, "result": "x"}
    draft = [init, by("claude-opus-5-6")] + cut
    assert run("claude", draft + [{**r, "result": "half"}])[2].endswith(" answered=claude-opus-5-5")   # seen only as a stream
    late = {"type": "assistant", "message": {"model": "claude-opus-5-5", "content": [{"type": "text", "text": "other"}]}}
    assert "answered" not in run("claude", [init, by("claude-opus-5-6"), late, res])[2]   # the result repeats the first message
    assert "answered" not in run("claude", old + [res])[2]   # the answer is the finished message, not the text after it

    g = {**r, "total_cost_usd": 0.0, "permission_denials": []}
    assert run("grok", [call("1", "web_search"), call("2", "web_fetch"), call("3", "search_tool"), g]) == (0, "final\n", "in=10 out=5 web=2")

    assert run("grok", [a, {**g, "usage": {}}])[2] == "web=0"

    gi = {"type": "system", "subtype": "init", "model": "grok-4.7"}
    assert "answered" not in run("grok", [gi, by("grok-4.7"), g])[2]
    assert run("grok", [gi, by("composer-2.5"), g])[2].endswith(" answered=composer-2.5")

    m = {"type": "item.completed", "item": {"type": "agent_message", "text": "hi"}}
    t = {"type": "turn.completed", "usage": {"input_tokens": 7, "output_tokens": 3}}
    assert run("codex", [m, t]) == (0, "hi\n", "in=7 out=3")
    assert run("codex", [m])[:2] == (3, "hi\n")

    d = {"event": "step_update", "step_update": {"step_type": "agent_response", "text_delta": "par"}}
    ok = {"event": "result", "result": {"status": "SUCCESS", "response": "whole", "usage": {"input_tokens": 1, "output_tokens": 2}}}
    assert run("agy", [d, d, ok]) == (0, "whole\n", "in=1 out=2")
    assert run("agy", [d, d])[:2] == (3, "parpar\n")
    assert run("agy", [d, {"event": "result", "result": {"status": "CANCELED"}}])[0] == 3
    bad = {"event": "result", "result": {"status": "ERROR", "usage": {"input_tokens": 10, "output_tokens": 20}}}
    end, again = {"event": "failed"}, {"event": "attempt", "retry": "503"}
    assert run("agy", [d, bad, end, again, ok]) == (0, "whole\n", "in=11 out=22 retry=503")
    assert run("agy", [d, bad, end, again, d]) == (3, "par\n", "in=10 out=20 retry=503")
    assert run("agy", [d, bad, end, again, {"event": "attempt"}]) == (1, None, "in=10 out=20")   # stopped before the retry
    assert run("agy", [d, bad]) == (1, None, "in=10 out=20")
    cut_off = {"event": "result", "result": {"status": "ERROR", "error": "interrupted", "response": ""}}
    assert run("agy", [d, cut_off])[:2] == (3, "par\n")   # what agy reports when the deadline stops it at work
    assert run("agy", [d, bad, end]) == (1, None, "in=10 out=20")   # text of a failed attempt is no answer
    assert run("agy", [d, end, again]) == (1, None, "retry=503")   # not even when agy died before its result event


if __name__ == "__main__":
    test_collect()
    print("ok")
