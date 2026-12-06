"""Internal cluster quality and partition stability."""

import numpy as np
from sklearn.metrics import (
    adjusted_rand_score,
    calinski_harabasz_score,
    davies_bouldin_score,
    silhouette_score,
)


def internal_metrics(matrix, labels):
    """Score assigned samples only, with coverage reported alongside the scores."""
    known = labels != -1
    _, sizes = np.unique(labels[known], return_counts=True)
    clustered = int(known.sum())
    result = {
        "n_clusters": len(sizes), "n_profiles": len(labels), "n_noise": len(labels) - clustered,
        "coverage": clustered / len(labels), "smallest_cluster": int(sizes.min()) if len(sizes) else 0,
        "silhouette": np.nan, "davies_bouldin": np.nan, "calinski_harabasz": np.nan,
    }
    if 2 <= len(sizes) < clustered:
        x, assigned = matrix[known], labels[known]
        result.update(
            silhouette=silhouette_score(x, assigned),
            davies_bouldin=davies_bouldin_score(x, assigned),
            calinski_harabasz=calinski_harabasz_score(x, assigned),
        )
    return result


def stability_metrics(full_labels, subset_fits):
    """Compare refits with the full partition on the sampled variants."""
    aris = []
    assigned_agreement = []
    for indices, labels in subset_fits:
        original = full_labels[indices]
        aris.append(adjusted_rand_score(original, labels))
        both = (original != -1) & (labels != -1)
        either = (original != -1) | (labels != -1)
        assigned_agreement.append(both.sum() / either.sum() if either.any() else np.nan)
    finite_agreement = np.asarray(assigned_agreement)
    finite_agreement = finite_agreement[np.isfinite(finite_agreement)]
    return {
        "stability_median_ari": float(np.median(aris)),
        "stability_p10_ari": float(np.quantile(aris, 0.1)),
        "stability_p90_ari": float(np.quantile(aris, 0.9)),
        "stability_median_assignment_jaccard": float(np.median(finite_agreement)) if len(finite_agreement) else np.nan,
    }
