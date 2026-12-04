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
import threading
import time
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


class ProviderError(RuntimeError):
    """Safe-to-display provider failure; never contains credentials or raw payloads.

    ``status`` is the HTTP status when there was one; ``retry_after`` is the
    provider's own hint (seconds) for when its quota or rate limit renews.
    """

    def __init__(self, message: str = "", *, status: int | None = None,
                 retry_after: float | None = None):
        super().__init__(message)
        self.status = status
        self.retry_after = retry_after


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

    @classmethod
    def from_env(cls) -> "ProviderConfig":
        if "," in os.environ.get("AICOS_LLM_PROVIDER", ""):
            raise ProviderError("عدة مزودين مضبوطين: استخدم get_provider() بدل ProviderConfig.")
        provider = os.environ.get("AICOS_LLM_PROVIDER", "offline").strip().lower()
        model = os.environ.get("AICOS_LLM_MODEL", "").strip()
        if not model:
            model = REMOTE_PROVIDERS.get(provider, ("", DEFAULT_MODEL, True))[1]
        api_key = os.environ.get("AICOS_LLM_API_KEY", "").strip()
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
        return cls(provider=provider, model=model, api_key=api_key, timeout=timeout)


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


def _retry_after(exc: urllib.error.HTTPError) -> float | None:
    """Seconds from a numeric Retry-After header, else None."""
    try:
        value = float(exc.headers.get("Retry-After", "")) if exc.headers else None
    except (TypeError, ValueError):
        return None
    return value if value is not None and value >= 0 else None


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
            raise ProviderError(_http_error_message(exc.code), status=exc.code,
                                retry_after=_retry_after(exc)) from None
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


MAX_COOLDOWN = 3600.0
DEFAULT_RATE_COOLDOWN = 60.0
TRANSIENT_COOLDOWN = 30.0
AUTH_COOLDOWN = 3600.0


class FailoverProvider:
    """Try providers in priority order, skipping ones that are cooling down.

    When a provider reports its quota is exhausted (429), is down, or rejects
    the key, it is parked until its own Retry-After (or a conservative default)
    has passed, and the SAME brief is sent to the next provider, so no context
    is lost. Once the cooldown ends the provider becomes first choice again, so
    it resumes automatically after the free quota renews. Quotas are never
    guessed: only the provider's real responses drive the cooldowns.
    """

    def __init__(self, providers: list[Provider], clock=time.monotonic):
        if not providers:
            raise ProviderError("لا يوجد أي مزود مضبوط.")
        self._providers = list(providers)
        self._clock = clock
        self._until: dict[int, float] = {}
        self._lock = threading.Lock()
        self.name = providers[0].name
        self.model = providers[0].model
        self.attempts: list[dict[str, Any]] = []

    def available(self) -> list[str]:
        now = self._clock()
        with self._lock:
            return [p.name for i, p in enumerate(self._providers)
                    if self._until.get(i, 0.0) <= now]

    def _park(self, index: int, error: ProviderError) -> None:
        status = error.status
        if status == 429:
            seconds = error.retry_after if error.retry_after is not None else DEFAULT_RATE_COOLDOWN
        elif status in (401, 403):
            seconds = AUTH_COOLDOWN
        else:
            seconds = error.retry_after if error.retry_after is not None else TRANSIENT_COOLDOWN
        with self._lock:
            self._until[index] = self._clock() + min(max(seconds, 1.0), MAX_COOLDOWN)

    def generate(self, brief: str) -> dict[str, Any]:
        self.attempts = []
        now = self._clock()
        with self._lock:
            order = [i for i in range(len(self._providers)) if self._until.get(i, 0.0) <= now]
        if not order:
            raise ProviderError("كل المزودين في فترة انتظار (الحصة مستنفدة)؛ سيُعاد المحاولة تلقائياً لاحقاً.")
        last: ProviderError | None = None
        for i in order:
            provider = self._providers[i]
            try:
                output = provider.generate(brief)
            except ProviderError as exc:
                self._park(i, exc)
                self.attempts.append({"provider": provider.name, "error": str(exc),
                                      "status": exc.status})
                last = exc
                continue
            self.name, self.model = provider.name, provider.model
            return output
        raise ProviderError("فشل كل المزودين المتاحين: " + str(last))


def _multi_provider_from_env(names: list[str]) -> Provider:
    try:
        timeout = float(os.environ.get("AICOS_LLM_TIMEOUT", str(DEFAULT_TIMEOUT)))
    except ValueError:
        timeout = DEFAULT_TIMEOUT
    providers: list[Provider] = []
    for name in names:
        if name not in REMOTE_PROVIDERS:
            raise ProviderError("مزود LLM المحدد غير مدعوم.")
        suffix = name.upper()
        key = os.environ.get(f"AICOS_LLM_API_KEY_{suffix}", "").strip()
        if not key:
            raise ProviderError(f"مفتاح {name} غير مضبوط (AICOS_LLM_API_KEY_{suffix}).")
        model = os.environ.get(f"AICOS_LLM_MODEL_{suffix}", "").strip() or None
        providers.append(OpenAIProvider(key, model, timeout, provider=name))
    return FailoverProvider(providers)


def get_provider(config: ProviderConfig | None = None) -> Provider:
    if config is None:
        names = [n.strip().lower()
                 for n in os.environ.get("AICOS_LLM_PROVIDER", "").split(",") if n.strip()]
        if len(names) > 1:
            return _multi_provider_from_env(list(dict.fromkeys(names)))
    config = config or ProviderConfig.from_env()
    if config.provider == "offline":
        return OfflineProvider()
    if config.provider in REMOTE_PROVIDERS:
        return OpenAIProvider(config.api_key, config.model, config.timeout,
                              provider=config.provider)
    raise ProviderError("مزود LLM المحدد غير مدعوم.")


def create_supervised_plan(brief: str, provider: Provider | None = None) -> dict[str, Any]:
    """Generate a draft plan; never executes or approves consequential actions."""
    brief = (brief or "").strip()
    if not 5 <= len(brief) <= MAX_BRIEF_LENGTH:
        raise ValueError("يجب أن يكون وصف الطلب بين 5 و4000 حرف.")
    selected = provider or get_provider()
    selected_name = selected.name
    fallback_reason = None
    try:
        output = validate_output(selected.generate(brief))
    except ProviderError as exc:
        if selected.name == "offline":
            raise
        fallback_reason = str(exc)
        selected = OfflineProvider()
        output = validate_output(selected.generate(brief))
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
    if getattr(selected, "attempts", None):
        result["failed_attempts"] = list(selected.attempts)
    if fallback_reason:
        result["fallback_reason"] = fallback_reason
        result["requested_provider"] = selected_name
    return result
