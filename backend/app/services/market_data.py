import logging
import re
import time
from datetime import date, timedelta
from decimal import Decimal

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.investments import Investment, InvestmentSnapshot

logger = logging.getLogger("finpriv.market_data")

CACHE_TTL_SECONDS = 6 * 60 * 60  # 6 hours

DEFAULT_MACRO_RATES: dict = {
    "selic_annual": 14.25,
    "cdi_annual": 14.15,
    "ipca_12m": 4.85,
    "source": "fallback",
}

TAX_EXEMPT_SUBTYPES = frozenset({"LCI", "LCA", "CRI", "CRA"})

_BCB_CACHE: tuple[float, dict] | None = None
_OPPS_CACHE: dict[str, tuple[float, list[dict]]] = {}


def _parse_br_float(raw: str | float | int | None) -> float | None:
    if raw is None:
        return None
    try:
        return float(str(raw).replace(",", ".").strip())
    except (ValueError, TypeError):
        return None


async def fetch_bcb_macro_rates() -> dict:
    """Fetch official Selic (432), CDI annualized (4389), and IPCA 12m (433) from BCB SGS."""
    global _BCB_CACHE
    now = time.monotonic()
    if _BCB_CACHE and (now - _BCB_CACHE[0]) < CACHE_TTL_SECONDS:
        return dict(_BCB_CACHE[1])

    rates = dict(DEFAULT_MACRO_RATES)
    got_any = False

    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            # Selic Meta (% a.a.)
            try:
                r = await client.get(
                    "https://api.bcb.gov.br/dados/serie/bcdata.sgs.432/dados/ultimos/1?formato=json"
                )
                if r.status_code == 200:
                    data = r.json()
                    if isinstance(data, list) and data:
                        val = _parse_br_float(data[-1].get("valor"))
                        if val is not None and val > 0:
                            rates["selic_annual"] = round(val, 2)
                            got_any = True
            except Exception as exc:
                logger.debug("BCB Selic fetch failed: %s", exc)

            # CDI anualizado (% a.a., base 252 d.u.)
            try:
                r = await client.get(
                    "https://api.bcb.gov.br/dados/serie/bcdata.sgs.4389/dados/ultimos/1?formato=json"
                )
                if r.status_code == 200:
                    data = r.json()
                    if isinstance(data, list) and data:
                        val = _parse_br_float(data[-1].get("valor"))
                        if val is not None and val > 0:
                            rates["cdi_annual"] = round(val, 2)
                            got_any = True
            except Exception as exc:
                logger.debug("BCB CDI fetch failed: %s", exc)

            # IPCA mensal (last 12 months compounded)
            try:
                r = await client.get(
                    "https://api.bcb.gov.br/dados/serie/bcdata.sgs.433/dados/ultimos/12?formato=json"
                )
                if r.status_code == 200:
                    data = r.json()
                    if isinstance(data, list) and len(data) >= 6:
                        factor = 1.0
                        for entry in data:
                            v = _parse_br_float(entry.get("valor"))
                            if v is not None:
                                factor *= 1.0 + (v / 100.0)
                        rates["ipca_12m"] = round((factor - 1.0) * 100.0, 2)
                        got_any = True
            except Exception as exc:
                logger.debug("BCB IPCA fetch failed: %s", exc)
    except Exception as exc:
        logger.debug("BCB HTTP client error: %s", exc)

    if got_any:
        rates["source"] = "bcb"
        _BCB_CACHE = (now, dict(rates))
    return rates


def get_cached_bcb_rates() -> dict:
    """Sync-safe getter returning cached BCB rates or safe fallback defaults."""
    if _BCB_CACHE:
        return dict(_BCB_CACHE[1])
    return dict(DEFAULT_MACRO_RATES)


def _effective_annual_rate(inv: Investment, cdi: float, selic: float, ipca: float) -> float:
    rt = (inv.rate_type or "").upper().strip()
    ar = float(inv.annual_rate) if inv.annual_rate is not None else None
    cls = (inv.asset_class or "").lower()

    if rt == "CDI":
        if ar is not None and ar > 0:
            if ar > 25:
                return (ar / 100.0) * (cdi / 100.0)
            return (cdi + ar) / 100.0
        return cdi / 100.0
    if rt == "SELIC":
        if ar is not None and ar > 0:
            if ar > 25:
                return (ar / 100.0) * (selic / 100.0)
            return (selic + ar) / 100.0
        return selic / 100.0
    if rt == "IPCA":
        spread = ar if ar is not None else 6.0
        return (1.0 + ipca / 100.0) * (1.0 + spread / 100.0) - 1.0
    if rt in {"PRE", "ANNUAL"}:
        return (ar if ar is not None else 10.0) / 100.0

    # Fallback by asset class when rate_type is missing
    if cls == "fixed_income":
        return cdi / 100.0
    if cls == "real_estate":
        return 0.095
    if cls in {"equity", "etf"}:
        return 0.10
    if cls == "mutual_fund":
        return (cdi / 100.0) * 0.95
    if cls == "pension":
        return (cdi / 100.0) * 0.90
    return 0.0


