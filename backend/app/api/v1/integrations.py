import json

import httpx
from fastapi import APIRouter, BackgroundTasks, Body, Depends, HTTPException, Request, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models.ai import SyncLog
from app.models.investments import PluggyItem
from app.models.user import User
from app.security.auth import get_current_user
from app.services.pluggy import PluggyService, process_pluggy_webhook_background
from app.services.reconciler import reconcile_internal_transfers

router = APIRouter(tags=["integrations"])


class ConnectTokenRequest(BaseModel):
    clientUserId: str | None = None
    itemId: str | None = None


class ConnectTokenResponse(BaseModel):
    accessToken: str


@router.get("/pluggy/status")
def pluggy_status(_: User = Depends(get_current_user)):
    service = PluggyService()
    return {"configured": service.is_configured()}


@router.post("/pluggy/connect-token", response_model=ConnectTokenResponse)
async def create_pluggy_connect_token(
    payload: ConnectTokenRequest = Body(default_factory=ConnectTokenRequest),
    current_user: User = Depends(get_current_user),
):
    service = PluggyService()
    if not service.is_configured():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Credenciais da Pluggy (PLUGGY_CLIENT_ID e PLUGGY_CLIENT_SECRET) não configuradas no .env do servidor.",
        )

    client_user_id = (payload.clientUserId or f"user-{current_user.id}").strip()
    try:
        access_token = await service.create_connect_token(
            client_user_id=client_user_id,
            item_id=payload.itemId,
        )
    except httpx.HTTPError:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Falha ao gerar Connect Token na API da Pluggy.",
        )

    return ConnectTokenResponse(accessToken=access_token)


@router.post("/pluggy/items/{item_id}/sync")
async def sync_pluggy_item(
    item_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    service = PluggyService()
    if not service.is_configured():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Credenciais da Pluggy não configuradas no .env do servidor.",
        )
    return await service.sync_item(db, item_id, user_id=current_user.id)


@router.post("/webhooks/pluggy")
async def pluggy_webhook(
    request: Request,
    background_tasks: BackgroundTasks,
):
    raw_body = await request.body()
    signature = request.headers.get("X-Pluggy-Signature") or request.headers.get("X-Webhook-Signature")
    service = PluggyService()
    if not service.verify_webhook_signature(raw_body, signature):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Assinatura de webhook inválida.")
    try:
        payload = json.loads(raw_body.decode("utf-8"))
    except Exception:
        raise HTTPException(status_code=400, detail="Payload JSON inválido.")
    if not isinstance(payload, dict) or not payload.get("event"):
        raise HTTPException(status_code=400, detail="Payload de webhook inválido: campo 'event' ausente.")

    # Respond HTTP 200 immediately (< 5s) and process sync/error asynchronously
    background_tasks.add_task(process_pluggy_webhook_background, payload)
    return {
        "received": True,
        "event": payload.get("event"),
        "eventId": payload.get("eventId"),
    }


@router.get("/pluggy/items")
def list_pluggy_items(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = db.scalars(
        select(PluggyItem)
        .where(PluggyItem.user_id == current_user.id)
        .order_by(PluggyItem.created_at.desc())
    ).all()
    return [
        {
            "id": r.id,
            "item_id": r.item_id,
            "connector_name": r.connector_name,
            "status": r.status,
            "last_synced_at": r.last_synced_at.isoformat() if r.last_synced_at else None,
        }
        for r in rows
    ]


@router.delete("/pluggy/items/{item_id}")
def delete_pluggy_item(
    item_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    row = db.scalars(
        select(PluggyItem).where(PluggyItem.item_id == item_id, PluggyItem.user_id == current_user.id)
    ).first()
    if not row:
        raise HTTPException(status_code=404, detail="Conexão Pluggy não encontrada.")
    db.delete(row)
    db.commit()
    return {"ok": True}


@router.post("/transactions/reconcile-transfers")
def run_reconcile_transfers(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    count = reconcile_internal_transfers(db, current_user.id)
    return {"ok": True, "reconciled": count}


@router.post("/sync/pluggy")
async def trigger_pluggy_sync(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    service = PluggyService()
    if not service.is_configured():
        return {
            "status": "skipped",
            "message": "Open Finance (Pluggy) não está configurado no .env. Use OFX/CSV ou lançamento manual.",
            "results": [],
        }
    stored_ids = [
        pi.item_id
        for pi in db.scalars(select(PluggyItem).where(PluggyItem.user_id == current_user.id)).all()
    ]
    if not stored_ids:
        stored_ids = await service.discover_existing_items(db, current_user.id)
    all_ids = list(dict.fromkeys([*stored_ids, *settings.pluggy_item_id_list]))
    results = []
    for item_id in all_ids:
        results.append(await service.sync_item(db, item_id, user_id=current_user.id))
    return {
        "status": "done",
        "items_count": len(all_ids),
        "imported": sum(r.get("imported", 0) for r in results),
        "investments_synced": sum(r.get("investments_synced", 0) for r in results),
        "transfers_reconciled": sum(r.get("transfers_reconciled", 0) for r in results),
        "results": results,
    }


@router.get("/sync/logs")
def list_sync_logs(
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = db.scalars(select(SyncLog).order_by(SyncLog.started_at.desc()).limit(30)).all()
    return [
        {
            "id": r.id,
            "source": r.source,
            "status": r.status,
            "records_imported": r.records_imported,
            "records_skipped": r.records_skipped,
            "error_message": r.error_message,
            "started_at": r.started_at,
            "finished_at": r.finished_at,
        }
        for r in rows
    ]
