import os
from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

# Force isolated test environment variables before importing app settings
os.environ["DATABASE_URL"] = "sqlite:///:memory:"
os.environ["SEED_MOCK_DATA"] = "true"
os.environ["AI_PROVIDER"] = "mock"
os.environ["READONLY_API_KEY"] = "test-readonly-key-123"
os.environ["SECRET_KEY"] = "test-secret-key-at-least-32-bytes-long"
os.environ["ADMIN_EMAIL"] = "admin@finpriv.local"
os.environ["ADMIN_PASSWORD"] = "FinPriv@2026!"

from app.config import get_settings  # noqa: E402
from app.database import Base, get_db  # noqa: E402
import app.models  # noqa: E402, F401
from app.seed import seed_database  # noqa: E402


@pytest.fixture()
def db_session() -> Generator[Session, None, None]:
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        future=True,
    )
    Base.metadata.create_all(bind=engine)
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)
    db = TestingSessionLocal()
    seed_database(db, force_mock=True)
    try:
        yield db
    finally:
        db.close()
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


@pytest.fixture()
def client(db_session: Session) -> Generator[TestClient, None, None]:
    from fastapi import FastAPI
    from app.api.v1.router import api_router

    get_settings.cache_clear()
    test_app = FastAPI()
    test_app.include_router(api_router)

    def _override_get_db():
        try:
            yield db_session
        finally:
            pass

    test_app.dependency_overrides[get_db] = _override_get_db
    with TestClient(test_app) as c:
        yield c


@pytest.fixture()
def auth_client(client: TestClient) -> TestClient:
    resp = client.post(
        "/api/v1/auth/login",
        json={"email": "admin@finpriv.local", "password": "FinPriv@2026!"},
    )
    assert resp.status_code == 200, resp.text
    return client
