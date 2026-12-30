import json
import re
import unicodedata
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.ai import AiMemory
from app.models.finance import Account, Category, Transaction
from app.models.investments import Investment, InvestmentYield
from app.models.planning import Budget, Debt, Goal
from app.models.user import User
from app.privacy.pii_patterns import (
    KNOWN_BANK_BRANDS,
    PORTUGUESE_NAME_STOPWORDS,
    REGEX_CHECKS,
)
from app.schemas.clean_copy import (
    CleanAccount,
    CleanAiMemory,
    CleanBudgetItem,
    CleanCategoryBreakdown,
    CleanDebt,
    CleanFinancialSnapshot,
    CleanGoal,
    CleanInvestment,
    CleanInvestmentSummary,
    CleanMonthlySummary,
    CleanTransaction,
)


class PrivacyViolationError(RuntimeError):
    """Raised when the outbound Clean Copy gate detects potential PII leakage."""


def normalize_text(value: str) -> str:
    """Lowercase and strip accents for robust accent-insensitive PII matching."""
    nfkd = unicodedata.normalize("NFKD", value)
    ascii_only = "".join(ch for ch in nfkd if not unicodedata.combining(ch))
    return ascii_only.lower()


def _digits_only(value: str) -> str:
    return re.sub(r"\D", "", value)


def _to_float(value: Decimal | float | int | None) -> float:
    if value is None:
        return 0.0
    return round(float(value), 2)


def _extract_name_tokens(text: str) -> list[str]:
    tokens: list[str] = []
    for raw in re.split(r"[^A-Za-zÀ-ÿ0-9]+", text):
        norm = normalize_text(raw)
        if len(norm) >= 4 and norm not in PORTUGUESE_NAME_STOPWORDS and not norm.isdigit():
            tokens.append(norm)
    return tokens


def _month_date_range(month: str) -> tuple[date, date]:
    year_s, mon_s = month.split("-")
    year, mon = int(year_s), int(mon_s)
    start = date(year, mon, 1)
    if mon == 12:
        next_start = date(year + 1, 1, 1)
    else:
        next_start = date(year, mon + 1, 1)
    return start, next_start - timedelta(days=1)


def _shift_month(month: str, delta: int) -> str:
    year_s, mon_s = month.split("-")
    total = (int(year_s) * 12 + (int(mon_s) - 1)) + delta
    return f"{total // 12:04d}-{(total % 12) + 1:02d}"


def _extract_pix_counterparty(description: str) -> str | None:
    """Best-effort extraction of person/entity names from Brazilian Pix/TED descriptions."""
    m = re.search(
        r"(?i)(?:pix\s+(?:enviado|recebido)|ted|doc)\s*[-:]\s*([A-Za-zÀ-ÿ][A-Za-zÀ-ÿ\s]{2,50})",
        description,
    )
    if not m:
        return None
    candidate = re.split(r"(?i)\b(?:cpf|cnpj|cep|rua|av\.?|avenida|\d)", m.group(1))[0].strip(" -:,")
    return candidate if len(candidate) >= 3 else None


