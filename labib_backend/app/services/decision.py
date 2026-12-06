"""Choose an executable model within the task's cluster and quality limits."""
import math
from sys import float_info

from app.config import settings
from app.services import catalog


def _rank(pool: list[dict], priority: str, metric: str, length: int) -> list[dict]:
    if priority == "quality":
        return sorted(pool, key=lambda p: (-(p["scores"].get(metric) or 0), p["carbon_g"]))
    if priority == "balanced" and pool:
        def log_values(profile):
            latency = (profile["ttft_s"] or 0) + length / max(profile["tokens_per_s"] or 1, 1)
            return math.log(max(profile["carbon_g"], float_info.min)), math.log(latency)

        values = {p["variant"]: log_values(p) for p in pool}
        carbon, latency = zip(*values.values())
        bounds = [(min(column), max(column)) for column in (carbon, latency)]

        def balance(profile):
            scaled = [(value - low) / (high - low) if high > low else 0
                      for value, (low, high) in zip(values[profile["variant"]], bounds)]
            return 0.65 * scaled[0] + 0.35 * scaled[1]

        return sorted(pool, key=balance)
    return sorted(pool, key=lambda p: p["carbon_g"])


def eligible(profile: dict, analysis: dict) -> bool:
    if analysis["complexity"] == "low":
        return profile.get("ttft_s") is not None and profile["ttft_s"] <= 3
    value = profile["scores"].get(analysis["metric_key"])
    return value is not None and value >= analysis["required_score"]


def local_profile(local_model: str | None, length: int) -> dict | None:
    """Use a matching dataset profile or the light cluster median as an impact proxy."""
    reference = settings.freetoken_reference_variant if settings.local_engine == "freetoken" else ""
    variant = reference or settings.local_map.get(local_model, local_model)
    if variant and (profile := catalog.get(variant, length)) and catalog.complete_impact(profile):
        return {**profile, "proxy": "same_model_in_dataset"}
    cluster = catalog.cluster_median(catalog.LIGHT_CLUSTER, length)
    if not cluster or not catalog.complete_impact(cluster):
        return None
    return {**cluster, **catalog.cluster_details(catalog.LIGHT_CLUSTER),
            "variant": f"{local_model} (light-cluster proxy)", "model": local_model, "host": "local",
            "scores": {}, "derived": False, "proxy": "light_cluster_median"}


def _cluster_expansion(allowed: list[str]) -> list[str]:
    ordered = list(catalog.CLUSTER_TIERS)
    strongest = max(ordered.index(cluster_id) for cluster_id in allowed)
    return [c for c in ordered[strongest + 1:] + ordered[:strongest][::-1] if c not in allowed]


def _cloud_target(profile: dict, model_map: dict) -> dict:
    spec = model_map[profile["variant"]]
    return {"mode": "cloud", "engine": "cloud", "provider_model": spec["model"],
            "reasoning_effort": spec.get("reasoning_effort"), "profile": profile}


def decide(analysis: dict, preference: str, priority: str, local: dict, cloud_ready: bool) -> dict:
    length = analysis["expected_tokens"]
    metric = analysis["metric_key"]
    complexity = analysis["complexity"]
    allowed = settings.allowed_clusters[complexity][:]
    searched = allowed[:]

    reasons = [f"Detected a {complexity}-complexity {analysis['task_type']} request "
               f"(score {analysis['complexity_score']}/100, expected reply ≈ {length} tokens)."]
    if complexity == "low":
        reasons.append("Simple task: no benchmark minimum, cloud models must reach their first token in ≤ 3 s.")
    else:
        reasons.append(f"Quality bar: ≥ {analysis['required_score']} on {analysis['quality_metric']} "
                       f"({analysis['required_pct']:.0f} % of the best available score, {analysis['best_available_score']}).")
    reasons.append(f"Allowed clusters for this complexity: {', '.join(allowed)}.")

    local_target = None
    if preference != "cloud" and local.get("ready"):
        profile = local_profile(local["model"], length)
        if profile:
            local_target = {"mode": "local", "engine": local["engine"], "provider_model": local["model"],
                            "reasoning_effort": None, "profile": profile}
    local_ok = local_target and (complexity == "low" or eligible(local_target["profile"], analysis))

    model_map = settings.cloud_map if cloud_ready else {}
    cloud = [p for variant in model_map if (p := catalog.get(variant, length))
             and p["tier"] and catalog.complete_impact(p)]
    cloud_eligible = [p for p in cloud if catalog.is_candidate(p) and eligible(p, analysis)] if preference != "local" else []

    target = None
    if local_target or (cloud and preference != "local"):
        for stage in [allowed, *([c] for c in _cluster_expansion(allowed))]:
            if stage is not allowed:
                reasons.append(f"Cluster search widened to {stage[0]} because no executable model in "
                               f"{', '.join(searched)} met the requirements.")
                searched.extend(stage)
            if local_ok and catalog.LIGHT_CLUSTER in stage:
                target = local_target
                break
            ranked_cloud = _rank([p for p in cloud_eligible if p["cluster_id"] in stage], priority, metric, length)
            if ranked_cloud:
                target = _cloud_target(ranked_cloud[0], model_map)
                break

    qualified = target is not None
    if not target:
        if cloud and preference != "local":
            target = _cloud_target(_rank(cloud, "quality", metric, length)[0], model_map)
        else:
            target = local_target
        if target:
            reasons.append("No executable model met all requirements. Using the best available option.")

    if target and target["mode"] == "local":
        reasons.append(f"Runs on your machine with {target['provider_model']} ({target['engine']}). "
                       f"Local execution uses {catalog.LIGHT_CLUSTER} ({catalog.CLUSTER_TIERS[catalog.LIGHT_CLUSTER]}).")
    elif target:
        profile = target["profile"]
        selection = {"eco": "Lowest estimated footprint", "balanced": "Best footprint and speed balance",
                     "quality": "Highest benchmark score"}[priority] if qualified else "Strongest available fallback"
        reasons.append(f"{selection} among executable options: {profile['variant']} "
                       f"({profile['cluster_id']}, {profile['tier']}, {profile['carbon_g']:.2f} gCO₂e per request in the dataset).")
    else:
        reasons.append("No executable model is available for the requested execution preference.")

    pool = [p for p in catalog.candidates(length) if p["cluster_id"] in searched and eligible(p, analysis)]
    ranked = _rank(pool, priority, metric, length)
    ideal = ranked[0] if ranked else None
    selected = target["profile"] if target else None
    alternatives = [p for p in ranked if p is not ideal and (not selected or p["variant"] != selected["variant"])][:4]

    escalation = None
    if selected:
        score = selected["scores"].get(metric)
        stronger = [p for p in cloud if p["variant"] != selected["variant"]
                    and (value := p["scores"].get(metric)) is not None
                    and value >= analysis["required_score"] and (score is None or value > score)]
        candidates = [p for p in stronger if p["cluster_id"] in searched] or stronger
        if candidates:
            escalation = _cloud_target(_rank(candidates, "quality", metric, length)[0], model_map)

    baseline = catalog.get(settings.baseline_model, length)
    return {
        "target": target, "ideal": ideal, "alternatives": alternatives, "eligible_count": len(pool),
        "escalation": escalation, "baseline": baseline if baseline and catalog.complete_impact(baseline) else None,
        "allowed_clusters": allowed, "searched_clusters": searched, "cluster_widened": searched != allowed,
        "reasons": reasons,
    }
