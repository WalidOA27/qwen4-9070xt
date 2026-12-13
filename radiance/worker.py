"""Prueba de integración contra la API local. No requiere librerías externas."""

import json
import random
import sys
import time
import urllib.error
import urllib.request as http

model = "qwen4-unbound14"


def run(case, prompt, fields, answers, n=192, follow=False):
    schema = {
        "type": "object",
        "properties": {k: {"type": "string"} for k in fields},
        "required": fields,
        "additionalProperties": False,
    }
    msgs = [{"role": "user", "content": prompt}]
    b = {
        "model": model,
        "messages": msgs,
        "temperature": 0,
        "reasoning_effort": "off",
        "max_tokens": n,
        "stream": True,
        "stream_options": {"include_usage": True},
        "response_format": {
            "type": "json_schema",
            "json_schema": {"name": "informe", "strict": True, "schema": schema},
        },
    }

    def ask():
        start = time.monotonic()
        rq = http.Request(
            "http://127.0.0.1:8099/v1/chat/completions",
            json.dumps(b).encode(),
            {"Content-Type": "application/json"},
        )
        first = None
        s = ""
        usage = {}
        finish = ""
        try:
            with http.urlopen(rq, timeout=900) as res:
                for line in res:
                    if not line.startswith(b"data:") or line[5:].strip() == b"[DONE]":
                        continue
                    j = json.loads(line[5:])
                    if "error" in j:
                        raise RuntimeError(j)
                    usage = j.get("usage") or usage
                    for c in j.get("choices", []):
                        tok = c.get("delta", {}).get("content") or ""
                        if tok and not first:
                            first = time.monotonic()
                        s += tok
                        finish = c.get("finish_reason") or finish
        except urllib.error.HTTPError as e:
            print(e.read()[:700])
            raise
        t = time.monotonic()
        try:
            y = json.loads(s)
        except ValueError:
            y = {}
        ok = sum(y.get(k) == v for k, v in answers.items())
        stat = {
            "case": case,
            "expected": answers,
            "output": s,
            "correct": ok,
            "items": len(answers),
            "finish": finish,
            "ttft": round(first - start, 3) if first else None,
            "seconds": round(t - start, 3),
            "usage": usage,
        }
        print(json.dumps(stat, ensure_ascii=False), flush=True)
        with open("logs/worker.jsonl", "a") as f:
            print(json.dumps(stat, ensure_ascii=False), file=f)
        return s

    s = ask()
    if follow:
        msgs.extend(
            [
                {"role": "assistant", "content": s},
                {
                    "role": "user",
                    "content": "Cambio de turno. Sustituye el valor de beta por ALT-7901. Conserva los demás códigos sin cambios. Devuelve los cinco en JSON.",
                },
            ]
        )
        answers["beta"] = "ALT-7901"
        case += "-follow"
        ask()


def longtest(size):
    rng = random.Random(7413 + size)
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
        "green",
        "blue",
        "pink",
        "red",
        "black",
        "white",
        "street",
        "home",
        "water",
        "signal",
        "local",
        "cloud",
    ]
    keys = ["alfa", "beta", "gamma", "delta", "omega"]
    codes = {
        k: f"{rng.choice(['FOX', 'OWL', 'LUX', 'SUN'])}-{rng.randrange(1000, 9999)}"
        for k in keys
    }
    blocks = []
    pos = 0
    for k, p in zip(keys + [None], [0.01, 0.25, 0.5, 0.75, 0.99, 1]):
        goal = int(size * p)
        blocks.append("".join(" " + x for x in rng.choices(words, k=goal - pos)))
        pos = goal
        if k:
            blocks.append(
                f"\nRegistro de auditoría confirmado. Clave {k} = {codes[k]}\n"
            )
    pre = "Extrae los códigos de los cinco registros de auditoría confirmados entre los datos de relleno.\n"
    end = "\nFin del documento. Devuelve JSON con los códigos exactos de alfa, beta, gamma, delta y omega. Sin explicaciones."
    run(str(size), pre + "".join(blocks) + end, keys, codes, 256, True)


for arg in sys.argv[1:]:
    if arg == "schema":
        d = {"ref": "T-009", "estado": "pendiente"}
        run(
            "schema",
            "Asigna estado pendiente a T-009 y devuelve ref y estado en JSON.",
            list(d),
            d,
        )
    elif arg.isdigit():
        longtest(int(arg))
