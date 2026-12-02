"""公网部署时的单密码访问保护。

本地开发不设 `FIN_ACCESS_PASSWORD` 时中间件直接放行；部署到公网必须设置，
否则任何拿到网址的人都能读写同一份项目与学习档案。
"""

from __future__ import annotations

import base64
import binascii
import secrets

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import PlainTextResponse

# 健康检查需要免密，平台用它判断服务是否启动。
PUBLIC_PATHS = {"/api/health"}


def auth_required(path: str, password: str) -> bool:
    return bool(password) and path not in PUBLIC_PATHS


def password_ok(header: str, password: str) -> bool:
    """校验 `Authorization: Basic ...`；密码为空时视为未启用鉴权。"""
    if not password:
        return True
    if not header.startswith("Basic "):
        return False
    try:
        raw = base64.b64decode(header[6:], validate=True).decode("utf-8")
        _, _, supplied = raw.partition(":")
    except (binascii.Error, UnicodeDecodeError):
        return False
    # compare_digest 对 str 只接受 ASCII；中文密码要先编码成 bytes，
    # 否则登录后会抛 TypeError，表现为 401 之后紧跟 500。
    return secrets.compare_digest(supplied.encode("utf-8"), password.encode("utf-8"))


class AccessPasswordMiddleware(BaseHTTPMiddleware):
    def __init__(self, app, password: str = ""):
        super().__init__(app)
        self.password = password

    async def dispatch(self, request, call_next):
        if not auth_required(request.url.path, self.password):
            return await call_next(request)
        if password_ok(request.headers.get("authorization", ""), self.password):
            return await call_next(request)

        return PlainTextResponse(
            "需要访问密码",
            status_code=401,
            headers={"WWW-Authenticate": 'Basic realm="FinMetrics Tutor"'},
        )
