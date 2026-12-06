"""Build comparable model-scenario profiles from the exploratory notebook's exports."""

from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import FunctionTransformer, RobustScaler


VARIANT = "Model Variant"
SCENARIO = "Query Length Category"
TOKENS = "Query Length"
DATE = "Snapshot Date"
ENERGY = "Mean Combined Energy (Wh)"
CARBON = "Mean Combined Carbon (gCO2e)"
WATER = "Mean Combined Water (Site & Source, mL)"
INTELLIGENCE = "Artificial Analysis Intelligence Index"
LATENCY = "First Answer Token (s)"
THROUGHPUT = "Median Tokens/s"
CIF = "CIF"
WATER_INTENSITY = "Water Intensity (mL/Wh)"
WATER_SITE = "Mean Combined Water (Site, mL)"
WATER_SOURCE = "Mean Combined Water (Source, mL)"
STALE = "flag_stale_measure"
IMPUTED = "flag_env_imputed"
SPIKES = ["flag_energy_spike", "flag_throughput_spike"]
REFERENCE = "Medium"
KEY = [VARIANT, SCENARIO]
DAY_KEY = [*KEY, DATE]
STABLE_METADATA = [
    "Model", "API ID", "Company", "Host", "Hardware", "Size", "Context Window Tokens", "Is Reasoning",
]
BENCHMARKS = [
    INTELLIGENCE, "AA-LCR (Long Context Reasoning)", "IFBench (Instruction Following)",
    "LiveCodeBench (Coding)", "SciCode (Coding)", "GPQA Diamond (Scientific Reasoning)",
    "Humanity's Last Exam (Reasoning & Knowledge)", "MMLU-Pro (Reasoning & Knowledge)",
    "MMMU-Pro (Visual Reasoning)", "Terminal-Bench Hard (Agentic Coding & Terminal Use)",
    "AIME 2025 (Competition Math)", "GDPval-AA", "τ²-Bench Telecom (Agentic Tool Use)",
    "AA-Omniscience Index", "AA-Omniscience Accuracy", "AA-Omniscience Non-Hallucination Rate",
    "AIME 2024 (Competition Math)", "APEX-Agents-AA", "CritPt (Physics Reasoning)",
    "HumanEval (Coding)", "Math 500 (Competition Math)",
]
INFERENCE = [LATENCY, THROUGHPUT, "P95 First Chunk (s)", "P5 Tokens/s"]
ENVIRONMENT = [ENERGY, CARBON, WATER, WATER_SITE, WATER_SOURCE, CIF, WATER_INTENSITY]
INFRASTRUCTURE = ["PUE", "WUE (Site)", "WUE (Source)"]
PROFILE_VALUES = [*ENVIRONMENT, *INFERENCE, *INFRASTRUCTURE, *BENCHMARKS]
CORE = [ENERGY, INTELLIGENCE, LATENCY, THROUGHPUT]
FEATURE_SETS = {
    "energy_quality_inference": CORE,
    "energy_inference": [ENERGY, LATENCY, THROUGHPUT],
    "energy_quality_inference_intensities": [*CORE, CIF, WATER_INTENSITY],
}
PRIMARY = next(iter(FEATURE_SETS))
FILES = {
    "raw": Path("Data/master_environmental_dataset.csv"),
    "clean": Path("outputs/environmental_dataset_clean.csv"),
    "ml_ready": Path("outputs/environmental_dataset_ml_ready.csv"),
    "dictionary": Path("outputs/data_dictionary.csv"),
}


