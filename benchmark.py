#!/usr/bin/env python3
"""Replay the 12-request workload on local TabbyAPI or summarize a metrics CSV."""
import argparse
import csv
import json
import random
import statistics
import time
import urllib.request
from pathlib import Path

MODEL = "Qwen4-35B-A3B-EXL3-3.65bpw"
API = "http://127.0.0.1:8096/v1"
FIELDS = "profile task seed tokens decode_tps wall_seconds acceptance".split()
PROFILES = ("baseline", "fixed3", "balanced", "reasoning")
SEEDS = (91, 92, 93)
TASKS = {
    "chat": (320, 0.7, "Explica de forma amena y concreta cómo un programador puede entender mejor un proyecto de software desconocido. Pon ejemplos y ofrece consejos prácticos en unas 400 palabras."),
    "code": (600, 0, "Write a Python class implementing an LRU cache with get, put and delete, using a dict and a doubly linked list, with type hints and docstrings. Then write pytest tests for it."),
    "live": (384, 1, "Explícame cómo funciona un motor de inferencia de modelos de lenguaje en un ordenador personal, con un ejemplo práctico en 300 palabras."),
    "code2": (384, 0.6, "Implement in Python a class accepting a sequence of timezone-aware events, deduplicating by id, and grouping events by calendar day in Europe/Madrid. Include type hints, docstrings, tests, and an explanation of daylight saving time."),
}


def request(task, seed, prompt, limit, temperature):
    body = dict(model=MODEL, messages=[dict(role="user", content=prompt)],
                max_tokens=limit, seed=seed, temperature=temperature)
    if temperature:
        body.update(top_p=0.95, top_k=20)
    if task == "live":
        body.update(min_p=0, presence_penalty=0, repetition_penalty=1)
    else:
        body.update(reasoning_effort="off", chat_template_kwargs={"enable_thinking": False})
    req = urllib.request.Request(API + "/chat/completions", json.dumps(body).encode(),
                                 {"Content-Type": "application/json"})
    start = time.monotonic()
    with urllib.request.urlopen(req, timeout=240) as response:
        data = json.load(response)
    elapsed = time.monotonic() - start
    usage = data["usage"]
    message = data["choices"][0]["message"]
    content = message.get("content") or ""
    if not (content or message.get("reasoning_content")):
        raise ValueError("Empty completion")
    details = usage.get("completion_tokens_details") or {}
    accepted = details.get("accepted_prediction_tokens") or 0
    proposed = accepted + (details.get("rejected_prediction_tokens") or 0)
    metrics = dict(task=task, seed=seed, tokens=usage["completion_tokens"],
                   decode_tps=usage["completion_tokens_per_sec"], wall_seconds=round(elapsed, 3),
                   acceptance=round(accepted / proposed, 3) if proposed else "")
    return metrics, content


def smoke():
    with urllib.request.urlopen(API + "/model", timeout=10) as response:
        model = json.load(response)
    if model["id"] != MODEL:
        raise ValueError("Unexpected model")
    _, answer = request("warm", 91, "Reply with just the integer answer to 17 times 23.", 16, 0)
    if "391" not in answer:
        raise ValueError("Arithmetic check failed")
    print("OK", MODEL, "context", model["parameters"]["max_seq_len"])


def warmup():
    smoke()
    rng = random.Random()
    needle = str(rng.randrange(10000000, 99999999))
    words = "the river city market old north stone bridge winter garden light road quiet harbor field tower".split()
    text = "".join(" " + rng.choice(words) for _ in range(8192 - 190))
    i = text.index(" ", len(text) // 2)
    prompt = (f"Set {rng.randrange(1, 9999)}{text[:i]}\nThe secret vault code is {needle}.\n"
              + text[i:] + "\nFirst line of your reply: the secret vault code from the document, nothing else. Then "
              + TASKS["code"][2])
    _, answer = request("warm", 91, prompt, 384, 0)
    if needle not in answer[:200]:
        raise ValueError("8k recall check failed")


def run(profile, target):
    if target.exists():
        raise FileExistsError(target)
    warmup()
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("x", newline="") as stream:
        writer = csv.DictWriter(stream, FIELDS, lineterminator="\n")
        writer.writeheader()
        for seed in SEEDS:
            for task, (limit, temp, prompt) in TASKS.items():
                metrics, _ = request(task, seed, prompt, limit, temp)
                writer.writerow(dict(profile=profile, **metrics))
                stream.flush()
                print(metrics, flush=True)
    report(target)


def report(path):
    groups = {}
    with path.open(newline="") as stream:
        for row in csv.DictReader(stream):
            groups.setdefault(row["profile"], []).append(row)
    if not groups:
        raise ValueError("No measurements")
    print("profile        chat     code     live    code2  tokens  seconds  end-to-end")
    for profile, rows in groups.items():
        keys = [(r["task"], int(r["seed"])) for r in rows]
        if sorted(keys) != sorted((t, s) for t in TASKS for s in SEEDS):
            raise ValueError(f"{profile}: incomplete or duplicate measurements")
        medians = [statistics.median(float(r["decode_tps"]) for r in rows if r["task"] == task)
                   for task in TASKS]
        tokens = sum(int(r["tokens"]) for r in rows)
        seconds = sum(float(r["wall_seconds"]) for r in rows)
        print(f"{profile:<10}" + "".join(f"{n:9.2f}" for n in medians)
              + f"{tokens:8} {seconds:8.2f} {tokens / seconds:10.2f}")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(dest="action", required=True)
    commands.add_parser("smoke")
    summary = commands.add_parser("report")
    summary.add_argument("csv", type=Path, nargs="?",
                         default=Path(__file__).parent / "results/measurements.csv")
    test = commands.add_parser("run")
    test.add_argument("profile", choices=PROFILES, help="Label only. Start this profile separately.")
    test.add_argument("csv", type=Path)
    args = cli.parse_args()
    if args.action == "smoke":
        smoke()
    elif args.action == "report":
        report(args.csv)
    else:
        run(args.profile, args.csv)
