"""Interpret cluster assignments and prepare scenario-level data for EcoRouter."""

from pathlib import Path
from tempfile import TemporaryDirectory

import joblib
import numpy as np
import pandas as pd
import sklearn

from .clustering import SEED
from .preprocessing import (
    CARBON, CIF, CORE, ENERGY, FEATURE_SETS, INFERENCE, INTELLIGENCE, KEY, LATENCY,
    PRIMARY, REFERENCE, SCENARIO, STABLE_METADATA, THROUGHPUT, TOKENS, VARIANT,
    WATER, WATER_INTENSITY,
)


CLUSTER = "cluster_id"
LABEL = "cluster_label"
STATUS = "reference_cluster_status"
RANK = "rank_within_cluster"
OBJECTIVES = {
    "energy_quality_latency": {ENERGY: 1, INTELLIGENCE: -1, LATENCY: 1},
    "carbon_water_quality_latency": {CARBON: 1, WATER: 1, INTELLIGENCE: -1, LATENCY: 1},
}
PRIMARY_PARETO = next(iter(OBJECTIVES))
INTERPRETATION = {
    ENERGY: ("Lower energy", "Higher energy"),
    INTELLIGENCE: ("lower intelligence scores", "higher intelligence scores"),
    LATENCY: ("shorter first-token latency", "longer first-token latency"),
    THROUGHPUT: ("lower throughput", "higher throughput"),
}
PROFILE_METRICS = [
    ENERGY, CARBON, WATER, INTELLIGENCE, *INFERENCE, CIF, WATER_INTENSITY,
    "LiveCodeBench (Coding)", "GPQA Diamond (Scientific Reasoning)", "retained_days",
]
CSV_FILES = {
    "cluster_assignments": "cluster_assignments.csv",
    "cluster_profiles": "cluster_profiles.csv",
    "model_efficiency_ranking": "model_efficiency_ranking.csv",
    "pareto_frontier": "pareto_frontier.csv",
    "clustering_metrics": "clustering_metrics.csv",
    "model_profiles": "model_profiles.csv",
}


def interpret_labels(reference, cluster_ids):
    """Describe extremes when a cluster median is outside the cohort's middle third."""
    lower, upper = (reference[CORE].quantile(q) for q in (1 / 3, 2 / 3))
    medians = reference.assign(**{CLUSTER: cluster_ids}).groupby(CLUSTER)[CORE].median()
    names = {}
    for cluster_id, row in medians.iterrows():
        descriptions = []
        for metric, (low_name, high_name) in INTERPRETATION.items():
            if row[metric] < lower[metric]:
                descriptions.append(low_name)
            elif row[metric] > upper[metric]:
                descriptions.append(high_name)
        label = ", ".join(descriptions)
        names[cluster_id] = label[0].upper() + label[1:] if label else "Intermediate feature medians"
    return names


def assign_reference(medium, reference, selected):
    """Number clusters by ascending median energy and preserve uncovered variants."""
    medians = reference.assign(native_label=selected.labels).groupby("native_label")[ENERGY].median()
    order = medians.drop(index=-1, errors="ignore").sort_values(kind="stable").index
    label_map = {int(native): f"C{number}" for number, native in enumerate(order, 1)}
    cluster_ids = pd.Series(selected.labels, index=reference.index).map(label_map)
    names = interpret_labels(reference, cluster_ids)
    columns = [
        VARIANT, *STABLE_METADATA, SCENARIO, TOKENS, *CORE, CARBON, WATER, "retained_days",
        "intelligence_days", "last_retained_date",
    ]
    assignments = medium[columns].copy()
    assignments[CLUSTER] = cluster_ids
    assignments[LABEL] = assignments[CLUSTER].map(names)
    assignments[STATUS] = "missing_reference_features"
    assignments.loc[medium[INTELLIGENCE].isna(), STATUS] = "missing_reference_intelligence"
    assignments.loc[reference.index, STATUS] = "assigned"
    assignments.loc[cluster_ids.index[cluster_ids.isna()], STATUS] = "noise"
    assignments["missing_reference_features"] = medium[CORE].apply(
        lambda row: " | ".join(row.index[row.isna()]), axis=1,
    )
    density_noise = (
        pd.Series(selected.density_labels == -1, index=reference.index, dtype="boolean")
        if selected.density_labels is not None else pd.Series(dtype="boolean")
    )
    assignments["dbscan_diagnostic_noise"] = density_noise
    return assignments.reset_index(drop=True), label_map


