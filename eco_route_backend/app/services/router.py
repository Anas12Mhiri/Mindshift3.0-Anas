from app.config import settings
from app.services.analysis import analyze_prompt
from app.services.providers import ollama_available, list_ollama_models, run_ollama, run_cloud, ProviderError
from app.services.quality import check_response
from app.services.impact import estimate_impact

async def route_prompt(payload):
    analysis = analyze_prompt(payload.prompt, payload.task_type)
    local_models = await list_ollama_models()
    local_ready = bool(local_models)
    local_model = payload.local_model or settings.ollama_default_model
    if local_models and local_model not in local_models:
        local_model = local_models[0]
    cloud_model = payload.cloud_model or settings.cloud_model

    if payload.execution_preference == "local":
        selected_mode = "local"
    elif payload.execution_preference == "cloud":
        selected_mode = "cloud"
    else:
        # Local-first for simple tasks, cloud for higher complexity.
        selected_mode = "local" if analysis["complexity"] == "low" else "cloud"

    if selected_mode == "local" and not local_ready:
        if payload.execution_preference == "local":
            raise ProviderError("Mode local demandé, mais Ollama n'est pas disponible ou aucun modèle n'est installé.")
        selected_mode = "cloud"

    if selected_mode == "cloud" and not settings.cloud_api_key:
        if payload.execution_preference == "auto" and local_ready:
            selected_mode = "local"
        else:
            raise ProviderError("Mode Cloud demandé ou nécessaire, mais CLOUD_API_KEY n'est pas configurée.")

    model_name = local_model if selected_mode == "local" else cloud_model
    if selected_mode == "local":
        answer, latency = await run_ollama(payload.prompt, local_model)
        model_label = f"ollama:{local_model}"
    else:
        answer, latency = await run_cloud(payload.prompt, cloud_model)
        model_label = cloud_model

    quality = check_response(payload.prompt, answer, analysis["task_type"], payload.quality_threshold)
    fallback_used = False

    # One escalation attempt: if local output fails basic checks, try cloud if configured.
    if (not quality["passed"] and selected_mode == "local" and payload.allow_fallback
            and settings.cloud_api_key):
        answer, latency = await run_cloud(payload.prompt, cloud_model)
        selected_mode = "cloud"
        model_label = cloud_model
        fallback_used = True
        quality = check_response(payload.prompt, answer, analysis["task_type"], payload.quality_threshold)

    impact = estimate_impact(model_label, analysis["complexity"], latency, analysis["task_type"])
    return {
        "answer": answer,
        "analysis": analysis,
        "routing": {
            "execution_mode": selected_mode,
            "model": model_label,
            "reason": "Exécution locale privilégiée pour une tâche simple." if selected_mode == "local"
                      else "Exécution Cloud choisie pour les besoins de capacité ou après fallback.",
            "fallback_used": fallback_used
        },
        "quality_guardian": quality,
        "environmental_impact": impact,
        "latency_ms": round(latency, 2)
    }
