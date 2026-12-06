"""Orchestration complète d'une requête :
analyse → décision (local / datacenter + modèle) → exécution (avec mesure GPU en local)
→ Quality Guardian (escalade éventuelle) → impact → comparaison avec la référence.
"""
from app.config import settings
from app.services import catalog, decision, impact
from app.services.analysis import analyze_prompt
from app.services.measure import GpuEnergyMeter
from app.services.providers import (ProviderError, freetoken_available, list_ollama_models, run_cloud,
                                    run_freetoken, run_ollama)
from app.services.quality import check_response

MAX_TOKENS_MARGIN = 1.5   # on laisse 50 % de marge au-delà de la longueur attendue


async def local_status(requested_model: str | None = None) -> dict:
    """Moteur local disponible et modèle à utiliser."""
    if settings.local_engine == "freetoken":
        ready = await freetoken_available()
        return {"engine": "freetoken", "ready": ready, "model": settings.freetoken_model or None, "installed": []}
    installed = await list_ollama_models()
    model = requested_model or settings.ollama_default_model
    if installed and model not in installed:
        # préférer un modèle installé qui existe dans le dataset
        model = next((m for m in installed if m in settings.local_map), installed[0])
    return {"engine": "ollama", "ready": bool(installed), "model": model if installed else None, "installed": installed}


async def _execute(target: dict, prompt: str, max_tokens: int) -> tuple[dict, dict | None]:
    """Exécute la requête ; en local, mesure l'énergie du GPU pendant l'appel."""
    if target["mode"] == "local":
        with GpuEnergyMeter() as meter:
            if target["engine"] == "freetoken":
                out = await run_freetoken(prompt, max_tokens)
            else:
                out = await run_ollama(prompt, target["provider_model"], max_tokens)
        return out, meter.result()
    out = await run_cloud(prompt, target["provider_model"], target.get("reasoning_effort"), max_tokens)
    return out, None


async def route_prompt(payload) -> dict:
    analysis = analyze_prompt(payload.prompt, payload.task_type, payload.reply_length)
    local = await local_status(payload.local_model)
    cloud_ready = bool(settings.cloud_api_key)
    d = decision.decide(analysis, payload.execution_preference, payload.priority, local, cloud_ready)
    target = d["target"]
    max_tokens = int(analysis["expected_tokens"] * MAX_TOKENS_MARGIN)

    result = {
        "analysis": analysis,
        "routing": None, "answer": None, "executed": False,
        "quality_guardian": None, "environmental_impact": None, "latency_ms": None,
        "availability": {"local_engine": local["engine"], "local_ready": local["ready"], "local_model": local["model"],
                         "cloud_ready": cloud_ready},
    }
    base = d["baseline"]
    result["baseline"] = impact.for_profile(base, "dataset_profile") | {"model": base["variant"]} if base else None
    result["decision"] = {
        "reasons": d["reasons"], "eligible_models": d["eligible_count"],
        "ideal_model": _brief(d["ideal"], analysis), "alternatives": [_brief(p, analysis) for p in d["alternatives"]],
    }

    if not target:
        if payload.execution_preference == "local" and not local["ready"]:
            raise ProviderError("Local mode requested, but no local engine is available (start Ollama or FreeToken).")
        if payload.execution_preference == "cloud" and not cloud_ready:
            raise ProviderError("Cloud mode requested, but CLOUD_API_KEY is not configured.")
        result["routing"] = {"execution_mode": "none", "note": "No engine available: decision only (dry run)."}
        return result

    profile = target["profile"]
    result["routing"] = {
        "execution_mode": target["mode"], "engine": target["engine"], "model": target["provider_model"],
        "reasoning_effort": target.get("reasoning_effort"), "catalog_variant": profile["variant"],
        "cluster_id": profile.get("cluster_id"), "host": profile.get("host"), "fallback_used": False,
        "profile_scores": profile.get("scores"),
    }
    if payload.dry_run:
        result["environmental_impact"] = (impact.for_local(profile, None) if target["mode"] == "local"
                                          else impact.for_profile(profile, "dataset_profile"))
        return _with_savings(result)

    out, measured = await _execute(target, payload.prompt, max_tokens)
    env = impact.for_local(profile, measured) if target["mode"] == "local" else impact.for_profile(profile, "dataset_profile")
    quality = check_response(payload.prompt, out["text"], analysis["task_type"], payload.quality_threshold)
    latency = out["latency_ms"]

    # Escalade unique vers un modèle cloud plus fort si la réponse échoue aux contrôles
    if not quality["passed"] and payload.allow_fallback and d["escalation"] and cloud_ready:
        esc = d["escalation"]
        first_attempt = {"model": target["provider_model"], "quality": quality, "impact": env}
        out = await run_cloud(payload.prompt, esc["model"], esc.get("reasoning_effort"), max_tokens)
        esc_profile = catalog.get(esc["variant"], analysis["expected_tokens"])
        env = impact.add(env, impact.for_profile(esc_profile, "dataset_profile"))
        quality = check_response(payload.prompt, out["text"], analysis["task_type"], payload.quality_threshold)
        latency += out["latency_ms"]
        result["routing"].update({"execution_mode": "cloud", "engine": "cloud", "model": esc["model"],
                                  "reasoning_effort": esc.get("reasoning_effort"), "catalog_variant": esc["variant"],
                                  "fallback_used": True, "first_attempt": first_attempt})

    result.update({"answer": out["text"], "executed": True, "quality_guardian": quality,
                   "environmental_impact": env, "latency_ms": round(latency, 1),
                   "completion_tokens": out.get("completion_tokens")})
    return _with_savings(result)


def _brief(p: dict | None, analysis: dict) -> dict | None:
    if not p:
        return None
    return {"variant": p["variant"], "host": p["host"], "cluster_id": p.get("cluster_id"),
            "energy_wh": p["energy_wh"], "carbon_g": p["carbon_g"], "water_ml": p["water_ml"],
            "score": p["scores"].get(analysis["metric_key"]), "ttft_s": p["ttft_s"]}


def _with_savings(result: dict) -> dict:
    env, base = result.get("environmental_impact"), result.get("baseline")
    if env and base and base["carbon_g"]:
        result["savings_vs_baseline_pct"] = {
            k: round((1 - env[k] / base[k]) * 100, 1) if base[k] else None for k in ("energy_wh", "carbon_g", "water_ml")
        }
    return result