def summarize_clusters(profiles):
    """Summarize model medians separately within each query-length scenario."""
    groups = profiles.dropna(subset=[CLUSTER]).groupby([TOKENS, SCENARIO, CLUSTER, LABEL], sort=True)
    medians = groups[PROFILE_METRICS].median().add_prefix("median ")
    counts = groups.agg(
        model_variants=(VARIANT, "size"),
        variants_with_intelligence=(INTELLIGENCE, "count"),
        variants_with_estimates=(ENERGY, "count"),
    )
    return counts.join(medians).reset_index()


def objective_costs(frame, objectives):
    """Return complete finite objectives, oriented so lower is better."""
    directions = pd.Series(objectives, dtype=float)
    values = frame[directions.index].astype(float)
    return values.loc[np.isfinite(values).all(axis=1)].mul(directions)


def dominance_matrix(costs):
    values = costs.to_numpy(dtype=float)
    left = values[:, np.newaxis, :]
    right = values[np.newaxis, :, :]
    return np.less_equal(left, right).all(axis=2) & np.less(left, right).any(axis=2)


def pareto_flags(frame, objectives):
    """Mark nondominated complete rows and leave incomplete rows unknown."""
    costs = objective_costs(frame, objectives)
    flags = pd.Series(pd.NA, index=frame.index, dtype="boolean")
    flags.loc[costs.index] = ~dominance_matrix(costs).any(axis=0)
    return flags


def pareto_frontiers(profiles):
    """Compute two frontiers within each scenario, retaining eligibility in profiles."""
    flags = pd.DataFrame(index=profiles.index)
    frontiers = []
    columns = [
        *KEY, TOKENS, "API ID", "Host", CLUSTER, ENERGY, CARBON, WATER, INTELLIGENCE,
        LATENCY, THROUGHPUT, "retained_days", "intelligence_days", "last_retained_date",
    ]
    for name, objectives in OBJECTIVES.items():
        flags[f"pareto_{name}"] = pd.Series(pd.NA, index=profiles.index, dtype="boolean")
        flag_column = f"pareto_{name}"
        for _, group in profiles.groupby(TOKENS, sort=True):
            members = pareto_flags(group, objectives)
            flags.loc[group.index, flag_column] = members
            costs = objective_costs(group, objectives)
            front = group.loc[members.fillna(False), columns].copy()
            front["objective_set"] = name
            front["eligible_models"] = len(costs)
            extrema = costs.eq(costs.min())
            front["best_objectives_in_scenario"] = [
                " | ".join(extrema.columns[extrema.loc[index]]) for index in front.index
            ]
            frontiers.append(front.sort_values([ENERGY, VARIANT]))
    return pd.concat(frontiers, ignore_index=True), flags


def pareto_layers(costs):
    dominance = dominance_matrix(costs)
    remaining = np.arange(len(costs))
    layers = np.empty(len(costs), dtype=int)
    layer = 1
    while len(remaining):
        front = ~dominance[np.ix_(remaining, remaining)].any(axis=0)
        layers[remaining[front]] = layer
        remaining = remaining[~front]
        layer += 1
    return layers


