"""Moteurs d'exécution : Ollama (local), FreeToken (local, API compatible OpenAI), cloud (API compatible OpenAI)."""
import json
import time

import httpx

from app.config import settings


class ProviderError(RuntimeError):
    pass


async def _stream_completion(response: httpx.Response, started: float, *, openai: bool) -> dict:
    """Read Ollama NDJSON or OpenAI SSE, timed at the first answer token."""
    parts = []
    first = last = None
    tokens = None
    eval_duration_ns = None
    async for line in response.aiter_lines():
        if openai:
            if not line.startswith("data:"):
                continue
            line = line[5:].strip()
            if line == "[DONE]":
                break
        if not line:
            continue
        chunk = json.loads(line)
        if chunk.get("error"):
            raise ProviderError("Le fournisseur a interrompu la réponse.")
        if openai:
            choices = chunk.get("choices") or []
            content = choices[0].get("delta", {}).get("content") if choices else None
            tokens = (chunk.get("usage") or {}).get("completion_tokens", tokens)
        else:
            content = chunk.get("message", {}).get("content")
            tokens = chunk.get("eval_count", tokens)
            eval_duration_ns = chunk.get("eval_duration", eval_duration_ns)
        if content:
            last = time.perf_counter()
            if first is None:
                first = last
            parts.append(content)
    throughput = None
    if tokens and eval_duration_ns:
        throughput = tokens / (eval_duration_ns / 1e9)
    elif tokens and tokens > 1 and first is not None and last > first:
        throughput = (tokens - 1) / (last - first)
    return {"text": "".join(parts), "latency_ms": (time.perf_counter() - started) * 1000,
            "completion_tokens": tokens, "ttft_s": first - started if first is not None else None,
            "tokens_per_s": throughput}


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


async def run_ollama(prompt: str, model: str, max_tokens: int | None = None, *, stream: bool = False) -> dict:
    started = time.perf_counter()
    payload = {"model": model, "messages": [{"role": "user", "content": prompt}], "stream": stream}
    if max_tokens:
        payload["options"] = {"num_predict": max_tokens}
    try:
        async with httpx.AsyncClient(timeout=300) as client:
            async with client.stream("POST", f"{settings.ollama_base_url.rstrip('/')}/api/chat", json=payload) as r:
                r.raise_for_status()
                if stream and "ndjson" in r.headers.get("content-type", ""):
                    return await _stream_completion(r, started, openai=False)
                await r.aread()
                data = r.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise ProviderError(f"Impossible de contacter Ollama : {exc}") from exc
    return {
        "text": data.get("message", {}).get("content", ""),
        "latency_ms": (time.perf_counter() - started) * 1000,
        "completion_tokens": data.get("eval_count"),
    }


# ---------------------------------------------------------------- API compatible OpenAI (FreeToken et cloud)
async def openai_chat(base_url: str, api_key: str, model: str, prompt: str,
                      reasoning_effort: str | None = None, max_tokens: int | None = None, label: str = "Cloud",
                      *, stream: bool = False) -> dict:
    started = time.perf_counter()
    body = {"model": model, "messages": [{"role": "user", "content": prompt}]}
    if reasoning_effort:
        body["reasoning_effort"] = reasoning_effort
    if max_tokens:
        body["max_completion_tokens"] = max_tokens
    if stream:
        body.update(stream=True, stream_options={"include_usage": True})
    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    try:
        async with httpx.AsyncClient(timeout=300) as client:
            async with client.stream("POST", f"{base_url.rstrip('/')}/chat/completions", headers=headers, json=body) as r:
                if stream and r.is_success and "text/event-stream" in r.headers.get("content-type", ""):
                    return await _stream_completion(r, started, openai=True)
                await r.aread()
                r.raise_for_status()
                data = r.json()
                text = data["choices"][0]["message"]["content"] or ""
    except httpx.HTTPStatusError as exc:
        raise ProviderError(f"Erreur {label} ({exc.response.status_code}).") from exc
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


async def run_freetoken(prompt: str, max_tokens: int | None = None, *, stream: bool = False) -> dict:
    if not settings.freetoken_base_url or not settings.freetoken_model:
        raise ProviderError("FreeToken n'est pas configuré (FREETOKEN_BASE_URL et FREETOKEN_MODEL dans .env).")
    return await openai_chat(settings.freetoken_base_url, "", settings.freetoken_model, prompt,
                             max_tokens=max_tokens, label="FreeToken", stream=stream)


async def run_cloud(prompt: str, model: str, reasoning_effort: str | None = None, max_tokens: int | None = None) -> dict:
    if not settings.cloud_api_key:
        raise ProviderError("CLOUD_API_KEY n'est pas configurée dans le fichier .env.")
    return await openai_chat(settings.cloud_base_url, settings.cloud_api_key, model, prompt,
                             reasoning_effort=reasoning_effort, max_tokens=max_tokens)
