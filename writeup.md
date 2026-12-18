# Week 10 — AI-Native Teams: Gateway, Routing & Cost

All model calls go through **LiteLLM** behind one choke point, `call_model()` in
`gateway_app.py`. The three models run locally on **Ollama**, so the real spend is $0 and
there are **no API keys anywhere in the repo**. Raw data: `results/runs.csv`. Table:
`results/summary.md`. Fallback runs: `results/fallback-demo.txt`. Tests:
`test_gateway.py` (4 passing, with LiteLLM stubbed).

## 1. Routing + fallback config

| Role | Model (LiteLLM id) | Size | Rule |
|---|---|---|---|
| `EASY_MODEL` | `ollama/llama3.2:1b` | 1.2B | task `easy` (sentiment), 30 s timeout |
| `HARD_MODEL` | `ollama/llama3.1:8b` | 8B | task `hard` (bug explanation), 120 s timeout |
| `FALLBACK_MODEL` | `ollama/gemma4:e4b-it-qat` | ~8B (4-bit QAT) | used when the primary raises or times out; 180 s timeout |

- **Routing:** `route()` looks up the task in the `ROUTES` table. An unknown task raises
  `ValueError` instead of silently using a default model.
- **Fallback:** `call_model()` catches any provider error or timeout and retries **once** on
  `FALLBACK_MODEL`. Each request carries the tuple of models it has already tried. If the fallback is
  already in it, the gateway raises `RuntimeError("all models failed: …")` instead of
  recursing, so it can't loop. `num_retries=0` keeps LiteLLM from silently retrying the
  primary before we fail over.
- **Config via env:** all model ids and timeouts can be overridden (`EASY_MODEL`,
  `HARD_MODEL`, `FALLBACK_MODEL`, `*_TIMEOUT`). A hosted model works by exporting its key
  (for example `HARD_MODEL=gpt-4o-mini OPENAI_API_KEY=…`). LiteLLM reads the key from the
  environment. `.env` is git-ignored.

**Fallback proof** (`results/fallback-demo.txt`, real runs):

| Scenario | Result |
|---|---|
| `HARD_TIMEOUT=2` (primary times out) | `llama3.1:8b failed (Timeout)` → answered by `gemma4`, `fell_back=True` |
| `HARD_MODEL=ollama/no-such-model` (primary errors) | `NotFoundError` → answered by `gemma4`, `fell_back=True` |
| primary **and** fallback missing | one fallback attempt, then `RuntimeError: all models failed` (no loop) |

## 2. Results (10 inputs per task, run by `measure.py`)

Each batch starts with one untimed warm-up call, so model-load time isn't counted. Latency
is wall-clock on a MacBook with Apple Silicon, Ollama 0.40, run sequentially.
**Actual cost** is what the gateway reports, which is $0 for local models. Because local
compute is free, I also priced the **measured token counts** with LiteLLM's built-in price table, as if the
cheap tier were `gpt-4o-mini` ($0.15 / $0.60 per 1M in/out) and the strong tier were
`gpt-4o` ($2.50 / $10.00 per 1M). This *hosted-proxy* cost is an estimate, not a bill.

| Route | Model | n | p50 latency | mean | max | tokens in/out | actual $/req | hosted-proxy $/req | quality |
|---|---|---|---|---|---|---|---|---|---|
| **easy → cheap (routed)** | llama3.2:1b | 10 | 0.06 s | 0.11 s | 0.52 s | 49 / 2 | $0 | $0.0000086 | 7/10 correct |
| **hard → strong (routed)** | llama3.1:8b | 10 | 22.16 s | 21.92 s | 29.38 s | 40 / 285 | $0 | $0.0029545 | 9/10 right root cause |
| easy → strong (baseline) | llama3.1:8b | 10 | 0.29 s | 0.31 s | 0.45 s | 34 / 2 | $0 | $0.0001082 | 9/10 correct |
| hard → cheap (baseline) | llama3.2:1b | 10 | 4.43 s | 4.74 s | 6.94 s | 55 / 248 | $0 | $0.0001568 | ~2/10 right root cause |

