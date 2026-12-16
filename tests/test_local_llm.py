import json

import httpx
import pytest

from src.llm.ollama import LocalModelError, OllamaClient


def client_for(handler):
    return OllamaClient(model="gemma2:2b", transport=httpx.MockTransport(handler))


def test_uses_local_model_without_streaming():
    def reply(request):
        assert request.url.host == "127.0.0.1"
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": "gemma2:2b"}]})
        assert request.url.path == "/api/generate"
        p = json.loads(request.content)
        assert p["model"] == "gemma2:2b"
        assert p["system"] == "Use local data only"
        assert p["stream"] is False and p["options"]["num_predict"] == 32
        return httpx.Response(200, json={"done": True, "response": " ready "})

    client = client_for(reply)
    assert client.models() == ("gemma2:2b",)
    assert client.generate("test", system="Use local data only", max_tokens=32) == "ready"


@pytest.mark.parametrize("origin", ["https://127.0.0.1:11434", "http://10.0.0.1",
                                   "http://127.0.0.1?x=y", "http://a@127.0.0.1"])
def test_refuses_nonlocal_or_ambiguous_origin(origin):
    with pytest.raises(ValueError, match="loopback"):
        OllamaClient(base_url=origin)


@pytest.mark.parametrize("payload", [{}, {"done": False, "response": "partial"},
                                    {"done": True, "response": " "},
                                    {"done": True, "response": "cut", "done_reason": "length"}])
def test_refuses_incomplete_generation(payload):
    with pytest.raises(LocalModelError):
        client_for(lambda req: httpx.Response(200, json=payload)).generate("test")


def test_timeout_and_invalid_input_have_clear_errors():
    def timeout(request):
        raise httpx.ReadTimeout("internal details", request=request)
    client = client_for(timeout)
    with pytest.raises(LocalModelError, match="timed out"):
        client.generate("test")
    with pytest.raises(ValueError):
        client.generate(" ")


def test_no_redirects_or_implicit_download():
    requests = []
    def redirect(request):
        requests.append(str(request.url))
        return httpx.Response(307, headers={"Location": "https://example.com/"})
    with pytest.raises(LocalModelError, match="307"):
        client_for(redirect).models()
    assert len(requests) == 1
