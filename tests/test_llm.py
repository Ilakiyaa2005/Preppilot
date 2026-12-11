"""Tests for Gemini LLM client cache, retries, and offline mock fallback."""

from prep.coach.llm import LLMClient
from prep.tools.question_bank import default_question_bank


class _FailingInteractions:
    def __init__(self, exc: Exception) -> None:
        self.exc = exc
        self.calls = 0

    def create(self, **kwargs):
        self.calls += 1
        raise self.exc


class _FakeClient:
    def __init__(self, exc: Exception) -> None:
        self.interactions = _FailingInteractions(exc)


class _SucceedingInteractions:
    def __init__(self, payload: str) -> None:
        self.payload = payload
        self.calls = 0

    def create(self, **kwargs):
        self.calls += 1
        text = self.payload

        class Resp:
            output_text = text

        return Resp()


class _FakeLiveClient:
    def __init__(self, payload: str) -> None:
        self.interactions = _SucceedingInteractions(payload)


def test_llm_rate_limit_429_falls_back_to_mock_without_crashing():
    fake = _FakeClient(RuntimeError("429 RESOURCE_EXHAUSTED"))
    llm = LLMClient(api_key="dummy-key", mock_mode=False, max_retries=1, backoff_base=0.0, client_override=fake)
    q = default_question_bank.get_by_id("q09")
    res = llm.evaluate_answer(q, "Arrays have contiguous memory.", {"answer_length": "short", "difficulty": 2, "explanation_style": "example-first", "pace": "normal"})
    assert fake.interactions.calls == 2
    assert res["offline_mode"] is True
    assert res["mode"] == "mock"
    assert "429" in (res["fallback_reason"] or "")


def test_llm_cache_reuses_identical_question_and_profile():
    payload = '{"clarity": 4, "structure": 4, "relevance": 4, "confidence": 4, "tip": "Keep it crisp.", "coach_reply": "Great answer!"}'
    fake = _FakeLiveClient(payload)
    llm = LLMClient(api_key="dummy-key", mock_mode=False, max_retries=0, client_override=fake)
    q = default_question_bank.get_by_id("q09")
    prof = {"answer_length": "short", "difficulty": 2, "explanation_style": "example-first", "pace": "normal"}

    res1 = llm.evaluate_answer(q, "Arrays use O(1) indexing.", prof)
    res2 = llm.evaluate_answer(q, "Arrays use O(1) indexing.", prof)
    assert res1["mode"] == "live"
    assert res1["cached"] is False
    assert res2["cached"] is True
    assert fake.interactions.calls == 1
