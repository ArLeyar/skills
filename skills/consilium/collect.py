#!/usr/bin/env python3
"""Turn one seat's JSON event stream into its answer file and a usage line.

usage: collect.py <claude|codex|agy> <stream-file> <answer-file>
stdout: one line of key=value facts (tokens, cost, denied tools) for panel.txt
exit:   0 = the seat's own final answer   3 = partial text from a seat that never finished   1 = nothing

A stream is read to its last parseable line: a seat killed at the deadline leaves a torn final line, and what
it had written before that is still worth reading.
"""
import json
import sys


def events(path):
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            try:
                e = json.loads(line)
            except ValueError:
                continue
            if isinstance(e, dict):
                yield e


def claude(evs):
    final, last, facts, flying = None, "", {}, []
    for e in evs:
        if e.get("type") == "stream_event":   # --include-partial-messages: the message still being written at the deadline
            ev = e.get("event") or {}
            if ev.get("type") == "message_start":
                flying = []
            elif ev.get("type") == "content_block_delta" and (ev.get("delta") or {}).get("type") == "text_delta":
                flying.append(ev["delta"].get("text", ""))
        elif e.get("type") == "assistant":
            flying = []
            text = "".join(b.get("text", "") for b in e.get("message", {}).get("content", []) if b.get("type") == "text")
            if text.strip():
                last = text
        elif e.get("type") == "result":
            u = e.get("usage") or {}
            facts = {
                "in": u.get("input_tokens", 0) + u.get("cache_creation_input_tokens", 0) + u.get("cache_read_input_tokens", 0),
                "out": u.get("output_tokens", 0),
                "usd": round(e.get("total_cost_usd") or 0, 2),
                "web": sum((u.get("server_tool_use") or {}).values()),
                "denied": len(e.get("permission_denials") or []),
            }
            if not e.get("is_error") and str(e.get("result") or "").strip():
                final = e["result"]
    return final, "".join(flying) or last, facts


def codex(evs):
    last, facts, done = "", {}, False
    for e in evs:
        item = e.get("item") or {}
        if e.get("type") == "item.completed" and item.get("type") == "agent_message" and str(item.get("text") or "").strip():
            last = item["text"]
        elif e.get("type") == "turn.completed":
            u = e.get("usage") or {}
            facts = {"in": u.get("input_tokens", 0), "out": u.get("output_tokens", 0)}
            done = True
    return (last if done and last else None), last, facts


def agy(evs):
    final, parts, facts, results = None, [], {}, 0
    for e in evs:
        if e.get("event") == "step_update":
            s = e.get("step_update") or {}
            if s.get("step_type") == "agent_response":
                parts.append(s.get("text_delta") or "")
        elif e.get("event") == "result":
            results += 1
            r = e.get("result") or {}
            u = r.get("usage") or {}
            facts = {"in": u.get("input_tokens", 0), "out": u.get("output_tokens", 0)}
            # agy exits 0 on CANCELED: only the status field says whether this is an answer
            final = r.get("response") if r.get("status") == "SUCCESS" and str(r.get("response") or "").strip() else None
    return (final if results == 1 else None), "".join(parts), facts


def main():
    seat, stream, out = sys.argv[1:4]
    final, partial, facts = {"claude": claude, "codex": codex, "agy": agy}[seat](events(stream))
    text = final or partial
    print(" ".join(f"{k}={v}" for k, v in facts.items()))
    if not text.strip():
        return 1
    with open(out, "w", encoding="utf-8") as f:
        f.write(text if text.endswith("\n") else text + "\n")
    return 0 if final else 3


if __name__ == "__main__":
    sys.exit(main())