def estimate_portfolio_yields(
    investments: list[Investment],
    rates: dict | None = None,
) -> dict:
    """Estimate daily (1 b.d.), weekly (5 b.d.), monthly (21 b.d.), and annual (252 b.d.) returns."""
    eff_rates = rates or get_cached_bcb_rates()
    cdi = float(eff_rates.get("cdi_annual", DEFAULT_MACRO_RATES["cdi_annual"]))
    selic = float(eff_rates.get("selic_annual", DEFAULT_MACRO_RATES["selic_annual"]))
    ipca = float(eff_rates.get("ipca_12m", DEFAULT_MACRO_RATES["ipca_12m"]))

    active_balance = 0.0
    daily_gross = 0.0
    weekly_gross = 0.0
    monthly_gross = 0.0
    monthly_net_est = 0.0
    annual_gross = 0.0
    weighted_rate_num = 0.0

    for inv in investments:
        if not inv.is_active:
            continue
        bal = float(inv.current_balance or 0)
        if bal <= 0:
            continue
        r = _effective_annual_rate(inv, cdi, selic, ipca)
        r = max(0.0, r)
        daily_r = (1.0 + r) ** (1.0 / 252.0) - 1.0
        weekly_r = (1.0 + daily_r) ** 5 - 1.0
        monthly_r = (1.0 + daily_r) ** 21 - 1.0

        m_gross = bal * monthly_r
        cls = (inv.asset_class or "").lower()
        sub = (inv.subtype or "").upper().strip()
        if cls == "fixed_income":
            ir = 0.0 if sub in TAX_EXEMPT_SUBTYPES else 0.175
        elif cls == "real_estate":
            ir = 0.0
        elif cls in {"mutual_fund", "pension"}:
            ir = 0.15
        else:
            ir = 0.15

        active_balance += bal
        daily_gross += bal * daily_r
        weekly_gross += bal * weekly_r
        monthly_gross += m_gross
        monthly_net_est += m_gross * (1.0 - ir)
        annual_gross += bal * r
        weighted_rate_num += bal * (r * 100.0)

    weighted_annual_rate_pct = round(weighted_rate_num / active_balance, 2) if active_balance > 0 else 0.0
    return {
        "daily_gross": round(daily_gross, 2),
        "weekly_gross": round(weekly_gross, 2),
        "monthly_gross": round(monthly_gross, 2),
        "monthly_net_est": round(monthly_net_est, 2),
        "annual_gross": round(annual_gross, 2),
        "weighted_annual_rate_pct": weighted_annual_rate_pct,
        "active_balance": round(active_balance, 2),
        "rates": {
            "selic_annual": cdi if selic <= 0 else selic,
            "cdi_annual": cdi,
            "ipca_12m": ipca,
            "source": eff_rates.get("source", "fallback"),
        },
    }


def record_investment_snapshot(
    db: Session,
    user_id: int,
    snapshot_date: date | None = None,
) -> InvestmentSnapshot:
    """Aggregate active investments and upsert today's portfolio snapshot for historical tracking."""
    target_date = snapshot_date or date.today()
    rows = list(
        db.scalars(
            select(Investment).where(
                Investment.user_id == user_id,
                Investment.is_active.is_(True),
            )
        ).all()
    )
    total_bal = sum((r.current_balance or Decimal("0.00") for r in rows), Decimal("0.00")).quantize(Decimal("0.01"))
    total_inv = sum((r.amount_invested or Decimal("0.00") for r in rows), Decimal("0.00")).quantize(Decimal("0.01"))
    total_prof = sum((r.profit_amount or Decimal("0.00") for r in rows), Decimal("0.00")).quantize(Decimal("0.01"))
    liquid_bal = sum(
        (r.current_balance or Decimal("0.00") for r in rows if r.is_liquid),
        Decimal("0.00"),
    ).quantize(Decimal("0.01"))

    existing = db.scalars(
        select(InvestmentSnapshot).where(
            InvestmentSnapshot.user_id == user_id,
            InvestmentSnapshot.date == target_date,
        )
    ).first()
    if existing:
        existing.total_balance = total_bal
        existing.total_invested = total_inv
        existing.total_profit = total_prof
        existing.liquid_balance = liquid_bal
        snap = existing
    else:
        snap = InvestmentSnapshot(
            user_id=user_id,
            date=target_date,
            total_balance=total_bal,
            total_invested=total_inv,
            total_profit=total_prof,
            liquid_balance=liquid_bal,
        )
        db.add(snap)

    db.commit()
    db.refresh(snap)
    return snap


