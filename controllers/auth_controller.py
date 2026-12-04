from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field

from security.jwt import create_access_token, get_current_user, verify_password

router = APIRouter(prefix="/api/v1/auth", tags=["Authentication"])


class LoginRequest(BaseModel):
    username: str
    password: str = Field(min_length=1)


@router.post("/token", summary="Login and issue a JWT access token")
def login(payload: LoginRequest, request: Request):
    db = request.app.state.db_session_factory()
    try:
        from entities.user import User
        from sqlalchemy import select
        user = db.scalar(select(User).where(User.username == payload.username))
        if user is None or not user.is_active or not verify_password(payload.password, user.password_hash):
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED,
                                detail="Sai tên đăng nhập hoặc mật khẩu",
                                headers={"WWW-Authenticate": "Bearer"})
        token, expires_in = create_access_token(user.id, request.app.state.settings)
        return {"access_token": token, "token_type": "bearer", "expires_in": expires_in,
                "role": user.role, "username": user.username}
    finally:
        db.close()


@router.get("/me", summary="Return the signed-in account")
def me(user=Depends(get_current_user)):
    return {"id": user.id, "username": user.username, "role": user.role}