def audit_inputs(root: Path):
    """Read each input once and reconcile the exports with the data dictionary."""
    raw = pd.read_csv(root / FILES["raw"], low_memory=False)
    clean = pd.read_csv(root / FILES["clean"], low_memory=False)
    ml = pd.read_csv(root / FILES["ml_ready"], low_memory=False)
    dictionary = pd.read_csv(root / FILES["dictionary"])
    required = {*DAY_KEY, TOKENS, *STABLE_METADATA, *PROFILE_VALUES, STALE, IMPUTED, *SPIKES}
    if missing := required.difference(clean):
        raise ValueError(f"Clean export is missing columns: {sorted(missing)}")
    if list(dictionary["colonne"]) != clean.columns.tolist():
        raise ValueError("Data dictionary does not match the cleaned export.")

    raw_key = ["SnapshotDate", "Model", "API ID", "Host", "length"]
    clean_key = [DATE, "Model", "API ID", "Host", SCENARIO]
    common = [DATE, VARIANT, TOKENS, INTELLIGENCE, ENERGY, CARBON, WATER]
    summary = pd.DataFrame([
        {
            "input": str(FILES[name]), "rows": len(frame), "columns": frame.shape[1],
            "exact_duplicate_rows": int(frame.duplicated().sum()),
            "missing_cells": int(frame.isna().sum().sum()),
            "duplicate_snapshot_keys": int(frame.duplicated(keys).sum()),
        }
        for name, frame, keys in [
            ("raw", raw, raw_key), ("clean", clean, DAY_KEY), ("ml_ready", ml, [DATE, VARIANT, TOKENS]),
        ]
    ])
    linkage = pd.Series({
        "raw repeated keys before variant split": int(raw.duplicated(raw_key).sum()),
        "clean repeated keys without variant": int(clean.duplicated(clean_key).sum()),
        "ML-ready matches clean on shared identifiers and primary targets": clean[common].equals(ml[common]),
        "raw '--' cells": int(raw.eq("--").sum().sum()),
    }, name="value")
    missing = dictionary.copy()
    missing["missing_rows"] = missing["colonne"].map(clean.isna().sum())
    missing["missing_pct"] = missing["missing_rows"] / len(clean) * 100
    missing = missing.sort_values(["missing_rows", "colonne"], ascending=[False, True])
    columns = [*DAY_KEY, TOKENS, *STABLE_METADATA, *PROFILE_VALUES, STALE, IMPUTED, *SPIKES]
    snapshots = clean[columns].copy()
    snapshots[DATE] = pd.to_datetime(snapshots[DATE], errors="raise")
    return snapshots, summary, linkage, missing


def prepare_snapshots(snapshots: pd.DataFrame):
    """Validate identity and use missing values to represent invalid numeric inputs."""
    frame = snapshots.drop_duplicates().copy()
    if frame[DAY_KEY + STABLE_METADATA + [TOKENS]].isna().any().any():
        raise ValueError("Missing required snapshot identity or metadata.")
    if frame.duplicated(DAY_KEY).any():
        raise ValueError("Multiple different rows share a model, scenario and day.")
    if frame.groupby(VARIANT)[STABLE_METADATA].nunique().gt(1).any().any():
        raise ValueError("Deployment metadata changed within a model variant.")
    if frame.groupby(SCENARIO)[TOKENS].nunique().gt(1).any():
        raise ValueError("Query length category has multiple token counts.")
    flags = [STALE, IMPUTED, *SPIKES]
    if not frame[flags].isin([0, 1]).all().all():
        raise ValueError("Expected binary quality flags in the cleaned export.")

    values = frame[PROFILE_VALUES].astype(float)
    invalid = ~np.isfinite(values) & values.notna()
    positive = [ENERGY, *INFERENCE, CIF, WATER_INTENSITY]
    nonnegative = [CARBON, WATER, WATER_SITE, WATER_SOURCE, "WUE (Site)", "WUE (Source)"]
    invalid[positive] |= values[positive].le(0)
    invalid[nonnegative] |= values[nonnegative].lt(0)
    invalid["PUE"] |= values["PUE"].lt(1)
    invalid[INTELLIGENCE] |= values[INTELLIGENCE].lt(0)
    frame[PROFILE_VALUES] = values.mask(invalid)
    return frame, invalid.sum().rename("invalid_rows")


