import json

from fastapi.testclient import TestClient

from app.privacy.sanitizer import normalize_text

READONLY_HEADERS = {"X-Readonly-Api-Key": "test-readonly-key-123"}


def test_readonly_rejects_missing_or_invalid_key(client: TestClient):
    assert client.get("/api/v1/readonly/summary").status_code == 401
    assert client.get("/api/v1/readonly/summary", headers={"X-Readonly-Api-Key": "wrong-key"}).status_code == 403


def test_readonly_rejects_write_methods(client: TestClient):
    assert client.post("/api/v1/readonly/transactions", headers=READONLY_HEADERS, json={}).status_code == 405
    assert client.delete("/api/v1/readonly/debts", headers=READONLY_HEADERS).status_code == 405


def test_readonly_endpoints_return_clean_copy_without_pii(client: TestClient):
    endpoints = [
        "/api/v1/readonly/health",
        "/api/v1/readonly/summary",
        "/api/v1/readonly/transactions?limit=200",
        "/api/v1/readonly/budgets",
        "/api/v1/readonly/goals",
        "/api/v1/readonly/debts",
        "/api/v1/readonly/memory",
    ]
    forbidden = [
        "joao", "silva", "maria", "oliveira", "pedro", "beatriz",
        "123.456.789-01", "nubank", "itau", "4829103-7", "lucas.mendes@email.com",
    ]

    for url in endpoints:
        resp = client.get(url, headers=READONLY_HEADERS)
        assert resp.status_code == 200, f"{url} returned {resp.status_code}: {resp.text}"
        blob = normalize_text(json.dumps(resp.json(), ensure_ascii=False))
        for secret in forbidden:
            assert secret not in blob, f"PII '{secret}' leaked on {url}"
