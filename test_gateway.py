"""Routing and fallback tests. LiteLLM is stubbed, so no model needs to be running."""
import pytest

import gateway_app as g


def fake_response(text="ok"):
    return {
        "choices": [{"message": {"content": text}}],
        "usage": {"prompt_tokens": 5, "completion_tokens": 1},
    }


@pytest.fixture(autouse=True)
def clear_log():
    g.CALL_LOG.clear()


def test_easy_and_hard_tasks_use_different_models(monkeypatch):
    seen = []
    monkeypatch.setattr(
        g.litellm, "completion", lambda model, **kw: seen.append(model) or fake_response()
    )
    g.classify_sentiment("great")
    g.explain_bug("x = 1/0")
    assert seen == [g.EASY_MODEL, g.HARD_MODEL]
    assert g.EASY_MODEL != g.HARD_MODEL


def test_primary_error_falls_back_once(monkeypatch):
    seen = []

    def completion(model, **kw):
        seen.append(model)
        if model == g.HARD_MODEL:
            raise TimeoutError("primary timed out")
        return fake_response("fallback answer")

    monkeypatch.setattr(g.litellm, "completion", completion)
    assert g.explain_bug("x = 1/0") == "fallback answer"
    assert seen == [g.HARD_MODEL, g.FALLBACK_MODEL]
    rec = g.CALL_LOG[-1]
    assert rec.fell_back and rec.model == g.FALLBACK_MODEL
    assert rec.errors == [f"{g.HARD_MODEL}: TimeoutError"]


def test_fallback_failure_does_not_loop(monkeypatch):
    seen = []

    def completion(model, **kw):
        seen.append(model)
        raise ConnectionError("down")

    monkeypatch.setattr(g.litellm, "completion", completion)
    with pytest.raises(RuntimeError, match="all models failed"):
        g.classify_sentiment("great")
    assert seen == [g.EASY_MODEL, g.FALLBACK_MODEL]  # exactly one fallback attempt


def test_unknown_task_is_rejected():
    with pytest.raises(ValueError):
        g.route("medium", "hi")
