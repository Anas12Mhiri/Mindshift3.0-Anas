"""Catalogue des modèles construit par le clustering (outputs/model_profiles.csv).

Une ligne = une variante de modèle × une longueur de réponse (300 / 1000 / 1500 / 2000 tokens),
avec ses médianes d'énergie, carbone, eau, latence, débit, scores de benchmarks et son cluster.
"""
import csv
from functools import lru_cache
from math import isfinite
from statistics import median

from app.config import settings

LENGTHS = (300, 1000, 1500, 2000)
CLUSTER_TIERS = {"C1": "light", "C2": "medium", "C3": "reasoning", "C4": "powerful"}
LIGHT_CLUSTER = "C1"
IMPACT_KEYS = ("energy_wh", "carbon_g", "water_ml")
SIZE_ORDINALS = {"Nano": 0, "Micro": 1, "Small": 2, "Medium": 3, "Large": 4}

METRICS = {
    "code": "LiveCodeBench (Coding)",
    "sci": "GPQA Diamond (Scientific Reasoning)",
    "ifb": "IFBench (Instruction Following)",
    "aaii": "Artificial Analysis Intelligence Index",
}
COLS = {
    "energy_wh": "Mean Combined Energy (Wh)",
    "carbon_g": "Mean Combined Carbon (gCO2e)",
    "water_ml": "Mean Combined Water (Site & Source, mL)",
    "ttft_s": "First Answer Token (s)",
    "tokens_per_s": "Median Tokens/s",
    "cif": "CIF",
    "wue_source": "WUE (Source)",
    "wue_site": "WUE (Site)",
    "water_intensity": "Water Intensity (mL/Wh)",
    "context_tokens": "Context Window Tokens",
    "pue": "PUE",
}


def _f(value):
    try:
        number = float(value)
        return number if isfinite(number) else None
    except (TypeError, ValueError):
        return None


@lru_cache
def load() -> dict:
    """Charge le CSV une seule fois : {(variante, longueur): profil}."""
    path = settings.path(settings.model_profiles_path)
    rows = {}
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            length = int(float(r["Query Length"]))
            prof = {
                "variant": r["Model Variant"], "model": r["Model"], "company": r["Company"], "host": r["Host"],
                "hardware": r["Hardware"], "length": length,
                "size_ordinal": SIZE_ORDINALS.get(r.get("Size")),
                "is_reasoning": r.get("Is Reasoning") in ("1", "True", "true"),
                "cluster_id": r.get("cluster_id") or None, "cluster_label": r.get("cluster_label") or None,
                "tier": CLUSTER_TIERS.get(r.get("cluster_id")),
                "retained_days": int(float(r.get("retained_days") or 0)),
                "derived": False, "source": "dataset_profile",
            }
            for key, col in COLS.items():
                prof[key] = _f(r.get(col))
            prof["scores"] = {k: _f(r.get(col)) for k, col in METRICS.items()}
            rows[(prof["variant"], length)] = prof
    return rows


def variants() -> list[str]:
    return sorted({v for v, _ in load()})


@lru_cache
def cluster_labels() -> dict[str, str]:
    return {p["cluster_id"]: p["cluster_label"] for p in load().values() if p["cluster_id"]}


def cluster_details(cluster_id: str | None) -> dict:
    return {"cluster_id": cluster_id, "cluster_label": cluster_labels().get(cluster_id),
            "tier": CLUSTER_TIERS.get(cluster_id)}


def nearest_length(tokens: int) -> int:
    return min(LENGTHS, key=lambda L: abs(L - tokens))


@lru_cache
def _length_ratio(length: int) -> float | None:
    rows = load()
    ratios = []
    for (variant, tokens), profile in rows.items():
        if tokens == length and profile["energy_wh"] is not None:
            reference = rows.get((variant, 1000))
            if reference and reference["energy_wh"]:
                ratios.append(profile["energy_wh"] / reference["energy_wh"])
    return median(ratios) if ratios else None


def get(variant: str, length: int) -> dict | None:
    """Profil d'une variante à une longueur ; si absent, dérivé de 1000 tokens (marqué derived)."""
    data = load()
    profile = data.get((variant, length))
    if profile and complete_impact(profile):
        return profile
    ref = data.get((variant, 1000))
    if length == 1000 or not ref or (k := _length_ratio(length)) is None:
        return profile
    out = {**ref, "length": length, "derived": True}
    for key in IMPACT_KEYS:
        out[key] = ref[key] * k if ref[key] is not None else None
    return out


def complete_impact(profile: dict) -> bool:
    return all(profile.get(key) is not None for key in IMPACT_KEYS)


def is_candidate(profile: dict) -> bool:
    return profile["retained_days"] >= settings.min_retained_days and complete_impact(profile)


def candidates(length: int) -> list[dict]:
    """Profils fiables (assez de jours de mesure, impacts connus) pour une longueur donnée."""
    return [p for (_, tokens), p in load().items() if tokens == length and is_candidate(p)]


def best_score(metric: str, length: int) -> float:
    values = [p["scores"][metric] for p in candidates(length) if p["scores"].get(metric) is not None]
    return max(values) if values else 0.0


def median_of(key: str, length: int = 1000) -> float | None:
    values = [p[key] for p in candidates(length) if p.get(key) is not None]
    return median(values) if values else None


@lru_cache
def clusters() -> list[dict]:
    """Profils médians des clusters (outputs/cluster_profiles.csv)."""
    path = settings.path(settings.cluster_profiles_path)
    out = []
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            out.append({
                "length": int(float(r["Query Length"])), "cluster_id": r["cluster_id"],
                "label": cluster_labels().get(r["cluster_id"]), "source": "cluster_proxy",
                "models": int(float(r["model_variants"])),
                "energy_wh": _f(r["median Mean Combined Energy (Wh)"]),
                "carbon_g": _f(r["median Mean Combined Carbon (gCO2e)"]),
                "water_ml": _f(r["median Mean Combined Water (Site & Source, mL)"]),
                "aaii": _f(r["median Artificial Analysis Intelligence Index"]),
                "ttft_s": _f(r["median First Answer Token (s)"]),
                "tokens_per_s": _f(r["median Median Tokens/s"]),
            })
    return out


def cluster_median(cluster_id: str, length: int) -> dict | None:
    return next((c for c in clusters() if c["cluster_id"] == cluster_id and c["length"] == length), None)