def retained_snapshots(frame, *, include_stale=False):
    """Select eligible source observations using the upstream quality flags."""
    keep = frame[IMPUTED].eq(0)
    if not include_stale:
        keep &= frame[STALE].eq(0)
    return frame.loc[keep]


def aggregate_profiles(frame, *, include_stale=False):
    """Give retained days equal weight within each variant and scenario."""
    kept = retained_snapshots(frame, include_stale=include_stale)
    original = frame.groupby(KEY, sort=True)
    groups = kept.groupby(KEY, sort=True)
    profiles = original[[TOKENS, *STABLE_METADATA]].first()
    profiles = profiles.join(groups[PROFILE_VALUES].median())
    profiles = profiles.join(original.agg(
        source_days=(DATE, "size"),
        latest_snapshot_date=(DATE, "max"),
        upstream_stale_days=(STALE, "sum"),
        upstream_imputed_days=(IMPUTED, "sum"),
    ))
    profiles = profiles.join(groups.agg(
        retained_days=(DATE, "size"),
        first_retained_date=(DATE, "min"),
        last_retained_date=(DATE, "max"),
        intelligence_days=(INTELLIGENCE, "count"),
        retained_energy_spikes=(SPIKES[0], "sum"),
        retained_throughput_spikes=(SPIKES[1], "sum"),
    ))
    complete = kept[CORE].notna().all(axis=1).groupby([kept[key] for key in KEY]).sum()
    profiles = profiles.join(complete.rename("complete_core_days"))
    iqr_metrics = [ENERGY, CARBON, WATER, LATENCY, THROUGHPUT]
    iqr = groups[iqr_metrics].quantile(0.75) - groups[iqr_metrics].quantile(0.25)
    profiles = profiles.join(iqr.add_suffix(" IQR"))
    count_cols = [
        "retained_days", "intelligence_days", "retained_energy_spikes",
        "retained_throughput_spikes", "complete_core_days",
    ]
    profiles[count_cols] = profiles[count_cols].fillna(0).astype(int)
    profiles["benchmark_scores_available"] = profiles[BENCHMARKS].notna().sum(axis=1)
    profiles["energy_per_1k_input_tokens_wh"] = profiles[ENERGY] * 1000 / profiles[TOKENS]
    return profiles.reset_index().sort_values([TOKENS, VARIANT], ignore_index=True)


def query_length_effect(frame):
    """Compare scenarios within the same variant and day, then weight variants equally."""
    values = [ENERGY, CARBON, WATER, LATENCY, THROUGHPUT]
    kept = retained_snapshots(frame)
    ref = kept.loc[kept[SCENARIO].eq(REFERENCE), [VARIANT, DATE, *values]]
    results = []
    for (tokens, scenario), group in kept.groupby([TOKENS, SCENARIO]):
        if scenario == REFERENCE:
            continue
        pairs = group[[VARIANT, DATE, *values]].merge(
            ref, on=[VARIANT, DATE], suffixes=("", "_reference"), validate="one_to_one",
        )
        for value in values:
            denominator = pairs[f"{value}_reference"]
            ratios = pairs[value].div(denominator.where(denominator.gt(0)))
            by_variant = ratios.groupby(pairs[VARIANT]).median().dropna()
            results.append({
                SCENARIO: scenario, TOKENS: tokens, "metric": value,
                "paired_days": int(ratios.notna().sum()), "paired_models": len(by_variant),
                "median_ratio": by_variant.median(), "q25_ratio": by_variant.quantile(0.25),
                "q75_ratio": by_variant.quantile(0.75),
            })
    return pd.DataFrame(results)


def make_preprocessor(features):
    """Log-scale positive ratio variables and robust-scale all selected features."""
    logged = [feature for feature in features if feature != INTELLIGENCE]
    linear = [feature for feature in features if feature == INTELLIGENCE]
    columns = ColumnTransformer([
        ("log10", FunctionTransformer(np.log10, feature_names_out="one-to-one"), logged),
        ("linear", "passthrough", linear),
    ], verbose_feature_names_out=False)
    return make_pipeline(columns, RobustScaler())
