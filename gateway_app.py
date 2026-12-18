"""AI-Native Teams — gateway + routing for Week 10.

Two LLM tasks of different difficulty, both routed through ONE gateway function
(`call_model`) so models can be swapped, routed, logged and failed over in one place.

LiteLLM is the gateway. All three models run locally on Ollama, so no API keys are needed.
Every model id can be overridden from the environment (for example
HARD_MODEL=gpt-4o-mini with OPENAI_API_KEY set). Keys are read by LiteLLM from the
environment and are never written in code.

Run:
    python gateway_app.py          # two demo calls
    python measure.py              # 10 inputs per task -> results/
"""
import os
import time
from dataclasses import dataclass, field

import litellm

litellm.suppress_debug_info = True

EASY_MODEL = os.environ.get("EASY_MODEL", "ollama/llama3.2:1b")  # 1.2B params: cheap/fast
HARD_MODEL = os.environ.get("HARD_MODEL", "ollama/llama3.1:8b")  # 8B params: stronger
FALLBACK_MODEL = os.environ.get("FALLBACK_MODEL", "ollama/gemma4:e4b-it-qat")

# Per-task routing rules: which model, and how long the primary gets before we fail over.
ROUTES = {
    "easy": {"model": EASY_MODEL, "timeout": float(os.environ.get("EASY_TIMEOUT", 30))},
    "hard": {"model": HARD_MODEL, "timeout": float(os.environ.get("HARD_TIMEOUT", 120))},
}
FALLBACK_TIMEOUT = float(os.environ.get("FALLBACK_TIMEOUT", 180))


@dataclass
class CallRecord:
    task: str
    model: str  # model that produced the answer
    latency_s: float  # wall-clock, including any failed primary attempt
    prompt_tokens: int
    completion_tokens: int
    cost_usd: float  # actual cost reported by the gateway (local Ollama = $0)
    fell_back: bool = False
    errors: list = field(default_factory=list)


CALL_LOG: list[CallRecord] = []


def call_model(
    model: str, prompt: str, timeout: float = 60, _attempted: tuple = ()
) -> tuple[str, dict]:
    """Single choke point for all model calls. Falls back once to FALLBACK_MODEL.

    `_attempted` holds the models already tried for this request. The fallback is used
    only if it hasn't been tried yet, so a failing fallback can't loop forever.
    """
    attempted = _attempted + (model,)
    try:
        resp = litellm.completion(
            model=model,
            messages=[{"role": "user", "content": prompt}],
            timeout=timeout,
            num_retries=0,
        )
    except Exception as exc:  # noqa: BLE001 — any provider error/timeout triggers fail-over
        if FALLBACK_MODEL in attempted:
            raise RuntimeError(f"all models failed: {attempted}") from exc
        print(f"  ! {model} failed ({type(exc).__name__}); falling back to {FALLBACK_MODEL}")
        text, meta = call_model(FALLBACK_MODEL, prompt, FALLBACK_TIMEOUT, attempted)
        meta["errors"].insert(0, f"{model}: {type(exc).__name__}")
        return text, meta

    usage = resp.get("usage") or {}
    try:
        cost = litellm.completion_cost(completion_response=resp)
    except Exception:  # noqa: BLE001 — unknown/local models have no price entry
        cost = 0.0
    meta = {
        "model": model,
        "prompt_tokens": usage.get("prompt_tokens", 0),
        "completion_tokens": usage.get("completion_tokens", 0),
        "cost_usd": cost or 0.0,
        "fell_back": len(attempted) > 1,
        "errors": [],
    }
    return resp["choices"][0]["message"]["content"].strip(), meta


def route(task: str, prompt: str) -> str:
    """Task-aware routing: easy -> EASY_MODEL, hard -> HARD_MODEL."""
    if task not in ROUTES:
        raise ValueError(f"unknown task {task!r}; expected one of {sorted(ROUTES)}")
    rule = ROUTES[task]
    started = time.perf_counter()
    out, meta = call_model(rule["model"], prompt, rule["timeout"])
    latency = time.perf_counter() - started
    CALL_LOG.append(CallRecord(task=task, latency_s=latency, **meta))
    print(f"[{task}] model={meta['model']} latency={latency:.2f}s fell_back={meta['fell_back']}")
    return out


# --- The two tasks -----------------------------------------------------------------
def classify_sentiment(review: str) -> str:  # EASY
    return route("easy", f"Reply with one word (positive/negative/neutral): {review}")


def explain_bug(code: str) -> str:  # HARD
    return route("hard", f"Explain the bug in this code and suggest a fix:\n{code}")


if __name__ == "__main__":
    print(classify_sentiment("This product totally changed my morning routine!"))
    print(explain_bug("def avg(xs): return sum(xs) / len(xs)  # crashes on []"))
