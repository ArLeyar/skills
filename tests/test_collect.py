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

    m = {"type": "item.completed", "item": {"type": "agent_message", "text": "hi"}}
    t = {"type": "turn.completed", "usage": {"input_tokens": 7, "output_tokens": 3}}
    assert run("codex", [m, t]) == (0, "hi\n", "in=7 out=3")
    assert run("codex", [m])[:2] == (3, "hi\n")

    d = {"event": "step_update", "step_update": {"step_type": "agent_response", "text_delta": "par"}}
    ok = {"event": "result", "result": {"status": "SUCCESS", "response": "whole", "usage": {"input_tokens": 1, "output_tokens": 2}}}
    assert run("agy", [d, d, ok]) == (0, "whole\n", "in=1 out=2")
    assert run("agy", [d, d])[:2] == (3, "parpar\n")
    assert run("agy", [d, {"event": "result", "result": {"status": "CANCELED"}}])[0] == 3


if __name__ == "__main__":
    test_collect()
    print("ok")
