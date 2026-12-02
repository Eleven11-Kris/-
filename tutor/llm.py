"""语言模型接入层。

只依赖标准库，避免为一个 HTTP 调用引入额外依赖。
支持任何 OpenAI 兼容端点（OpenAI / DeepSeek / 通义 / 本地 vLLM 等）。

重要设计：没有配置 API Key 时，整个产品仍然可用 ——
教学回答会退化为「结构化知识节点 + 模板」模式，
而不是直接报错。这样学生今天就能用，明天再配模型也行。
"""

from __future__ import annotations

import json
import os
import ssl
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

_ENV_FILE = Path(__file__).resolve().parent.parent / ".env"


def _load_dotenv() -> None:
    """读取项目根目录的 .env。不覆盖已有的环境变量。

    只做最小解析（KEY=VALUE、# 注释、成对引号），不引入 python-dotenv 依赖。
    """
    if not _ENV_FILE.exists():
        return
    try:
        for raw in _ENV_FILE.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, val = line.partition("=")
            key = key.strip()
            val = val.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = val
    except Exception:
        pass


_load_dotenv()


@dataclass
class LLMConfig:
    base_url: str
    api_key: str
    model: str
    timeout: int = 60
    temperature: float = 0.3
    max_tokens: int = 1600

    @property
    def endpoint(self) -> str:
        base = self.base_url.rstrip("/")
        if base.endswith("/chat/completions"):
            return base
        return f"{base}/chat/completions"


def load_config() -> LLMConfig | None:
    key = os.environ.get("FIN_LLM_API_KEY", "").strip()
    if not key:
        return None
    return LLMConfig(
        base_url=os.environ.get("FIN_LLM_BASE_URL", "https://api.openai.com/v1").strip(),
        api_key=key,
        model=os.environ.get("FIN_LLM_MODEL", "gpt-4o-mini").strip(),
        timeout=int(os.environ.get("FIN_LLM_TIMEOUT", "60")),
        temperature=float(os.environ.get("FIN_LLM_TEMPERATURE", "0.3")),
    )


class LLMError(RuntimeError):
    pass


_CA_CANDIDATES = (
    "/etc/ssl/cert.pem",
    "/etc/ssl/certs/ca-certificates.crt",
    "/etc/pki/tls/certs/ca-bundle.crt",
    "/usr/local/etc/openssl/cert.pem",
)


def _ssl_context():
    """挑一个真的有根证书的信任库。

    优先级：FIN_LLM_CA_BUNDLE（企业代理的根证书）→ certifi → 系统 CA 包。
    必须显式指定：有些 Python 构建（尤其 macOS 上 python.org 的版本）
    `get_default_verify_paths()` 返回的 cafile/capath 全是 None，
    于是每一次 HTTPS 都会报「self-signed certificate in certificate chain」，
    看起来像网络问题，其实是本地没有信任库。
    """
    bundle = os.environ.get("FIN_LLM_CA_BUNDLE", "").strip()
    if bundle and Path(bundle).exists():
        return ssl.create_default_context(cafile=bundle)

    try:
        import certifi  # type: ignore

        return ssl.create_default_context(cafile=certifi.where())
    except Exception:
        pass

    for path in _CA_CANDIDATES:
        if Path(path).exists():
            return ssl.create_default_context(cafile=path)
    return ssl.create_default_context()


def complete(
    system: str,
    messages: list[dict],
    *,
    config: LLMConfig | None = None,
    temperature: float | None = None,
    max_tokens: int | None = None,
) -> str:
    cfg = config or load_config()
    if cfg is None:
        raise LLMError("未配置语言模型：请设置 FIN_LLM_API_KEY")

    payload = {
        "model": cfg.model,
        "messages": [{"role": "system", "content": system}] + messages,
        "temperature": cfg.temperature if temperature is None else temperature,
        "max_tokens": max_tokens or cfg.max_tokens,
    }
    req = urllib.request.Request(
        cfg.endpoint,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {cfg.api_key}",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=cfg.timeout, context=_ssl_context()) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="ignore")[:400]
        raise LLMError(f"模型接口返回 {exc.code}：{detail}") from exc
    except Exception as exc:
        raise LLMError(f"模型调用失败：{exc}") from exc

    try:
        return data["choices"][0]["message"]["content"].strip()
    except (KeyError, IndexError) as exc:
        raise LLMError(f"模型返回格式异常：{str(data)[:300]}") from exc


def status() -> dict:
    cfg = load_config()
    if cfg is None:
        return {
            "configured": False,
            "mode": "offline",
            "hint": "未配置模型，当前使用「知识节点 + 模板」教学；设置 FIN_LLM_API_KEY 可启用自由讲解。",
        }
    return {
        "configured": True,
        "mode": "llm",
        "model": cfg.model,
        "base_url": cfg.base_url,
    }
