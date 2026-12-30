from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.user import User
from app.schemas.auth import CredentialsUpdateRequest, LoginRequest, RegisterRequest, UserResponse
from app.security.auth import (
    clear_auth_cookie,
    create_access_token,
    get_current_user,
    hash_password,
    set_auth_cookie,
    verify_password,
)
from app.security.rate_limit import check_login_rate_limit, record_login_attempt

router = APIRouter(prefix="/auth", tags=["auth"])


def _client_ip(request: Request) -> str:
    forwarded = request.headers.get("X-Forwarded-For")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


@router.post("/login", response_model=UserResponse)
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    ip = _client_ip(request)
    identifier = payload.email.lower().strip()

    check_login_rate_limit(db, identifier=identifier, ip_address=ip)

    user = db.scalars(select(User).where(User.email == identifier)).first()
    if not user or not user.is_active or not verify_password(payload.password, user.password_hash):
        record_login_attempt(db, identifier=identifier, ip_address=ip, success=False)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="E-mail ou senha inválidos.",
        )

    record_login_attempt(db, identifier=identifier, ip_address=ip, success=True)
    token = create_access_token(user_id=user.id, email=user.email)
    set_auth_cookie(response, token)
    return user


@router.post("/register", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
def register(
    payload: RegisterRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    # Allow open registration only when database has no users yet (first-time setup).
    user_count = db.scalar(select(func.count(User.id))) or 0
    if user_count > 0:
        # Require authenticated session to create additional users
        get_current_user(request, db)

    email = payload.email.lower().strip()
    existing = db.scalars(select(User).where(User.email == email)).first()
    if existing:
        raise HTTPException(status_code=400, detail="Já existe um usuário com este e-mail.")

    user = User(
        email=email,
        full_name=payload.full_name.strip(),
        password_hash=hash_password(payload.password),
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    token = create_access_token(user_id=user.id, email=user.email)
    set_auth_cookie(response, token)
    return user


@router.post("/logout")
def logout(response: Response):
    clear_auth_cookie(response)
    return {"ok": True}


@router.get("/me", response_model=UserResponse)
def me(current_user: User = Depends(get_current_user)):
    return current_user


@router.put("/credentials", response_model=UserResponse)
def update_credentials(
    payload: CredentialsUpdateRequest,
    response: Response,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not verify_password(payload.current_password, current_user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Senha atual incorreta.",
        )

    if payload.new_email:
        new_email = payload.new_email.lower().strip()
        if new_email != current_user.email:
            existing = db.scalars(select(User).where(User.email == new_email)).first()
            if existing and existing.id != current_user.id:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Já existe outro usuário com este e-mail.",
                )
            current_user.email = new_email

    if payload.full_name:
        current_user.full_name = payload.full_name.strip()

    if payload.new_password:
        current_user.password_hash = hash_password(payload.new_password)

    db.commit()
    db.refresh(current_user)
    token = create_access_token(user_id=current_user.id, email=current_user.email)
    set_auth_cookie(response, token)
    return current_user
