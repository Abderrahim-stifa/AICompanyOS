"""Tests for the optional LLM provider boundary (no live API key required)."""
import json
import unittest
from unittest.mock import Mock, patch

from core.llm_provider import (
    OfflineProvider, OpenAIProvider, ProviderConfig, ProviderError,
    create_supervised_plan, get_provider, validate_output,
)


VALID = {
    "summary": "خطة أولية",
    "deliverables": ["تحليل المتطلبات"],
    "assumptions": ["توفر الميزانية"],
    "risks": ["تغير النطاق"],
    "questions": ["ما الموعد؟"],
    "provenance": {"source": "model_draft"},
}


class LLMProviderTests(unittest.TestCase):
    def test_offline_is_default_and_does_not_need_credentials(self):
        with patch.dict("os.environ", {}, clear=True):
            provider = get_provider()
        self.assertIsInstance(provider, OfflineProvider)
        result = create_supervised_plan("أريد تطوير منصة لإدارة العملاء", provider)
        self.assertEqual(result["provider"], "offline")
        self.assertFalse(result["approved"])
        self.assertFalse(result["execution_performed"])
        self.assertTrue(result["requires_human_approval"])

    def test_environment_configuration_uses_secret_env_var(self):
        env = {
            "AICOS_LLM_PROVIDER": "openai",
            "AICOS_LLM_API_KEY": "test-secret",
            "AICOS_LLM_MODEL": "test-model",
            "AICOS_LLM_TIMEOUT": "999",
        }
        with patch.dict("os.environ", env, clear=True):
            config = ProviderConfig.from_env()
        self.assertEqual(config.model, "test-model")
        self.assertEqual(config.timeout, 60.0)
        self.assertEqual(config.api_key, "test-secret")

    def test_missing_key_fails_without_exposing_secret(self):
        with patch.dict("os.environ", {"AICOS_LLM_PROVIDER": "openai"}, clear=True):
            with self.assertRaisesRegex(ProviderError, "مفتاح API"):
                ProviderConfig.from_env()

    def test_unknown_provider_rejected(self):
        with patch.dict("os.environ", {"AICOS_LLM_PROVIDER": "unknown"}, clear=True):
            with self.assertRaises(ProviderError):
                ProviderConfig.from_env()

    def test_openai_adapter_parses_mocked_response(self):
        body = {"choices": [{"message": {"content": json.dumps(VALID, ensure_ascii=False)}}]}
        response = Mock()
        response.read.return_value = json.dumps(body).encode("utf-8")
        response.__enter__ = Mock(return_value=response)
        response.__exit__ = Mock(return_value=False)
        with patch("core.llm_provider.urllib.request.urlopen", return_value=response) as call:
            provider = OpenAIProvider("secret", "mock-model", 5)
            result = create_supervised_plan("أريد دراسة جدوى لمشروع", provider)
        self.assertEqual(result["summary"], VALID["summary"])
        self.assertEqual(result["model"], "mock-model")
        self.assertTrue(result["requires_human_approval"])
        request = call.call_args.args[0]
        self.assertEqual(request.full_url, "https://api.openai.com/v1/chat/completions")
        self.assertIn("Bearer secret", request.get_header("Authorization"))

    def test_remote_provider_failure_falls_back_to_offline(self):
        class BrokenProvider:
            name = "openai"
            model = "test-model"

            def generate(self, brief):
                raise ProviderError("تعذر الاتصال بمزود LLM أو انتهت مهلة الاتصال.")

        result = create_supervised_plan("أريد دراسة جدوى لمشروع", BrokenProvider())
        self.assertEqual(result["provider"], "offline")
        self.assertEqual(result["requested_provider"], "openai")
        self.assertIn("fallback_reason", result)
        self.assertFalse(result["execution_performed"])

    def test_invalid_structured_output_rejected(self):
        with self.assertRaises(ProviderError):
            validate_output({"summary": "ناقص"})

    def test_non_string_list_items_rejected(self):
        invalid = dict(VALID, risks=[{"execute": "danger"}])
        with self.assertRaises(ProviderError):
            validate_output(invalid)

    def test_brief_length_is_bounded(self):
        with self.assertRaises(ValueError):
            create_supervised_plan("قصير")
        with self.assertRaises(ValueError):
            create_supervised_plan("x" * 4001)

    def test_provider_error_is_sanitized(self):
        with patch("core.llm_provider.urllib.request.urlopen", side_effect=TimeoutError()):
            with self.assertRaisesRegex(ProviderError, "تعذر الاتصال"):
                OpenAIProvider("do-not-leak").generate("طلب اختبار")


