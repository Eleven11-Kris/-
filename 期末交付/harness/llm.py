"""OpenAI 兼容的大模型客户端。

harness 需要的不只是「发一句话」，还要拿到 usage、tool_calls 和可重试的错误，
所以没有复用 tutor/llm.py 的单轮 complete()，而是单独做一层薄封装。

支持的 provider：
- deepseek：DeepSeek 官方 API（默认 deepseek-chat）
- glm：智谱开放平台（默认 glm-4-flash）
- openai：OpenAI 兼容端点
- fin：沿用项目已有的 FIN_LLM_* 配置
"""

from __future__ import annotations

import json
import os
import ssl
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

_ENV_FILE = Path(__file__).resolve().parent.parent / ".env"
_CA_CANDIDATES = (
    "/etc/ssl/cert.pem",
    "/etc/ssl/certs/ca-certificates.crt",
    "/etc/pki/tls/certs/ca-bundle.crt",
    "/usr/local/etc/openssl/cert.pem",
)


def _load_dotenv() -> None:
    """只做最小解析，不覆盖已有环境变量。"""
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


def _ssl_context():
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


@dataclass
class Usage:
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0

    def add(self, other: "Usage") -> None:
        self.prompt_tokens += other.prompt_tokens
        self.completion_tokens += other.completion_tokens
        self.total_tokens += other.total_tokens

    def as_dict(self) -> dict:
        return {
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "total_tokens": self.total_tokens,
        }


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict


@dataclass
class LLMResponse:
    content: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    usage: Usage = field(default_factory=Usage)
    finish_reason: str = ""
    raw: dict = field(default_factory=dict)


@dataclass
class ProviderConfig:
    name: str
    base_url: str
    api_key: str
    model: str
    timeout: int = 120
    temperature: float = 0.2
    max_tokens: int = 2400
    input_price: float = 0.0  # 美元 / 百万 token
    output_price: float = 0.0

    @property
    def endpoint(self) -> str:
        base = self.base_url.rstrip("/")
        if base.endswith("/chat/completions"):
            return base
        return f"{base}/chat/completions"

    def cost(self, usage: Usage) -> float:
        return (
            usage.prompt_tokens / 1_000_000 * self.input_price
            + usage.completion_tokens / 1_000_000 * self.output_price
        )


PROVIDERS = {
    "deepseek": {
        "base_url": "https://api.deepseek.com/v1",
        "model": "deepseek-chat",
        "key_env": ("DEEPSEEK_API_KEY",),
        "input_price": 0.27,
        "output_price": 1.10,
    },
    "glm": {
        "base_url": "https://open.bigmodel.cn/api/paas/v4",
        "model": "glm-4-flash",
        "key_env": ("GLM_API_KEY", "ZHIPU_API_KEY"),
        # glm-4-air 约 ¥0.5/百万 token（智谱定价），按 1 USD ≈ 7.1 CNY 折算为美元估算；
        # 可用 GLM_INPUT_PRICE / GLM_OUTPUT_PRICE 覆盖精确值。
        "input_price": 0.07,
        "output_price": 0.07,
    },
    "openai": {
        "base_url": "https://api.openai.com/v1",
        "model": "gpt-4o-mini",
        "key_env": ("OPENAI_API_KEY",),
        "input_price": 0.15,
        "output_price": 0.60,
    },
}