class AliasRegistry:
    """Deterministic registry mapping real identities to generic aliases and tracking PII terms."""

    def __init__(self) -> None:
        self.account_aliases: dict[int, str] = {}
        self.counterparty_aliases: dict[str, str] = {}
        self.creditor_aliases: dict[str, str] = {}
        self.institution_aliases: dict[str, str] = {}
        self._person_counter = 0
        self._merchant_counter = 0
        self._bank_counter = 0
        self._card_counter = 0
        self._creditor_counter = 0
        self._inst_counter = 0

        # Exact normalized phrases/documents to replace or block
        self.exact_pii_phrases: dict[str, str] = {}  # normalized_phrase -> alias or [REDACTED]
        self.forbidden_tokens: set[str] = set()
        self.forbidden_digits: set[str] = set()

    def register_user(self, user: User) -> None:
        if user.email:
            self.exact_pii_phrases[normalize_text(user.email)] = "[EMAIL_REDACTED]"
        if user.full_name:
            norm_full = normalize_text(user.full_name)
            if len(norm_full) >= 3:
                self.exact_pii_phrases[norm_full] = "Titular"
                for tok in _extract_name_tokens(user.full_name):
                    # Avoid blocking generic seed label "usuario"/"local"
                    if tok not in {"usuario", "local", "admin"}:
                        self.forbidden_tokens.add(tok)

    def register_account(self, account: Account) -> str:
        if account.id in self.account_aliases:
            return self.account_aliases[account.id]

        alias = (account.clean_alias or "").strip()
        if not alias:
            if account.account_type == "credit_card":
                self._card_counter += 1
                alias = f"Cartao_{self._card_counter}"
            else:
                self._bank_counter += 1
                suffix = chr(ord("A") + ((self._bank_counter - 1) % 26))
                alias = f"Banco_{suffix}"

        self.account_aliases[account.id] = alias

        for raw in (account.name, account.institution_name):
            if raw and len(raw.strip()) >= 3:
                norm = normalize_text(raw.strip())
                self.exact_pii_phrases[norm] = alias

        if account.account_number:
            norm_num = normalize_text(account.account_number.strip())
            if len(norm_num) >= 4:
                self.exact_pii_phrases[norm_num] = "[CONTA_REDACTED]"
            digits = _digits_only(account.account_number)
            if len(digits) >= 5:
                self.forbidden_digits.add(digits)
            for chunk in re.findall(r"\d{4,}", account.account_number):
                if len(chunk) >= 5:
                    self.forbidden_digits.add(chunk)

        return alias

    def register_counterparty(self, name: str | None, is_commercial: bool = False) -> str | None:
        if not name or not name.strip():
            return None
        cleaned = name.strip()
        norm = normalize_text(cleaned)
        if norm in self.counterparty_aliases:
            return self.counterparty_aliases[norm]

        if is_commercial:
            self._merchant_counter += 1
            alias = f"Comercio_{self._merchant_counter:02d}"
        else:
            self._person_counter += 1
            alias = f"Pessoa_{self._person_counter:02d}"

        self.counterparty_aliases[norm] = alias
        self.exact_pii_phrases[norm] = alias

        # Protect every non-stopword token of a person's real name
        if not is_commercial:
            for tok in _extract_name_tokens(cleaned):
                self.forbidden_tokens.add(tok)

        return alias

    def register_document(self, doc: str | None) -> None:
        if not doc or not doc.strip():
            return
        norm = normalize_text(doc.strip())
        self.exact_pii_phrases[norm] = "[DOC_REDACTED]"
        digits = _digits_only(doc)
        if len(digits) >= 8:
            self.forbidden_digits.add(digits)

    def register_debt(self, debt: Debt) -> str:
        cred_norm = normalize_text(debt.creditor_raw or "")
        if cred_norm in self.creditor_aliases:
            return self.creditor_aliases[cred_norm]

        alias = (debt.clean_creditor_alias or "").strip()
        if not alias:
            self._creditor_counter += 1
            alias = f"Credor_{self._creditor_counter}"

        if cred_norm:
            self.creditor_aliases[cred_norm] = alias
            self.exact_pii_phrases[cred_norm] = alias
        return alias

    def register_investment(self, inv: Investment) -> str:
        raw_inst = (inv.institution_raw or "").strip()
        norm_inst = normalize_text(raw_inst)
        if norm_inst and norm_inst in self.institution_aliases:
            return self.institution_aliases[norm_inst]

        alias = (inv.clean_institution_alias or "").strip()
        if not alias:
            self._inst_counter += 1
            alias = f"Corretora_{chr(ord('A') + ((self._inst_counter - 1) % 26))}"

        if norm_inst and len(norm_inst) >= 3:
            self.institution_aliases[norm_inst] = alias
            self.exact_pii_phrases[norm_inst] = alias
            for tok in _extract_name_tokens(raw_inst):
                if tok not in {"carteira", "pessoal", "corretora", "investimentos", "dtvm", "ltda"}:
                    self.forbidden_tokens.add(tok)
        return alias


