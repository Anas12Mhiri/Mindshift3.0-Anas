"""Shared contract for training and serving the energy regressor."""
import math

from app.services import catalog

VARIANT = "Model Variant"
LENGTH = "Query Length"
ENERGY = catalog.COLS["energy_wh"]
CARBON = catalog.COLS["carbon_g"]
WATER = catalog.COLS["water_ml"]
WATER_INTENSITY = catalog.COLS["water_intensity"]
INTELLIGENCE = catalog.METRICS["aaii"]
CATEGORICAL = ["Host", "Hardware"]
PROFILE_NUMERIC = {
    "Size Ordinal": "size_ordinal",
    "Is Reasoning": "is_reasoning",
    "Context Window Tokens": "context_tokens",
    "PUE": "pue",
    "CIF": "cif",
    "WUE (Site)": "wue_site",
    "WUE (Source)": "wue_source",
}
TIMINGS = {"Log Latency": catalog.COLS["ttft_s"], "Log Throughput": catalog.COLS["tokens_per_s"]}


def feature_columns(with_timings: bool) -> list[str]:
    return [LENGTH, *PROFILE_NUMERIC, INTELLIGENCE, *CATEGORICAL, *(TIMINGS if with_timings else ())]


def profile_features(profile: dict, tokens: int, reference: dict, with_timings: bool) -> dict:
    values = {
        LENGTH: tokens,
        **{column: profile.get(key) for column, key in PROFILE_NUMERIC.items()},
        INTELLIGENCE: profile["scores"].get("aaii"),
        "Host": profile["host"],
        "Hardware": profile["hardware"],
    }
    if with_timings:
        for column, key in (("Log Latency", "ttft_s"), ("Log Throughput", "tokens_per_s")):
            value = reference.get(key)
            values[column] = math.log10(value) if value is not None and value > 0 else None
    return {key: values[key] if values[key] is not None else math.nan for key in feature_columns(with_timings)}
