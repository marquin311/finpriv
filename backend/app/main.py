from contextlib import asynccontextmanager
import logging

from fastapi import BackgroundTasks, Body, Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.integrations import (
    ConnectTokenRequest,
    ConnectTokenResponse,
    create_pluggy_connect_token,
    pluggy_webhook,
)
from app.api.v1.router import api_router
from app.config import settings
from app.database import Base, SessionLocal, engine
import app.models  # noqa: F401
from app.models.user import User
from app.security.auth import get_current_user
from app.seed import seed_database
from app.services.scheduler import start_scheduler, stop_scheduler

logging.basicConfig(level=logging.INFO)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Ensure schema exists (Alembic is primary; create_all guarantees safe startup in dev)
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        seed_database(db)
    finally:
        db.close()

    start_scheduler()
    try:
        yield
    finally:
        stop_scheduler()


app = FastAPI(
    title=f"{settings.app_name} API",
    version="0.1.0",
    description="Gestão Financeira Pessoal Privacy-by-Design com Cópia Limpa, IA de 3 papéis e MCP Read-Only.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["*"],
)

app.include_router(api_router)


@app.post("/api/connect-token", response_model=ConnectTokenResponse, tags=["integrations"])
async def connect_token_alias(
    payload: ConnectTokenRequest = Body(default_factory=ConnectTokenRequest),
    current_user: User = Depends(get_current_user),
):
    return await create_pluggy_connect_token(payload=payload, current_user=current_user)


@app.post("/api/webhooks/pluggy", tags=["integrations"])
async def pluggy_webhook_alias(
    request: Request,
    background_tasks: BackgroundTasks,
):
    return await pluggy_webhook(request=request, background_tasks=background_tasks)