_CURATED_B3_CATALOG: dict[str, dict] = {
    # FIIs (7)
    "HGLG11": {
        "name": "CSHG Logística FII",
        "asset_class": "real_estate",
        "asset_class_label": "FIIs",
        "segment": "Logística (Tijolo)",
        "yield_label": "Renda mensal isenta IR",
        "fit_profiles": ["conservador", "moderado", "arrojado"],
        "rationale": "FII de logística consolidado para diversificar fora da Renda Fixa com renda mensal.",
    },
    "MXRF11": {
        "name": "Maxi Renda FII",
        "asset_class": "real_estate",
        "asset_class_label": "FIIs",
        "segment": "Papel (CRI · Base R$ 10)",
        "yield_label": "Renda mensal isenta IR",
        "fit_profiles": ["conservador", "moderado", "arrojado"],
        "rationale": "FII de papel líquido e acessível (cota base R$ 10) para iniciar exposição a FIIs.",
    },
    "XPLG11": {
        "name": "XP Log FII",
        "asset_class": "real_estate",
        "asset_class_label": "FIIs",
        "segment": "Logística (Tijolo)",
        "yield_label": "Renda mensal isenta IR",
        "fit_profiles": ["moderado", "arrojado"],
        "rationale": "Galpões logísticos com contratos atípicos e boa liquidez na B3.",
    },
    "BTLG11": {
        "name": "BTG Pactual Logística FII",
        "asset_class": "real_estate",
        "asset_class_label": "FIIs",
        "segment": "Logística (Tijolo)",
        "yield_label": "Renda mensal isenta IR",
        "fit_profiles": ["moderado", "arrojado"],
        "rationale": "Portfólio logístico bem localizado próximo a grandes centros consumidores.",
    },
    "VISC11": {
        "name": "Vinci Shopping Centers FII",
        "asset_class": "real_estate",
        "asset_class_label": "FIIs",
        "segment": "Shoppings (Tijolo)",
        "yield_label": "Renda mensal isenta IR",
        "fit_profiles": ["moderado", "arrojado"],
        "rationale": "Exposição diversificada a shopping centers em diferentes regiões do Brasil.",
    },
    "KNCR11": {
        "name": "Kinea Rendimentos FII",
        "asset_class": "real_estate",
        "asset_class_label": "FIIs",
        "segment": "Papel (CDI · High Grade)",
        "yield_label": "Renda mensal isenta IR",
        "fit_profiles": ["conservador", "moderado"],
        "rationale": "FII de recebíveis indexados ao CDI com foco em baixo risco de crédito.",
    },
    "KNRI11": {
        "name": "Kinea Renda Imobiliária",
        "asset_class": "real_estate",
        "asset_class_label": "FIIs",
        "segment": "Híbrido (Lajes & Logística)",
        "yield_label": "Renda mensal isenta IR",
        "fit_profiles": ["conservador", "moderado"],
        "rationale": "Combina galpões logísticos e lajes corporativas de alto padrão em um único FII.",
    },
    # ETFs (6)
    "IVVB11": {
        "name": "iShares S&P 500 ETF",
        "asset_class": "etf",
        "asset_class_label": "ETFs",
        "segment": "EUA · S&P 500 (Dólar)",
        "yield_label": "Exposição S&P 500 + Dólar",
        "fit_profiles": ["conservador", "moderado", "arrojado"],
        "rationale": "Diversificação global nas 500 maiores empresas dos EUA com baixo custo.",
    },
    "WRLD11": {
        "name": "Investo FTSE Global ETF",
        "asset_class": "etf",
        "asset_class_label": "ETFs",
        "segment": "Global (9.000+ ações)",
        "yield_label": "Ações globais + Dólar",
        "fit_profiles": ["moderado", "arrojado"],
        "rationale": "Um único ETF para investir em mais de 9.000 empresas desenvolvidas e emergentes.",
    },
    "BOVA11": {
        "name": "iShares Ibovespa ETF",
        "asset_class": "etf",
        "asset_class_label": "ETFs",
        "segment": "Brasil · Ibovespa",
        "yield_label": "Índice Ibovespa",
        "fit_profiles": ["moderado", "arrojado"],
        "rationale": "Exposição ampla às maiores ações brasileiras em um único ativo.",
    },
    "DIVO11": {
        "name": "It Now IDIV ETF",
        "asset_class": "etf",
        "asset_class_label": "ETFs",
        "segment": "Brasil · Dividendos",
        "yield_label": "Índice de Dividendos",
        "fit_profiles": ["moderado", "arrojado"],
        "rationale": "Reúne empresas brasileiras com histórico consistente de distribuição de dividendos.",
    },
    "IMAB11": {
        "name": "It Now IMA-B ETF",
        "asset_class": "etf",
        "asset_class_label": "ETFs",
        "segment": "Renda Fixa · IPCA+",
        "yield_label": "Títulos Tesouro IPCA+",
        "fit_profiles": ["conservador", "moderado"],
        "rationale": "ETF de renda fixa que replica uma cesta diversificada de títulos públicos IPCA+.",
    },
    "SMAL11": {
        "name": "iShares Small Caps ETF",
        "asset_class": "etf",
        "asset_class_label": "ETFs",
        "segment": "Brasil · Small Caps",
        "yield_label": "Small Caps Brasil",
        "fit_profiles": ["arrojado"],
        "rationale": "Foco em empresas brasileiras de menor capitalização com maior potencial de crescimento.",
    },
    # Ações (3)
    "ITUB4": {
        "name": "Itaú Unibanco PN",
        "asset_class": "equity",
        "asset_class_label": "Ações",
        "segment": "Bancos · Dividendos",
        "yield_label": "Ação bancária · Dividendos",
        "fit_profiles": ["moderado", "arrojado"],
        "rationale": "Setor financeiro resiliente com histórico consistente de lucro e proventos.",
    },
    "VALE3": {
        "name": "Vale ON",
        "asset_class": "equity",
        "asset_class_label": "Ações",
        "segment": "Mineração · Dolarizada",
        "yield_label": "Commodities · Dividendos",
        "fit_profiles": ["moderado", "arrojado"],
        "rationale": "Receita dolarizada em mineração com forte geração de caixa.",
    },
    "PETR4": {
        "name": "Petrobras PN",
        "asset_class": "equity",
        "asset_class_label": "Ações",
        "segment": "Energia · Dividendos",
        "yield_label": "Energia · Dividendos",
        "fit_profiles": ["arrojado"],
        "rationale": "Alta liquidez e distribuição expressiva de dividendos (maior volatilidade).",
    },
}

