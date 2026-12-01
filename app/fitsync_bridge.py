"""FitSync 與足弓同站、同一對外 port 7777。

公開路徑（IIS 剝 /s115321503 後，或本機直連）：
  /dashboard/*  → 儀表板（/dashboard/api、/dashboard/static）
  /list/*       → 訓練清單（避開足弓 SPA 的 /menu）
  /callback     → LINE Messaging webhook

預設用 HTTP 轉到本機 FitSync（FITSYNC_UPSTREAM，預設 127.0.0.1:5000），
IIS 不必再開 5000。設 FITSYNC_INPROCESS=1 才同進程 import（需 ODBC／EasyOCR）。
"""
from __future__ import annotations

import importlib.util
import logging
import os
import sys
from pathlib import Path

import httpx
from starlette.requests import Request
from starlette.responses import Response
from starlette.types import ASGIApp, Message, Receive, Scope, Send

logger = logging.getLogger(__name__)

_DEFAULT_DIR = Path(r"C:\Users\admin\Desktop\FitSync-main\linebot_service")
FITSYNC_DIR = Path(os.getenv("FITSYNC_DIR", str(_DEFAULT_DIR))).resolve()
FITSYNC_UPSTREAM = (os.getenv("FITSYNC_UPSTREAM") or "http://127.0.0.1:5000").rstrip("/")
FITSYNC_INPROCESS = os.getenv("FITSYNC_INPROCESS", "").lower() in {"1", "true", "yes"}

_fitsync_app: ASGIApp | None = None
_fitsync_load_error: str | None = None


def _strip_student_prefix(path: str) -> str:
    for prefix in ("/s115321503",):
        if path == prefix:
            return "/"
        if path.startswith(prefix + "/"):
            return path[len(prefix) :] or "/"
    return path


def map_to_fitsync_path(path: str) -> str | None:
    """公開 path → FitSync 內部 path；非 FitSync 回 None。"""
    path = _strip_student_prefix(path)

    if path == "/callback" or path.startswith("/callback/"):
        return path

    if path == "/list" or path.startswith("/list/"):
        rest = path[len("/list") :] or "/"
        if rest in ("", "/"):
            return "/"
        if rest == "/index.html":
            return "/"
        return rest

    if path == "/dashboard" or path.startswith("/dashboard/"):
        rest = path[len("/dashboard") :] or "/"
        if rest in ("", "/"):
            return "/dashboard"
        if rest.startswith("/api") or rest.startswith("/static"):
            return rest
        return "/dashboard" + rest

    # 舊 LIFF Endpoint：/fitsync → 訓練清單；/fitsync/dashboard → 儀表板
    if path == "/fitsync" or path.startswith("/fitsync/"):
        rest = path[len("/fitsync") :] or "/"
        if rest in ("", "/"):
            return "/"
        if rest == "/index.html":
            return "/"
        if rest == "/dashboard" or rest.startswith("/dashboard/"):
            drest = rest[len("/dashboard") :] or "/"
            if drest in ("", "/"):
                return "/dashboard"
            if drest.startswith("/api") or drest.startswith("/static"):
                return drest
            return "/dashboard" + drest
        if rest.startswith("/api") or rest.startswith("/static"):
            return rest
        return rest

    return None


def _load_fitsync_app() -> ASGIApp | None:
    global _fitsync_app, _fitsync_load_error
    if not FITSYNC_INPROCESS:
        return None
    if _fitsync_app is not None:
        return _fitsync_app
    if _fitsync_load_error is not None:
        return None

    main_py = FITSYNC_DIR / "main.py"
    if not main_py.is_file():
        _fitsync_load_error = f"找不到 {main_py}"
        logger.warning("FitSync 同進程載入略過：%s", _fitsync_load_error)
        return None

    try:
        from dotenv import load_dotenv

        load_dotenv(FITSYNC_DIR / ".env", override=False)
        root = str(FITSYNC_DIR)
        if root not in sys.path:
            sys.path.insert(0, root)

        spec = importlib.util.spec_from_file_location("fitsync_linebot_main", main_py)
        if spec is None or spec.loader is None:
            raise RuntimeError("無法建立 fitsync module spec")
        mod = importlib.util.module_from_spec(spec)
        sys.modules["fitsync_linebot_main"] = mod
        prev = os.getcwd()
        try:
            os.chdir(root)
            spec.loader.exec_module(mod)
        finally:
            os.chdir(prev)

        _fitsync_app = mod.app
        logger.info("FitSync 已同進程掛載自 %s", FITSYNC_DIR)
        return _fitsync_app
    except Exception as exc:  # noqa: BLE001
        _fitsync_load_error = str(exc)
        logger.exception("FitSync 同進程載入失敗：%s", exc)
        return None


async def _proxy_upstream(request: Request, fitsync_path: str) -> Response:
    url = f"{FITSYNC_UPSTREAM}{fitsync_path}"
    if request.url.query:
        url = f"{url}?{request.url.query}"
    headers = {
        k: v
        for k, v in request.headers.items()
        if k.lower() not in {"host", "content-length"}
    }
    body = await request.body()
    async with httpx.AsyncClient(follow_redirects=False, timeout=120.0) as client:
        upstream = await client.request(
            request.method,
            url,
            headers=headers,
            content=body,
        )
    excluded = {"content-encoding", "transfer-encoding", "content-length", "connection"}
    out_headers = {
        k: v for k, v in upstream.headers.items() if k.lower() not in excluded
    }
    return Response(
        content=upstream.content,
        status_code=upstream.status_code,
        headers=out_headers,
    )


class FitsyncDispatchMiddleware:
    """最外層：命中 /dashboard、/list、/callback 就進 FitSync。"""

    def __init__(self, app: ASGIApp):
        self.app = app
        if FITSYNC_INPROCESS:
            _load_fitsync_app()
        else:
            logger.info(
                "FitSync 路徑 /dashboard /list /callback → %s",
                FITSYNC_UPSTREAM,
            )

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        path = scope.get("path") or ""
        mapped = map_to_fitsync_path(path)
        if mapped is None:
            await self.app(scope, receive, send)
            return

        fitsync = _load_fitsync_app()
        if fitsync is not None:
            new_scope = dict(scope)
            new_scope["path"] = mapped
            new_scope["raw_path"] = mapped.encode("utf-8")
            new_scope["root_path"] = ""
            prev = os.getcwd()
            try:
                if FITSYNC_DIR.is_dir():
                    os.chdir(FITSYNC_DIR)
                await fitsync(new_scope, receive, send)
            finally:
                os.chdir(prev)
            return

        if FITSYNC_UPSTREAM:
            request = Request(scope, receive)
            try:
                response = await _proxy_upstream(request, mapped)
            except httpx.HTTPError as exc:
                response = Response(
                    f"FitSync upstream 無法連線（{FITSYNC_UPSTREAM}）：{exc}",
                    status_code=502,
                    media_type="text/plain; charset=utf-8",
                )
            await response(scope, receive, send)
            return

        response = Response(
            "FitSync 未設定 FITSYNC_UPSTREAM。",
            status_code=503,
            media_type="text/plain; charset=utf-8",
        )
        await response(scope, receive, send)
