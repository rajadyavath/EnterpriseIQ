"""Small, bounded loopback client for locally cached Ollama models."""
import argparse
import json
import math
import time
from urllib.parse import urlsplit

import httpx

from src.config import settings


class LocalModelError(RuntimeError):
    """The local model could not fulfill a request."""


class OllamaClient:
    def __init__(self, base_url=None, model=None, *, timeout=None, transport=None):
        endpoint = base_url or settings.ollama_base_url
        parts = urlsplit(endpoint)
        if (parts.scheme != "http" or parts.hostname not in {"127.0.0.1", "::1"}
                or parts.username or parts.password or parts.path not in {"", "/"}
                or parts.query or parts.fragment):
            raise ValueError("Ollama requires an HTTP loopback origin")
        self.base_url = endpoint.rstrip("/")
        self.model = model or settings.ollama_model
        self.timeout = settings.llm_timeout_seconds if timeout is None else timeout
        if not math.isfinite(self.timeout) or self.timeout <= 0:
            raise ValueError("timeout must be a finite positive number")
        self.transport = transport

    def _call(self, method, path, payload=None):
        try:
            with httpx.Client(base_url=self.base_url, timeout=httpx.Timeout(
                    self.timeout, connect=min(self.timeout, 4.0)),
                    trust_env=False, follow_redirects=False, transport=self.transport) as client:
                response = client.request(method, path, json=payload)
                response.raise_for_status()
                value = response.json()
            if not isinstance(value, dict):
                raise ValueError("Expected a JSON object")
            return value
        except httpx.HTTPStatusError as error:
            if error.response.status_code == 404:
                raise LocalModelError("Local Ollama endpoint or configured model was not found") from error
            raise LocalModelError(f"Ollama returned HTTP {error.response.status_code}") from error
        except httpx.TimeoutException as error:
            raise LocalModelError("Local Ollama timed out") from error
        except (httpx.HTTPError, ValueError) as error:
            raise LocalModelError("Could not read a response from local Ollama") from error

    def models(self) -> tuple[str, ...]:
        result = self._call("GET", "/api/tags")
        items = result.get("models")
        if not isinstance(items, list) or any(
                not isinstance(x, dict) or not isinstance(x.get("name"), str) for x in items):
            raise LocalModelError("Ollama returned an invalid model list")
        return tuple(x["name"] for x in items)

    def generate(self, prompt: str, *, system: str = "", max_tokens: int = 256) -> str:
        if not isinstance(prompt, str) or not prompt.strip() or len(prompt) + len(system) > 12000:
            raise ValueError("Model input must be nonempty and at most 12,000 characters")
        if type(max_tokens) is not int or not 1 <= max_tokens <= 512:
            raise ValueError("max_tokens must be between 1 and 512")
        result = self._call("POST", "/api/generate", {
            "model": self.model, "system": system, "prompt": prompt, "stream": False,
            "keep_alive": "2m",
            "options": {"temperature": settings.llm_temperature, "num_ctx": 4096,
                        "num_predict": max_tokens},
        })
        answer = result.get("response")
        if result.get("done_reason") == "length":
            raise LocalModelError("The local model hit its output limit")
        if result.get("done") is not True or not isinstance(answer, str) or not answer.strip():
            raise LocalModelError("The local model returned no complete text")
        return answer.strip()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--smoke", action="store_true", help="Generate one short local response")
    args = parser.parse_args()
    try:
        client = OllamaClient()
        models = client.models()
        print(json.dumps({"configured_model": client.model, "cached_models": models}))
        if args.smoke:
            if client.model not in models:
                raise LocalModelError("Configured model is not in the local cache; nothing was downloaded")
            started = time.perf_counter()
            answer = client.generate("Reply with one word: READY.", max_tokens=32)
            print(json.dumps({"response": answer, "seconds": round(time.perf_counter() - started, 3)}))
        return 0
    except (LocalModelError, ValueError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    raise SystemExit(main())
