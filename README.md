# Week 10 — LLM Gateway & Task-Aware Routing

Two LLM tasks (easy: sentiment, hard: bug explanation) go through one `call_model()`
choke point via **LiteLLM**, with task-aware routing and a loop-safe fallback.

## Prerequisites
- Python 3.12, [Ollama](https://ollama.com) running locally
- Models: `ollama pull llama3.2:1b && ollama pull llama3.1:8b && ollama pull gemma4:e4b-it-qat`

## Install & run
```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt pytest
python gateway_app.py     # two demo calls
python measure.py         # 10 inputs per task + baselines -> results/
pytest                    # routing + fallback tests (no models needed)
```

## Configuration (env vars — no keys are committed)
| Variable | Default |
|---|---|
| `EASY_MODEL` | `ollama/llama3.2:1b` |
| `HARD_MODEL` | `ollama/llama3.1:8b` |
| `FALLBACK_MODEL` | `ollama/gemma4:e4b-it-qat` |
| `EASY_TIMEOUT` / `HARD_TIMEOUT` / `FALLBACK_TIMEOUT` | `30` / `120` / `180` s |

For a hosted model, export its key (e.g. `OPENAI_API_KEY`) and set e.g. `HARD_MODEL=gpt-4o-mini`.

Results and the routing recommendation: [`writeup.md`](writeup.md).
