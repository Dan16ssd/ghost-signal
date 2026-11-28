"""The AI is a Vultr model: request shape, secrets, budget and fallbacks. No test touches the network."""
import logging

import httpx
import pytest

from ghost_signal import answer, store
from ghost_signal.config import Settings
from tests.test_answer_and_app import _FakeAI, fake_ai, offline  # noqa: F401

KEY = "vk-test-secret-0123456789"


def _live(**kw) -> Settings:
    return Settings(use_llm=True, vultr_api_key=KEY, vultr_model="test-model", **kw)


def test_request_goes_to_vultr_with_bearer_key_and_model(monkeypatch):
    seen = {}

    def post(url, headers=None, json=None, timeout=None, **kw):
        from types import SimpleNamespace as NS
        seen.update(url=url, headers=headers, body=json, timeout=timeout)
        return NS(raise_for_status=lambda: None, json=lambda: {"choices": [{"message": {"content": " hi \n"}}]})

    monkeypatch.setattr(answer, "settings", _live())
    monkeypatch.setattr(httpx, "post", post)
    assert answer._ai("be brief", "hello") == "hi"
    assert seen["url"] == "https://api.vultrinference.com/v1/chat/completions"
    assert seen["headers"] == {"Authorization": f"Bearer {KEY}"}
    assert seen["body"]["model"] == "test-model"
    assert seen["body"]["messages"] == [{"role": "system", "content": "be brief"}, {"role": "user", "content": "hello"}]
    assert seen["timeout"] <= 30


def test_token_limit_leaves_room_for_thinking(monkeypatch):
    sent = []
    fake = lambda url, headers=None, json=None, timeout=None, **kw: (  # noqa: E731
        sent.append(json["max_tokens"]) or type("R", (), {
            "raise_for_status": lambda s: None, "json": lambda s: {"choices": [{"message": {"content": "ok"}}]}})())
    monkeypatch.setattr(answer, "settings", _live())
    monkeypatch.setattr(httpx, "post", fake)
    answer._ai("s", "u", max_tokens=300)
    answer._ai("s", "u", max_tokens=4000)
    assert sent == [3000, 4000]


def test_answer_prompt_asks_for_the_question_language_not_laos():
    prompt = answer.SYSTEM_PROMPT.format(limit=300)
    assert "language of the question" in prompt and "rural Laos" not in prompt


def test_empty_reply_is_a_failure(monkeypatch):
    monkeypatch.setattr(answer, "settings", _live())
    fake_ai(monkeypatch, type("Empty", (_FakeAI,), {"reply": "  "}))
    with pytest.raises(RuntimeError):
        answer._ai("s", "u")


def test_http_error_is_a_failure(monkeypatch):
    from types import SimpleNamespace as NS

    def boom():
        raise httpx.HTTPStatusError("401", request=None, response=None)

    monkeypatch.setattr(answer, "settings", _live())
    monkeypatch.setattr(httpx, "post", lambda *a, **kw: NS(raise_for_status=boom))
    with pytest.raises(httpx.HTTPStatusError):
        answer._ai("s", "u")


def test_failed_ai_falls_back_to_the_plain_extract(monkeypatch):
    def down(*a, **kw):
        raise httpx.ConnectTimeout("slow")

    monkeypatch.setattr(answer, "settings", _live())
    monkeypatch.setattr(httpx, "post", down)
    r = answer.handle("dengue")
    assert r.kind == "answer" and r.text.startswith("Dengue fever is a mosquito-borne")


def test_every_ai_call_counts_against_the_daily_budget(monkeypatch):
    monkeypatch.setattr(answer, "settings", _live(max_ai_calls_per_day=2))
    fake_ai(monkeypatch)
    answer._ai("s", "u")
    answer._ai("s", "u")
    with pytest.raises(answer.BudgetSpent):
        answer._ai("s", "u")
    assert store.used_today("ai") == 2


def test_key_is_never_logged(monkeypatch, caplog):
    def down(*a, **kw):
        raise httpx.ConnectTimeout("slow")

    monkeypatch.setattr(answer, "settings", _live())
    monkeypatch.setattr(httpx, "post", down)
    with caplog.at_level(logging.DEBUG):
        answer.handle("dengue")
    assert KEY not in caplog.text


def test_no_anthropic_left_in_code_or_dependencies():
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent
    files = [*root.joinpath("ghost_signal").glob("*.py"), root / "requirements.txt", root / ".env.example", root / "render.yaml"]
    for f in files:
        text = f.read_text(encoding="utf-8").lower()
        assert "anthropic" not in text and "claude" not in text, f.name
