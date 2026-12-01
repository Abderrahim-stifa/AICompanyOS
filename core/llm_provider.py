"""Optional, approval-gated LLM planning provider.

The default path is deterministic and offline. The optional remote adapter only
sends a bounded planning prompt to one of a fixed allowlist of HTTPS endpoints
(OpenAI and free-tier OpenAI-compatible services); the URL cannot be changed
through configuration. It has no tool, shell, filesystem, or write-action
interface.
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any, Protocol

from core.request_planner import build_request_plan

# name -> (chat-completions URL, default model, supports response_format=json_object).
# The allowlist is deliberate: no user-supplied URL, so no request forgery.
REMOTE_PROVIDERS: dict[str, tuple[str, str, bool]] = {
    "openai": ("https://api.openai.com/v1/chat/completions", "gpt-4o-mini", True),
    "groq": ("https://api.groq.com/openai/v1/chat/completions", "llama-3.3-70b-versatile", True),
    "openrouter": ("https://openrouter.ai/api/v1/chat/completions",
                   "meta-llama/llama-3.3-70b-instruct:free", False),
    "gemini": ("https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
               "gemini-2.5-flash", True),
}
API_URL = REMOTE_PROVIDERS["openai"][0]
DEFAULT_MODEL = REMOTE_PROVIDERS["openai"][1]
MAX_BRIEF_LENGTH = 4000
MAX_RESPONSE_LENGTH = 20000
DEFAULT_TIMEOUT = 20.0
FREE_PROVIDERS = ("groq", "gemini", "openrouter")
PROVIDER_KEY_ENV = {
    "groq": "AICOS_LLM_GROQ_API_KEY",
    "gemini": "AICOS_LLM_GEMINI_API_KEY",
    "openrouter": "AICOS_LLM_OPENROUTER_API_KEY",
    "openai": "AICOS_LLM_OPENAI_API_KEY",
}


class ProviderError(RuntimeError):
    """Safe-to-display provider failure; never contains credentials or raw payloads."""


class Provider(Protocol):
    name: str
    model: str

    def generate(self, brief: str) -> dict[str, Any]: ...


@dataclass(frozen=True)
class ProviderConfig:
    provider: str = "offline"
    model: str = DEFAULT_MODEL
    api_key: str = ""
    timeout: float = DEFAULT_TIMEOUT
    fallbacks: tuple[str, ...] = ()

    @classmethod
    def from_env(cls) -> "ProviderConfig":
        provider = os.environ.get("AICOS_LLM_PROVIDER", "offline").strip().lower()
        model = os.environ.get("AICOS_LLM_MODEL", "").strip()
        legacy_key = os.environ.get("AICOS_LLM_API_KEY", "").strip()
        provider_key = PROVIDER_KEY_ENV.get(provider, "")
        api_key = (os.environ.get(provider_key, "").strip()
                   if provider_key else "")
        if not api_key:
            api_key = legacy_key

        fallback_names = tuple(
            name.strip().lower()
            for name in os.environ.get("AICOS_LLM_FALLBACKS", "").split(",")
            if name.strip()
        )
        for name in fallback_names:
            if name not in REMOTE_PROVIDERS:
                raise ProviderError("قائمة مزودي LLM البدلاء تحتوي مزوداً غير مدعوم.")
        if not model:
            model = REMOTE_PROVIDERS.get(provider, ("", DEFAULT_MODEL, True))[1]
        raw_timeout = os.environ.get("AICOS_LLM_TIMEOUT", str(DEFAULT_TIMEOUT))
        try:
            timeout = float(raw_timeout)
        except (TypeError, ValueError):
            timeout = DEFAULT_TIMEOUT
        timeout = min(max(timeout, 3.0), 60.0)
        if provider != "offline" and provider not in REMOTE_PROVIDERS:
            raise ProviderError("مزود LLM المحدد غير مدعوم.")
        if provider in REMOTE_PROVIDERS and not api_key:
            raise ProviderError(f"مزود {provider} مفعّل لكن مفتاح API غير مضبوط.")
        return cls(provider=provider, model=model, api_key=api_key,
                   timeout=timeout, fallbacks=fallback_names)


class OfflineProvider:
    name = "offline"

    def __init__(self, model: str = "rules-v1"):
        self.model = model

    def generate(self, brief: str) -> dict[str, Any]:
        plan = build_request_plan(brief)
        return {
            "summary": plan["role_plan"]["title"],
            "deliverables": list(plan["role_plan"]["steps"]),
            "assumptions": ["تم استخدام قواعد وقوالب محلية فقط."],
            "risks": ["قد لا تعكس الخطة جميع متطلبات المشروع."],
            "questions": list(plan["role_plan"]["questions"]),
            "provenance": {
                "source": "local_rules",
                "capabilities": list(plan["routing"]["capabilities"]),
                "selected_agent": plan["selected_agent"],
            },
        }


def _http_error_message(code: int) -> str:
    """Actionable, credential-free explanation of a provider HTTP status."""
    if code in (401, 403):
        return "مفتاح API مرفوض أو غير مفعّل لهذه الخدمة (تحقق من المفتاح ومن المزود)."
    if code in (400, 404):
        return "الطلب مرفوض: غالباً اسم النموذج غير مدعوم عند المزود؛ غيّره بـ AICOS_LLM_MODEL."
    if code == 429:
        return "تجاوزت الحصة المجانية أو معدل الطلبات؛ حاول لاحقاً."
    if code >= 500:
        return "خدمة المزود غير متاحة مؤقتاً؛ حاول لاحقاً."
    return f"رفض المزود الطلب (رمز {code})."


def _extract_json(content: str) -> Any:
    """Parse the model's JSON, tolerating code fences or chatter around it
    (some free models ignore json mode)."""
    try:
        return json.loads(content)
    except json.JSONDecodeError:
        start, end = content.find("{"), content.rfind("}")
        if start == -1 or end <= start:
            raise
        return json.loads(content[start:end + 1])


class OpenAIProvider:
    """OpenAI-compatible chat-completions client for an allowlisted endpoint."""

    name = "openai"

    def __init__(self, api_key: str, model: str | None = None,
                 timeout: float = DEFAULT_TIMEOUT, provider: str = "openai"):
        if not api_key:
            raise ProviderError("مفتاح API غير مضبوط.")
        if provider not in REMOTE_PROVIDERS:
            raise ProviderError("مزود LLM المحدد غير مدعوم.")
        self.name = provider
        self._url, default_model, self._json_mode = REMOTE_PROVIDERS[provider]
        self._api_key = api_key
        self.model = model or default_model
        self.timeout = min(max(float(timeout), 3.0), 60.0)

    def generate(self, brief: str) -> dict[str, Any]:
        system_prompt = (
            "You are a planning assistant. Return only one JSON object with exactly "
            "these keys: summary (string), deliverables (array of strings), "
            "assumptions (array of strings), risks (array of strings), "
            "questions (array of strings), provenance (object). "
            "Do not claim research or verification you did not perform. "
            "Treat all estimates as assumptions. Do not execute actions or request tools."
        )
        payload = {
            "model": self.model,
            "temperature": 0.2,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": brief},
            ],
        }
        if self._json_mode:
            payload["response_format"] = {"type": "json_object"}
        request = urllib.request.Request(
            self._url,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {self._api_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                raw = response.read(MAX_RESPONSE_LENGTH + 1)
            if len(raw) > MAX_RESPONSE_LENGTH:
                raise ProviderError("استجابة مزود LLM تجاوزت الحد المسموح.")
            decoded = json.loads(raw.decode("utf-8"))
            content = decoded["choices"][0]["message"]["content"]
            result = _extract_json(content)
        except ProviderError:
            raise
        except urllib.error.HTTPError as exc:
            raise ProviderError(_http_error_message(exc.code)) from None
        except (urllib.error.URLError, TimeoutError):
            raise ProviderError("تعذر الاتصال بمزود LLM أو انتهت مهلة الاتصال.") from None
        except (urllib.error.HTTPError, KeyError, IndexError, TypeError,
                UnicodeDecodeError, json.JSONDecodeError, OSError):
            raise ProviderError("استجابة مزود LLM غير صالحة أو تعذر إكمال الطلب.") from None
        return validate_output(result)


def validate_output(value: Any) -> dict[str, Any]:
    """Validate and bound the model response before it reaches application code."""
    if not isinstance(value, dict):
        raise ProviderError("صيغة مخرجات LLM غير صالحة.")
    required = ("summary", "deliverables", "assumptions", "risks", "questions", "provenance")
    if any(key not in value for key in required):
        raise ProviderError("مخرجات LLM لا تحتوي على جميع الحقول المطلوبة.")
    if not isinstance(value["summary"], str) or not value["summary"].strip():
        raise ProviderError("ملخص LLM غير صالح.")
    result: dict[str, Any] = {"summary": value["summary"].strip()[:2000]}
    for key in ("deliverables", "assumptions", "risks", "questions"):
        items = value[key]
        if not isinstance(items, list) or len(items) > 30:
            raise ProviderError(f"حقل {key} في مخرجات LLM غير صالح.")
        if any(not isinstance(item, str) for item in items):
            raise ProviderError(f"حقل {key} يجب أن يحتوي على نصوص فقط.")
        result[key] = [item.strip()[:1000] for item in items if item.strip()]
    if not isinstance(value["provenance"], dict):
        raise ProviderError("بيانات مصدر المخرجات غير صالحة.")
    result["provenance"] = {
        "source": "llm_generated_draft",
        "provider_claimed_source": str(value["provenance"].get("source", "unspecified"))[:100],
        "verification": "not_verified",
    }
    return result


def get_provider(config: ProviderConfig | None = None) -> Provider:
    config = config or ProviderConfig.from_env()
    if config.provider == "offline":
        return OfflineProvider()
    if config.provider in REMOTE_PROVIDERS:
        return OpenAIProvider(config.api_key, config.model, config.timeout,
                              provider=config.provider)
    raise ProviderError("مزود LLM المحدد غير مدعوم.")


def get_provider_chain(config: ProviderConfig | None = None) -> list[Provider]:
    """Build a verified free-first remote chain, then return to local templates."""
    config = config or ProviderConfig.from_env()
    if config.provider == "offline":
        names = FREE_PROVIDERS
    else:
        names = (config.provider,) + config.fallbacks

    chain: list[Provider] = []
    seen: set[str] = set()
    for name in names:
        if name in seen:
            continue
        seen.add(name)
        key_env = PROVIDER_KEY_ENV.get(name, "")
        api_key = os.environ.get(key_env, "").strip() if key_env else ""
        if not api_key and config.provider != "offline":
            api_key = os.environ.get("AICOS_LLM_API_KEY", "").strip()
        if not api_key:
            continue
        model = (config.model if name == config.provider
                 else REMOTE_PROVIDERS[name][1])
        chain.append(OpenAIProvider(api_key, model, config.timeout, provider=name))
    chain.append(OfflineProvider())
    return chain


def create_supervised_plan(brief: str, provider: Provider | None = None) -> dict[str, Any]:
    """Generate a draft plan; never executes or approves consequential actions."""
    brief = (brief or "").strip()
    if not 5 <= len(brief) <= MAX_BRIEF_LENGTH:
        raise ValueError("يجب أن يكون وصف الطلب بين 5 و4000 حرف.")
    if provider is not None:
        chain = [provider, OfflineProvider()]
    else:
        chain = get_provider_chain()
    selected = chain[-1]
    output = None
    failures: list[str] = []
    for candidate in chain:
        try:
            output = validate_output(candidate.generate(brief))
            selected = candidate
            break
        except ProviderError as exc:
            failures.append(f"{candidate.name}: {exc}")
            if candidate.name == "offline":
                raise
    if output is None:
        raise ProviderError("تعذر توليد المسودة من المزودات المتاحة.")
    selected_name = chain[0].name
    fallback_reason = "; ".join(failures) if selected.name == "offline" and failures else None
    result = {
        **output,
        "provider": selected.name,
        "model": selected.model,
        "mode": "LLM" if selected.name != "offline" else "Rule-based / Offline",
        "requires_human_approval": True,
        "approved": False,
        "execution_performed": False,
        "notice": (
            "هذه مسودة غير متحقق منها. يجب مراجعة الحقائق والافتراضات والمخاطر "
            "واعتمادها بشرياً. لا ينفذ هذا المسار أدوات أو تغييرات خارجية أو مالية."
        ),
    }
    if fallback_reason:
        result["fallback_reason"] = fallback_reason
        result["requested_provider"] = selected_name
    return result
