"""FinPriv Read-Only MCP Server.

Connects Claude Desktop or any MCP client strictly to the anonymized
`/api/v1/readonly/*` REST endpoints using `READONLY_API_KEY`.
Zero database access, zero write operations, zero PII.
"""

import os
from typing import Any

import httpx
from mcp.server.fastmcp import FastMCP

FINPRIV_API_URL = os.getenv("FINPRIV_API_URL", "http://localhost:8000").rstrip("/")
READONLY_API_KEY = os.getenv("READONLY_API_KEY", "")

mcp = FastMCP("finpriv-readonly")


async def _get_readonly(path: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
    if not READONLY_API_KEY:
        raise RuntimeError("READONLY_API_KEY não configurada no ambiente do servidor MCP.")
    headers = {"X-Readonly-Api-Key": READONLY_API_KEY}
    async with httpx.AsyncClient(timeout=20.0) as client:
        resp = await client.get(f"{FINPRIV_API_URL}{path}", headers=headers, params=params)
        resp.raise_for_status()
        return resp.json()


@mcp.tool()
async def get_monthly_summary(month: str | None = None) -> dict[str, Any]:
    """Retorna o resumo financeiro mensal anonimizado (receitas, despesas, taxa de poupança, dívidas e reserva)."""
    params = {"month": month} if month else None
    return await _get_readonly("/api/v1/readonly/summary", params=params)


@mcp.tool()
async def list_clean_transactions(
    month: str | None = None,
    category: str | None = None,
    limit: int = 100,
) -> dict[str, Any]:
    """Lista transações da Cópia Limpa (sem nomes reais, CPFs, contas ou bancos)."""
    params: dict[str, Any] = {"limit": min(max(limit, 1), 500)}
    if month:
        params["month"] = month
    if category:
        params["category"] = category
    return await _get_readonly("/api/v1/readonly/transactions", params=params)


@mcp.tool()
async def get_budgets(month: str | None = None) -> dict[str, Any]:
    """Retorna o comparativo Orçado vs. Realizado por categoria para o mês informado (YYYY-MM)."""
    params = {"month": month} if month else None
    return await _get_readonly("/api/v1/readonly/budgets", params=params)


@mcp.tool()
async def get_goals() -> dict[str, Any]:
    """Retorna metas financeiras e status da Reserva de Emergência (em meses de custo de vida)."""
    return await _get_readonly("/api/v1/readonly/goals")


@mcp.tool()
async def get_debts() -> dict[str, Any]:
    """Retorna dívidas e parcelamentos anonimizados (Credor_1, saldo devedor, parcela e juros)."""
    return await _get_readonly("/api/v1/readonly/debts")


@mcp.tool()
async def get_investments(month: str | None = None) -> dict[str, Any]:
    """Retorna a carteira de investimentos e rendimentos anonimizados (Corretora_A, classe, saldo e lucro)."""
    params = {"month": month} if month else None
    return await _get_readonly("/api/v1/readonly/investments", params=params)


@mcp.tool()
async def get_financial_memories() -> dict[str, Any]:
    """Retorna as preferências e metas de longo prazo (sem PII) salvas na memória da IA."""
    return await _get_readonly("/api/v1/readonly/memory")


if __name__ == "__main__":
    mcp.run(transport="stdio")