def build_alias_registry(db: Session, user_id: int | None = None) -> AliasRegistry:
    registry = AliasRegistry()

    user_stmt = select(User)
    if user_id is not None:
        user_stmt = user_stmt.where(User.id == user_id)
    for user in db.scalars(user_stmt).all():
        registry.register_user(user)

    acc_stmt = select(Account).order_by(Account.id.asc())
    if user_id is not None:
        acc_stmt = acc_stmt.where(Account.user_id == user_id)
    accounts = list(db.scalars(acc_stmt).all())
    for acc in accounts:
        registry.register_account(acc)

    account_ids = [a.id for a in accounts]
    if account_ids:
        tx_stmt = (
            select(Transaction)
            .where(Transaction.account_id.in_(account_ids))
            .order_by(Transaction.date.asc(), Transaction.id.asc())
        )
        for tx in db.scalars(tx_stmt).all():
            is_comm = bool(tx.mcc_code and tx.mcc_code.isdigit())
            if tx.counterparty_name:
                registry.register_counterparty(tx.counterparty_name, is_commercial=is_comm)
            else:
                extracted = _extract_pix_counterparty(tx.description_raw or "")
                if extracted:
                    registry.register_counterparty(extracted, is_commercial=False)
            if tx.counterparty_document:
                registry.register_document(tx.counterparty_document)

    debt_stmt = select(Debt).order_by(Debt.id.asc())
    if user_id is not None:
        debt_stmt = debt_stmt.where(Debt.user_id == user_id)
    for debt in db.scalars(debt_stmt).all():
        registry.register_debt(debt)

    inv_stmt = select(Investment).order_by(Investment.id.asc())
    if user_id is not None:
        inv_stmt = inv_stmt.where(Investment.user_id == user_id)
    for inv in db.scalars(inv_stmt).all():
        registry.register_investment(inv)

    return registry


def _replace_case_insensitive_normalized(text: str, phrase_norm: str, replacement: str) -> str:
    """Replace occurrences of an accent-normalized phrase while preserving other text."""
    # Build regex pattern matching both accented and unaccented characters via word boundaries
    # Fallback fast path: scan normalized string spans
    norm_text = normalize_text(text)
    if phrase_norm not in norm_text:
        return text

    # Map normalized indices back to original indices (safe for NFKD combining marks)
    orig_positions: list[int] = []
    for idx, ch in enumerate(text):
        n = normalize_text(ch)
        for _ in n:
            orig_positions.append(idx)

    # Guard if length mismatch
    if len(orig_positions) != len(norm_text):
        return re.sub(re.escape(phrase_norm), replacement, text, flags=re.IGNORECASE)

    pattern = re.compile(r"(?<![a-z0-9])" + re.escape(phrase_norm) + r"(?![a-z0-9])")
    matches = list(pattern.finditer(norm_text))
    if not matches:
        return text

    result = text
    for m in reversed(matches):
        start_orig = orig_positions[m.start()]
        end_orig = orig_positions[m.end() - 1] + 1
        result = result[:start_orig] + replacement + result[end_orig:]
    return result


def scrub_pii_text(text: str | None, registry: AliasRegistry) -> str:
    """Scrub all PII (regex patterns, known names, documents, banks, accounts) from free text."""
    if not text:
        return ""

    out = text

    # 1. Replace longest known exact phrases first (full names, banks, account numbers, docs)
    for phrase_norm in sorted(registry.exact_pii_phrases.keys(), key=len, reverse=True):
        if len(phrase_norm) < 3:
            continue
        replacement = registry.exact_pii_phrases[phrase_norm]
        out = _replace_case_insensitive_normalized(out, phrase_norm, replacement)

    # 2. Replace known bank brands
    for brand in sorted(KNOWN_BANK_BRANDS, key=len, reverse=True):
        out = _replace_case_insensitive_normalized(out, brand, "Banco")

    # 3. Replace standalone forbidden name tokens
    for tok in sorted(registry.forbidden_tokens, key=len, reverse=True):
        out = _replace_case_insensitive_normalized(out, tok, "[NOME_REDACTED]")

    # 4. Replace raw forbidden digit sequences (account numbers, CPFs without punctuation)
    for digits in sorted(registry.forbidden_digits, key=len, reverse=True):
        if digits in out:
            out = out.replace(digits, "[NUM_REDACTED]")

    # 5. Apply strict regex scrubbers
    for label, pattern in REGEX_CHECKS:
        out = pattern.sub(f"[{label}_REDACTED]", out)

    return out


def _flatten_strings(obj: Any) -> list[str]:
    strings: list[str] = []
    if isinstance(obj, str):
        strings.append(obj)
    elif isinstance(obj, dict):
        for v in obj.values():
            strings.extend(_flatten_strings(v))
    elif isinstance(obj, (list, tuple, set)):
        for item in obj:
            strings.extend(_flatten_strings(item))
    return strings


