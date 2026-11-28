import json
import re
from dataclasses import dataclass
from time import monotonic

import httpx
from pydantic import ValidationError

from app.config import BACKEND, Settings
from app.schemas import Draft


@dataclass
class ProviderResult:
    draft: Draft | None = None
    error: str | None = None
    retryable: bool = False
    request_id: str | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    elapsed_ms: int = 0


def valid_id(value) -> str | None:
    if isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_.-]{1,100}", value):
        return value
    return None


def token_count(value) -> int | None:
    return value if type(value) is int and value >= 0 else None


class DeepSeek:
    def __init__(self, settings: Settings):
        self.settings = settings

    def generate(self, sample: list[int | str], excerpt: str | None, kind: str = "read_output") -> ProviderResult:
        started = monotonic()
        try:
            return self._generate(sample, excerpt, kind, started)
        except (httpx.TimeoutException, httpx.TransportError):
            return ProviderResult(error="model_unavailable", retryable=True,
                                  elapsed_ms=int((monotonic() - started) * 1000))
        except (OSError, ValueError, TypeError, httpx.InvalidURL):
            return ProviderResult(error="model_config_invalid",
                                  elapsed_ms=int((monotonic() - started) * 1000))

    def _generate(self, sample, excerpt, kind, started):
        config = self.settings
        if config.deepseek_base_url.rstrip("/") != "https://api.deepseek.com" or config.deepseek_model != "deepseek-flash":
            return ProviderResult(error="model_config_invalid")
        filename = "read_output_v1.txt" if kind == "read_output" else "exercise_v2.txt"
        prompt = (BACKEND / "app" / "prompts" / filename).read_text(encoding="utf-8")
        with httpx.Client(timeout=config.model_timeout_seconds, follow_redirects=False, trust_env=False) as client:
            response = client.post(
                f"{config.deepseek_base_url.rstrip('/')}/chat/completions",
                headers={"Authorization": f"Bearer {config.deepseek_api_key.get_secret_value().strip()}"},
                json={
                    "model": config.deepseek_model,
                    "messages": [
                        {"role": "system", "content": prompt},
                        {"role": "user", "content": json.dumps(
                            {"type": kind, "synthetic_input": sample, "approved_reference": excerpt}, ensure_ascii=False,
                        )},
                    ],
                    "thinking": {"type": "disabled"},
                    "response_format": {"type": "json_object"},
                    "max_tokens": config.model_max_output_tokens,
                    "stream": False,
                },
            )
        elapsed = int((monotonic() - started) * 1000)
        result = ProviderResult(request_id=valid_id(response.headers.get("x-request-id")), elapsed_ms=elapsed)
        if response.status_code != 200:
            result.retryable = response.status_code == 429 or response.status_code >= 500
            result.error = "model_unavailable" if result.retryable else "model_rejected"
            return result
        try:
            data = response.json()
            result.request_id = result.request_id or valid_id(data.get("id"))
            usage = data.get("usage") or {}
            result.input_tokens = token_count(usage.get("prompt_tokens"))
            result.output_tokens = token_count(usage.get("completion_tokens"))
            choice = data["choices"][0]
            if choice["finish_reason"] != "stop":
                raise ValueError("Incomplete response")
            result.draft = Draft.model_validate_json(choice["message"]["content"])
        except (AttributeError, KeyError, IndexError, TypeError, ValueError, ValidationError):
            result.error = "model_format"
            result.retryable = True
        return result
