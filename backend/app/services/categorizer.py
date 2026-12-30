import re
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.finance import CategorizationRule, Category, MccMapping, Transaction
from app.privacy.sanitizer import normalize_text

# Built-in fallback heuristics (always flagged for review since confidence < 0.75)
HEURISTIC_KEYWORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("Salário", ("salario", "pagamento folha", "folha pag", "holerite", "pro-labore")),
    ("Freelance", ("freelance", "consultoria", "nota fiscal", "honorarios")),
    ("Rendimentos", ("rendimento", "dividendo", "jcp", "tesouro direto")),
    ("Supermercado", ("mercado", "supermercado", "carrefour", "pao de acucar", "assai", "atacadao", "hortifruti", "extra hiperm")),
    ("Restaurantes & Delivery", ("ifood", "rappi", "restaurante", "padaria", "lanchonete", "pizzaria", "burger", "starbucks", "cafe ", "outback")),
    ("Transporte", ("uber", "99app", "99pop", "cabify", "posto ", "shell", "ipiranga", "combustivel", "estacionamento", "sem parar", "pedagio", "metro")),
    ("Saúde & Farmácia", ("farmacia", "drogaria", "drogasil", "droga raia", "pague menos", "unimed", "plano saude", "consulta", "laboratorio", "dentista")),
    ("Moradia", ("aluguel", "condominio", "iptu", "enel", "light", "cemig", "sabesp", "sanepar", "comgas", "claro", "vivo fibra", "tim fibra", "internet")),
    ("Lazer & Assinaturas", ("netflix", "spotify", "disney", "hbo", "max ", "prime video", "youtube", "steam", "playstation", "cinema", "smart fit", "academia", "bluefit")),
    ("Educação", ("udemy", "coursera", "alura", "faculdade", "escola", "curso", "livraria", "amazon books")),
    ("Compras", ("amazon", "mercado livre", "shopee", "shein", "magalu", "magazine luiza", "zara", "renner", "riachuelo", "apple", "kabum")),
    ("Dívidas & Parcelas", ("emprestimo", "financiamento", "consignado", "parcelamento", "juros")),
)


@dataclass
class CategorizationResult:
    category_id: int | None
    source: str
    confidence: float
    needs_review: bool


class CategorizationService:
    """Cascading transaction categorization: User Rules -> MCC -> Heuristics -> Review Queue."""

    def __init__(self, db: Session) -> None:
        self.db = db
        self._rules = list(
            db.scalars(
                select(CategorizationRule)
                .where(CategorizationRule.is_active.is_(True))
                .order_by(CategorizationRule.priority.asc(), CategorizationRule.id.asc())
            ).all()
        )
        self._mcc_map: dict[str, int] = {
            m.mcc_code.strip(): m.category_id
            for m in db.scalars(select(MccMapping)).all()
        }
        all_cats = list(db.scalars(select(Category)).all())
        self._categories_by_name: dict[str, int] = {
            normalize_text(c.name): c.id for c in all_cats
        }
        self._category_types: dict[int, str] = {c.id: c.type for c in all_cats}

    def categorize_fields(
        self,
        description_raw: str,
        counterparty_name: str | None = None,
        mcc_code: str | None = None,
        tx_type: str = "expense",
    ) -> CategorizationResult:
        # 1. Custom User Rules (highest priority)
        for rule in self._rules:
            target = {
                "description": description_raw or "",
                "counterparty": counterparty_name or "",
                "mcc": mcc_code or "",
            }.get(rule.match_field, description_raw or "")

            if self._matches_rule(target, rule.match_type, rule.pattern):
                return CategorizationResult(
                    category_id=rule.category_id,
                    source="rule",
                    confidence=0.95,
                    needs_review=False,
                )

        # 2. MCC Mapping
        if mcc_code and mcc_code.strip() in self._mcc_map:
            return CategorizationResult(
                category_id=self._mcc_map[mcc_code.strip()],
                source="mcc",
                confidence=0.85,
                needs_review=False,
            )

        # 3. Heuristic keyword match (low confidence -> flagged for review; never cross income/expense)
        combined = normalize_text(f"{description_raw or ''} {counterparty_name or ''}")
        for cat_name, keywords in HEURISTIC_KEYWORDS:
            if any(kw in combined for kw in keywords):
                cat_id = self._categories_by_name.get(normalize_text(cat_name))
                if cat_id is not None:
                    cat_type = self._category_types.get(cat_id)
                    if cat_type == "income" and tx_type == "expense":
                        continue
                    if cat_type == "expense" and tx_type == "income":
                        continue
                    return CategorizationResult(
                        category_id=cat_id,
                        source="heuristic",
                        confidence=0.65,
                        needs_review=True,
                    )

        # 4. Transfer fallback
        if tx_type == "transfer" or "pix" in combined or "ted " in combined or "doc enviado" in combined or "doc recebido" in combined:
            cat_id = self._categories_by_name.get(normalize_text("Transferências Pix"))
            if cat_id is not None:
                return CategorizationResult(
                    category_id=cat_id,
                    source="heuristic",
                    confidence=0.50,
                    needs_review=True,
                )

        # 5. Uncategorized -> Review Queue
        return CategorizationResult(
            category_id=None,
            source="uncategorized",
            confidence=0.0,
            needs_review=True,
        )

    def apply_to_transaction(self, tx: Transaction) -> Transaction:
        result = self.categorize_fields(
            description_raw=tx.description_raw,
            counterparty_name=tx.counterparty_name,
            mcc_code=tx.mcc_code,
            tx_type=tx.type,
        )
        tx.category_id = result.category_id
        tx.categorization_source = result.source
        tx.categorization_confidence = result.confidence
        tx.needs_review = result.needs_review
        return tx

    @staticmethod
    def _matches_rule(target: str, match_type: str, pattern: str) -> bool:
        if not target or not pattern:
            return False
        norm_target = normalize_text(target)
        norm_pattern = normalize_text(pattern)
        if match_type == "exact":
            return norm_target.strip() == norm_pattern.strip()
        if match_type == "regex":
            try:
                return re.search(pattern, target, flags=re.IGNORECASE) is not None
            except re.error:
                return False
        return norm_pattern in norm_target


def reapply_rules_to_pending(db: Session) -> int:
    """Re-run categorization rules on uncategorized or review-queue transactions."""
    service = CategorizationService(db)
    pending = list(
        db.scalars(
            select(Transaction).where(
                Transaction.categorization_source != "manual",
                Transaction.needs_review.is_(True),
            )
        ).all()
    )
    updated = 0
    for tx in pending:
        res = service.categorize_fields(
            tx.description_raw,
            tx.counterparty_name,
            tx.mcc_code,
            tx.type,
        )
        if res.source == "rule" and res.category_id is not None:
            tx.category_id = res.category_id
            tx.categorization_source = res.source
            tx.categorization_confidence = res.confidence
            tx.needs_review = res.needs_review
            updated += 1
    if updated:
        db.commit()
    return updated