def assert_clean_payload(payload: Any, registry: AliasRegistry) -> None:
    """Outbound privacy gate. Raises PrivacyViolationError if any PII leaks."""
    if isinstance(payload, str):
        text_blob = payload
    else:
        text_blob = json.dumps(payload, ensure_ascii=False, default=str)

    # 1. Regex check across all string values (ignore ISO dates like 2026-12-29)
    for label, pattern in REGEX_CHECKS:
        match = pattern.search(text_blob)
        if match:
            raise PrivacyViolationError(
                f"Bloqueio de privacidade: padrão sensível detectado ({label})."
            )

    norm_blob = normalize_text(text_blob)

    # 2. Known bank brands check
    for brand in KNOWN_BANK_BRANDS:
        if re.search(r"(?<![a-z0-9])" + re.escape(brand) + r"(?![a-z0-9])", norm_blob):
            raise PrivacyViolationError(
                "Bloqueio de privacidade: nome de instituição financeira detectado."
            )

    # 3. Exact registered PII phrases (full names, emails, docs, account names)
    for phrase_norm in registry.exact_pii_phrases:
        if len(phrase_norm) >= 4 and re.search(
            r"(?<![a-z0-9])" + re.escape(phrase_norm) + r"(?![a-z0-9])", norm_blob
        ):
            raise PrivacyViolationError(
                "Bloqueio de privacidade: entidade sensível registrada detectada."
            )

    # 4. Individual person name tokens (prevents partial name leakage like "João" or "Silva")
    for tok in registry.forbidden_tokens:
        if re.search(r"(?<![a-z0-9])" + re.escape(tok) + r"(?![a-z0-9])", norm_blob):
            raise PrivacyViolationError(
                "Bloqueio de privacidade: fragmento de nome real detectado."
            )

    # 5. Raw forbidden digits (account numbers, CPFs)
    digits_blob = _digits_only(text_blob)
    for digits in registry.forbidden_digits:
        if len(digits) >= 6 and digits in digits_blob:
            raise PrivacyViolationError(
                "Bloqueio de privacidade: sequência numérica de conta/documento detectada."
            )


