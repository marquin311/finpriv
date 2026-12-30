import csv
import hashlib
import io
import re
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.ai import SyncLog
from app.models.finance import Account, Transaction
from app.privacy.sanitizer import normalize_text
from app.services.categorizer import CategorizationService


def _decode_bytes(content: bytes) -> str:
    for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            return content.decode(enc)
        except UnicodeDecodeError:
            continue
    return content.decode("latin-1", errors="replace")


def _parse_amount(raw: str) -> Decimal:
    s = (raw or "").strip()
    if not s:
        return Decimal("0.00")
    s = re.sub(r"[R$\s]", "", s)
    # Detect Brazilian format: 1.234,56 or -123,45
    if "," in s and "." in s:
        if s.rfind(",") > s.rfind("."):
            s = s.replace(".", "").replace(",", ".")
        else:
            s = s.replace(",", "")
    elif "," in s:
        s = s.replace(",", ".")
    try:
        return Decimal(s).quantize(Decimal("0.01"))
    except InvalidOperation:
        return Decimal("0.00")


def _parse_date(raw: str) -> date | None:
    s = (raw or "").strip()
    if not s:
        return None
    # OFX format: 20261215120000[-3:BRT]
    m_ofx = re.match(r"^(\d{4})(\d{2})(\d{2})", s)
    if m_ofx:
        return date(int(m_ofx.group(1)), int(m_ofx.group(2)), int(m_ofx.group(3)))
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%Y/%m/%d", "%d/%m/%y"):
        try:
            return datetime.strptime(s[:10], fmt).date()
        except ValueError:
            continue
    return None


def _hash_external_id(prefix: str, account_id: int, tx_date: date, amount: Decimal, desc: str) -> str:
    digest = hashlib.sha256(f"{account_id}|{tx_date.isoformat()}|{amount}|{desc.strip()}".encode("utf-8")).hexdigest()[:24]
    return f"{prefix}:{account_id}:{digest}"


def _extract_ofx_tag(block: str, tag: str) -> str:
    # Matches both XML <TAG>value</TAG> and SGML <TAG>value\n
    m = re.search(rf"<{tag}>\s*([^<\r\n]+)", block, flags=re.IGNORECASE)
    return m.group(1).strip() if m else ""


def parse_ofx_bytes(content: bytes) -> list[dict]:
    """Resilient pure-Python OFX parser supporting Brazilian bank SGML and XML formats."""
    text = _decode_bytes(content)
    blocks = re.split(r"(?i)<STMTTRN>", text)[1:]
    parsed: list[dict] = []

    for block in blocks:
        end_split = re.split(r"(?i)</STMTTRN>", block, maxsplit=1)[0]
        dt_raw = _extract_ofx_tag(end_split, "DTPOSTED")
        amt_raw = _extract_ofx_tag(end_split, "TRNAMT")
        fitid = _extract_ofx_tag(end_split, "FITID")
        name = _extract_ofx_tag(end_split, "NAME")
        memo = _extract_ofx_tag(end_split, "MEMO")
        trntype = _extract_ofx_tag(end_split, "TRNTYPE").upper()

        tx_date = _parse_date(dt_raw)
        if not tx_date:
            continue

        amount = _parse_amount(amt_raw)
        description = " - ".join(part for part in (name, memo) if part).strip() or "Lançamento OFX"

        if amount > 0:
            tx_type = "income"
        elif amount < 0:
            tx_type = "expense"
        else:
            tx_type = "transfer"

        if trntype == "XFER" or ("pix" in normalize_text(description) and amount == 0):
            tx_type = "transfer"

        parsed.append(
            {
                "date": tx_date,
                "amount": amount,
                "type": tx_type,
                "description_raw": description,
                "counterparty_name": name or None,
                "fitid": fitid or None,
                "mcc_code": None,
            }
        )

    return parsed


def _find_column(headers: list[str], candidates: tuple[str, ...]) -> str | None:
    norm_map = {normalize_text(h).strip(): h for h in headers}
    for cand in candidates:
        if cand in norm_map:
            return norm_map[cand]
    for norm_h, orig_h in norm_map.items():
        if any(cand in norm_h for cand in candidates):
            return orig_h
    return None


