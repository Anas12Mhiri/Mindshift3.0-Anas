import csv
from pathlib import Path
from app.config import settings

def _to_float(value):
    try:
        return float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return None

def estimate_impact(model_name: str, complexity: str, latency_ms: float, task_type: str) -> dict:
    # Try matching a reference row from the user's environmental benchmark CSV.
    path = Path(settings.dataset_path) if settings.dataset_path else None
    if path and path.is_file():
        try:
            with path.open("r", encoding="utf-8-sig", newline="") as f:
                rows = list(csv.DictReader(f))
            candidates = [r for r in rows if model_name.lower() in str(r.get("Model", "")).lower()]
            if candidates:
                row = candidates[0]
                energy = _to_float(row.get("Mean Combined Energy (Wh)"))
                carbon = _to_float(row.get("Mean Combined Carbon (gCO2e)"))
                water = _to_float(row.get("Mean Combined Water (Site & Source, mL)"))
                if energy is not None and carbon is not None and water is not None:
                    return {
                        "energy_wh": energy, "carbon_g": carbon, "water_ml": water,
                        "source": "benchmark_dataset",
                        "warning": "Valeurs de référence du dataset, pas une mesure directe de cette requête."
                    }
        except (OSError, csv.Error):
            pass

    # Transparent illustrative estimates for prototype UI only; not measured values.
    level = {"low": 1.0, "medium": 2.5, "high": 5.0}.get(complexity, 1.0)
    local = "local" in model_name.lower() or model_name.startswith("ollama:")
    factor = 0.65 if local else 1.0
    task_factor = 1.15 if task_type in ("coding", "reasoning") else 1.0
    return {
        "energy_wh": round(level * factor * task_factor, 4),
        "carbon_g": round(level * factor * task_factor * 0.35, 4),
        "water_ml": round(level * factor * task_factor * 8.0, 4),
        "source": "demo_estimate",
        "warning": "Estimation illustrative du prototype ; ne constitue pas une mesure réelle."
    }
