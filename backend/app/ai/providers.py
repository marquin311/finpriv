import asyncio
import json
import logging
import re
from dataclasses import dataclass

import httpx

from app.config import settings

logger = logging.getLogger("finpriv.ai")
TRANSIENT_STATUSES = {429, 500, 502, 503, 504}


@dataclass
class RoleCallResult:
    text: str
    provider_used: str
    model_used: str


class AIClient:
    """Provider-agnostic AI client supporting Google Gemini (default), Groq, OpenRouter, Anthropic, and Mock."""

    def _api_key_for(self, provider: str) -> str:
        return {
            "gemini": settings.gemini_api_key,
            "groq": settings.groq_api_key,
            "openrouter": settings.openrouter_api_key,
            "anthropic": settings.anthropic_api_key,
            "mock": "mock-key",
        }.get(provider, "")

    def role_status(self, role: str) -> dict:
        provider = settings.resolved_provider(role)
        model = settings.resolved_model(role)
        has_key = provider == "mock" or bool(self._api_key_for(provider))
        effective = provider if has_key else ("mock (fallback)" if settings.ai_mock_fallback else f"{provider} (sem chave)")
        return {
            "role": role,
            "provider": provider,
            "model": model,
            "key_configured": has_key,
            "effective_mode": effective,
        }

    async def complete(
        self,
        role: str,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.2,
    ) -> RoleCallResult:
        provider = settings.resolved_provider(role)
        model = settings.resolved_model(role)
        api_key = self._api_key_for(provider)

        if provider == "mock":
            return RoleCallResult(
                text=self._mock_response(role, user_prompt),
                provider_used="mock",
                model_used="local-deterministic",
            )

        if not api_key:
            if settings.ai_mock_fallback:
                return RoleCallResult(
                    text=self._mock_response(role, user_prompt),
                    provider_used=f"{provider}->mock(fallback)",
                    model_used="local-deterministic",
                )
            raise RuntimeError(f"Chave de API não configurada para o provedor '{provider}'.")

        try:
            if provider == "gemini":
                text, model_used = await self._call_gemini_with_fallback(
                    api_key, model, system_prompt, user_prompt, temperature
                )
                return RoleCallResult(text=text, provider_used=provider, model_used=model_used)
            elif provider == "groq":
                text = await self._call_openai_compat(
                    "https://api.groq.com/openai/v1/chat/completions",
                    api_key,
                    model,
                    system_prompt,
                    user_prompt,
                    temperature,
                )
            elif provider == "openrouter":
                text = await self._call_openai_compat(
                    "https://openrouter.ai/api/v1/chat/completions",
                    api_key,
                    model,
                    system_prompt,
                    user_prompt,
                    temperature,
                    extra_headers={"X-Title": settings.app_name},
                )
            elif provider == "anthropic":
                text = await self._call_anthropic(api_key, model, system_prompt, user_prompt, temperature)
            else:
                raise ValueError(f"Provedor de IA desconhecido: {provider}")
        except httpx.HTTPStatusError as exc:
            status_code = exc.response.status_code
            logger.warning("AI provider '%s' HTTP %s for role '%s'", provider, status_code, role)
            if status_code in TRANSIENT_STATUSES and settings.ai_mock_fallback:
                return RoleCallResult(
                    text=self._mock_response(role, user_prompt),
                    provider_used=f"{provider}({status_code})->mock(fallback)",
                    model_used="local-deterministic",
                )
            raise RuntimeError(
                f"Provedor de IA '{provider}' retornou HTTP {status_code}. Tente novamente em instantes."
            ) from None
        except httpx.HTTPError:
            logger.warning("AI provider '%s' transport error for role '%s'", provider, role)
            if settings.ai_mock_fallback:
                return RoleCallResult(
                    text=self._mock_response(role, user_prompt),
                    provider_used=f"{provider}(offline)->mock(fallback)",
                    model_used="local-deterministic",
                )
            raise RuntimeError(
                f"Falha de rede ao consultar provedor de IA '{provider}'."
            ) from None

        return RoleCallResult(text=text, provider_used=provider, model_used=model)

    async def _call_gemini_with_fallback(
        self,
        api_key: str,
        model: str,
        system_prompt: str,
        user_prompt: str,
        temperature: float,
    ) -> tuple[str, str]:
        try:
            text = await self._call_gemini(api_key, model, system_prompt, user_prompt, temperature)
            return text, model
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code in TRANSIENT_STATUSES and model != "gemini-flash-lite-latest":
                logger.info("Retrying Gemini with fallback model gemini-flash-lite-latest after HTTP %s", exc.response.status_code)
                text = await self._call_gemini(
                    api_key, "gemini-flash-lite-latest", system_prompt, user_prompt, temperature
                )
                return text, "gemini-flash-lite-latest"
            raise

    async def _call_gemini(
        self,
        api_key: str,
        model: str,
        system_prompt: str,
        user_prompt: str,
        temperature: float,
    ) -> str:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        headers = {
            "x-goog-api-key": api_key,
            "Content-Type": "application/json",
        }
        payload = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": {"temperature": temperature, "maxOutputTokens": 1200},
        }
        delays = (0.5,)
        last_exc: Exception | None = None
        async with httpx.AsyncClient(timeout=25.0) as client:
            for attempt in range(len(delays) + 1):
                try:
                    resp = await client.post(url, headers=headers, json=payload)
                    if resp.status_code in TRANSIENT_STATUSES and attempt < len(delays):
                        await asyncio.sleep(delays[attempt])
                        continue
                    resp.raise_for_status()
                    data = resp.json()
                    candidates = data.get("candidates") or []
                    if not candidates:
                        return ""
                    parts = candidates[0].get("content", {}).get("parts") or []
                    return "\n".join(p.get("text", "") for p in parts).strip()
                except httpx.TransportError as exc:
                    last_exc = exc
                    if attempt < len(delays):
                        await asyncio.sleep(delays[attempt])
                        continue
                    raise
        if last_exc:
            raise last_exc
        return ""

    async def _call_openai_compat(
        self,
        url: str,
        api_key: str,
        model: str,
        system_prompt: str,
        user_prompt: str,
        temperature: float,
        extra_headers: dict | None = None,
    ) -> str:
        headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
        if extra_headers:
            headers.update(extra_headers)
        payload = {
            "model": model,
            "temperature": temperature,
            "max_tokens": 1200,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        async with httpx.AsyncClient(timeout=60.0) as client:
            resp = await client.post(url, headers=headers, json=payload)
            resp.raise_for_status()
            data = resp.json()
        choices = data.get("choices") or []
        if not choices:
            return ""
        return (choices[0].get("message", {}).get("content") or "").strip()

    async def _call_anthropic(
        self,
        api_key: str,
        model: str,
        system_prompt: str,
        user_prompt: str,
        temperature: float,
    ) -> str:
        headers = {
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
            "Content-Type": "application/json",
        }
        payload = {
            "model": model,
            "max_tokens": 1200,
            "temperature": temperature,
            "system": system_prompt,
            "messages": [{"role": "user", "content": user_prompt}],
        }
        async with httpx.AsyncClient(timeout=60.0) as client:
            resp = await client.post("https://api.anthropic.com/v1/messages", headers=headers, json=payload)
            resp.raise_for_status()
            data = resp.json()
        content = data.get("content") or []
        return "\n".join(b.get("text", "") for b in content if b.get("type") == "text").strip()

    def _mock_response(self, role: str, user_prompt: str) -> str:
        """Deterministic local response over Clean Copy JSON when running offline/in tests."""
        if role == "investigator":
            snapshot = self._extract_snapshot_from_prompt(user_prompt)
            summary = snapshot.get("summary", {})
            budgets = snapshot.get("budgets", [])
            debts = snapshot.get("debts", [])
            goals = snapshot.get("goals", [])

            red_budgets = [b for b in budgets if b.get("status") == "red"]
            yellow_budgets = [b for b in budgets if b.get("status") == "yellow"]
            income = float(summary.get("total_income", 0))
            expense = float(summary.get("total_expense", 0))
            net = float(summary.get("net_balance", 0))
            savings_rate = float(summary.get("savings_rate_percent", 0))
            pending = int(summary.get("pending_review_count", 0))
            debt_total = float(summary.get("total_debt_balance", 0))
            debt_monthly = float(summary.get("total_monthly_debt_payment", 0))
            emergency_months = float(summary.get("emergency_fund_months_covered", 0))

            lines = [
                f"Mês analisado: {summary.get('month', 'atual')} (Cópia Limpa verificada).",
                f"Fluxo: Receitas R$ {income:,.2f} | Despesas R$ {expense:,.2f} | Saldo livre R$ {net:,.2f} (taxa de poupança: {savings_rate:.1f}%).",
            ]
            if red_budgets:
                items = ", ".join(f"{b['category_name']} ({b['usage_percent']:.0f}%: R$ {b['actual_amount']:,.2f}/R$ {b['planned_amount']:,.2f})" for b in red_budgets)
                lines.append(f"Orçamentos estourados: {items}.")
            if yellow_budgets:
                items = ", ".join(f"{b['category_name']} ({b['usage_percent']:.0f}%)" for b in yellow_budgets)
                lines.append(f"Orçamentos em alerta (>=80%): {items}.")
            if debts:
                top_rate = max(debts, key=lambda d: d.get("interest_rate_monthly", 0))
                lines.append(
                    f"Dívidas: Saldo devedor total R$ {debt_total:,.2f} (parcela mensal R$ {debt_monthly:,.2f}). "
                    f"Maior taxa: {top_rate.get('alias')} ({top_rate.get('interest_rate_monthly', 0)*100:.2f}% a.m., saldo R$ {top_rate.get('remaining_balance', 0):,.2f})."
                )
            if goals:
                lines.append(f"Reserva de emergência cobre {emergency_months:.1f} meses de custo de vida médio.")
            inv_total = float(summary.get("total_investments", 0))
            net_worth = float(summary.get("net_worth", 0))
            monthly_yields = float(summary.get("monthly_yields", 0))
            if inv_total > 0 or net_worth != 0:
                lines.append(
                    f"Patrimônio líquido: R$ {net_worth:,.2f} | Investimentos: R$ {inv_total:,.2f} | Rendimentos no mês: R$ {monthly_yields:,.2f}."
                )
            if pending > 0:
                lines.append(f"Pendências: {pending} lançamento(s) aguardando revisão manual de categoria.")
            return "\n".join(lines)

        if role == "writer":
            diag_match = re.search(r"DIAGNOSTICO_INVESTIGADOR:\s*(.+)", user_prompt, flags=re.DOTALL)
            diag = diag_match.group(1).strip() if diag_match else user_prompt.strip()
            return (
                "**Análise rápida (Modo Cópia Limpa — sem PII)**\n\n"
                + "\n".join(f"- {line.strip()}" for line in diag.splitlines() if line.strip())
                + "\n\n**Próximos passos sugeridos:**\n"
                "1. Revise as categorias acima de 100% no **Plano** e ajuste os gastos variáveis do restante do mês.\n"
                "2. Priorize amortizar a dívida com maior taxa de juros mensal antes de ampliar gastos discricionários.\n"
                "3. Categorize os lançamentos pendentes na aba **Lançamentos** para manter suas projeções exatas."
            )

        if role == "memory":
            lower = user_prompt.lower()
            extracted = []
            m_budget = re.search(r"(?:gastar|limite|meta|teto)\s+(?:de\s+|at[eé]\s+)?r\$\s*([\d.,]+)\s+(?:em|com)\s+([a-zà-ÿ ]{3,30})", lower)
            if m_budget:
                val, cat = m_budget.group(1), m_budget.group(2).strip(" .,!?")
                key = f"teto_{re.sub(r'[^a-z0-9]+', '_', cat).strip('_')[:30]}"
                extracted.append(
                    {
                        "action": "upsert",
                        "fact_key": key,
                        "content": f"Meta de manter gastos em {cat} até R$ {val} por mês.",
                        "category": "budget_rule",
                    }
                )
            elif "prioriz" in lower and ("divida" in lower or "dívida" in lower or "quitar" in lower):
                extracted.append(
                    {
                        "action": "upsert",
                        "fact_key": "prioridade_quitacao_divida",
                        "content": "Prioriza quitar dívidas ativas antes de acelerar outros investimentos.",
                        "category": "debt_strategy",
                    }
                )
            return json.dumps(extracted, ensure_ascii=False)

        return ""

    @staticmethod
    def _extract_snapshot_from_prompt(prompt: str) -> dict:
        m = re.search(r"COPIA_LIMPA_JSON:\s*(\{.*\})", prompt, flags=re.DOTALL)
        if not m:
            return {}
        try:
            return json.loads(m.group(1))
        except Exception:
            return {}
