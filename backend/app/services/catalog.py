"""Catalogue des modèles construit par le clustering (outputs/model_profiles.csv).

Une ligne = une variante de modèle × une longueur de réponse (300 / 1000 / 1500 / 2000 tokens),
avec ses médianes d'énergie, carbone, eau, latence, débit, scores de benchmarks et son cluster.
"""
import csv
from functools import lru_cache
from statistics import median

from app.config import settings

LENGTHS = (300, 1000, 1500, 2000)
# Rapport médian intra-modèle énergie(L) / énergie(1000) mesuré sur le dataset,
# utilisé seulement quand une variante n'a pas été mesurée à une longueur donnée.
LENGTH_RATIO = {300: 1 / 2.991, 1000: 1.0, 1500: 4.562 / 2.991, 2000: 7.961 / 2.991}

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
    "pue": "PUE",
}


def _f(value):
    try:
        return float(value)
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
                "is_reasoning": r.get("Is Reasoning") in ("1", "True", "true"),
                "cluster_id": r.get("cluster_id") or None, "cluster_label": r.get("cluster_label") or None,
                "retained_days": int(float(r.get("retained_days") or 0)),
                "derived": False,
            }
            for key, col in COLS.items():
                prof[key] = _f(r.get(col))
            prof["scores"] = {k: _f(r.get(col)) for k, col in METRICS.items()}
            rows[(prof["variant"], length)] = prof
    return rows


def variants() -> list[str]:
    return sorted({v for v, _ in load()})


def nearest_length(tokens: int) -> int:
    return min(LENGTHS, key=lambda L: abs(L - tokens))


def get(variant: str, length: int) -> dict | None:
    """Profil d'une variante à une longueur ; si absent, dérivé de 1000 tokens (marqué derived)."""
    data = load()
    if (variant, length) in data:
        return data[(variant, length)]
    ref = data.get((variant, 1000))
    if not ref:
        return None
    k = LENGTH_RATIO[length]
    out = {**ref, "length": length, "derived": True}
    for key in ("energy_wh", "carbon_g", "water_ml"):
        out[key] = ref[key] * k if ref[key] is not None else None
    return out


def candidates(length: int) -> list[dict]:
    """Profils fiables (assez de jours de mesure, impacts connus) pour une longueur donnée."""
    return [p for (v, L), p in load().items()
            if L == length and p["retained_days"] >= settings.min_retained_days
            and p["energy_wh"] is not None and p["carbon_g"] is not None]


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
                "length": int(float(r["Query Length"])), "cluster_id": r["cluster_id"], "label": r["cluster_label"],
                "models": int(float(r["model_variants"])),
                "energy_wh": _f(r["median Mean Combined Energy (Wh)"]),
                "carbon_g": _f(r["median Mean Combined Carbon (gCO2e)"]),
                "water_ml": _f(r["median Mean Combined Water (Site & Source, mL)"]),
                "aaii": _f(r["median Artificial Analysis Intelligence Index"]),
            })
    return out


def cluster_median(cluster_id: str, length: int) -> dict | None:
    return next((c for c in clusters() if c["cluster_id"] == cluster_id and c["length"] == length), None)
