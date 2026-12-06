"""Fit and compare models on a common reference cohort."""

from dataclasses import dataclass
from math import ceil

import numpy as np
import pandas as pd
from sklearn.cluster import AgglomerativeClustering, DBSCAN, KMeans
from sklearn.metrics import adjusted_rand_score
from sklearn.neighbors import NearestNeighbors
from threadpoolctl import threadpool_limits

from .evaluation import internal_metrics, stability_metrics
from .preprocessing import FEATURE_SETS, PRIMARY, VARIANT, make_preprocessor


SEED = 42
RESAMPLES = 24
SUBSAMPLE_FRACTION = 0.80
K_VALUES = tuple(range(2, 9))
LINKAGES = ("ward", "average", "complete")
MIN_SAMPLES = (3, 4, 5, 7)
EPS_QUANTILES = (0.40, 0.55, 0.70, 0.80, 0.90, 0.95, 1.00)


@dataclass(frozen=True)
class Candidate:
    algorithm: str
    k: int | None = None
    linkage: str | None = None
    eps: float | None = None
    min_samples: int | None = None

    @property
    def name(self):
        if self.algorithm == "K-Means":
            return f"K-Means k={self.k}"
        if self.algorithm == "Hierarchical":
            return f"Hierarchical {self.linkage} k={self.k}"
        return f"DBSCAN min_samples={self.min_samples} eps={self.eps:.8g}"

    def estimator(self):
        if self.algorithm == "K-Means":
            return KMeans(n_clusters=self.k, n_init=20, random_state=SEED)
        if self.algorithm == "Hierarchical":
            return AgglomerativeClustering(n_clusters=self.k, linkage=self.linkage)
        if self.algorithm == "DBSCAN":
            return DBSCAN(eps=self.eps, min_samples=self.min_samples)
        raise ValueError(f"Unknown algorithm {self.algorithm!r}")


@dataclass
class SearchResult:
    metrics: pd.DataFrame
    candidate: Candidate
    preprocessor: object
    estimator: object
    matrix: np.ndarray
    labels: np.ndarray
    density_candidate: Candidate | None
    density_labels: np.ndarray | None
    neighbors: dict


def candidates_for(matrix, max_k):
    k_values = [k for k in K_VALUES if k <= max_k]
    candidates = [Candidate("K-Means", k=k) for k in (1, *k_values)]
    candidates.extend(Candidate("Hierarchical", k=k, linkage=linkage) for linkage in LINKAGES for k in k_values)
    neighbors = {}
    search = NearestNeighbors(n_neighbors=min(max(MIN_SAMPLES), len(matrix))).fit(matrix)
    distances, _ = search.kneighbors(matrix)
    for min_samples in MIN_SAMPLES:
        if min_samples > distances.shape[1]:
            continue
        radii = np.sort(distances[:, min_samples - 1])
        neighbors[min_samples] = radii
        eps_values = np.unique(np.quantile(radii, EPS_QUANTILES))
        candidates.extend(Candidate("DBSCAN", eps=float(eps), min_samples=min_samples) for eps in eps_values if eps > 0)
    return candidates, neighbors


