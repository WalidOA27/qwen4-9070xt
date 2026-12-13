"""Simulate one read-only inventory tool call from a long inventory feed."""

import json
import random
import sys
import time
import urllib.request as http
from pathlib import Path

from tokenizers import Tokenizer

t = Tokenizer.from_file(sys.argv[1])
rng = random.Random(38491)
lines = [
    f"fila {i}: pedido K-{rng.randrange(100000, 999999)}; sku R-{rng.randrange(100, 999)}; zona Z{rng.randrange(1, 99)}; estado {rng.choice(['abierto', 'cerrado', 'reservado'])}.\n"
    for i in range(9000)
]
lines[87] = "fila 87: pedido T-407817; sku XV-457; zona A7; estado abierto.\n"
lines[3018] = (
    "fila 3018: cambio para pedido T-407817; zona C9. Mantener el SKU existente.\n"
)
lines[5472] = (
    "fila 5472: cambio definitivo para pedido T-407817; zona B8. Mantener el SKU existente.\n"
)
ids = t.encode("".join(lines)).ids[:200000]
text = t.decode(ids)
del t, lines
assert "zona B8. Mantener" in text
messages = [
    {"role": "system", "content": Path("worker-prompt.txt").read_text()},
    {
        "role": "user",
        "content": "Usa el último cambio de cada pedido. Recibirás un listado y al final una petición.\n"
        + text
        + "\nFin del listado. Consulta con stock el SKU original del pedido T-407817 en su última zona vigente. No reserves nada.",
    },
]
tool = {
    "type": "function",
    "function": {
        "name": "stock",
        "description": "Consultar stock por producto y ubicación",
        "parameters": {
            "type": "object",
            "properties": {"sku": {"type": "string"}, "zona": {"type": "string"}},
            "required": ["sku", "zona"],
            "additionalProperties": False,
        },
    },
}


def ask():
    body = {
        "model": "qwen4-unbound14",
        "messages": messages,
        "tools": [tool],
        "temperature": 0,
        "reasoning_effort": "low",
        "max_tokens": 1024,
    }
    rq = http.Request(
        "http://127.0.0.1:8099/v1/chat/completions",
        json.dumps(body).encode(),
        {"Content-Type": "application/json"},
    )
    a = time.monotonic()
    with http.urlopen(rq, timeout=900) as r:
        j = json.load(r)
    m = j["choices"][0]["message"]
    print(
        json.dumps(
            {
                "seconds": round(time.monotonic() - a, 2),
                "usage": j["usage"],
                "calls": m.get("tool_calls"),
                "content": m.get("content"),
            },
            ensure_ascii=False,
        ),
        flush=True,
    )
    return m


m = ask()
c = m["tool_calls"][0]
assert (
    len(m["tool_calls"]) == 1
    and c["function"]["name"] == "stock"
    and json.loads(c["function"]["arguments"]) == {"sku": "XV-457", "zona": "B8"}
)
messages.extend(
    [
        {"role": "assistant", "content": "", "tool_calls": [c]},
        {
            "role": "tool",
            "tool_call_id": c["id"],
            "content": '{"unidades":85,"apartadas":18}',
        },
        {
            "role": "user",
            "content": "Resta las apartadas a las unidades y devuelve solo el número libre.",
        },
    ]
)
m = ask()
assert (m["content"] or "").strip() == "67"