_FII_BATCH = ["HGLG11", "MXRF11", "XPLG11", "BTLG11", "VISC11", "KNCR11", "KNRI11"]
_ETF_EQUITY_BATCH = ["IVVB11", "WRLD11", "BOVA11", "DIVO11", "IMAB11", "SMAL11", "ITUB4", "VALE3", "PETR4"]


def _compute_dy_from_brapi(item: dict) -> tuple[float | None, float | None]:
    """Compute trailing 12-month dividend yield (%) and latest dividend rate from brapi cashDividends."""
    price = _parse_br_float(item.get("regularMarketPrice"))
    dd = item.get("dividendsData")
    if not isinstance(dd, dict):
        return None, None
    cash_divs = dd.get("cashDividends")
    if not isinstance(cash_divs, list) or not cash_divs:
        return None, None

    cutoff = date.today() - timedelta(days=365)
    total_12m = 0.0
    latest_date: date | None = None
    latest_rate: float | None = None

    for div in cash_divs:
        if not isinstance(div, dict):
            continue
        rate = _parse_br_float(div.get("rate"))
        raw_dt = str(div.get("paymentDate") or div.get("lastDatePrior") or "")[:10]
        if rate is None or rate <= 0 or len(raw_dt) != 10:
            continue
        try:
            pay_dt = date.fromisoformat(raw_dt)
        except ValueError:
            continue
        if latest_date is None or pay_dt > latest_date:
            latest_date = pay_dt
            latest_rate = rate
        if pay_dt >= cutoff:
            total_12m += rate

    dy_12m = None
    if price and price > 0 and total_12m > 0:
        cand = round((total_12m / price) * 100.0, 2)
        if 0 < cand <= 40.0:
            dy_12m = cand
    last_div = round(latest_rate, 2) if (latest_rate is not None and latest_rate > 0) else None
    return dy_12m, last_div


def _extract_quote_dict(item: dict, with_dividends: bool = False) -> dict:
    dy_12m, last_div = _compute_dy_from_brapi(item) if with_dividends else (None, None)
    return {
        "price": _parse_br_float(item.get("regularMarketPrice")),
        "change": _parse_br_float(item.get("regularMarketChangePercent")),
        "name": item.get("shortName") or item.get("longName"),
        "week_52_low": _parse_br_float(item.get("fiftyTwoWeekLow")),
        "week_52_high": _parse_br_float(item.get("fiftyTwoWeekHigh")),
        "dividend_yield_12m": dy_12m,
        "last_dividend": last_div,
    }