def load_provider(name: str = "deepseek", model: str | None = None) -> ProviderConfig:
    name = (name or "deepseek").lower()
    if name == "fin":
        key = os.environ.get("FIN_LLM_API_KEY", "").strip()
        if not key:
            raise RuntimeError("未配置 FIN_LLM_API_KEY")
        return ProviderConfig(
            name="fin",
            base_url=os.environ.get("FIN_LLM_BASE_URL", "https://api.openai.com/v1"),
            api_key=key,
            model=model or os.environ.get("FIN_LLM_MODEL", "gpt-4o-mini"),
            timeout=int(os.environ.get("FIN_LLM_TIMEOUT", "120")),
            input_price=float(os.environ.get("FIN_LLM_INPUT_PRICE", "0")),
            output_price=float(os.environ.get("FIN_LLM_OUTPUT_PRICE", "0")),
        )

    preset = PROVIDERS.get(name)
    if preset is None:
        raise RuntimeError(f"未知 provider：{name}")

    key = ""
    for env_name in preset["key_env"]:
        key = os.environ.get(env_name, "").strip()
        if key:
            break
    # 兼容项目已有的 FIN_LLM_*：只在该 provider 的专用 key 缺失时使用
    if not key and name == "deepseek":
        key = os.environ.get("FIN_LLM_API_KEY", "").strip()
        if key:
            preset = {
                **preset,
                "base_url": os.environ.get("FIN_LLM_BASE_URL", preset["base_url"]),
                "model": os.environ.get("FIN_LLM_MODEL", preset["model"]),
            }
    if not key:
        envs = " / ".join(preset["key_env"])
        raise RuntimeError(f"未配置 {envs}；请写入 .env 或环境变量")

    return ProviderConfig(
        name=name,
        base_url=os.environ.get(f"{name.upper()}_BASE_URL", preset["base_url"]),
        api_key=key,
        model=model or os.environ.get(f"{name.upper()}_MODEL", preset["model"]),
        timeout=int(os.environ.get("HARNESS_LLM_TIMEOUT", "120")),
        temperature=float(os.environ.get("HARNESS_LLM_TEMPERATURE", "0.2")),
        max_tokens=int(os.environ.get("HARNESS_LLM_MAX_TOKENS", "3200")),
        input_price=float(os.environ.get(f"{name.upper()}_INPUT_PRICE", preset["input_price"])),
        output_price=float(os.environ.get(f"{name.upper()}_OUTPUT_PRICE", preset["output_price"])),
    )


class LLMError(RuntimeError):
    pass


class LLMClient:
    """一个尽量少依赖的 chat completions 客户端。"""

    def __init__(self, config: ProviderConfig):
        self.config = config

    def chat(
        self,
        messages: list[dict],
        *,
        tools: list[dict] | None = None,
        tool_choice: str | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> LLMResponse:
        payload: dict = {
            "model": self.config.model,
            "messages": messages,
            "temperature": self.config.temperature if temperature is None else temperature,
            "max_tokens": self.config.max_tokens if max_tokens is None else max_tokens,
        }
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = tool_choice or "auto"

        last_error: Exception | None = None
        for attempt in range(3):
            try:
                return self._post(payload)
            except _RetryableError as exc:
                last_error = exc
                time.sleep(2**attempt)
        raise LLMError(f"模型调用失败：{last_error}")

    def _post(self, payload: dict) -> LLMResponse:
        req = urllib.request.Request(
            self.config.endpoint,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.config.api_key}",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(
                req, timeout=self.config.timeout, context=_ssl_context()
            ) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="ignore")[:500]
            if exc.code in {429, 500, 502, 503, 504}:
                raise _RetryableError(f"HTTP {exc.code}：{detail}") from exc
            raise LLMError(f"模型接口返回 {exc.code}：{detail}") from exc
        except Exception as exc:
            raise _RetryableError(f"{type(exc).__name__}：{exc}") from exc

        try:
            choice = data["choices"][0]
            message = choice.get("message", {})
        except (KeyError, IndexError, TypeError) as exc:
            raise LLMError(f"模型返回格式异常：{str(data)[:300]}") from exc

        usage_raw = data.get("usage") or {}
        usage = Usage(
            prompt_tokens=int(usage_raw.get("prompt_tokens", 0) or 0),
            completion_tokens=int(usage_raw.get("completion_tokens", 0) or 0),
            total_tokens=int(usage_raw.get("total_tokens", 0) or 0),
        )
        if not usage.total_tokens:
            usage.total_tokens = usage.prompt_tokens + usage.completion_tokens

        calls: list[ToolCall] = []
        for tc in message.get("tool_calls") or []:
            fn = tc.get("function") or {}
            raw_args = fn.get("arguments") or "{}"
            try:
                args = json.loads(raw_args) if isinstance(raw_args, str) else dict(raw_args)
            except json.JSONDecodeError:
                # 模型偶尔输出破损 JSON：先试着从字符串里抠出最外层的 { ... }
                start, end = raw_args.find("{"), raw_args.rfind("}")
                if start >= 0 and end > start:
                    try:
                        args = json.loads(raw_args[start : end + 1])
                    except json.JSONDecodeError:
                        args = {"_raw": raw_args}
                else:
                    args = {"_raw": raw_args}
            calls.append(
                ToolCall(
                    id=str(tc.get("id") or f"call_{len(calls)}"),
                    name=str(fn.get("name") or ""),
                    arguments=args,
                )
            )

        return LLMResponse(
            content=(message.get("content") or "").strip(),
            tool_calls=calls,
            usage=usage,
            finish_reason=str(choice.get("finish_reason") or ""),
            raw=data,
        )


class _RetryableError(RuntimeError):
    pass