**How quality was judged.** Sentiment is checked automatically against my labels in
`measure.py`. For bug explanations I compared each answer with the known bug
(outputs in `runs.csv`):
- **8B model:** right on 9/10. On the `with open` case it blamed "scope" instead of the closed file.
- **1B model:** right only on `is_even` and, partly, `xs[len(xs)]`. Elsewhere it gave confident wrong
  explanations, for example "bitwise OR" for `role == 'admin' or 'owner'` and "factorial of a negative
  number" for the missing base case.

**Surprise:** the cheap model **never answered "neutral"**. All 3 of its errors were neutral
reviews called positive or negative. The 8B model's only error was also a neutral one: it called
the manual-languages sentence positive.

## 3. Recommended routing policy and projected savings

1. **Bug explanation → strong model, always.** The 1B model is 4.6× faster, but it is wrong
   about 8 times out of 10, and it sounds just as confident when it is wrong. A wrong bug
   explanation costs a developer far more time than the model saves.
2. **Sentiment → cheap model, *if* the product only needs positive/negative.** In that case
   the cheap model got all 7/7 polar reviews right. If "neutral" matters, these measurements
   say the 1B model isn't good enough. Then I would either send sentiment to the strong
   model, or keep it cheap and escalate any review the cheap model can't label confidently.
   That escalation is a policy I'd still have to measure.
3. **Keep the fallback on a different model family** (gemma vs llama), so one model's
   outage or bad release doesn't take down both paths.

**Savings vs. "always use the strong model"** (hosted-proxy prices, per 1,000 requests):

| Traffic mix (easy : hard) | always strong | routed | saving |
|---|---|---|---|
| 50 : 50 (this experiment) | $1.53 | $1.48 | **3%** |
| 80 : 20 | $0.68 | $0.60 | **12%** |
| 95 : 5 | $0.25 | $0.16 | **38%** |

Routing an easy request makes *that request* ~92% cheaper ($0.000108 → $0.0000086). But
in my workload the hard route makes up 96% of the spend. Its long outputs (285 tokens)
cost far more than the 2-token sentiment replies. So the honest projection is **~3% savings
at a 50/50 mix, rising to ~38% only when easy traffic is ≥95%**. For this workload, the
bigger cost lever is the hard route itself: capping its `max_tokens` or asking for a
shorter answer. On latency, routing cuts easy-request p50 from 0.29 s to 0.06 s.

**Limits:** n = 10 per route, one machine, a single run, and the hosted prices are a proxy.
These numbers support a direction, not a precise forecast.

## 4. What you learned

This week we built an LLM gateway. We sent easy tasks to a small model and hard tasks to a stronger one. If a model failed, a backup model answered. Everything ran on our own computer with Ollama.

One entry point makes things easier. All model calls go through one function, call_model. So we can change models, keep logs and switch to the backup in one place.

A backup plan must be tested. We tried a timeout and a model that does not exist, and the backup answered both times. When both models were down, it tried once and then gave an error, so there was no endless loop.

A small model is fast, but not always good enough. For sentiment analysis, the small model took about 0.06 seconds and got 7 out of 10 right, but it never answered "neutral". The strong model took about 0.3 seconds and got 9 out of 10.

A model can be wrong and still sound sure. When explaining bugs, the small model got only about 2 out of 10 right, but its wrong answers sounded very confident. The strong model got 9 out of 10, but it took about 22 seconds.

We saved less money than we expected. Our local models cost $0, so we used GPT-4o and GPT-4o mini prices to compare. The cheap model makes an easy request about 92% cheaper. But 96% of the total cost comes from the hard task, because its answers are long. With half easy and half hard requests, we save only 3%. If 95% of the requests are easy, we save 38%.