async def fetch_market_opportunities(
    profile_type: str,
    underweight_classes: list[str],
    brapi_token: str = "",
    rates: dict | None = None,
) -> list[dict]:
    """Return live BCB fixed-income benchmarks + rich B3 FII/ETF/Stock quotes matched to investor profile."""
    eff_rates = rates or get_cached_bcb_rates()
    under_set = sorted(set(underweight_classes))
    token_flag = "tok" if brapi_token.strip() else "pub"
    cache_key = f"v2:{profile_type}:{','.join(under_set)}:{token_flag}"
    now = time.monotonic()
    cached = _OPPS_CACHE.get(cache_key)
    if cached and (now - cached[0]) < CACHE_TTL_SECONDS:
        return list(cached[1])

    selic = float(eff_rates.get("selic_annual", DEFAULT_MACRO_RATES["selic_annual"]))
    cdi = float(eff_rates.get("cdi_annual", DEFAULT_MACRO_RATES["cdi_annual"]))
    ipca = float(eff_rates.get("ipca_12m", DEFAULT_MACRO_RATES["ipca_12m"]))
    bcb_live = eff_rates.get("source") == "bcb"

    # 1. Fixed Income Benchmarks from BCB
    fi_cards: list[dict] = [
        {
            "ticker": "SELIC",
            "name": "Tesouro Selic / CDB 100% CDI",
            "asset_class": "fixed_income",
            "asset_class_label": "Renda Fixa",
            "segment": "Liquidez Diária",
            "price": None,
            "change_percent": None,
            "dividend_yield_12m": None,
            "last_dividend": None,
            "week_52_low": None,
            "week_52_high": None,
            "fit_profiles": ["conservador", "moderado", "arrojado"],
            "recommended_for_profile": True,
            "yield_label": f"{selic:.2f}% a.a. (Selic) · D+0/D+1",
            "source": "BCB" if bcb_live else "Referência",
            "live_quote": bcb_live,
            "helps_diversify": "fixed_income" in under_set,
            "rationale": "Ideal para Reserva de Emergência e metas de curto prazo com liquidez diária.",
            "ai_prompt": f"Com a Selic em {selic:.2f}% a.a. e meu perfil {profile_type}, quanto devo manter em liquidez diária?",
        },
        {
            "ticker": "LCI/LCA",
            "name": "LCI / LCA ~92% CDI (Isento IR)",
            "asset_class": "fixed_income",
            "asset_class_label": "Renda Fixa",
            "segment": "Isento de IR",
            "price": None,
            "change_percent": None,
            "dividend_yield_12m": None,
            "last_dividend": None,
            "week_52_low": None,
            "week_52_high": None,
            "fit_profiles": ["conservador", "moderado", "arrojado"],
            "recommended_for_profile": True,
            "yield_label": f"~{cdi * 0.92:.2f}% líq. (~{cdi * 0.92 / 0.825:.2f}% equiv. bruto)",
            "source": "BCB" if bcb_live else "Referência",
            "live_quote": bcb_live,
            "helps_diversify": "fixed_income" in under_set,
            "rationale": "Isenção de IR aumenta o retorno líquido comparado a CDBs tributáveis de mesmo prazo.",
            "ai_prompt": f"Com CDI em {cdi:.2f}% a.a., vale a pena trocar parte dos meus CDBs por LCI/LCA isenta de IR?",
        },
        {
            "ticker": "IPCA+",
            "name": "Tesouro IPCA+ (Referência)",
            "asset_class": "fixed_income",
            "asset_class_label": "Renda Fixa",
            "segment": "Proteção Inflação",
            "price": None,
            "change_percent": None,
            "dividend_yield_12m": None,
            "last_dividend": None,
            "week_52_low": None,
            "week_52_high": None,
            "fit_profiles": ["conservador", "moderado", "arrojado"],
            "recommended_for_profile": True,
            "yield_label": f"IPCA ({ipca:.2f}%) + ~6,5% a.a.",
            "source": "BCB" if bcb_live else "Referência",
            "live_quote": bcb_live,
            "helps_diversify": "fixed_income" in under_set,
            "rationale": "Protege o poder de compra acima da inflação para objetivos de médio/longo prazo.",
            "ai_prompt": f"Com IPCA 12m em {ipca:.2f}%, faz sentido adicionar Tesouro IPCA+ na minha carteira?",
        },
    ]

    # 2. Live B3 Quotes via brapi.dev
    quotes: dict[str, dict] = {}
    headers: dict[str, str] = {}
    token = brapi_token.strip()
    if token:
        headers["Authorization"] = f"Bearer {token}"

    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            if token:
                # Batch 1: FIIs with trailing 12m dividends
                fii_symbols = ",".join(_FII_BATCH)
                try:
                    resp_fiis = await client.get(
                        f"https://brapi.dev/api/quote/{fii_symbols}",
                        params={"dividends": "true"},
                        headers=headers,
                    )
                    if resp_fiis.status_code == 200:
                        for item in resp_fiis.json().get("results", []):
                            sym = str(item.get("symbol", "")).upper()
                            if sym:
                                quotes[sym] = _extract_quote_dict(item, with_dividends=True)
                    else:
                        # Graceful retry without dividends param
                        resp_fb = await client.get(
                            f"https://brapi.dev/api/quote/{fii_symbols}",
                            headers=headers,
                        )
                        if resp_fb.status_code == 200:
                            for item in resp_fb.json().get("results", []):
                                sym = str(item.get("symbol", "")).upper()
                                if sym:
                                    quotes[sym] = _extract_quote_dict(item, with_dividends=False)
                except Exception as exc:
                    logger.debug("brapi FII batch failed: %s", exc)

                # Batch 2: ETFs + Stocks
                etf_eq_symbols = ",".join(_ETF_EQUITY_BATCH)
                try:
                    resp_etfs = await client.get(
                        f"https://brapi.dev/api/quote/{etf_eq_symbols}",
                        headers=headers,
                    )
                    if resp_etfs.status_code == 200:
                        for item in resp_etfs.json().get("results", []):
                            sym = str(item.get("symbol", "")).upper()
                            if sym:
                                quotes[sym] = _extract_quote_dict(item, with_dividends=False)
                except Exception as exc:
                    logger.debug("brapi ETF/Equity batch failed: %s", exc)
            else:
                # Free public quotes without token
                resp_q = await client.get("https://brapi.dev/api/quote/ITUB4,PETR4,VALE3")
                if resp_q.status_code == 200:
                    for item in resp_q.json().get("results", []):
                        sym = str(item.get("symbol", "")).upper()
                        if sym:
                            quotes[sym] = _extract_quote_dict(item, with_dividends=False)
                # Free public FII list
                resp_f = await client.get(
                    "https://brapi.dev/api/quote/list",
                    params={"type": "fund", "limit": "6", "sortBy": "volume", "sortOrder": "desc"},
                )
                if resp_f.status_code == 200:
                    for item in resp_f.json().get("stocks", []):
                        sym = str(item.get("stock", "")).upper()
                        if sym:
                            quotes[sym] = {
                                "price": _parse_br_float(item.get("close")),
                                "change": _parse_br_float(item.get("change")),
                                "name": item.get("name"),
                                "week_52_low": None,
                                "week_52_high": None,
                                "dividend_yield_12m": None,
                                "last_dividend": None,
                            }
    except Exception as exc:
        logger.debug("brapi.dev fetch failed (using curated fallback): %s", exc)

    # 3. Build B3 cards
    b3_cards: list[dict] = []
    for ticker, meta in _CURATED_B3_CATALOG.items():
        if profile_type == "conservador" and meta["asset_class"] == "equity":
            continue
        q = quotes.get(ticker)
        live = bool(q and q.get("price") is not None)
        fit_profiles = meta.get("fit_profiles", ["moderado", "arrojado"])
        b3_cards.append(
            {
                "ticker": ticker,
                "name": meta["name"],
                "asset_class": meta["asset_class"],
                "asset_class_label": meta["asset_class_label"],
                "segment": meta["segment"],
                "price": round(float(q["price"]), 2) if live else None,
                "change_percent": round(float(q["change"]), 2) if (q and q.get("change") is not None) else None,
                "dividend_yield_12m": q.get("dividend_yield_12m") if q else None,
                "last_dividend": q.get("last_dividend") if q else None,
                "week_52_low": round(float(q["week_52_low"]), 2) if (q and q.get("week_52_low") is not None) else None,
                "week_52_high": round(float(q["week_52_high"]), 2) if (q and q.get("week_52_high") is not None) else None,
                "fit_profiles": fit_profiles,
                "recommended_for_profile": profile_type in fit_profiles,
                "yield_label": meta["yield_label"],
                "source": "brapi.dev" if live else "Catálogo B3",
                "live_quote": live,
                "helps_diversify": meta["asset_class"] in under_set,
                "rationale": meta["rationale"],
                "ai_prompt": f"Analise se {ticker} ({meta['asset_class_label']} · {meta['segment']}) faz sentido para diversificar minha carteira de perfil {profile_type}.",
            }
        )

    combined = b3_cards + fi_cards
    combined.sort(
        key=lambda c: (
            not c["helps_diversify"],
            not c.get("recommended_for_profile", False),
            not c["live_quote"],
            c["asset_class"] == "fixed_income",
            -(c.get("dividend_yield_12m") or 0.0),
        )
    )
    result = combined[:18]
    _OPPS_CACHE[cache_key] = (now, list(result))
    return result


