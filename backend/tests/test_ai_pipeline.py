import json

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.pipeline import FinancialAIPipeline
from app.ai.providers import AIClient, RoleCallResult
from app.models.ai import AiMemory
from app.privacy.sanitizer import normalize_text


class RecordingAIClient(AIClient):
    """Captures exact prompts sent to all 3 LLM roles to prove zero PII leaves the server."""

    def __init__(self) -> None:
        self.calls: list[dict] = []

    async def complete(
        self,
        role: str,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.2,
    ) -> RoleCallResult:
        self.calls.append(
            {
                "role": role,
                "system_prompt": system_prompt,
                "user_prompt": user_prompt,
            }
        )
        if role == "investigator":
            return RoleCallResult(
                text="Diagnóstico: Alimentação acima do orçamento no mês atual.",
                provider_used="recording-mock",
                model_used="mock-investigator",
            )
        if role == "writer":
            return RoleCallResult(
                text="Você estourou Alimentação este mês. Reduza delivery nas próximas semanas.",
                provider_used="recording-mock",
                model_used="mock-writer",
            )
        return RoleCallResult(
            text=json.dumps(
                [
                    {
                        "action": "upsert",
                        "fact_key": "teto_alimentacao_teste",
                        "content": "Meta de gastar até R$ 800 em alimentação para João Carlos da Silva.",
                        "category": "budget_rule",
                    }
                ],
                ensure_ascii=False,
            ),
            provider_used="recording-mock",
            model_used="mock-memory",
        )


@pytest.mark.asyncio
async def test_three_role_pipeline_sends_zero_pii_and_scrubs_memory(db_session: Session):
    recorder = RecordingAIClient()
    pipeline = FinancialAIPipeline(client=recorder)

    result = await pipeline.run_chat(
        db=db_session,
        user_id=1,
        message="Onde gastei demais este mês? Fiz Pix para João Carlos da Silva CPF 123.456.789-01 pelo Nubank.",
    )

    assert result["clean_copy_verified"] is True
    assert [c["role"] for c in recorder.calls] == ["investigator", "writer", "memory"]

    forbidden = [
        "joao",
        "carlos",
        "silva",
        "maria",
        "oliveira",
        "123.456.789-01",
        "nubank",
        "itau",
        "4829103-7",
        "4532 8811 2299 4401",
        "lucas.mendes@email.com",
    ]
    for call in recorder.calls:
        blob = normalize_text(call["system_prompt"] + "\n" + call["user_prompt"])
        for secret in forbidden:
            assert secret not in blob, f"PII '{secret}' leaked to role '{call['role']}'"

    # Verify extracted memory was re-sanitized before saving to SQLite
    saved = db_session.scalars(
        select(AiMemory).where(AiMemory.fact_key == "teto_alimentacao_teste")
    ).first()
    assert saved is not None
    norm_mem = normalize_text(saved.content)
    assert "joao" not in norm_mem
    assert "silva" not in norm_mem
    assert "800" in norm_mem


def test_ai_status_endpoint_defaults_to_gemini_and_hides_keys(auth_client):
    resp = auth_client.get("/api/v1/ai/status")
    assert resp.status_code == 200
    data = resp.json()
    assert data["clean_copy_mode"] is True
    assert set(data["roles"].keys()) == {"investigator", "writer", "memory"}
    assert "gemini_api_key" not in json.dumps(data).lower()


@pytest.mark.asyncio
async def test_gemini_uses_header_key_and_retries_on_503(monkeypatch):
    import httpx

    calls: list[dict] = []

    class FakeResp:
        def __init__(self, status_code: int, body: dict):
            self.status_code = status_code
            self._body = body

        def raise_for_status(self):
            if self.status_code >= 400:
                req = httpx.Request("POST", "https://generativelanguage.googleapis.com/v1beta/models/test")
                raise httpx.HTTPStatusError(
                    f"HTTP {self.status_code}",
                    request=req,
                    response=httpx.Response(self.status_code, request=req),
                )

        def json(self):
            return self._body

    async def fake_post(self, url, headers=None, params=None, json=None, **kwargs):
        calls.append({"url": url, "headers": headers, "params": params})
        if len(calls) == 1:
            return FakeResp(503, {})
        return FakeResp(
            200,
            {"candidates": [{"content": {"parts": [{"text": "Resposta OK"}]}}]},
        )

    monkeypatch.setattr(httpx.AsyncClient, "post", fake_post)

    client = AIClient()
    text = await client._call_gemini("my-secret-key", "gemini-flash-latest", "sys", "usr", 0.2)
    assert text == "Resposta OK"
    assert len(calls) == 2
    assert calls[0]["params"] is None  # NEVER in URL query string
    assert calls[0]["headers"]["x-goog-api-key"] == "my-secret-key"