if __name__ == "__main__":
    unittest.main()


# ---- free OpenAI-compatible providers ------------------------------------------------
import json  # noqa: E402
import pytest  # noqa: E402

from core.llm_provider import REMOTE_PROVIDERS  # noqa: E402

_GOOD = {"summary": "s", "deliverables": ["d"], "assumptions": ["a"], "risks": ["r"],
         "questions": ["q"], "provenance": {"source": "x"}}


def _response(content):
    response = Mock()
    response.read.return_value = json.dumps(
        {"choices": [{"message": {"content": content}}]}).encode()
    response.__enter__ = lambda self: self
    response.__exit__ = lambda *a: False
    return response


@pytest.mark.parametrize("name", ["groq", "openrouter", "gemini"])
def test_free_providers_are_configurable_with_their_own_default_model(name):
    env = {"AICOS_LLM_PROVIDER": name, "AICOS_LLM_API_KEY": "k"}
    with patch.dict("os.environ", env, clear=True):
        config = ProviderConfig.from_env()
    assert config.provider == name and config.model == REMOTE_PROVIDERS[name][1]


def test_model_can_be_overridden_for_a_free_provider():
    env = {"AICOS_LLM_PROVIDER": "groq", "AICOS_LLM_API_KEY": "k", "AICOS_LLM_MODEL": "other"}
    with patch.dict("os.environ", env, clear=True):
        assert ProviderConfig.from_env().model == "other"


@pytest.mark.parametrize("name", ["groq", "openrouter", "gemini"])
def test_free_provider_requires_a_key(name):
    with patch.dict("os.environ", {"AICOS_LLM_PROVIDER": name}, clear=True):
        with pytest.raises(ProviderError):
            ProviderConfig.from_env()


@pytest.mark.parametrize("name", ["groq", "openrouter", "gemini"])
def test_requests_go_only_to_the_allowlisted_endpoint(name):
    with patch("core.llm_provider.urllib.request.urlopen",
               return_value=_response(json.dumps(_GOOD))) as call:
        provider = OpenAIProvider("secret", provider=name)
        assert provider.name == name
        provider.generate("طلب اختبار")
    request = call.call_args.args[0]
    assert request.full_url == REMOTE_PROVIDERS[name][0]
    body = json.loads(request.data)
    assert ("response_format" in body) is REMOTE_PROVIDERS[name][2]


def test_json_wrapped_in_a_code_fence_is_accepted():
    fenced = "إليك النتيجة:\n```json\n" + json.dumps(_GOOD) + "\n```"
    with patch("core.llm_provider.urllib.request.urlopen", return_value=_response(fenced)):
        assert OpenAIProvider("k", provider="openrouter").generate("x")["summary"] == "s"


def test_non_json_reply_is_a_safe_provider_error():
    with patch("core.llm_provider.urllib.request.urlopen", return_value=_response("no json here")):
        with pytest.raises(ProviderError):
            OpenAIProvider("k", provider="groq").generate("x")


def test_unknown_provider_name_cannot_pick_an_arbitrary_url():
    with pytest.raises(ProviderError):
        OpenAIProvider("k", provider="https://evil.example")


def test_fallback_reports_the_requested_free_provider():
    from core.llm_provider import create_supervised_plan
    with patch("core.llm_provider.urllib.request.urlopen", side_effect=TimeoutError()):
        result = create_supervised_plan("خطة لتطبيق مقهى", OpenAIProvider("k", provider="groq"))
    assert result["provider"] == "offline" and result["requested_provider"] == "groq"


# ---- actionable provider errors and the llm-check command -------------------------------
import io  # noqa: E402
import urllib.error  # noqa: E402


def _http_error(code):
    return urllib.error.HTTPError("https://x", code, "err", {}, io.BytesIO(b"secret-body"))


@pytest.mark.parametrize("code,fragment", [
    (401, "مفتاح"), (403, "مفتاح"), (404, "النموذج"), (400, "النموذج"),
    (429, "الحصة"), (503, "غير متاحة"),
])
def test_http_errors_explain_the_cause_without_leaking_anything(code, fragment):
    with patch("core.llm_provider.urllib.request.urlopen", side_effect=_http_error(code)):
        with pytest.raises(ProviderError) as exc:
            OpenAIProvider("do-not-leak", provider="groq").generate("x")
    assert fragment in str(exc.value)
    assert "do-not-leak" not in str(exc.value) and "secret-body" not in str(exc.value)


