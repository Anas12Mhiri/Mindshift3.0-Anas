import time
import httpx
from app.config import settings

class ProviderError(RuntimeError):
    pass

async def ollama_available() -> bool:
    try:
        async with httpx.AsyncClient(timeout=2.5) as client:
            r = await client.get(f"{settings.ollama_base_url.rstrip('/')}/api/tags")
            return r.is_success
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

async def run_ollama(prompt: str, model: str) -> tuple[str, float]:
    started = time.perf_counter()
    try:
        async with httpx.AsyncClient(timeout=180) as client:
            r = await client.post(
                f"{settings.ollama_base_url.rstrip('/')}/api/chat",
                json={"model": model, "messages": [{"role": "user", "content": prompt}], "stream": False}
            )
            r.raise_for_status()
            content = r.json().get("message", {}).get("content", "")
            return content, (time.perf_counter() - started) * 1000
    except httpx.HTTPError as exc:
        raise ProviderError(f"Impossible de contacter Ollama : {exc}") from exc

async def run_cloud(prompt: str, model: str | None = None) -> tuple[str, float]:
    if not settings.cloud_api_key:
        raise ProviderError("CLOUD_API_KEY n'est pas configurée dans le fichier .env.")
    started = time.perf_counter()
    base = settings.cloud_base_url.rstrip("/")
    try:
        async with httpx.AsyncClient(timeout=180) as client:
            r = await client.post(
                f"{base}/chat/completions",
                headers={"Authorization": f"Bearer {settings.cloud_api_key}"},
                json={
                    "model": model or settings.cloud_model,
                    "messages": [{"role": "user", "content": prompt}],
                    "temperature": 0.2
                }
            )
            r.raise_for_status()
            data = r.json()
            content = data["choices"][0]["message"]["content"]
            return content, (time.perf_counter() - started) * 1000
    except httpx.HTTPStatusError as exc:
        detail = exc.response.text[:500]
        raise ProviderError(f"Erreur du fournisseur Cloud ({exc.response.status_code}) : {detail}") from exc
    except (httpx.HTTPError, KeyError, IndexError, ValueError) as exc:
        raise ProviderError(f"Échec de l'appel Cloud : {exc}") from exc