def search_space(reference, features):
    """Compare candidates in one feature space with identical subsamples."""
    n = len(reference)
    sample_size = int(n * SUBSAMPLE_FRACTION)
    max_k = min(sample_size - 1, max(K_VALUES))
    if max_k < min(K_VALUES):
        raise ValueError("Too few complete reference profiles to estimate clustering stability.")
    minimum_cluster_size = max(3, ceil(0.05 * n))
    rng = np.random.default_rng(SEED)
    draws = [np.sort(rng.choice(n, size=sample_size, replace=False)) for _ in range(RESAMPLES)]
    preprocessor = make_preprocessor(features)
    matrix = preprocessor.fit_transform(reference[features])
    subsets = [(indices, make_preprocessor(features).fit_transform(reference.iloc[indices][features])) for indices in draws]
    candidates, neighbors = candidates_for(matrix, max_k)
    rows = []
    partitions = {}
    for candidate in candidates:
        estimator = candidate.estimator()
        labels = estimator.fit_predict(matrix)
        partitions[candidate.name] = labels
        scores = internal_metrics(matrix, labels)
        stable = dict.fromkeys([
            "stability_median_ari", "stability_p10_ari", "stability_p90_ari",
            "stability_median_assignment_jaccard",
        ], np.nan)
        if pd.notna(scores["silhouette"]):
            fits = ((indices, candidate.estimator().fit_predict(values)) for indices, values in subsets)
            stable = stability_metrics(labels, fits)
        rows.append({
            "candidate": candidate.name, "algorithm": candidate.algorithm,
            "k": candidate.k, "linkage": candidate.linkage, "eps": candidate.eps,
            "min_samples": candidate.min_samples, "inertia": getattr(estimator, "inertia_", np.nan),
            **scores, **stable,
        })
    metrics = pd.DataFrame(rows).set_index("candidate")
    metrics["minimum_cluster_size_required"] = minimum_cluster_size
    metrics["eligible"] = (
        metrics["silhouette"].notna() & metrics["coverage"].eq(1)
        & metrics["smallest_cluster"].ge(minimum_cluster_size)
    )
    metrics["selection_score"] = (metrics["stability_median_ari"] + metrics["silhouette"]) / 2
    ranked = metrics.sort_values(
        ["selection_score", "stability_median_ari", "davies_bouldin", "calinski_harabasz", "n_clusters"],
        ascending=[False, False, True, False, True],
    )
    if not ranked["eligible"].any():
        raise ValueError("No candidate meets the full-coverage and minimum cluster size criteria.")
    name = ranked.loc[ranked["eligible"]].index[0]
    candidate = next(item for item in candidates if item.name == name)
    estimator = candidate.estimator()
    labels = estimator.fit_predict(matrix)
    if not np.array_equal(labels, partitions[name]):
        raise RuntimeError("Refitting the selected model did not reproduce its partition.")
    metrics["best_in_feature_set"] = metrics.index == name
    metrics["ari_to_feature_set_winner"] = [adjusted_rand_score(labels, partitions[key]) for key in metrics.index]
    density = ranked.loc[ranked["algorithm"].eq("DBSCAN") & ranked["silhouette"].notna()]
    density = density.sort_values(["coverage", "selection_score"], ascending=False, kind="stable")
    density_name = density.index[0] if len(density) else None
    density_candidate = next((item for item in candidates if item.name == density_name), None)
    metrics["density_diagnostic"] = metrics.index == density_name
    return SearchResult(
        metrics.reset_index(), candidate, preprocessor, estimator, matrix, labels,
        density_candidate, partitions.get(density_name), neighbors,
    )


def compare_feature_sets(reference):
    """Use the primary feature space to select the deployed analysis partition."""
    with threadpool_limits(limits=1):
        results = {name: search_space(reference, features) for name, features in FEATURE_SETS.items()}
    selected = results[PRIMARY]
    frames = []
    for name, result in results.items():
        metrics = result.metrics.copy()
        metrics.insert(0, "feature_set", name)
        metrics["features"] = " | ".join(FEATURE_SETS[name])
        metrics["selected"] = metrics["best_in_feature_set"] & (name == PRIMARY)
        metrics["ari_winner_to_primary"] = adjusted_rand_score(selected.labels, result.labels)
        frames.append(metrics)
    return pd.concat(frames, ignore_index=True), selected


def refit_sensitivity(reference, alternative, selected, features):
    """Check whether the chosen algorithm reproduces labels under an alternate cohort."""
    base = pd.Series(selected.labels, index=reference[VARIANT])
    alternative = alternative.dropna(subset=features).loc[lambda x: x[VARIANT].isin(base.index)]
    if len(alternative) <= max(1, selected.candidate.k or selected.candidate.min_samples):
        return len(alternative), np.nan
    with threadpool_limits(limits=1):
        values = make_preprocessor(features).fit_transform(alternative[features])
        labels = selected.candidate.estimator().fit_predict(values)
    return len(labels), adjusted_rand_score(base.loc[alternative[VARIANT]], labels)
