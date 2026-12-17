import os
import time

import httpx
from authlib.integrations.starlette_client import OAuth
from dotenv import load_dotenv
from fastapi import APIRouter, Depends, HTTPException, Request, status
from starlette.responses import JSONResponse, RedirectResponse, Response

from app.core.security import COOKIE_NAME, create_access_token, get_current_member
from app.repositories import member as member_repo
from app.schemas.member import LineLiffLogin, MemberProfile, MemberProfileUpdate

load_dotenv()

router = APIRouter(prefix="/auth", tags=["auth"])
LINE_VERIFY_URL = "https://api.line.me/oauth2/v2.1/verify"

_oauth = OAuth()
_client_id = os.getenv("GOOGLE_CLIENT_ID")
_client_secret = os.getenv("GOOGLE_CLIENT_SECRET")
if _client_id and _client_secret:
    _oauth.register(
        name="google",
        client_id=_client_id,
        client_secret=_client_secret,
        server_metadata_url="https://accounts.google.com/.well-known/openid-configuration",
        client_kwargs={"scope": "openid email profile"},
    )


def _redirect_uri() -> str:
    uri = os.getenv("GOOGLE_REDIRECT_URI", "").strip()
    if not uri:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Google login is not configured")
    return uri


def _cookie_secure() -> bool:
    return os.getenv("AUTH_COOKIE_SECURE", "true").lower() == "true"


def _verified(value) -> bool:
    if isinstance(value, bool):
        return value
    return str(value).lower() == "true"


@router.get("/google/login")
async def google_login(request: Request):
    if not hasattr(_oauth, "google"):
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Google login is not configured")
    return await _oauth.google.authorize_redirect(request, _redirect_uri())


@router.get("/google/callback", include_in_schema=False)
async def google_callback(request: Request):
    if not hasattr(_oauth, "google"):
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Google login is not configured")
    try:
        token = await _oauth.google.authorize_access_token(request)
    except Exception:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Google login failed")
    user = token.get("userinfo") or {}
    google_sub = user.get("sub")
    email = user.get("email")
    if not google_sub or not email or not _verified(user.get("email_verified")):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Google account is not verified")
    saved = member_repo.upsert_google_member(
        google_sub=google_sub,
        email=email,
        name=user.get("name"),
        picture=user.get("picture"),
        email_verified=True,
    )
    destination = os.getenv("AUTH_SUCCESS_REDIRECT_URL", "/")
    # 每次登入換一個網址，瀏覽器就不會拿快取裡的舊首頁；前端 router 會把參數拿掉。
    separator = "&" if "?" in destination else "?"
    destination = f"{destination}{separator}login={int(time.time())}"
    response = RedirectResponse(url=destination, status_code=status.HTTP_303_SEE_OTHER)
    response.set_cookie(
        key=COOKIE_NAME,
        value=create_access_token(saved["id"]),
        httponly=True,
        secure=_cookie_secure(),
        samesite="lax",
        max_age=int(os.getenv("ACCESS_TOKEN_EXPIRE_SECONDS", "28800")),
        path="/",
    )
    return response


@router.post("/line/liff")
async def line_liff_login(body: LineLiffLogin) -> JSONResponse:
    """LIFF：前端送 id_token → 向 LINE 驗證 → 寫 member.line_user_id → 設 JWT Cookie。"""
    channel_id = os.getenv("LINE_LOGIN_CHANNEL_ID", "").strip()
    if not channel_id:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="LINE login is not configured (LINE_LOGIN_CHANNEL_ID)",
        )
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            res = await client.post(
                LINE_VERIFY_URL,
                data={"id_token": body.id_token, "client_id": channel_id},
            )
    except httpx.HTTPError:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="LINE verify failed")
    if res.status_code != 200:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid LINE id_token")
    payload = res.json()
    line_user_id = payload.get("sub")
    if not line_user_id:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="LINE token missing sub")
    saved = member_repo.upsert_line_member(
        line_user_id=line_user_id,
        email=payload.get("email"),
        name=payload.get("name"),
        picture=payload.get("picture"),
    )
    response = JSONResponse({"ok": True, "member": saved})
    response.set_cookie(
        key=COOKIE_NAME,
        value=create_access_token(saved["id"]),
        httponly=True,
        secure=_cookie_secure(),
        samesite="lax",
        max_age=int(os.getenv("ACCESS_TOKEN_EXPIRE_SECONDS", "28800")),
        path="/",
    )
    return response


@router.get("/me", response_model=MemberProfile)
def read_current_member(member: dict = Depends(get_current_member)) -> dict:
    return member


@router.patch("/me", response_model=MemberProfile)
def update_current_member(
    body: MemberProfileUpdate,
    member: dict = Depends(get_current_member),
) -> dict:
    display_name = body.display_name.strip()
    if len(display_name) < 2:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Display name too short",
        )
    updated = member_repo.update_display_name(member["id"], display_name)
    if updated is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    return updated


@router.post("/logout")
def logout() -> Response:
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    # 必須和 set_cookie 的 path / Secure / HttpOnly / SameSite 一致，瀏覽器才會刪掉。
    response.delete_cookie(
        COOKIE_NAME,
        path="/",
        secure=_cookie_secure(),
        httponly=True,
        samesite="lax",
    )
    return response