class CleanCopyService:
    """Builds strictly anonymized, allowlisted financial views ("Cópia Limpa")."""

    def __init__(self, db: Session, user_id: int | None = None) -> None:
        self.db = db
        self.user_id = user_id
        self.registry = build_alias_registry(db, user_id=user_id)
        self._categories: dict[int, Category] = {
            c.id: c for c in db.scalars(select(Category)).all()
        }

    def _category_names(self, category_id: int | None) -> tuple[str, str | None]:
        if category_id is None or category_id not in self._categories:
            return "Sem categoria", None
        cat = self._categories[category_id]
        if cat.parent_id and cat.parent_id in self._categories:
            parent = self._categories[cat.parent_id]
            return parent.name, cat.name
        return cat.name, None

    def _user_accounts(self) -> list[Account]:
        stmt = select(Account).where(Account.is_active.is_(True)).order_by(Account.id.asc())
        if self.user_id is not None:
            stmt = stmt.where(Account.user_id == self.user_id)
        return list(self.db.scalars(stmt).all())

    def get_clean_accounts(self) -> list[CleanAccount]:
        items: list[CleanAccount] = []
        for acc in self._user_accounts():
            items.append(
                CleanAccount(
                    alias=self.registry.register_account(acc),
                    account_type=acc.account_type,
                    current_balance=_to_float(acc.current_balance),
                    credit_limit=_to_float(acc.credit_limit),
                    closing_day=acc.closing_day,
                    due_day=acc.due_day,
                )
            )
        return items

    def get_clean_transactions(
        self,
        month: str | None = None,
        category_name: str | None = None,
        limit: int = 200,
    ) -> list[CleanTransaction]:
        accounts = self._user_accounts()
        acc_ids = [a.id for a in accounts]
        if not acc_ids:
            return []

        stmt = (
            select(Transaction)
            .where(Transaction.account_id.in_(acc_ids))
            .order_by(Transaction.date.desc(), Transaction.id.desc())
        )
        if month:
            start, end = _month_date_range(month)
            stmt = stmt.where(Transaction.date >= start, Transaction.date <= end)

        rows = list(self.db.scalars(stmt).all())
        result: list[CleanTransaction] = []
        cat_filter = normalize_text(category_name) if category_name else None

        for tx in rows:
            cat_name, sub_name = self._category_names(tx.category_id)
            if cat_filter and cat_filter not in normalize_text(cat_name) and cat_filter not in normalize_text(sub_name or ""):
                continue

            is_comm = bool(tx.mcc_code and tx.mcc_code.isdigit())
            cp_raw = tx.counterparty_name or _extract_pix_counterparty(tx.description_raw or "")
            cp_alias = self.registry.register_counterparty(cp_raw, is_commercial=is_comm) if cp_raw else None

            installment_label = None
            if tx.installment_number and tx.installment_total:
                installment_label = f"{tx.installment_number}/{tx.installment_total}"

            result.append(
                CleanTransaction(
                    id=tx.id,
                    date=tx.date,
                    amount=_to_float(tx.amount),
                    type=tx.type,
                    account_alias=self.registry.account_aliases.get(tx.account_id, "Conta_A"),
                    counterparty_alias=cp_alias,
                    category_name=cat_name,
                    subcategory_name=sub_name,
                    mcc_code=tx.mcc_code,
                    installment_label=installment_label,
                    needs_review=tx.needs_review,
                )
            )
            if len(result) >= limit:
                break

        return result

    def get_clean_debts(self) -> list[CleanDebt]:
        stmt = select(Debt).where(Debt.is_active.is_(True)).order_by(Debt.remaining_balance.desc())
        if self.user_id is not None:
            stmt = stmt.where(Debt.user_id == self.user_id)
        debts: list[CleanDebt] = []
        for idx, d in enumerate(self.db.scalars(stmt).all(), start=1):
            alias = self.registry.register_debt(d) or f"Credor_{idx}"
            debts.append(
                CleanDebt(
                    alias=alias,
                    debt_type=d.debt_type,
                    total_amount=_to_float(d.total_amount),
                    remaining_balance=_to_float(d.remaining_balance),
                    monthly_payment=_to_float(d.monthly_payment),
                    interest_rate_monthly=_to_float(d.interest_rate_monthly),
                    remaining_installments=d.remaining_installments,
                    due_day=d.due_day,
                    expected_payoff_date=d.expected_payoff_date,
                )
            )
        return debts

    def _avg_monthly_expense_3m(self, month: str) -> float:
        anchor = min(month, date.today().strftime("%Y-%m"))
        months = [_shift_month(anchor, -2), _shift_month(anchor, -1), anchor]
        totals: list[float] = []
        for m in months:
            txs = self.get_clean_transactions(month=m, limit=1000)
            exp = sum(abs(t.amount) for t in txs if t.type == "expense")
            if exp > 0:
                totals.append(exp)
        return round(sum(totals) / len(totals), 2) if totals else 0.0

    def _avg_3m_by_category(self, month: str) -> list[CleanCategoryBreakdown]:
        anchor = min(month, date.today().strftime("%Y-%m"))
        months = [_shift_month(anchor, -2), _shift_month(anchor, -1), anchor]
        active_months = 0
        cat_totals: dict[str, float] = {}
        for m in months:
            txs = self.get_clean_transactions(month=m, limit=2000)
            m_exp = 0.0
            for t in txs:
                if t.type == "expense":
                    amt = abs(t.amount)
                    m_exp += amt
                    cat_totals[t.category_name] = cat_totals.get(t.category_name, 0.0) + amt
            if m_exp > 0:
                active_months += 1
        if active_months == 0:
            return []
        avgs = {k: round(v / active_months, 2) for k, v in cat_totals.items()}
        total_avg = sum(avgs.values())
        return [
            CleanCategoryBreakdown(
                category_name=name,
                total=val,
                share_percent=round((val / total_avg * 100.0), 1) if total_avg > 0 else 0.0,
            )
            for name, val in sorted(avgs.items(), key=lambda kv: kv[1], reverse=True)
        ]

    def get_next_month_preview(self, month: str) -> dict:
        next_m = _shift_month(month, 1)
        txs = self.get_clean_transactions(month=next_m, limit=500)
        committed_exp = round(sum(abs(t.amount) for t in txs if t.type == "expense"), 2)
        by_cat: dict[str, float] = {}
        for t in txs:
            if t.type == "expense":
                by_cat[t.category_name] = by_cat.get(t.category_name, 0.0) + abs(t.amount)
        budgets = self.get_clean_budgets(next_m)
        return {
            "month": next_m,
            "committed_transactions_count": sum(1 for t in txs if t.type == "expense"),
            "committed_expense": committed_exp,
            "planned_budget_total": round(sum(b.planned_amount for b in budgets), 2),
            "top_committed_categories": [
                {"category_name": k, "total": round(v, 2)}
                for k, v in sorted(by_cat.items(), key=lambda kv: kv[1], reverse=True)[:6]
            ],
        }

    def get_clean_recurring_summary(self, month: str) -> dict:
        if self.user_id is None:
            return {"total_fixed_monthly": 0.0, "count": 0, "items": []}
        from app.services.analytics import detect_recurring_bills

        raw = detect_recurring_bills(self.db, self.user_id, month)
        clean_items = []
        for idx, it in enumerate(raw.get("items", []), start=1):
            label = f"Recorrencia_{idx:02d}" if it.get("source") == "subscription" else f"Divida_{idx:02d}"
            clean_items.append(
                {
                    "label": label,
                    "category": it.get("category", "Outros"),
                    "estimated_amount": it.get("estimated_amount", 0.0),
                    "due_day": it.get("due_day", 1),
                    "source": it.get("source", "subscription"),
                }
            )
        return {
            "total_fixed_monthly": raw.get("total_fixed_monthly", 0.0),
            "count": raw.get("count", 0),
            "items": clean_items,
        }

    def get_clean_goals(self, month: str | None = None) -> list[CleanGoal]:
        ref_month = month or date.today().strftime("%Y-%m")
        avg_exp = self._avg_monthly_expense_3m(ref_month)
        links_summary = None
        if self.user_id is not None:
            from app.services.analytics import compute_goal_links_summary

            links_summary = compute_goal_links_summary(self.db, self.user_id)

        stmt = select(Goal).where(Goal.is_active.is_(True)).order_by(Goal.is_emergency_fund.desc(), Goal.id.asc())
        if self.user_id is not None:
            stmt = stmt.where(Goal.user_id == self.user_id)

        goals: list[CleanGoal] = []
        for g in self.db.scalars(stmt).all():
            target = _to_float(g.target_amount)
            if g.is_emergency_fund and avg_exp > 0:
                target = round(avg_exp * max(1, g.emergency_months_target), 2)
            current = _to_float(g.current_amount)
            linked_total = links_summary["by_goal_total"].get(g.id, 0.0) if links_summary else 0.0
            if g.is_emergency_fund and links_summary:
                included = linked_total if linked_total > 0 else links_summary["unearmarked_liquid"]
                effective = round(current + included, 2)
            else:
                included = linked_total
                effective = round(current + linked_total, 2)
            pct = round((effective / target * 100.0), 1) if target > 0 else 0.0
            suggested = _to_float(g.monthly_contribution_suggested) if g.monthly_contribution_suggested else None
            goals.append(
                CleanGoal(
                    name=scrub_pii_text(g.name, self.registry),
                    is_emergency_fund=g.is_emergency_fund,
                    emergency_months_target=g.emergency_months_target,
                    target_amount=target,
                    current_amount=current,
                    linked_investments_total=round(included, 2),
                    effective_current_amount=effective,
                    progress_percent=min(pct, 999.0),
                    target_date=g.target_date,
                    monthly_contribution_suggested=suggested,
                )
            )
        return goals

    def get_clean_budgets(self, month: str) -> list[CleanBudgetItem]:
        stmt = select(Budget).where(Budget.month == month)
        if self.user_id is not None:
            stmt = stmt.where(Budget.user_id == self.user_id)
        budgets = list(self.db.scalars(stmt).all())

        month_txs = self.get_clean_transactions(month=month, limit=1000)
        spent_by_cat: dict[str, float] = {}
        for t in month_txs:
            if t.type == "expense":
                spent_by_cat[t.category_name] = spent_by_cat.get(t.category_name, 0.0) + abs(t.amount)

        items: list[CleanBudgetItem] = []
        for b in budgets:
            cat_name, _ = self._category_names(b.category_id)
            planned = _to_float(b.planned_amount)
            actual = round(spent_by_cat.get(cat_name, 0.0), 2)
            remaining = round(planned - actual, 2)
            pct = round((actual / planned * 100.0), 1) if planned > 0 else 0.0
            if pct > 100:
                bstatus = "red"
            elif pct >= 80:
                bstatus = "yellow"
            else:
                bstatus = "green"
            items.append(
                CleanBudgetItem(
                    category_name=cat_name,
                    planned_amount=planned,
                    actual_amount=actual,
                    remaining_amount=remaining,
                    usage_percent=pct,
                    status=bstatus,
                )
            )
        items.sort(key=lambda x: x.usage_percent, reverse=True)
        return items

    def get_clean_memories(self) -> list[CleanAiMemory]:
        stmt = select(AiMemory).where(AiMemory.is_active.is_(True)).order_by(AiMemory.updated_at.desc())
        memories: list[CleanAiMemory] = []
        for m in self.db.scalars(stmt).all():
            memories.append(
                CleanAiMemory(
                    id=m.id,
                    fact_key=m.fact_key,
                    content=scrub_pii_text(m.content, self.registry),
                    category=m.category,
                )
            )
        return memories

    def get_clean_investments(self) -> list[CleanInvestment]:
        stmt = (
            select(Investment)
            .where(Investment.is_active.is_(True))
            .order_by(Investment.current_balance.desc())
        )
        if self.user_id is not None:
            stmt = stmt.where(Investment.user_id == self.user_id)
        items: list[CleanInvestment] = []
        for inv in self.db.scalars(stmt).all():
            alias = self.registry.register_investment(inv)
            invested = _to_float(inv.amount_invested)
            balance = _to_float(inv.current_balance)
            profit = _to_float(inv.profit_amount)
            pct = round((profit / invested * 100.0), 2) if invested > 0 else 0.0
            items.append(
                CleanInvestment(
                    id=inv.id,
                    asset_class=inv.asset_class,
                    subtype=inv.subtype,
                    institution_alias=alias,
                    amount_invested=invested,
                    current_balance=balance,
                    profit_amount=profit,
                    profit_percent=pct,
                    annual_rate=_to_float(inv.annual_rate) if inv.annual_rate is not None else None,
                    rate_type=inv.rate_type,
                    due_date=inv.due_date,
                    is_liquid=inv.is_liquid,
                )
            )
        return items

    def get_clean_investments_summary(self, month: str) -> CleanInvestmentSummary:
        items = self.get_clean_investments()
        total_bal = round(sum(i.current_balance for i in items), 2)
        total_inv = round(sum(i.amount_invested for i in items), 2)
        total_prof = round(sum(i.profit_amount for i in items), 2)
        prof_pct = round((total_prof / total_inv * 100.0), 2) if total_inv > 0 else 0.0
        liquid_bal = round(sum(i.current_balance for i in items if i.is_liquid), 2)

        start, end = _month_date_range(month)
        y_stmt = select(InvestmentYield).where(InvestmentYield.date >= start, InvestmentYield.date <= end)
        if self.user_id is not None:
            y_stmt = y_stmt.where(InvestmentYield.user_id == self.user_id)
        monthly_yields = round(sum(_to_float(y.amount) for y in self.db.scalars(y_stmt).all()), 2)

        by_cls: dict[str, float] = {}
        for i in items:
            by_cls[i.asset_class] = by_cls.get(i.asset_class, 0.0) + i.current_balance
        breakdown = [
            CleanCategoryBreakdown(
                category_name=cls_name,
                total=round(val, 2),
                share_percent=round((val / total_bal * 100.0), 1) if total_bal > 0 else 0.0,
            )
            for cls_name, val in sorted(by_cls.items(), key=lambda kv: kv[1], reverse=True)
        ]
        return CleanInvestmentSummary(
            total_balance=total_bal,
            total_invested=total_inv,
            total_profit=total_prof,
            profit_percent=prof_pct,
            liquid_balance=liquid_bal,
            monthly_yields=monthly_yields,
            by_class=breakdown,
        )

    def get_monthly_summary(self, month: str) -> CleanMonthlySummary:
        txs = self.get_clean_transactions(month=month, limit=2000)
        accounts = self.get_clean_accounts()
        debts = self.get_clean_debts()
        goals = self.get_clean_goals(month=month)
        inv_summary = self.get_clean_investments_summary(month)

        income = round(sum(t.amount for t in txs if t.type == "income"), 2)
        expense = round(sum(abs(t.amount) for t in txs if t.type == "expense"), 2)
        net = round(income - expense, 2)
        savings_rate = round((net / income * 100.0), 1) if income > 0 else 0.0
        pending = sum(1 for t in txs if t.needs_review)

        liquid = round(
            sum(a.current_balance for a in accounts if a.account_type in {"checking", "savings", "cash"}),
            2,
        )
        card_bill = round(
            sum(abs(a.current_balance) for a in accounts if a.account_type == "credit_card"),
            2,
        )
        debt_balance = round(sum(d.remaining_balance for d in debts), 2)
        debt_monthly = round(sum(d.monthly_payment for d in debts), 2)
        avg_exp = self._avg_monthly_expense_3m(month)
        net_worth = round(liquid + inv_summary.total_balance - card_bill - debt_balance, 2)

        emergency_current = sum(g.current_amount for g in goals if g.is_emergency_fund) + inv_summary.liquid_balance
        months_covered = round(emergency_current / avg_exp, 1) if avg_exp > 0 else 0.0

        by_cat: dict[str, float] = {}
        for t in txs:
            if t.type == "expense":
                by_cat[t.category_name] = by_cat.get(t.category_name, 0.0) + abs(t.amount)

        top_cats = [
            CleanCategoryBreakdown(
                category_name=name,
                total=round(val, 2),
                share_percent=round((val / expense * 100.0), 1) if expense > 0 else 0.0,
            )
            for name, val in sorted(by_cat.items(), key=lambda kv: kv[1], reverse=True)[:8]
        ]

        return CleanMonthlySummary(
            month=month,
            total_income=income,
            total_expense=expense,
            net_balance=net,
            savings_rate_percent=savings_rate,
            pending_review_count=pending,
            total_debt_balance=debt_balance,
            total_monthly_debt_payment=debt_monthly,
            total_liquid_balance=liquid,
            total_credit_card_bill=card_bill,
            total_investments=inv_summary.total_balance,
            net_worth=net_worth,
            monthly_yields=inv_summary.monthly_yields,
            avg_monthly_expense_3m=avg_exp,
            emergency_fund_months_covered=months_covered,
            top_categories=top_cats,
        )

    def build_snapshot(self, month: str | None = None, tx_limit: int = 120) -> CleanFinancialSnapshot:
        from app.services.analytics import compute_goal_links_summary, compute_goals_monthly_commitment
        from app.services.market_data import estimate_portfolio_yields, get_cached_bcb_rates

        ref_month = month or date.today().strftime("%Y-%m")
        inv_stmt = select(Investment).where(Investment.is_active.is_(True))
        if self.user_id is not None:
            inv_stmt = inv_stmt.where(Investment.user_id == self.user_id)
        raw_invs = list(self.db.scalars(inv_stmt).all())
        yields_est = estimate_portfolio_yields(raw_invs, get_cached_bcb_rates())

        if self.user_id is not None:
            links_summary = compute_goal_links_summary(self.db, self.user_id)
            yields_est["earmarked_for_goals"] = links_summary["earmarked_total"]
            yields_est["free_for_new_goals"] = links_summary["free_total"]
            goals_commitment = compute_goals_monthly_commitment(self.db, self.user_id, ref_month)
        else:
            goals_commitment = 0.0

        snapshot = CleanFinancialSnapshot(
            clean_copy_verified=True,
            month=ref_month,
            summary=self.get_monthly_summary(ref_month),
            accounts=self.get_clean_accounts(),
            budgets=self.get_clean_budgets(ref_month),
            debts=self.get_clean_debts(),
            goals=self.get_clean_goals(ref_month),
            investments_summary=self.get_clean_investments_summary(ref_month),
            investments=self.get_clean_investments(),
            transactions=self.get_clean_transactions(month=ref_month, limit=tx_limit),
            memories=self.get_clean_memories(),
            next_month_preview=self.get_next_month_preview(ref_month),
            avg_3m_by_category=self._avg_3m_by_category(ref_month),
            recurring_summary=self.get_clean_recurring_summary(ref_month),
            portfolio_yields=yields_est,
            goals_monthly_commitment=goals_commitment,
        )
        # Final mandatory outbound privacy gate
        assert_clean_payload(snapshot.model_dump(mode="json"), self.registry)
        return snapshot

    def sanitize_user_text(self, text: str) -> str:
        cleaned = scrub_pii_text(text, self.registry)
        assert_clean_payload(cleaned, self.registry)
        return cleaned
