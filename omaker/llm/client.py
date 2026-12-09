"""Minimal Ollama client for local Qwen3, with JSON-schema output and retries."""
from __future__ import annotations

import json
import re
from typing import Protocol, runtime_checkable

import requests

from omaker.config import llm_seed, ollama_host

DEFAULT_MODEL = "qwen3:8b"


class LLMError(RuntimeError):
    pass


@runtime_checkable
class LLMClient(Protocol):
    """What the pipeline needs from an LLM. OllamaClient implements it; another provider only has to match it."""

    model: str

    def chat_json(self, system: str, user: str, schema: dict, temperature: float = 0.1, retries: int = 2): ...


class OllamaClient:
    def __init__(self, model: str = DEFAULT_MODEL, host: str | None = None, num_ctx: int = 8192, timeout: int = 600,
                 max_tokens: int = 4096, seed: int | None = None):
        self.model = model
        self.seed = seed   # None: OMAKER_LLM_SEED, lido a cada pedido
        self.host = (host or ollama_host()).rstrip("/")  # None: OLLAMA_HOST lido agora
        self.num_ctx = num_ctx   # Ollama's default (2-4k) silently truncates long prompts
        self.timeout = timeout
        self.max_tokens = max_tokens   # teto da resposta: um modelo em laço para aqui, e não no timeout

    def installed_models(self) -> list[str]:
        """Nomes dos modelos instalados no Ollama."""
        try:
            r = requests.get(f"{self.host}/api/tags", timeout=5)
            r.raise_for_status()
        except requests.RequestException as err:
            raise LLMError(f"Cannot reach Ollama at {self.host}. Install/start it (`ollama serve`).") from err
        return [m.get("name", "") for m in r.json().get("models", [])]

    def check(self):
        """Fails early with an actionable message if Ollama or the model is missing."""
        names = self.installed_models()
        # O Ollama só aceita o nome exato; sem tag, ele usa ":latest" (e não qualquer tag do modelo).
        wanted = self.model if ":" in self.model else self.model + ":latest"
        if wanted not in names:
            available = ", ".join(names) if names else "(nenhum)"
            raise LLMError(f"Model '{self.model}' is not installed (the exact name is required). "
                           f"Installed models: {available}. Run: ollama pull {self.model}")

    def _post(self, payload: dict) -> str:
        r = requests.post(f"{self.host}/api/chat", json=payload, timeout=self.timeout)
        if r.status_code == 400 and "think" in r.text.lower() and "think" in payload:
            payload = {k: v for k, v in payload.items() if k != "think"}  # older Ollama / non-thinking model
            r = requests.post(f"{self.host}/api/chat", json=payload, timeout=self.timeout)
        if r.status_code != 200:
            raise LLMError(f"Ollama error {r.status_code}: {r.text[:300]}")
        data = r.json()
        if data.get("done_reason") == "length":
            # Com temperatura 0 e semente fixa, repetir a pergunta repetiria o laço: falha já.
            raise LLMError(f"The model hit the output limit ({self.max_tokens} tokens) without finishing "
                           f"its answer; it is probably repeating itself.")
        return data["message"]["content"]

    @staticmethod
    def _parse_json(content: str):
        content = re.sub(r"<think>.*?</think>", "", content, flags=re.DOTALL).strip()
        content = re.sub(r"^```(?:json)?\s*|\s*```$", "", content).strip()
        return json.loads(content)

    def _options(self, temperature: float) -> dict:
        options = {"temperature": temperature, "num_ctx": self.num_ctx, "num_predict": self.max_tokens}
        seed = self.seed if self.seed is not None else llm_seed()  # a avaliação fixa 0 para poder repetir
        if seed is not None:
            options["seed"] = seed
        return options

    def chat_json(self, system: str, user: str, schema: dict, temperature: float = 0.1, retries: int = 2):
        """Returns parsed JSON that follows `schema`. Retries with the parse error as feedback."""
        messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        last_err: Exception | None = None
        for _ in range(retries + 1):
            content = self._post(
                {
                    "model": self.model,
                    "messages": messages,
                    "stream": False,
                    "think": False,       # no reasoning block mixed into the answer
                    "format": schema,     # structured output enforced by Ollama
                    "options": self._options(temperature),
                }
            )
            try:
                return self._parse_json(content)
            except json.JSONDecodeError as e:
                last_err = e
                messages += [
                    {"role": "assistant", "content": content},
                    {"role": "user", "content": f"That was not valid JSON ({e}). Return only valid JSON that matches the schema."},
                ]
        raise LLMError(f"The model did not return valid JSON after {retries + 1} attempts: {last_err}")