def build_diversification_suggestion(
    profile_type: str,
    total_balance: float,
    allocation_comparison: list[dict],
    live_ideas: list[dict],
    contribution_amount: float = 1000.0,
) -> dict:
    """Build a concrete, whole-share FII + ETF diversification basket for a given contribution amount."""
    contrib = max(50.0, float(contribution_amount or 1000.0))

    # 1. Calculate class gaps in BRL
    class_gaps = []
    underweight_var: list[tuple[str, float]] = []
    for a in allocation_comparison:
        cls = a["asset_class"]
        actual_pct = float(a.get("actual_percent", 0.0))
        target_pct = float(a.get("target_percent", 0.0))
        gap_pct = max(0.0, target_pct - actual_pct)
        gap_brl = round((gap_pct / 100.0) * total_balance, 2) if total_balance > 0 else 0.0
        class_gaps.append(
            {
                "asset_class": cls,
                "label": a.get("label", cls),
                "actual_percent": actual_pct,
                "target_percent": target_pct,
                "gap_brl": gap_brl,
            }
        )
        if cls in {"real_estate", "etf", "equity"} and gap_pct > 1.0:
            underweight_var.append((cls, gap_pct))

    if underweight_var:
        total_gap = sum(g for _, g in underweight_var)
        weights = {cls: g / total_gap for cls, g in underweight_var}
    else:
        weights = {"real_estate": 0.55, "etf": 0.45}

    # Filter priced candidates matching profile first, falling back to any priced in class
    def _candidates(cls: str) -> list[dict]:
        priced = [i for i in live_ideas if i.get("asset_class") == cls and (i.get("price") or 0) > 0]
        rec = [i for i in priced if i.get("recommended_for_profile")]
        return rec if rec else priced

    suggested_items: list[dict] = []
    total_allocated = 0.0

    # Helper to allocate whole shares from a slice budget across distinct segments
    def _allocate_class(cls: str, budget: float, max_picks: int, preferred_order: list[str]) -> None:
        nonlocal total_allocated
        if budget < 10.0:
            return
        pool = _candidates(cls)
        if not pool:
            return

        # Sort by preferred order, then affordability (when budget is small) & DY
        ordered: list[dict] = []
        used_segments: set[str] = set()
        by_ticker = {p["ticker"]: p for p in pool}
        for t in preferred_order:
            cand = by_ticker.get(t)
            if cand and cand["price"] <= budget:
                seg = cand.get("segment") or cand["ticker"]
                if seg not in used_segments:
                    ordered.append(cand)
                    used_segments.add(seg)
        for cand in pool:
            if cand["ticker"] in {o["ticker"] for o in ordered}:
                continue
            if cand["price"] <= budget:
                seg = cand.get("segment") or cand["ticker"]
                if seg not in used_segments or len(ordered) == 0:
                    ordered.append(cand)
                    used_segments.add(seg)

        picks = ordered[:max_picks]
        if not picks:
            return

        per_pick = budget / len(picks)
        remaining_slice = budget
        for idx, pick in enumerate(picks):
            price = float(pick["price"])
            slice_amt = remaining_slice if idx == len(picks) - 1 else min(per_pick, remaining_slice)
            shares = int(slice_amt // price)
            if shares <= 0 and remaining_slice >= price:
                shares = 1
            if shares <= 0:
                continue
            cost = round(shares * price, 2)
            remaining_slice = round(remaining_slice - cost, 2)
            total_allocated = round(total_allocated + cost, 2)

            last_div = pick.get("last_dividend")
            dy_12m = pick.get("dividend_yield_12m")
            est_monthly_div = 0.0
            if cls == "real_estate":
                if last_div and last_div > 0:
                    est_monthly_div = round(shares * float(last_div), 2)
                elif dy_12m and dy_12m > 0:
                    est_monthly_div = round(cost * (float(dy_12m) / 100.0) / 12.0, 2)

            suggested_items.append(
                {
                    "ticker": pick["ticker"],
                    "name": pick["name"],
                    "asset_class": cls,
                    "asset_class_label": pick["asset_class_label"],
                    "segment": pick.get("segment") or pick["asset_class_label"],
                    "price": round(price, 2),
                    "shares": shares,
                    "estimated_cost": cost,
                    "dividend_yield_12m": dy_12m,
                    "last_dividend": last_div,
                    "estimated_monthly_dividend": est_monthly_div,
                }
            )

    fii_budget = contrib * weights.get("real_estate", 0.0)
    etf_budget = contrib * weights.get("etf", 0.0)
    eq_budget = contrib * weights.get("equity", 0.0)

    _allocate_class("real_estate", fii_budget, 3, ["MXRF11", "HGLG11", "VISC11", "KNCR11", "XPLG11", "BTLG11", "KNRI11"])
    _allocate_class("etf", etf_budget, 2, ["BOVA11", "IVVB11", "DIVO11", "WRLD11", "IMAB11", "SMAL11"])
    _allocate_class("equity", eq_budget, 1, ["ITUB4", "VALE3", "PETR4"])

    # Use leftover cash for an affordable FII share if possible (e.g. MXRF11)
    remaining_cash = round(max(0.0, contrib - total_allocated), 2)
    est_total_monthly_div = round(sum(i["estimated_monthly_dividend"] for i in suggested_items), 2)

    tickers_txt = ", ".join(f"{i['shares']}x {i['ticker']}" for i in suggested_items)
    ai_prompt = (
        f"Com base no meu perfil {profile_type} e um aporte de R$ {contrib:,.2f}, avalie esta cesta sugerida de ETFs e FIIs: "
        f"{tickers_txt}. Explique o papel de cada ativo, os riscos e se vale ajustar os pesos."
        if suggested_items
        else f"Com base no meu perfil {profile_type} e um aporte de R$ {contrib:,.2f}, quais ETFs e FIIs devo priorizar para diversificar?"
    )

    return {
        "contribution_amount": round(contrib, 2),
        "total_allocated": total_allocated,
        "remaining_cash": remaining_cash,
        "estimated_monthly_dividends": est_total_monthly_div,
        "class_gaps": class_gaps,
        "suggested_items": suggested_items,
        "ai_prompt": ai_prompt,
    }


def _infer_b3_class(ticker: str, name: str, raw_type: str | None) -> tuple[str, str, str]:
    if ticker in _CURATED_B3_CATALOG:
        m = _CURATED_B3_CATALOG[ticker]
        return m["asset_class"], m["asset_class_label"], m["segment"]
    up_name = (name or "").upper()
    if ticker.endswith("11"):
        if any(k in up_name for k in ("ETF", "ISHARES", "IT NOW", "INVESTO", "HASHDEX", "TREND", "BOVA", "IVVB", "WRLD")):
            return "etf", "ETFs", "ETF B3"
        return "real_estate", "FIIs", "Fundo Imobiliário"
    if (raw_type or "").lower() == "fund":
        return "real_estate", "FIIs", "Fundo Imobiliário"
    return "equity", "Ações", "Ação B3"


async def search_b3_tickers(query: str, brapi_token: str = "") -> list[dict]:
    """Search B3 FIIs, ETFs, and Stocks live via brapi.dev."""
    q = re.sub(r"[^A-Za-z0-9]", "", query or "").upper()[:16]
    if len(q) < 2:
        return []

    headers: dict[str, str] = {}
    if brapi_token.strip():
        headers["Authorization"] = f"Bearer {brapi_token.strip()}"

    results: list[dict] = []
    seen: set[str] = set()

    try:
        async with httpx.AsyncClient(timeout=6.0) as client:
            # Exact ticker lookup with dividends when query matches ticker format
            if re.fullmatch(r"[A-Z]{4}\d{1,2}", q):
                try:
                    resp_exact = await client.get(
                        f"https://brapi.dev/api/quote/{q}",
                        params={"dividends": "true"},
                        headers=headers,
                    )
                    if resp_exact.status_code == 200:
                        for item in resp_exact.json().get("results", []):
                            sym = str(item.get("symbol", "")).upper()
                            if not sym:
                                continue
                            qd = _extract_quote_dict(item, with_dividends=True)
                            nm = str(qd.get("name") or sym)
                            cls, cls_label, seg = _infer_b3_class(sym, nm, None)
                            seen.add(sym)
                            results.append(
                                {
                                    "ticker": sym,
                                    "name": _CURATED_B3_CATALOG[sym]["name"] if sym in _CURATED_B3_CATALOG else nm,
                                    "asset_class": cls,
                                    "asset_class_label": cls_label,
                                    "segment": seg,
                                    "price": round(qd["price"], 2) if qd["price"] is not None else None,
                                    "change_percent": round(qd["change"], 2) if qd["change"] is not None else None,
                                    "dividend_yield_12m": qd["dividend_yield_12m"],
                                    "last_dividend": qd["last_dividend"],
                                    "week_52_low": round(qd["week_52_low"], 2) if qd["week_52_low"] is not None else None,
                                    "week_52_high": round(qd["week_52_high"], 2) if qd["week_52_high"] is not None else None,
                                    "ai_prompt": f"Analise o ativo {sym} ({cls_label} · {seg}) e diga se faz sentido para o meu perfil e carteira atual.",
                                }
                            )
                except Exception as exc:
                    logger.debug("Exact brapi search failed for %s: %s", q, exc)

            # Broad search list
            resp_list = await client.get(
                "https://brapi.dev/api/quote/list",
                params={"search": q, "limit": "8"},
                headers=headers,
            )
            if resp_list.status_code == 200:
                for item in resp_list.json().get("stocks", []):
                    sym = str(item.get("stock", "")).upper()
                    if not sym or sym in seen:
                        continue
                    nm = str(item.get("name") or sym)
                    cls, cls_label, seg = _infer_b3_class(sym, nm, item.get("type"))
                    price = _parse_br_float(item.get("close"))
                    change = _parse_br_float(item.get("change"))
                    seen.add(sym)
                    results.append(
                        {
                            "ticker": sym,
                            "name": _CURATED_B3_CATALOG[sym]["name"] if sym in _CURATED_B3_CATALOG else nm,
                            "asset_class": cls,
                            "asset_class_label": cls_label,
                            "segment": seg,
                            "price": round(price, 2) if price is not None else None,
                            "change_percent": round(change, 2) if change is not None else None,
                            "dividend_yield_12m": None,
                            "last_dividend": None,
                            "week_52_low": None,
                            "week_52_high": None,
                            "ai_prompt": f"Analise o ativo {sym} ({cls_label} · {seg}) e diga se faz sentido para o meu perfil e carteira atual.",
                        }
                    )
    except Exception as exc:
        logger.debug("brapi search failed for %s: %s", q, exc)

    return results[:8]
