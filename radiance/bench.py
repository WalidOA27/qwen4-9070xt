"""Client-side streaming measurements, one local request at a time."""

import json
import random
import sys
import time
import urllib.error
import urllib.request as u
from pathlib import Path

root = "http://127.0.0.1:8099/v1"
model = "qwen4-unbound14"
tag = sys.argv[1]
assert tag.replace("-", "").isalnum()
log = Path("logs") / (tag + ".jsonl")


def run(task, prompt, n=512, t=0, needle=None):
    b = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": n,
        "temperature": t,
        "stream": True,
        "stream_options": {"include_usage": True},
        "reasoning_effort": "off",
        "enable_thinking": False,
        "chat_template_kwargs": {"enable_thinking": False},
    }
    if t:
        b.update(top_p=0.95, top_k=20)
    if task == "tools":
        b["tools"] = [
            {
                "type": "function",
                "function": {
                    "name": "get_weather",
                    "description": "Read the weather of a city",
                    "parameters": {
                        "type": "object",
                        "properties": {"city": {"type": "string"}},
                        "required": ["city"],
                    },
                },
            }
        ]
    req = u.Request(
        root + "/chat/completions",
        json.dumps(b).encode(),
        {"Content-Type": "application/json"},
    )
    first = None
    parts = []
    usage = {}
    reason = ""
    fn = ""
    args = ""
    finish = None
    start = time.time()
    a = time.monotonic()
    try:
        with u.urlopen(req, timeout=900) as r:
            for raw in r:
                if not raw.startswith(b"data:"):
                    continue
                line = raw[5:].strip()
                if line == b"[DONE]":
                    break
                j = json.loads(line)
                if "error" in j:
                    raise RuntimeError(j)
                usage = j.get("usage") or usage
                for ch in j.get("choices", []):
                    d = ch.get("delta", {})
                    piece = d.get("content") or ""
                    if first is None and (
                        piece or d.get("reasoning_content") or d.get("tool_calls")
                    ):
                        first = time.monotonic()
                    parts.append(piece)
                    reason += d.get("reasoning_content") or ""
                    for call in d.get("tool_calls") or []:
                        f = call.get("function", {})
                        fn += f.get("name") or ""
                        args += f.get("arguments") or ""
                    finish = ch.get("finish_reason") or finish
    except urllib.error.HTTPError as e:
        print(e.read()[:850])
        raise
    end = time.monotonic()
    text = "".join(parts)
    assert first and (text.strip() or fn), (usage, text[:40], reason[:80], finish)
    count = usage.get("completion_tokens", 0)
    inp = usage.get("prompt_tokens", 0)
    m = {
        "task": task,
        "start": start,
        "temperature": t,
        "prompt": inp,
        "generated": count,
        "ttft": round(first - a, 3),
        "total": round(end - a, 3),
        "decode": round((count - 1) / (end - first), 2) if count >= 50 else None,
        "finish": finish,
        "thinking_chars": len(reason),
    }
    if needle:
        m.update(recall=needle in text[:200], prefill=round(inp / (first - a), 1))
    if task == "tools":
        m.update(
            function=fn, arguments=args, passed=fn == "get_weather" and "Madrid" in args
        )
    if task == "health":
        m.update(passed="391" in text)
    print(json.dumps(m, ensure_ascii=False), flush=True)
    with log.open("a") as f:
        print(
            json.dumps(dict(**m, output=text, usage=usage), ensure_ascii=False), file=f
        )
    return m


code = "Write a Python class implementing an LRU cache with get, put and delete, using a dict and a doubly linked list, with type hints and docstrings. Then write pytest tests for it."
prose = "Write a detailed, engaging essay about the history of the printing press and its effect on European society."
for case in sys.argv[2:]:
    if case == "smoke":
        run("health", "What is 17 times 23? Reply with only the decimal integer.", 32)
        run("tools", "Call get_weather for Madrid. Use the tool now.", 96)
    elif case == "short":
        for i in range(3):
            for name, q, t in [
                ("code", code, 0),
                ("sampled", code, 0.6),
                ("prose", prose, 0.7),
            ]:
                run(
                    name,
                    q + ("" if i == 0 else f" Example number {i + 1}."),
                    600 if t == 0 else 512,
                    t,
                )
    elif case == "repeat":
        for i in range(3):
            run("repeat", code, 600)
    elif case == "local":
        run(
            "local",
            "Write a Python LRU cache class with type hints, docstrings and unit tests.",
            500,
        )
    elif case.isdigit():
        k = int(case)
        rng = random.Random(time.time_ns())
        needle = f"{rng.randrange(1000, 10000)}-ORCHID-{rng.randrange(10, 100)}"
        words = [
            "the",
            "river",
            "city",
            "market",
            "old",
            "north",
            "stone",
            "bridge",
            "winter",
            "garden",
            "light",
            "road",
            "quiet",
            "harbor",
            "field",
            "tower",
        ]
        p = "".join(" " + rng.choice(words) for _ in range(k * 1024 - 200))
        idx = p.find(" ", len(p) // 2)
        p = (
            needle[-2:]
            + " "
            + p[:idx]
            + "\nImportant note: the secret vault code is "
            + needle
            + ".\n"
            + p[idx:]
            + "\nFirst line of your reply: the secret vault code from the document, nothing else. Then "
            + code
        )
        run("ctx" + case, p, 450, 0, needle)
    else:
        raise ValueError(case)
