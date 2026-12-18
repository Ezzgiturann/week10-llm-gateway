"""Run 10 inputs per task through the gateway and record latency + cost per route.

Also runs two baselines for the policy decision: the easy inputs sent to the STRONG
model ("always strong"), and the hard inputs sent to the CHEAP model ("always cheap").

Local Ollama calls really cost $0. To show what the same routing would cost on a hosted
provider, the measured token counts are priced with LiteLLM's built-in price table
(no network call): cheap tier = gpt-4o-mini, strong tier = gpt-4o.

    python measure.py            # writes results/runs.csv and results/summary.md
"""
import csv
import statistics
import time
from pathlib import Path

import litellm

import gateway_app as g

HOSTED_PRICE_PROXY = {"cheap": "gpt-4o-mini", "strong": "gpt-4o"}

REVIEWS = [  # (text, expected label)
    ("This product totally changed my morning routine!", "positive"),
    ("Broke after two days and support never answered.", "negative"),
    ("It arrived on Tuesday in a brown box.", "neutral"),
    ("Absolutely love it, worth every penny.", "positive"),
    ("The battery dies by lunchtime. Very disappointed.", "negative"),
    ("It's fine. Does what the label says, nothing more.", "neutral"),
    ("Best purchase I've made this year, my kids adore it.", "positive"),
    ("Smells awful and the zipper fell off. Returning it.", "negative"),
    ("The manual is available in English and German.", "neutral"),
    ("Not what I expected — cheap plastic and it squeaks.", "negative"),
]

BUGGY_CODE = [
    "def avg(xs): return sum(xs) / len(xs)  # crashes on []",
    "def add_item(item, items=[]):\n    items.append(item)\n    return items",
    "for i in range(len(xs)):\n    if xs[i] == target:\n        xs.remove(xs[i])",
    "def is_even(n): return n % 2 == 1",
    "with open('data.txt') as f:\n    pass\nprint(f.read())",
    "def last(xs): return xs[len(xs)]",
    "if user.role == 'admin' or 'owner':\n    grant_access()",
    "total = 0\nfor price in prices:\n    total =+ price",
    "def fact(n):\n    return n * fact(n - 1)",
    "import json\ncfg = json.loads(open('cfg.json'))",
]


def hosted_cost(tier: str, rec: g.CallRecord) -> float:
    p, c = litellm.cost_per_token(
        model=HOSTED_PRICE_PROXY[tier],
        prompt_tokens=rec.prompt_tokens,
        completion_tokens=rec.completion_tokens,
    )
    return p + c


def run_batch(label, task_fn, inputs, model_override=None):
    """Warm the model once (cold load excluded), then time 10 routed calls."""
    saved = dict(g.ROUTES)
    if model_override:
        task = "easy" if task_fn is g.classify_sentiment else "hard"
        g.ROUTES[task] = {**g.ROUTES[task], "model": model_override}
    try:
        task_fn(inputs[0])  # warm-up, not recorded
        g.CALL_LOG.pop()
        rows = []
        for item in inputs:
            out = task_fn(item)
            rec = g.CALL_LOG[-1]
            rows.append((label, rec, out))
        return rows
    finally:
        g.ROUTES.clear()
        g.ROUTES.update(saved)


def main():
    out_dir = Path("results")
    out_dir.mkdir(exist_ok=True)
    texts = [t for t, _ in REVIEWS]
    batches = [
        ("easy -> cheap (routed)", "cheap", run_batch("easy->cheap", g.classify_sentiment, texts)),
        ("hard -> strong (routed)", "strong", run_batch("hard->strong", g.explain_bug, BUGGY_CODE)),
        ("easy -> strong (baseline)", "strong",
         run_batch("easy->strong", g.classify_sentiment, texts, g.HARD_MODEL)),
        ("hard -> cheap (baseline)", "cheap",
         run_batch("hard->cheap", g.explain_bug, BUGGY_CODE, g.EASY_MODEL)),
    ]

    with open(out_dir / "runs.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["batch", "i", "model", "latency_s", "prompt_tok", "completion_tok",
                    "actual_cost_usd", "hosted_proxy_cost_usd", "fell_back", "output"])
        for name, tier, rows in batches:
            for i, (_, rec, out) in enumerate(rows):
                w.writerow([name, i, rec.model, f"{rec.latency_s:.2f}", rec.prompt_tokens,
                            rec.completion_tokens, f"{rec.cost_usd:.6f}",
                            f"{hosted_cost(tier, rec):.6f}", rec.fell_back,
                            out.replace("\n", " ")[:300]])

    lines = ["| Route | Model | n | p50 latency (s) | mean latency (s) | max (s) | "
             "mean tokens in/out | actual $/req | hosted-proxy $/req | correct |",
             "|---|---|---|---|---|---|---|---|---|---|"]
    for name, tier, rows in batches:
        recs = [r for _, r, _ in rows]
        lat = [r.latency_s for r in recs]
        correct = "—"
        if name.startswith("easy"):
            ok = sum(exp in out.lower() for (_, _, out), (_, exp) in zip(rows, REVIEWS))
            correct = f"{ok}/10"
        lines.append(
            f"| {name} | `{recs[0].model}` (≈{HOSTED_PRICE_PROXY[tier]}) | {len(recs)} | "
            f"{statistics.median(lat):.2f} | {statistics.mean(lat):.2f} | {max(lat):.2f} | "
            f"{statistics.mean(r.prompt_tokens for r in recs):.0f}/"
            f"{statistics.mean(r.completion_tokens for r in recs):.0f} | "
            f"${statistics.mean(r.cost_usd for r in recs):.4f} | "
            f"${statistics.mean(hosted_cost(tier, r) for r in recs):.6f} | {correct} |"
        )
    summary = "\n".join(lines)
    (out_dir / "summary.md").write_text(
        f"Generated {time.strftime('%Y-%m-%d %H:%M')} by measure.py\n\n{summary}\n"
    )
    print(summary)


if __name__ == "__main__":
    main()