def parse_csv_bytes(content: bytes) -> list[dict]:
    """Flexible CSV parser supporting Brazilian `;` and `,` delimiters and BR currency/date formats."""
    text = _decode_bytes(content)
    sample = text[:2048]
    delimiter = ";" if sample.count(";") >= sample.count(",") else ","

    reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)
    if not reader.fieldnames:
        return []

    headers = list(reader.fieldnames)
    date_col = _find_column(headers, ("data", "date", "dtposted", "lancamento"))
    desc_col = _find_column(headers, ("descricao", "description", "historico", "memo", "title", "estabelecimento"))
    amount_col = _find_column(headers, ("valor", "amount", "quantia", "total"))
    cp_col = _find_column(headers, ("contraparte", "counterparty", "favorecido", "nome", "destinatario"))
    doc_col = _find_column(headers, ("cpf", "cnpj", "documento", "document"))
    mcc_col = _find_column(headers, ("mcc", "mcc_code"))
    type_col = _find_column(headers, ("tipo", "type"))

    if not date_col or not amount_col:
        raise ValueError("CSV inválido: não foi possível identificar colunas de 'data' e 'valor'.")

    parsed: list[dict] = []
    for row in reader:
        tx_date = _parse_date(str(row.get(date_col, "")))
        if not tx_date:
            continue
        amount = _parse_amount(str(row.get(amount_col, "")))
        description = str(row.get(desc_col, "") if desc_col else "").strip() or "Lançamento CSV"
        raw_type = normalize_text(str(row.get(type_col, "") if type_col else ""))

        if raw_type in {"income", "receita", "entrada", "credito"}:
            tx_type = "income"
            amount = abs(amount)
        elif raw_type in {"expense", "despesa", "saida", "debito"}:
            tx_type = "expense"
            amount = -abs(amount)
        elif raw_type in {"transfer", "transferencia"}:
            tx_type = "transfer"
        else:
            tx_type = "income" if amount > 0 else ("expense" if amount < 0 else "transfer")

        parsed.append(
            {
                "date": tx_date,
                "amount": amount,
                "type": tx_type,
                "description_raw": description,
                "counterparty_name": (str(row.get(cp_col, "")).strip() or None) if cp_col else None,
                "counterparty_document": (str(row.get(doc_col, "")).strip() or None) if doc_col else None,
                "mcc_code": (str(row.get(mcc_col, "")).strip() or None) if mcc_col else None,
                "fitid": None,
            }
        )

    return parsed


def import_transactions_from_rows(
    db: Session,
    account: Account,
    rows: list[dict],
    source: str,
) -> dict:
    """Persist parsed rows idempotently, run categorization, update account balance, and log sync."""
    log = SyncLog(source=source, status="success", started_at=datetime.now(timezone.utc))
    db.add(log)
    categorizer = CategorizationService(db)

    existing_ext = set(
        db.scalars(
            select(Transaction.external_id).where(Transaction.external_id.is_not(None))
        ).all()
    )

    imported = 0
    skipped = 0
    balance_delta = Decimal("0.00")

    for row in rows:
        fitid = row.get("fitid")
        if fitid:
            ext_id = f"{source}:{account.id}:{fitid}"
        else:
            ext_id = _hash_external_id(
                source,
                account.id,
                row["date"],
                row["amount"],
                row["description_raw"],
            )

        if ext_id in existing_ext:
            skipped += 1
            continue

        tx = Transaction(
            account_id=account.id,
            date=row["date"],
            amount=row["amount"],
            type=row["type"],
            description_raw=row["description_raw"],
            counterparty_name=row.get("counterparty_name"),
            counterparty_document=row.get("counterparty_document"),
            mcc_code=row.get("mcc_code"),
            external_id=ext_id,
        )
        categorizer.apply_to_transaction(tx)
        db.add(tx)
        existing_ext.add(ext_id)
        imported += 1
        balance_delta += row["amount"]

    if imported > 0:
        account.current_balance = (account.current_balance or Decimal("0.00")) + balance_delta

    log.records_imported = imported
    log.records_skipped = skipped
    log.status = "success"
    log.finished_at = datetime.now(timezone.utc)
    db.commit()

    return {
        "source": source,
        "account_id": account.id,
        "imported": imported,
        "skipped": skipped,
        "total_parsed": len(rows),
    }