def test_llm_check_reports_success(tmp_path, monkeypatch, capsys):
    import cli
    monkeypatch.setenv("AICOS_DB_PATH", str(tmp_path / "c.db"))
    monkeypatch.setenv("AICOS_LOG_DIR", str(tmp_path / "logs"))
    monkeypatch.setenv("AICOS_LLM_PROVIDER", "groq")
    monkeypatch.setenv("AICOS_LLM_API_KEY", "k-secret")
    with patch("core.llm_provider.urllib.request.urlopen", return_value=_response(json.dumps(_GOOD))):
        assert cli.main(["llm-check"]) == 0
    out = capsys.readouterr().out
    assert "provider=groq" in out and "OK" in out and "k-secret" not in out


def test_llm_check_reports_a_rejected_key(tmp_path, monkeypatch, capsys):
    import cli
    monkeypatch.setenv("AICOS_DB_PATH", str(tmp_path / "c.db"))
    monkeypatch.setenv("AICOS_LOG_DIR", str(tmp_path / "logs"))
    monkeypatch.setenv("AICOS_LLM_PROVIDER", "gemini")
    monkeypatch.setenv("AICOS_LLM_API_KEY", "k-secret")
    with patch("core.llm_provider.urllib.request.urlopen", side_effect=_http_error(403)):
        assert cli.main(["llm-check"]) == 1
    err = capsys.readouterr().err
    assert "FAILED" in err and "مفتاح" in err and "k-secret" not in err


def test_llm_check_without_a_provider_explains_how_to_enable(tmp_path, monkeypatch, capsys):
    import cli
    monkeypatch.setenv("AICOS_DB_PATH", str(tmp_path / "c.db"))
    monkeypatch.setenv("AICOS_LOG_DIR", str(tmp_path / "logs"))
    monkeypatch.delenv("AICOS_LLM_PROVIDER", raising=False)
    assert cli.main(["llm-check"]) == 0
    assert "AICOS_LLM_PROVIDER" in capsys.readouterr().out


# ---- multi-provider failover ----
from core.llm_provider import FailoverProvider  # noqa: E402


class _Stub:
    def __init__(self, name, error=None):
        self.name, self.model, self.error, self.calls = name, "m", error, 0

    def generate(self, brief):
        self.calls += 1
        if self.error:
            raise self.error
        return {**_GOOD, "from": self.name}


class _Clock:
    now = 0.0

    def __call__(self):
        return self.now


def test_failover_moves_to_next_provider_with_same_brief():
    a = _Stub("groq", ProviderError("quota", status=429, retry_after=120))
    b = _Stub("gemini")
    fo = FailoverProvider([a, b], clock=_Clock())
    out = fo.generate("brief")
    assert out["from"] == "gemini" and fo.name == "gemini"
    assert fo.attempts[0]["provider"] == "groq" and fo.attempts[0]["status"] == 429


def test_failover_resumes_primary_after_cooldown():
    clock = _Clock()
    a = _Stub("groq", ProviderError("quota", status=429, retry_after=120))
    b = _Stub("gemini")
    fo = FailoverProvider([a, b], clock=clock)
    fo.generate("x")
    fo.generate("x")
    assert a.calls == 1  # parked, not retried during the cooldown
    assert fo.available() == ["gemini"]
    clock.now = 121.0
    a.error = None
    assert fo.generate("x")["from"] == "groq"


def test_failover_all_down_raises_and_auth_error_parks_long():
    clock = _Clock()
    a = _Stub("groq", ProviderError("bad key", status=403))
    b = _Stub("gemini", ProviderError("down", status=503))
    fo = FailoverProvider([a, b], clock=clock)
    try:
        fo.generate("x")
    except ProviderError:
        pass
    else:
        raise AssertionError("expected ProviderError")
    try:
        fo.generate("x")
    except ProviderError as exc:
        assert "انتظار" in str(exc)
    clock.now = 31.0
    assert fo.available() == ["gemini"]  # transient recovers, bad key stays parked


def test_env_comma_list_builds_failover(monkeypatch):
    monkeypatch.setenv("AICOS_LLM_PROVIDER", "groq,gemini")
    monkeypatch.setenv("AICOS_LLM_API_KEY_GROQ", "k1")
    monkeypatch.setenv("AICOS_LLM_API_KEY_GEMINI", "k2")
    fo = get_provider()
    assert isinstance(fo, FailoverProvider) and fo.available() == ["groq", "gemini"]
    monkeypatch.delenv("AICOS_LLM_API_KEY_GEMINI")
    try:
        get_provider()
    except ProviderError as exc:
        assert "GEMINI" in str(exc)
    else:
        raise AssertionError("expected ProviderError")