def rank_within_clusters(profiles):
    """Rank Pareto layers first, then equal-weight objective percentile ranks."""
    columns = [
        *KEY, TOKENS, CLUSTER, LABEL, "API ID", "Host", ENERGY, CARBON, WATER,
        INTELLIGENCE, LATENCY, THROUGHPUT, "retained_days", "intelligence_days",
    ]
    ranked = []
    for _, group in profiles.dropna(subset=[CLUSTER]).groupby([TOKENS, CLUSTER], sort=True):
        costs = objective_costs(group, OBJECTIVES[PRIMARY_PARETO])
        table = group.loc[costs.index, columns].copy()
        table["cluster_scenario_eligible_models"] = len(table)
        table["cluster_pareto_layer"] = pareto_layers(costs)
        table["equal_weight_objective_rank"] = costs.rank(ascending=False, pct=True).mean(axis=1)
        table = table.sort_values(
            ["cluster_pareto_layer", "equal_weight_objective_rank", ENERGY, VARIANT],
            ascending=[True, False, True, True],
        )
        table[RANK] = np.arange(1, len(table) + 1)
        ranked.append(table)
    return pd.concat(ranked, ignore_index=True)


def routing_tables(profiles, medium, reference, metrics, selected):
    """Assemble the CSV tables and the label mapping for the fitted estimator."""
    assignments, label_map = assign_reference(medium, reference, selected)
    catalog = profiles.merge(assignments[[VARIANT, CLUSTER, LABEL, STATUS]], on=VARIANT, how="left", validate="many_to_one")
    catalog[STATUS] = catalog[STATUS].fillna("missing_reference_scenario")
    catalog["cluster_reference_scenario"] = REFERENCE
    catalog["reference_profile"] = catalog[SCENARIO].eq(REFERENCE)
    ranking = rank_within_clusters(catalog)
    frontier, flags = pareto_frontiers(catalog)
    catalog = catalog.join(flags)
    catalog = catalog.merge(ranking[[*KEY, RANK, "cluster_pareto_layer"]], on=KEY, how="left", validate="one_to_one")
    catalog[[RANK, "cluster_pareto_layer"]] = catalog[[RANK, "cluster_pareto_layer"]].astype("Int64")
    tables = {
        "cluster_assignments": assignments,
        "cluster_profiles": summarize_clusters(catalog),
        "model_efficiency_ranking": ranking,
        "pareto_frontier": frontier,
        "clustering_metrics": metrics,
        "model_profiles": catalog,
    }
    return tables, label_map


def export_results(directory: Path, tables, selected, label_map, reference, source_sha256):
    """Serialize CSVs and fitted objects after staging every file successfully."""
    directory.mkdir(parents=True, exist_ok=True)
    model_file = "clustering_model.joblib"
    preprocessing_file = "clustering_preprocessing.joblib"
    bundle = {
        "estimator": selected.estimator,
        "algorithm": selected.candidate.name,
        "native_to_cluster_id": label_map,
        "features": FEATURE_SETS[PRIMARY],
        "transformed_features": selected.preprocessor.get_feature_names_out().tolist(),
        "reference_scenario": REFERENCE,
        "reference_query_tokens": int(reference[TOKENS].iloc[0]),
        "reference_variants_in_fit_order": reference[VARIANT].tolist(),
        "clean_input_sha256": source_sha256,
        "reference_variants": len(reference),
        "random_seed": SEED,
        "scikit_learn_version": sklearn.__version__,
    }
    with TemporaryDirectory(prefix=".clustering-", dir=directory) as staging:
        staging_path = Path(staging)
        for name, filename in CSV_FILES.items():
            tables[name].to_csv(staging_path / filename, index=False)
        joblib.dump(bundle, staging_path / model_file, compress=3)
        joblib.dump(selected.preprocessor, staging_path / preprocessing_file, compress=3)
        filenames = [*CSV_FILES.values(), model_file, preprocessing_file]
        for filename in filenames:
            (staging_path / filename).replace(directory / filename)
    return [directory / name for name in filenames]
