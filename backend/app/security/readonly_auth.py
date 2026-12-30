import hmac

from fastapi import Header, HTTPException, status

from app.config import settings


def verify_readonly_api_key(
    x_readonly_api_key: str | None = Header(default=None, alias="X-Readonly-Api-Key"),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> str:
    expected = (settings.readonly_api_key or "").strip()
    if not expected:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="READONLY_API_KEY não configurada no servidor.",
        )

    provided = (x_readonly_api_key or "").strip()
    if not provided and authorization:
        parts = authorization.split(" ", 1)
        if len(parts) == 2 and parts[0].lower() == "bearer":
            provided = parts[1].strip()

    if not provided:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token de acesso somente leitura ausente. Envie X-Readonly-Api-Key ou Bearer token.",
        )

    if not hmac.compare_digest(provided, expected):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="READONLY_API_KEY inválida.",
        )

    return provided
