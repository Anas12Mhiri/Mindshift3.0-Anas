"""Décision de routage : OÙ exécuter (local ou datacenter) et AVEC QUEL modèle.

1. Éligibilité (catalogue du clustering) :
   - tâche simple  → modèles rapides sans phase de réflexion (latence du 1er token ≤ 3 s) ;
   - sinon         → score du benchmark de la tâche ≥ barre de qualité.
2. « Modèle idéal » : meilleur choix dans TOUT le catalogue selon la priorité (analyse).
3. Choix exécutable : parmi les modèles réellement disponibles
   - local  : modèle installé dans Ollama / FreeToken (relié à sa variante du dataset),
   - cloud  : variantes présentes dans CLOUD_MODEL_MAP si une clé API est configurée.
   Mode auto : local si la tâche est simple ou si le modèle local passe la barre, sinon cloud.
"""
import math

from app.config import settings
from app.services import catalog


def _rank(pool: list[dict], priority: str, metric: str, length: int) -> list[dict]:
    latency = lambda p: (p["ttft_s"] or 0) + length / max(p["tokens_per_s"] or 1, 1)
    if priority == "quality":
        return sorted(pool, key=lambda p: (-(p["scores"].get(metric) or 0), p["carbon_g"]))
    if priority == "balanced":
        lc = [math.log(p["carbon_g"]) for p in pool]
        ll = [math.log(latency(p)) for p in pool]
        norm = lambda arr, v: 0 if max(arr) == min(arr) else (v - min(arr)) / (max(arr) - min(arr))
        return sorted(pool, key=lambda p: 0.65 * norm(lc, math.log(p["carbon_g"])) + 0.35 * norm(ll, math.log(latency(p))))
    return sorted(pool, key=lambda p: p["carbon_g"])


def eligible(profile: dict, analysis: dict) -> bool:
    if analysis["complexity"] == "low":
        return (profile.get("ttft_s") or 99) <= 3
    value = profile["scores"].get(analysis["metric_key"])
    return value is not None and value >= analysis["required_score"]


def local_profile(local_model: str | None, length: int) -> dict | None:
    """Profil du dataset du modèle local (même modèle mesuré dans le cloud), ou médiane du cluster léger."""
    variant = settings.freetoken_reference_variant if settings.local_engine == "freetoken" else None
    variant = variant or (settings.local_map.get(local_model or "") if local_model else None)
    if variant and (p := catalog.get(variant, length)):
        return {**p, "proxy": "same_model_in_dataset"}
    c1 = catalog.cluster_median("C1", length)
    if not c1:
        return None
    return {"variant": f"{local_model or 'local model'} (light-cluster proxy)", "model": local_model, "host": "local",
            "company": "", "cluster_id": "C1", "energy_wh": c1["energy_wh"], "carbon_g": c1["carbon_g"],
            "water_ml": c1["water_ml"], "ttft_s": 0.5, "tokens_per_s": 100.0, "scores": {}, "is_reasoning": False,
            "length": length, "derived": True, "proxy": "light_cluster_median"}


def decide(analysis: dict, preference: str, priority: str, local: dict, cloud_ready: bool) -> dict:
    L = analysis["expected_tokens"]
    metric = analysis["metric_key"]
    pool = [p for p in catalog.candidates(L) if eligible(p, analysis)]
    if not pool:  # garde-fou : jamais vide
        pool = [p for p in catalog.candidates(L) if p["scores"].get(metric) is not None]
    ranked = _rank(pool, priority, metric, L)
    ideal = ranked[0] if ranked else None

    # Options réellement exécutables
    lp = local_profile(local.get("model"), L) if local.get("ready") else None
    local_ok = bool(lp) and (analysis["complexity"] == "low" or eligible(lp, analysis))
    cloud_pool = [p for p in ranked if p["variant"] in settings.cloud_map] if cloud_ready else []
    if cloud_ready and not cloud_pool:  # aucune variante mappée ne passe la barre → la plus forte disponible
        mapped = [catalog.get(v, L) for v in settings.cloud_map]
        mapped = [p for p in mapped if p and p["scores"].get(metric) is not None]
        cloud_pool = sorted(mapped, key=lambda p: -(p["scores"].get(metric) or 0))[:1]

    reasons = [f"Detected a {analysis['complexity']}-complexity {analysis['task_type']} request "
               f"(score {analysis['complexity_score']}/100, expected reply ≈ {L} tokens)."]
    if analysis["complexity"] == "low":
        reasons.append("Simple task: no benchmark minimum, fast non-reasoning models only (first token ≤ 3 s).")
    else:
        reasons.append(f"Quality bar: ≥ {analysis['required_score']} on {analysis['quality_metric']} "
                       f"({analysis['required_pct']:.0f} % of the best available score, {analysis['best_available_score']}).")

    if preference == "local":
        mode = "local" if lp else None
    elif preference == "cloud":
        mode = "cloud" if cloud_pool else None
    else:
        mode = "local" if local_ok else ("cloud" if cloud_pool else ("local" if lp else None))

    target = None
    if mode == "local":
        target = {"mode": "local", "engine": local["engine"], "provider_model": local.get("model"),
                  "reasoning_effort": None, "profile": lp}
        reasons.append(f"Runs on your machine with {local.get('model')} ({local['engine']}): no datacenter needed."
                       + ("" if local_ok else " Note: forced local although the quality bar may not be met."))
    elif mode == "cloud":
        p = cloud_pool[0]
        spec = settings.cloud_map[p["variant"]]
        target = {"mode": "cloud", "engine": "cloud", "provider_model": spec["model"],
                  "reasoning_effort": spec.get("reasoning_effort"), "profile": p}
        reasons.append(f"Lowest-footprint executable model that clears the bar: {p['variant']} "
                       f"({p['carbon_g']:.2f} gCO₂e per request in the dataset).")

    if ideal and target and ideal["variant"] != target["profile"]["variant"]:
        reasons.append(f"Best option in the whole catalogue would be {ideal['variant']} "
                       f"({ideal['carbon_g']:.2f} gCO₂e), not available with your current providers.")

    # Escalade possible : modèle cloud plus fort que la cible
    escalation = None
    if cloud_ready:
        stronger = [p for p in cloud_pool if target and p["variant"] != target["profile"]["variant"]]
        if not stronger and target and target["mode"] == "local":
            stronger = cloud_pool
        if stronger:
            s = sorted(stronger, key=lambda p: -(p["scores"].get(metric) or 0))[0]
            escalation = {"variant": s["variant"], **settings.cloud_map[s["variant"]]}

    baseline = catalog.get(settings.baseline_model, L)
    return {
        "target": target, "ideal": ideal, "alternatives": ranked[1:5], "eligible_count": len(pool),
        "escalation": escalation, "baseline": baseline, "reasons": reasons,
    }
