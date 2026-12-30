from functools import lru_cache
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_ROOT = BACKEND_DIR.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(str(PROJECT_ROOT / ".env"), str(BACKEND_DIR / ".env")),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "FinPriv"
    environment: str = "development"

    # Database
    database_url: str = "sqlite:///./data/finance.db"

    # Auth & Security
    secret_key: str = "dev-only-insecure-secret-change-in-production-finpriv-2026"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 1440
    cookie_name: str = "finpriv_session"
    cookie_secure: bool = False
    cookie_samesite: str = "lax"
    login_max_attempts: int = 5
    login_lockout_minutes: int = 15

    # Default admin/demo user
    admin_email: str = "admin@finpriv.local"
    admin_password: str = "FinPriv@2026!"
    admin_name: str = "Usuário Local"
    seed_mock_data: bool = True

    # CORS
    cors_origins: str = (
        "http://localhost:5173,http://127.0.0.1:5173,"
        "http://localhost:4173,http://localhost:8080"
    )

    # AI Layer (Default: Google Gemini)
    ai_provider: str = "gemini"
    ai_mock_fallback: bool = True

    ai_provider_investigator: str = ""
    ai_model_investigator: str = "gemini-flash-latest"

    ai_provider_writer: str = ""
    ai_model_writer: str = "gemini-flash-latest"

    ai_provider_memory: str = ""
    ai_model_memory: str = "gemini-flash-lite-latest"

    gemini_api_key: str = ""
    groq_api_key: str = ""
    openrouter_api_key: str = ""
    anthropic_api_key: str = ""

    # Read-Only external API (MCP / Claude Desktop)
    readonly_api_key: str = "change-me-readonly-api-key-finpriv"

    # Optional B3 market data token (brapi.dev) for full FII/ETF/Stock quotes
    brapi_token: str = ""

    # Web Push Notifications (VAPID) & Serverless Cron
    vapid_public_key: str = ""
    vapid_private_key: str = ""
    vapid_subject: str = "mailto:admin@finpriv.local"
    cron_secret: str = ""

    # Open Finance (Pluggy) — accepts PLUGGY_CLIENT_ID/SECRET or CLIENT_ID/SECRET
    pluggy_client_id: str = ""
    pluggy_client_secret: str = ""
    client_id: str = ""
    client_secret: str = ""
    pluggy_webhook_secret: str = ""
    pluggy_webhook_url: str = ""
    pluggy_item_ids: str = ""
    pluggy_sync_hour: int = 6
    pluggy_sync_minute: int = 0

    @property
    def resolved_pluggy_client_id(self) -> str:
        return (self.pluggy_client_id or self.client_id or "").strip()

    @property
    def resolved_pluggy_client_secret(self) -> str:
        return (self.pluggy_client_secret or self.client_secret or "").strip()

    @property
    def cors_origins_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def pluggy_item_id_list(self) -> list[str]:
        return [i.strip() for i in self.pluggy_item_ids.split(",") if i.strip()]

    def resolved_provider(self, role: str) -> str:
        override = {
            "investigator": self.ai_provider_investigator,
            "writer": self.ai_provider_writer,
            "memory": self.ai_provider_memory,
        }.get(role, "")
        return (override or self.ai_provider or "gemini").strip().lower()

    def resolved_model(self, role: str) -> str:
        return {
            "investigator": self.ai_model_investigator,
            "writer": self.ai_model_writer,
            "memory": self.ai_model_memory,
        }[role].strip()


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
