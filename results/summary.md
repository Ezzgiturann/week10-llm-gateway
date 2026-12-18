Generated 2026-12-18 13:34 by measure.py

| Route | Model | n | p50 latency (s) | mean latency (s) | max (s) | mean tokens in/out | actual $/req | hosted-proxy $/req | correct |
|---|---|---|---|---|---|---|---|---|---|
| easy -> cheap (routed) | `ollama/llama3.2:1b` (≈gpt-4o-mini) | 10 | 0.06 | 0.11 | 0.52 | 49/2 | $0.0000 | $0.000009 | 7/10 |
| hard -> strong (routed) | `ollama/llama3.1:8b` (≈gpt-4o) | 10 | 22.16 | 21.92 | 29.38 | 40/285 | $0.0000 | $0.002954 | — |
| easy -> strong (baseline) | `ollama/llama3.1:8b` (≈gpt-4o) | 10 | 0.29 | 0.31 | 0.45 | 34/2 | $0.0000 | $0.000108 | 9/10 |
| hard -> cheap (baseline) | `ollama/llama3.2:1b` (≈gpt-4o-mini) | 10 | 4.43 | 4.74 | 6.94 | 55/248 | $0.0000 | $0.000157 | — |
