"""Moteurs d'exécution : Ollama (local), FreeToken (local, API compatible OpenAI), cloud (API compatible OpenAI)."""
import time

import httpx

from app.config import settings


class ProviderError(RuntimeError):
    pass


# ---------------------------------------------------------------- Ollama
async def ollama_available() -> bool:
    try:
        async with httpx.AsyncClient(timeout=2.5) as client:
            return (await client.get(f"{settings.ollama_base_url.rstrip('/')}/api/tags")).is_success
    except httpx.HTTPError:
        return False


async def list_ollama_models() -> list[str]:
    try:
        async with httpx.AsyncClient(timeout=4) as client:
            r = await client.get(f"{settings.ollama_base_url.rstrip('/')}/api/tags")
            r.raise_for_status()
            return [m.get("name", "") for m in r.json().get("models", []) if m.get("name")]
    except (httpx.HTTPError, ValueError):
        return []


async def run_ollama(prompt: str, model: str, max_tokens: int | None = None) -> dict:
    started = time.perf_counter()
    payload = {"model": model, "messages": [{"role": "user", "content": prompt}], "stream": False}
    if max_tokens:
        payload["options"] = {"num_predict": max_tokens}
    try:
        async with httpx.AsyncClient(timeout=300) as client:
            r = await client.post(f"{settings.ollama_base_url.rstrip('/')}/api/chat", json=payload)
            r.raise_for_status()
            data = r.json()
    except httpx.HTTPError as exc:
        raise ProviderError(f"Impossible de contacter Ollama : {exc}") from exc
    return {
        "text": data.get("message", {}).get("content", ""),
        "latency_ms": (time.perf_counter() - started) * 1000,
        "completion_tokens": data.get("eval_count"),
    }


# ---------------------------------------------------------------- API compatible OpenAI (FreeToken et cloud)
async def openai_chat(base_url: str, api_key: str, model: str, prompt: str,
                      reasoning_effort: str | None = None, max_tokens: int | None = None, label: str = "Cloud") -> dict:
    started = time.perf_counter()
    body = {"model": model, "messages": [{"role": "user", "content": prompt}]}
    if reasoning_effort:
        body["reasoning_effort"] = reasoning_effort
    if max_tokens:
        body["max_completion_tokens"] = max_tokens
    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    try:
        async with httpx.AsyncClient(timeout=300) as client:
            r = await client.post(f"{base_url.rstrip('/')}/chat/completions", headers=headers, json=body)
            r.raise_for_status()
            data = r.json()
            text = data["choices"][0]["message"]["content"] or ""
    except httpx.HTTPStatusError as exc:
        raise ProviderError(f"Erreur {label} ({exc.response.status_code}) : {exc.response.text[:400]}") from exc
    except (httpx.HTTPError, KeyError, IndexError, ValueError) as exc:
        raise ProviderError(f"Échec de l'appel {label} : {exc}") from exc
    return {
        "text": text,
        "latency_ms": (time.perf_counter() - started) * 1000,
        "completion_tokens": (data.get("usage") or {}).get("completion_tokens"),
    }


async def freetoken_available() -> bool:
    if not settings.freetoken_base_url:
        return False
    try:
        async with httpx.AsyncClient(timeout=2.5) as client:
            return (await client.get(f"{settings.freetoken_base_url.rstrip('/')}/models")).is_success
    except httpx.HTTPError:
        return False


async def run_freetoken(prompt: str, max_tokens: int | None = None) -> dict:
    if not settings.freetoken_base_url or not settings.freetoken_model:
        raise ProviderError("FreeToken n'est pas configuré (FREETOKEN_BASE_URL et FREETOKEN_MODEL dans .env).")
    return await openai_chat(settings.freetoken_base_url, "", settings.freetoken_model, prompt,
                             max_tokens=max_tokens, label="FreeToken")


async def run_cloud(prompt: str, model: str, reasoning_effort: str | None = None, max_tokens: int | None = None) -> dict:
    if not settings.cloud_api_key:
        raise ProviderError("CLOUD_API_KEY n'est pas configurée dans le fichier .env.")
    return await openai_chat(settings.cloud_base_url, settings.cloud_api_key, model, prompt,
                             reasoning_effort=reasoning_effort, max_tokens=max_tokens)
