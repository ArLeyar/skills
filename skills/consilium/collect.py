#!/usr/bin/env python3
"""Turn one seat's JSON event stream into its answer file and a usage line.

usage: collect.py <claude|codex|agy|grok> <stream-file> <answer-file>
stdout: one line of key=value facts (tokens, cost, web calls, denied tools, a model that stepped in) for panel.txt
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


def num(d, key):
    v = d.get(key)
    return v if isinstance(v, (int, float)) else 0


def why(msg):  # lands in <seat>.err: a seat that ends without an answer says so on stdout, which nobody reads
    print(msg, file=sys.stderr)


def claude(evs, requested=""):
    final, last, facts, flying = None, "", {}, []
    authors = {}   # finished text -> the model that wrote it
    asked = said = writing = ""   # a flagged request is re-run on an older model, and only the messages say so
    web = set()   # Claude Code runs WebSearch/WebFetch itself, so usage.server_tool_use stays 0: count the calls
    for e in evs:
        if e.get("type") == "system" and e.get("subtype") == "init":
            asked = asked or str(e.get("model") or "").split("[")[0]   # "[1m]" is a context suffix, not a model
        if e.get("type") == "stream_event":   # --include-partial-messages: the message still being written at the deadline
            ev = e.get("event") or {}
            if ev.get("type") == "message_start":
                flying = []
                writing = str((ev.get("message") or {}).get("model") or "")
            elif ev.get("type") == "content_block_delta" and (ev.get("delta") or {}).get("type") == "text_delta":
                flying.append(str(ev["delta"].get("text") or ""))
        elif e.get("type") == "assistant":
            flying = []
            blocks = (e.get("message") or {}).get("content") or []
            text = "".join(str(b.get("text") or "") for b in blocks if isinstance(b, dict) and b.get("type") == "text")
            web.update(b.get("id") for b in blocks if isinstance(b, dict) and b.get("type") in ("tool_use", "server_tool_use")
                       and b.get("name") in ("WebSearch", "WebFetch", "web_search", "web_fetch"))
            if text.strip():
                last = text
                said = authors[text.strip()] = str(e["message"].get("model") or "")
        elif e.get("type") == "result":
            u = e.get("usage") or {}
            facts = {
                "in": num(u, "input_tokens") + num(u, "cache_creation_input_tokens") + num(u, "cache_read_input_tokens"),
                "out": num(u, "output_tokens"),
                "usd": round(num(e, "total_cost_usd"), 3),
                "web": len(web),
                "denied": len(e.get("permission_denials") or []),
            }
            if not e.get("is_error") and isinstance(e.get("result"), str) and e["result"].strip():
                final = e["result"]
            else:
                why(f"claude result: subtype={e.get('subtype')} is_error={e.get('is_error')} {str(e.get('result'))[:300]}")
    fly = "".join(flying)
    # the author of the text returned below, not of the last event; a result that matches no text is put down to the
    # last finished message, because a fallback named by guess is better than one that goes unseen
    if final:
        wrote = authors.get(final.strip()) or (writing if fly.strip() == final.strip() else said)
    else:
        wrote = writing if fly.strip() else said
    if web:
        facts["web"] = len(web)   # a seat cut off at the deadline has no result event, its searches still count
    asked = requested or asked   # a CLI that swaps models at startup announces the swapped one
    if asked and wrote and wrote != "<synthetic>" and wrote != asked:   # an error message carries the model "<synthetic>"
        facts["answered"] = wrote
    return final, (fly if fly.strip() else last), facts


def grok(evs, requested=""):   # --output-format streaming-messages-json is Claude's wire format
    final, partial, facts = claude(evs, requested)
    facts.pop("usd", None)      # 0 on a subscription login: unreported, not free
    facts.pop("denied", None)   # grok never collects refusals
    if not facts.get("in") and not facts.get("out"):   # a run stopped at the deadline reports zeros: unknown
        facts.pop("in", None)
        facts.pop("out", None)
    return final, partial, facts


def codex(evs):
    last, facts, done = "", {}, False
    for e in evs:
        item = e.get("item") or {}
        if e.get("type") == "item.completed" and item.get("type") == "agent_message" and str(item.get("text") or "").strip():
            last = item["text"]
        elif e.get("type") == "turn.completed":
            u = e.get("usage") or {}
            facts = {"in": num(u, "input_tokens"), "out": num(u, "output_tokens")}
            done = True
        elif e.get("type") in ("turn.failed", "error"):
            done = False
            why(f"codex {e.get('type')}: {json.dumps(e)[:300]}")
    return (last if done and last else None), last, facts


def agy(evs):
    final, parts, facts, results = None, [], {}, 0
    before, again = (0, 0), {}   # tokens of the attempts that failed, and why run.sh started agy again
    for e in evs:
        # "failed" and "attempt" are written by run.sh, not agy: agy exited with an error, and agy was started again.
        # What a failed attempt said is not an answer, not even a partial one if the deadline comes next.
        if e.get("event") == "failed":
            final, parts, results = None, [], 0
            before = num(facts, "in"), num(facts, "out")
        elif e.get("event") == "attempt":
            again = {"retry": e["retry"]} if e.get("retry") else {}   # bare: the retry just announced never started
        elif e.get("event") == "step_update":
            s = e.get("step_update") or {}
            if s.get("step_type") == "agent_response":
                parts.append(str(s.get("text_delta") or ""))
        elif e.get("event") == "result":
            results += 1
            r = e.get("result") if isinstance(e.get("result"), dict) else {}
            u = r.get("usage") or {}
            facts = {"in": before[0] + num(u, "input_tokens"), "out": before[1] + num(u, "output_tokens")}
            # agy exits 0 on CANCELED: only the status field says whether this is an answer
            final = r["response"] if r.get("status") == "SUCCESS" and isinstance(r.get("response"), str) and r["response"].strip() else None
            if final is None:
                why(f"agy result: status={r.get('status')}")
            # an agy that failed and then hangs is stopped by the deadline before run.sh can write "failed". Stopped while
            # it was still working, it reports ERROR too, but as "interrupted": that text is a partial answer.
            if r.get("status") == "ERROR" and r.get("error") != "interrupted":
                parts = []
    return (final if results == 1 else None), "".join(parts), {**facts, **again}


def main():
    seat, stream, out, *requested = sys.argv[1:]
    final, partial, facts = {"claude": claude, "codex": codex, "agy": agy, "grok": grok}[seat](events(stream), *requested)
    text = final or partial
    print(" ".join(f"{k}={v}" for k, v in facts.items()))
    if not text.strip():
        return 1
    with open(out, "w", encoding="utf-8") as f:
        f.write(text if text.endswith("\n") else text + "\n")
    return 0 if final else 3


if __name__ == "__main__":
    sys.exit(main())
