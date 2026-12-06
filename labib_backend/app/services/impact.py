"""Impact environnemental d'une exécution, avec sa source toujours indiquée.

Sources possibles :
- measured_gpu       : énergie mesurée pendant l'exécution locale (nvidia-smi) ;
- dataset_profile    : médiane du dataset pour ce modèle et cette longueur de réponse (cloud) ;
- dataset_proxy      : même modèle mesuré dans le dataset, utilisé comme approximation du local ;
- cluster_proxy      : médiane du cluster « léger » quand le modèle local n'est pas dans le dataset.
"""
from app.config import settings
from app.services import catalog

SOURCES = ("measured_gpu", "dataset_profile", "dataset_proxy", "cluster_proxy")


def source_list(*values: str) -> list[str]:
    available = {source for value in values for source in value.split("+")}
    return [source for source in SOURCES if source in available]


def for_profile(profile: dict, source: str) -> dict:
    return {
        "energy_wh": round(profile["energy_wh"], 5), "carbon_g": round(profile["carbon_g"], 5),
        "water_ml": round(profile["water_ml"], 4), "source": source,
        "dataset_variant": profile["variant"], "reply_length_tokens": profile["length"],
        "derived_length": profile.get("derived", False),
        "warning": "Reference values from the MindShift dataset (median), not a direct measurement of this request.",
    }


def for_local(profile: dict, measured: dict | None) -> dict:
    cif = (settings.local_cif_kg_per_kwh or catalog.median_of("cif")) if measured else None
    wue = catalog.median_of("wue_source") if measured else None
    if measured and cif is not None and wue is not None:
        wh = measured["energy_wh"]
        out = {
            "energy_wh": round(wh, 5), "carbon_g": round(wh * cif, 5), "water_ml": round(wh * wue, 4),
            "source": "measured_gpu", "measurement": measured,
            "carbon_factor_kg_per_kwh": cif,
            "carbon_factor_source": "LOCAL_CIF_KG_PER_KWH (.env)" if settings.local_cif_kg_per_kwh else "dataset median CIF (proxy)",
            "warning": "Energy measured on the GPU only (nvidia-smi); CPU/RAM not included. Carbon and water use conversion factors.",
        }
        if profile.get("proxy") == "same_model_in_dataset":
            out["same_model_in_datacenter"] = for_profile(profile, "dataset_profile")
        return out
    src = "dataset_proxy" if profile.get("proxy") == "same_model_in_dataset" else "cluster_proxy"
    out = for_profile(profile, src)
    reason = "Dataset conversion factors unavailable" if measured else "No GPU measurement available"
    reference = "same model in a datacenter" if src == "dataset_proxy" else "light cluster median"
    out["warning"] = f"{reason}: using the {reference} as a proxy."
    return out


def add(a: dict, b: dict) -> dict:
    return {**a, "energy_wh": round(a["energy_wh"] + b["energy_wh"], 5), "carbon_g": round(a["carbon_g"] + b["carbon_g"], 5),
            "water_ml": round(a["water_ml"] + b["water_ml"], 4), "source": f"{a['source']}+{b['source']}",
            "sources": source_list(a["source"], b["source"]), "includes_escalation": True,
            "warning": f"{a['warning']} Includes the cloud retry ({b['warning']})"}
