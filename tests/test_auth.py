import base64

from app.auth import AccessPasswordMiddleware, auth_required, password_ok


def _basic(user: str, password: str) -> str:
    raw = f"{user}:{password}".encode("utf-8")
    return "Basic " + base64.b64encode(raw).decode("ascii")


def test_access_password_disabled_when_empty():
    assert password_ok("", "") is True
    assert auth_required("/", "") is False


def test_access_password_requires_header():
    assert password_ok("", "secret") is False
    assert password_ok("Bearer token", "secret") is False


def test_access_password_accepts_correct_password():
    assert password_ok(_basic("student", "secret"), "secret") is True


def test_access_password_rejects_wrong_password():
    assert password_ok(_basic("student", "wrong"), "secret") is False


def test_access_password_rejects_malformed_header():
    assert password_ok("Basic not-base64", "secret") is False


def test_access_password_accepts_non_ascii_password():
    # 中文密码曾触发 compare_digest 的 ASCII 限制，登录后直接 500。
    assert password_ok(_basic("student", "课堂密码"), "课堂密码") is True
    assert password_ok(_basic("student", "课堂密码"), "另一组密码") is False


def test_health_is_public_for_platform_probe():
    assert auth_required("/api/health", "secret") is False
    assert auth_required("/api/dashboard", "secret") is True


def test_middleware_is_registered_in_app():
    from app.main import app

    assert any(m.cls is AccessPasswordMiddleware for m in app.user_middleware)
