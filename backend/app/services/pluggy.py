import hashlib
import hmac
import logging
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.database import SessionLocal
from app.models.ai import SyncLog
from app.models.finance import Account, Transaction
from app.models.investments import Investment, PluggyItem
from app.models.user import User
from app.services.categorizer import CategorizationService
from app.services.reconciler import reconcile_internal_transfers

logger = logging.getLogger("finpriv.pluggy")
PLUGGY_BASE_URL = "https://api.pluggy.ai"


class PluggyService:
    """Decoupled Open Finance (Pluggy) client supporting webhooks and daily scheduled sync."""

    def __init__(self) -> None:
        self.client_id = settings.resolved_pluggy_client_id
        self.client_secret = settings.resolved_pluggy_client_secret
        self.webhook_secret = settings.pluggy_webhook_secret
        self.webhook_url = settings.pluggy_webhook_url

    def is_configured(self) -> bool:
        return bool(self.client_id and self.client_secret)

    def verify_webhook_signature(self, raw_body: bytes, signature: str | None) -> bool:
        if not self.webhook_secret:
            return True
        if not signature:
            return False
        expected = hmac.new(
            self.webhook_secret.encode("utf-8"),
            raw_body,
            hashlib.sha256,
        ).hexdigest()
        return hmac.compare_digest(expected, signature.strip())

    async def authenticate(self) -> str:
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.post(
                f"{PLUGGY_BASE_URL}/auth",
                json={"clientId": self.client_id, "clientSecret": self.client_secret},
            )
            resp.raise_for_status()
            return resp.json()["apiKey"]

    async def create_connect_token(
        self,
        client_user_id: str,
        item_id: str | None = None,
        webhook_url: str | None = None,
    ) -> str:
        if not self.is_configured():
            raise RuntimeError("Credenciais da Pluggy não configuradas no ambiente do servidor.")

        api_key = await self.authenticate()
        options: dict[str, object] = {
            "clientUserId": client_user_id,
            "avoidDuplicates": True,
        }
        effective_webhook = (webhook_url or self.webhook_url or "").strip()
        if effective_webhook:
            options["webhookUrl"] = effective_webhook

        body: dict[str, object] = {"options": options}
        if item_id:
            body["itemId"] = item_id

        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.post(
                f"{PLUGGY_BASE_URL}/connect_token",
                headers={"X-API-KEY": api_key, "Content-Type": "application/json"},
                json=body,
            )
            resp.raise_for_status()
            return resp.json()["accessToken"]

    async def fetch_item(self, api_key: str, item_id: str) -> dict | None:
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.get(
                    f"{PLUGGY_BASE_URL}/items/{item_id}",
                    headers={"X-API-KEY": api_key},
                )
                if resp.status_code >= 400:
                    return None
                return resp.json()
        except Exception:
            return None

    async def fetch_investments(self, api_key: str, item_id: str) -> list[dict]:
        """Fetch investments for an item (gracefully returns [] when unavailable/unsupported)."""
        try:
            async with httpx.AsyncClient(timeout=25.0) as client:
                resp = await client.get(
                    f"{PLUGGY_BASE_URL}/investments",
                    params={"itemId": item_id},
                    headers={"X-API-KEY": api_key},
                )
                if resp.status_code in {400, 403, 404, 410}:
                    return []
                resp.raise_for_status()
                return resp.json().get("results", [])
        except Exception:
            logger.warning("Pluggy investments fetch skipped for item=%s", item_id)
            return []

    @staticmethod
    def _map_asset_class(inv_type: str | None, subtype: str | None) -> tuple[str, bool]:
        t = str(inv_type or "").upper()
        st = str(subtype or "").upper()
        if st == "REAL_ESTATE_FUND":
            return "real_estate", False
        if t == "FIXED_INCOME":
            return "fixed_income", st in {"CDB", "TREASURY", "LCI", "LCA", "LC", ""}
        if t == "EQUITY":
            return "equity", False
        if t == "ETF":
            return "etf", False
        if t == "MUTUAL_FUND":
            return "mutual_fund", st == "FIXED_INCOME_FUND"
        if t == "SECURITY":
            return "pension", False
        return "other", False

    async def fetch_accounts(self, api_key: str, item_id: str) -> list[dict]:
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.get(
                f"{PLUGGY_BASE_URL}/accounts",
                params={"itemId": item_id},
                headers={"X-API-KEY": api_key},
            )
            resp.raise_for_status()
            return resp.json().get("results", [])

    async def fetch_account_by_id(self, api_key: str, account_id: str) -> dict | None:
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.get(
                    f"{PLUGGY_BASE_URL}/accounts/{account_id}",
                    headers={"X-API-KEY": api_key},
                )
                if resp.status_code >= 400:
                    return None
                return resp.json()
        except Exception:
            return None

    async def discover_existing_items(self, db: Session, user_id: int) -> list[str]:
        """Recover Pluggy itemIds from already-imported Pluggy account UUIDs."""
        if not self.is_configured():
            return []
        accounts = list(
            db.scalars(
                select(Account).where(
                    Account.user_id == user_id,
                    Account.external_id.like("pluggy:%"),
                )
            ).all()
        )
        if not accounts:
            return []

        api_key = await self.authenticate()
        discovered: list[str] = []
        seen: set[str] = set()

        for acc in accounts:
            ext = acc.external_id or ""
            acc_uuid = ext.split("pluggy:", 1)[1].strip() if "pluggy:" in ext else ""
            if not acc_uuid:
                continue
            remote = await self.fetch_account_by_id(api_key, acc_uuid)
            item_id = (remote or {}).get("itemId")
            if not item_id or item_id in seen:
                continue
            seen.add(item_id)
            discovered.append(item_id)

            existing = db.scalars(
                select(PluggyItem).where(PluggyItem.item_id == item_id)
            ).first()
            if not existing:
                item_info = await self.fetch_item(api_key, item_id)
                connector_name = (
                    ((item_info or {}).get("connector") or {}).get("name")
                    or "Instituição Open Finance"
                )
                db.add(
                    PluggyItem(
                        user_id=user_id,
                        item_id=item_id,
                        connector_name=connector_name,
                        status="active",
                    )
                )

        if discovered:
            db.commit()
        return discovered

    async def fetch_transactions(self, api_key: str, account_id: str, from_date: str) -> list[dict]:
        """Fetch transactions from Pluggy v2 cursor-paginated endpoint."""
        all_results: list[dict] = []
        url = f"{PLUGGY_BASE_URL}/v2/transactions"
        params: dict[str, object] | None = {
            "accountId": account_id,
            "dateFrom": from_date,
        }
        headers = {"X-API-KEY": api_key}

        async with httpx.AsyncClient(timeout=30.0) as client:
            for _ in range(20):
                resp = await client.get(url, params=params, headers=headers)
                resp.raise_for_status()
                data = resp.json()
                all_results.extend(data.get("results", []))

                next_link = data.get("next")
                if not next_link or not isinstance(next_link, str):
                    break
                if next_link.startswith("http"):
                    url = next_link
                    params = None
                elif next_link.startswith("/"):
                    url = f"{PLUGGY_BASE_URL}{next_link}"
                    params = None
                elif next_link.startswith("?"):
                    url = f"{PLUGGY_BASE_URL}/v2/transactions{next_link}"
                    params = None
                else:
                    url = f"{PLUGGY_BASE_URL}/v2/transactions"
                    params = {
                        "accountId": account_id,
                        "dateFrom": from_date,
                        "after": next_link,
                    }

        return all_results

    async def sync_item(self, db: Session, item_id: str, user_id: int | None = None) -> dict:
        log = SyncLog(source="pluggy", status="running", started_at=datetime.now(timezone.utc))
        db.add(log)
        db.commit()

        if not self.is_configured():
            log.status = "skipped"
            log.error_message = "Chaves Pluggy não configuradas (modo OFX/CSV/Manual ativo)."
            log.finished_at = datetime.now(timezone.utc)
            db.commit()
            return {"status": "skipped", "imported": 0, "skipped": 0, "reason": log.error_message}

        target_user = (
            db.get(User, user_id)
            if user_id
            else db.scalars(select(User).order_by(User.id.asc())).first()
        )
        if not target_user:
            log.status = "error"
            log.error_message = "Nenhum usuário encontrado para associar contas Pluggy."
            log.finished_at = datetime.now(timezone.utc)
            db.commit()
            return {"status": "error", "imported": 0, "skipped": 0}

        try:
            api_key = await self.authenticate()
            item_info = await self.fetch_item(api_key, item_id)
            connector_name = (
                ((item_info or {}).get("connector") or {}).get("name")
                or "Instituição Open Finance"
            )

            # Persist PluggyItem so daily pull sync works without domain/webhooks/env editing
            pluggy_item = db.scalars(
                select(PluggyItem).where(PluggyItem.item_id == item_id)
            ).first()
            if not pluggy_item:
                pluggy_item = PluggyItem(
                    user_id=target_user.id,
                    item_id=item_id,
                    connector_name=connector_name,
                    status="syncing",
                )
                db.add(pluggy_item)
                db.flush()
            else:
                pluggy_item.connector_name = connector_name
                pluggy_item.status = "syncing"

            remote_accounts = await self.fetch_accounts(api_key, item_id)
            categorizer = CategorizationService(db)
            from_date = (date.today() - timedelta(days=90)).isoformat()

            imported = 0
            skipped = 0
            inv_synced = 0

            for ra in remote_accounts:
                ext_acc_id = f"pluggy:{ra['id']}"
                account = db.scalars(
                    select(Account).where(Account.external_id == ext_acc_id)
                ).first()
                acc_type = "credit_card" if ra.get("type") == "CREDIT" else "checking"

                if not account:
                    existing_count = len(list(db.scalars(select(Account)).all()))
                    alias = (
                        f"Cartao_{existing_count + 1}"
                        if acc_type == "credit_card"
                        else f"Banco_{chr(ord('A') + (existing_count % 26))}"
                    )
                    credit_data = ra.get("creditData") or {}
                    raw_bal = Decimal(str(ra.get("balance") or 0)).quantize(Decimal("0.01"))
                    norm_bal = -abs(raw_bal) if (acc_type == "credit_card" and raw_bal > 0) else raw_bal
                    credit_limit = Decimal(str(credit_data.get("creditLimit") or 0)).quantize(Decimal("0.01"))
                    due_raw = credit_data.get("balanceDueDate")
                    close_raw = credit_data.get("balanceCloseDate")
                    due_day = int(str(due_raw)[8:10]) if due_raw and len(str(due_raw)) >= 10 else None
                    close_day = int(str(close_raw)[8:10]) if close_raw and len(str(close_raw)) >= 10 else None

                    account = Account(
                        user_id=target_user.id,
                        name=ra.get("name") or "Conta Open Finance",
                        institution_name=ra.get("owner") or connector_name or ra.get("name") or "Instituição Open Finance",
                        account_type=acc_type,
                        account_number=ra.get("number"),
                        credit_limit=credit_limit,
                        closing_day=close_day,
                        due_day=due_day,
                        current_balance=norm_bal,
                        external_id=ext_acc_id,
                        clean_alias=alias,
                    )
                    db.add(account)
                    db.flush()
                else:
                    raw_bal = Decimal(str(ra.get("balance") if ra.get("balance") is not None else account.current_balance)).quantize(Decimal("0.01"))
                    account.current_balance = -abs(raw_bal) if (acc_type == "credit_card" and raw_bal > 0) else raw_bal
                    if acc_type == "credit_card":
                        credit_data = ra.get("creditData") or {}
                        if credit_data.get("creditLimit") is not None:
                            account.credit_limit = Decimal(str(credit_data["creditLimit"])).quantize(Decimal("0.01"))
                        if credit_data.get("balanceDueDate") and len(str(credit_data["balanceDueDate"])) >= 10:
                            account.due_day = int(str(credit_data["balanceDueDate"])[8:10])
                        if credit_data.get("balanceCloseDate") and len(str(credit_data["balanceCloseDate"])) >= 10:
                            account.closing_day = int(str(credit_data["balanceCloseDate"])[8:10])

                remote_txs = await self.fetch_transactions(api_key, ra["id"], from_date)
                for rt in remote_txs:
                    ext_tx_id = f"pluggy:{rt['id']}"
                    exists = db.scalars(
                        select(Transaction.id).where(Transaction.external_id == ext_tx_id)
                    ).first()
                    if exists:
                        skipped += 1
                        continue

                    amt = Decimal(str(rt.get("amount", 0))).quantize(Decimal("0.01"))
                    rt_type = str(rt.get("type") or "").upper()
                    if rt_type == "DEBIT":
                        amt = -abs(amt)
                    elif rt_type == "CREDIT":
                        amt = abs(amt)

                    tx_date = date.fromisoformat(str(rt["date"])[:10])
                    tx_type = "income" if amt > 0 else ("expense" if amt < 0 else "transfer")

                    payment_data = rt.get("paymentData") or {}
                    receiver = payment_data.get("receiver") or {}
                    doc_num = receiver.get("documentNumber") or {}
                    cc_meta = rt.get("creditCardMetadata") or {}

                    tx = Transaction(
                        account_id=account.id,
                        date=tx_date,
                        amount=amt,
                        type=tx_type,
                        description_raw=rt.get("description") or "Transação Open Finance",
                        counterparty_name=receiver.get("name"),
                        counterparty_document=doc_num.get("value"),
                        mcc_code=cc_meta.get("mcc"),
                        external_id=ext_tx_id,
                    )
                    categorizer.apply_to_transaction(tx)
                    db.add(tx)
                    imported += 1

            # Sync investments for this item
            remote_invs = await self.fetch_investments(api_key, item_id)
            inst_alias_map: dict[str, str] = {}
            existing_invs = list(
                db.scalars(select(Investment).where(Investment.user_id == target_user.id)).all()
            )
            for ei in existing_invs:
                inst_alias_map[ei.institution_raw.strip().lower()] = ei.clean_institution_alias

            for ri in remote_invs:
                ext_inv_id = f"pluggy:inv:{ri['id']}"
                asset_class, default_liquid = self._map_asset_class(ri.get("type"), ri.get("subtype"))
                inst_obj = ri.get("institution") or {}
                inst_name = str(inst_obj.get("name") or connector_name or "Corretora")
                inst_key = inst_name.strip().lower()
                if inst_key not in inst_alias_map:
                    idx = len(inst_alias_map)
                    inst_alias_map[inst_key] = f"Corretora_{chr(ord('A') + (idx % 26))}"
                inst_alias = inst_alias_map[inst_key]

                balance = Decimal(str(ri.get("balance") or 0)).quantize(Decimal("0.01"))
                orig_raw = ri.get("amountOriginal") or ri.get("amount") or balance
                invested = Decimal(str(orig_raw)).quantize(Decimal("0.01"))
                profit_raw = ri.get("amountProfit")
                profit = (
                    Decimal(str(profit_raw)).quantize(Decimal("0.01"))
                    if profit_raw is not None
                    else (balance - invested)
                )
                rate_val = ri.get("rate") if ri.get("rate") is not None else ri.get("annualRate")
                annual_rate = Decimal(str(rate_val)).quantize(Decimal("0.0001")) if rate_val is not None else None
                due_raw = ri.get("dueDate")
                due_dt = date.fromisoformat(str(due_raw)[:10]) if due_raw else None

                inv = db.scalars(
                    select(Investment).where(Investment.external_id == ext_inv_id)
                ).first()
                now_utc = datetime.now(timezone.utc)
                if not inv:
                    inv = Investment(
                        user_id=target_user.id,
                        external_id=ext_inv_id,
                        pluggy_item_id=item_id,
                        name=str(ri.get("name") or "Investimento Open Finance")[:200],
                        code=(str(ri.get("code"))[:40] if ri.get("code") else None),
                        institution_raw=inst_name[:160],
                        clean_institution_alias=inst_alias,
                        asset_class=asset_class,
                        subtype=(str(ri.get("subtype"))[:48] if ri.get("subtype") else None),
                        amount_invested=invested,
                        current_balance=balance,
                        profit_amount=profit,
                        annual_rate=annual_rate,
                        rate_type=(str(ri.get("rateType"))[:32] if ri.get("rateType") else None),
                        due_date=due_dt,
                        is_liquid=default_liquid,
                        last_synced_at=now_utc,
                        is_active=True,
                    )
                    db.add(inv)
                else:
                    inv.current_balance = balance
                    inv.amount_invested = invested
                    inv.profit_amount = profit
                    inv.annual_rate = annual_rate
                    inv.rate_type = (str(ri.get("rateType"))[:32] if ri.get("rateType") else inv.rate_type)
                    inv.due_date = due_dt or inv.due_date
                    inv.last_synced_at = now_utc
                    inv.is_active = True
                inv_synced += 1

            pluggy_item.status = "synced"
            pluggy_item.last_synced_at = datetime.now(timezone.utc)

            log.status = "success"
            log.records_imported = imported + inv_synced
            log.records_skipped = skipped
            log.finished_at = datetime.now(timezone.utc)
            db.commit()

            reconciled = reconcile_internal_transfers(db, target_user.id)
            try:
                from app.services.market_data import record_investment_snapshot

                record_investment_snapshot(db, target_user.id)
            except Exception:
                logger.warning("Failed to record investment snapshot after Pluggy sync")
            return {
                "status": "success",
                "imported": imported,
                "skipped": skipped,
                "investments_synced": inv_synced,
                "transfers_reconciled": reconciled,
            }

        except httpx.HTTPStatusError as exc:
            detail = f"{exc} | body={exc.response.text[:300]}"
            log.status = "error"
            log.error_message = detail[:500]
            log.finished_at = datetime.now(timezone.utc)
            db.commit()
            return {"status": "error", "imported": 0, "skipped": 0, "error": detail[:500]}

        except Exception as exc:
            log.status = "error"
            log.error_message = str(exc)[:500]
            log.finished_at = datetime.now(timezone.utc)
            db.commit()
            return {"status": "error", "imported": 0, "skipped": 0, "error": str(exc)}

    def handle_item_error(
        self,
        db: Session,
        item_id: str | None,
        error_info: object,
        event_id: str | None = None,
    ) -> dict:
        now = datetime.now(timezone.utc)
        msg = f"event={event_id or '-'} item={item_id or '-'} error={error_info}"[:500]
        db.add(
            SyncLog(
                source="pluggy",
                status="error",
                records_imported=0,
                records_skipped=0,
                error_message=msg,
                started_at=now,
                finished_at=now,
            )
        )
        db.commit()
        logger.warning("Pluggy item/error logged: %s", msg)
        return {"status": "error_logged", "item_id": item_id}

    async def handle_webhook(self, db: Session, payload: dict) -> dict:
        event = str(payload.get("event", ""))
        event_id = payload.get("eventId")
        data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
        item_id = payload.get("itemId") or data.get("itemId")

        logger.info(
            "Pluggy webhook received: event=%s eventId=%s itemId=%s",
            event,
            event_id,
            item_id,
        )

        if event in {"item/created", "item/updated", "transactions/created", "transactions/updated"} and item_id:
            return await self.sync_item(db, str(item_id))

        if event == "item/error":
            error_info = payload.get("error") or data.get("error")
            return self.handle_item_error(
                db,
                str(item_id) if item_id else None,
                error_info,
                event_id=str(event_id) if event_id else None,
            )

        return {"status": "ignored", "event": event}


async def process_pluggy_webhook_background(payload: dict) -> None:
    """Process Pluggy webhook events asynchronously with a fresh DB session."""
    db = SessionLocal()
    try:
        await PluggyService().handle_webhook(db, payload)
    except Exception:
        logger.exception("Unhandled error while processing Pluggy webhook in background")
    finally:
        db.close()
