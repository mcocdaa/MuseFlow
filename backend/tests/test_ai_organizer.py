import json
import httpx
import pytest

from app.services import ai_organizer
from app.services.ai_organizer import (
    build_llm_http_client,
    request_ai_triage,
    resolve_llm_proxy,
)

PROXY_ENV_VARS = (
    "MUSEFLOW_HTTP_PROXY",
    "HTTP_PROXY",
    "HTTPS_PROXY",
    "ALL_PROXY",
    "NO_PROXY",
    "http_proxy",
    "https_proxy",
    "all_proxy",
    "no_proxy",
)


def _clear_proxy_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for var in PROXY_ENV_VARS:
        monkeypatch.delenv(var, raising=False)


def _transport_proxy_url(client: httpx.Client, url: str) -> str | None:
    req = client.build_request("POST", url)
    transport = client._transport_for_url(req.url)
    proxy_url = getattr(getattr(transport, "_pool", None), "_proxy_url", None)
    if proxy_url is None:
        return None
    return bytes(proxy_url).decode("ascii")


def test_resolve_llm_proxy_defaults_to_none_when_unset(monkeypatch: pytest.MonkeyPatch) -> None:
    _clear_proxy_env(monkeypatch)

    assert resolve_llm_proxy() is None
    with build_llm_http_client() as client:
        assert client._mounts == {}
        assert _transport_proxy_url(client, "https://api.openai.com/v1/chat/completions") is None


def test_resolve_llm_proxy_ignores_blank_env(monkeypatch: pytest.MonkeyPatch) -> None:
    _clear_proxy_env(monkeypatch)
    monkeypatch.setenv("MUSEFLOW_HTTP_PROXY", "   ")

    assert resolve_llm_proxy() is None


def test_resolve_llm_proxy_uses_museflow_http_proxy_env(monkeypatch: pytest.MonkeyPatch) -> None:
    _clear_proxy_env(monkeypatch)
    monkeypatch.setenv("MUSEFLOW_HTTP_PROXY", "  http://proxy.internal:8080  ")

    assert resolve_llm_proxy() == "http://proxy.internal:8080"
    with build_llm_http_client() as client:
        assert (
            _transport_proxy_url(client, "https://api.openai.com/v1/chat/completions")
            == "http://proxy.internal:8080/"
        )


def test_resolve_llm_proxy_explicit_arg_overrides_env(monkeypatch: pytest.MonkeyPatch) -> None:
    _clear_proxy_env(monkeypatch)
    monkeypatch.setenv("MUSEFLOW_HTTP_PROXY", "http://env-proxy.local:8080")

    assert resolve_llm_proxy(proxy="http://arg-proxy.local:9090") == "http://arg-proxy.local:9090"


def test_build_llm_http_client_honors_standard_https_proxy_and_override(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _clear_proxy_env(monkeypatch)
    monkeypatch.setenv("HTTPS_PROXY", "http://corp-proxy.local:3128")

    # No MuseFlow-specific override -> defers cleanly to httpx standard env handling
    assert resolve_llm_proxy() is None
    with build_llm_http_client() as client:
        assert (
            _transport_proxy_url(client, "https://api.openai.com/v1/chat/completions")
            == "http://corp-proxy.local:3128/"
        )
        assert _transport_proxy_url(client, "http://127.0.0.1:11434/v1/chat/completions") is None

    # MUSEFLOW_HTTP_PROXY overrides HTTPS_PROXY
    monkeypatch.setenv("MUSEFLOW_HTTP_PROXY", "http://override.local:8888")
    assert resolve_llm_proxy() == "http://override.local:8888"
    with build_llm_http_client() as client:
        assert (
            _transport_proxy_url(client, "https://api.openai.com/v1/chat/completions")
            == "http://override.local:8888/"
        )


def test_request_ai_triage_proxy_default_none_and_env_override(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sample_video = tmp_path / "clip.mp4"
    sample_video.write_bytes(b"fake-mp4")

    plan_payload = {
        "summary": "Grouped sample media",
        "collections": [],
        "recommended_supersets": [],
    }
    captured_calls: list[dict] = []

    class FakeResponse:
        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict:
            return {
                "choices": [
                    {"message": {"content": json.dumps(plan_payload)}}
                ]
            }

    class FakeClient:
        def __init__(self, *, proxy=None, timeout=None, **kwargs) -> None:
            captured_calls.append({"proxy": proxy, "timeout": timeout, **kwargs})

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb) -> bool:
            return False

        def post(self, url, json=None, headers=None):
            return FakeResponse()

    monkeypatch.setattr(ai_organizer.httpx, "Client", FakeClient)

    # 1. Default when unset: single attempt with proxy=None (no hardcoded local proxy fallback)
    _clear_proxy_env(monkeypatch)
    result = request_ai_triage(
        str(tmp_path),
        base_url="https://api.example.com/v1",
        api_key="test-key",
        model="gpt-4o",
    )
    assert result["summary"] == "Grouped sample media"
    assert result["total_scanned_files"] == 1
    assert captured_calls == [{"proxy": None, "timeout": 120.0}]

    # 2. Explicit MUSEFLOW_HTTP_PROXY env override
    captured_calls.clear()
    monkeypatch.setenv("MUSEFLOW_HTTP_PROXY", "http://10.0.0.5:8080")
    request_ai_triage(
        str(tmp_path),
        base_url="https://api.example.com/v1",
        api_key="test-key",
        model="gpt-4o",
    )
    assert captured_calls == [{"proxy": "http://10.0.0.5:8080", "timeout": 120.0}]


def test_request_ai_triage_does_not_retry_hardcoded_proxy_on_error(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "clip.mp4").write_bytes(b"fake-mp4")
    _clear_proxy_env(monkeypatch)

    captured_proxies: list[object] = []

    class FailingClient:
        def __init__(self, *, proxy=None, timeout=None) -> None:
            captured_proxies.append(proxy)

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb) -> bool:
            return False

        def post(self, url, json=None, headers=None):
            raise httpx.ConnectError("connection failed")

    monkeypatch.setattr(ai_organizer.httpx, "Client", FailingClient)

    with pytest.raises(RuntimeError, match="Failed to communicate with AI API"):
        request_ai_triage(
            str(tmp_path),
            base_url="https://api.example.com/v1",
            api_key="test-key",
            model="gpt-4o",
        )

    assert captured_proxies == [None]
