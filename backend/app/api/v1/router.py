from fastapi import APIRouter

from app.api.v1 import (
    accounts,
    ai,
    auth,
    categories,
    dashboard,
    integrations,
    investments,
    notifications,
    planning,
    readonly,
    settings,
    transactions,
)

api_router = APIRouter(prefix="/api/v1")


@api_router.get("/health", tags=["health"])
def health():
    return {"status": "ok", "privacy_mode": "clean-copy-strict"}


api_router.include_router(auth.router)
api_router.include_router(accounts.router)
api_router.include_router(categories.router)
api_router.include_router(transactions.router)
api_router.include_router(planning.router)
api_router.include_router(investments.router)
api_router.include_router(dashboard.router)
api_router.include_router(integrations.router)
api_router.include_router(notifications.router)
api_router.include_router(settings.router)
api_router.include_router(ai.router)
api_router.include_router(readonly.router)
