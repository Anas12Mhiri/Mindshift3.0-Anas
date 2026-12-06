"""Figures for clustering diagnostics, interpretation and routing trade-offs."""

from math import ceil
from pathlib import Path

import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.ticker import MaxNLocator
import numpy as np
import pandas as pd
from scipy.cluster.hierarchy import dendrogram, linkage
from sklearn.decomposition import PCA
from sklearn.metrics import silhouette_samples

from .cluster_analysis import CLUSTER, PRIMARY_PARETO
from .preprocessing import (
    CARBON, ENERGY, INTELLIGENCE, LATENCY, PRIMARY, REFERENCE, SCENARIO, THROUGHPUT, TOKENS,
    VARIANT, WATER,
)


COLORS = ("#0072B2", "#D55E00", "#009E73", "#9C4D99", "#B07D00", "#57B4CB", "#964B30", "#526A35")
GRAY = "#78838C"
SHORT = {
    ENERGY: "Energy (Wh/prompt)",
    CARBON: "Carbon (gCO₂e/prompt)",
    WATER: "Water (mL/prompt)",
    INTELLIGENCE: "Intelligence Index",
    LATENCY: "First-token latency (s)",
    THROUGHPUT: "Throughput (tokens/s)",
}
STYLE = {
    "font.family": "DejaVu Sans",
    "font.size": 10,
    "axes.titlelocation": "left",
    "axes.titleweight": "bold",
    "axes.labelcolor": "#334155",
    "axes.spines.top": False,
    "axes.spines.right": False,
    "axes.edgecolor": "#94A3B8",
    "axes.axisbelow": True,
    "axes.grid": True,
    "grid.color": "#DCE4EB",
    "grid.linewidth": 0.6,
    "legend.frameon": False,
    "figure.dpi": 110,
    "savefig.dpi": 160,
}


def save_figure(fig, directory, name):
    file = directory / f"clustering_{name}.png"
    fig.savefig(file, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return file


def diagnostics(directory, metrics, selected, assignments, label_map, reference_label):
    paths = {}
    kmeans = metrics.loc[metrics["algorithm"].eq("K-Means")].sort_values("k")
    fig, ax = plt.subplots(figsize=(7.6, 4.2), layout="constrained")
    ax.plot(kmeans["k"], kmeans["inertia"], "o-", color=COLORS[0])
    if selected.candidate.algorithm == "K-Means":
        ax.axvline(selected.candidate.k, ls="--", color=GRAY, label="Selected k")
        ax.legend()
    ax.xaxis.set_major_locator(MaxNLocator(integer=True))
    ax.set(title=f"K-Means elbow · {reference_label}", xlabel="Number of clusters", ylabel="Within-cluster sum of squares")
    paths["elbow"] = save_figure(fig, directory, "kmeans_elbow")

    palette = {cluster: COLORS[i] for i, cluster in enumerate(sorted(label_map.values()))}
    fig, (curve, samples) = plt.subplots(1, 2, figsize=(11.7, 4.6), layout="constrained")
    curve.plot(kmeans["k"], kmeans["silhouette"], "o-", color=COLORS[0], label="Silhouette")
    curve.plot(kmeans["k"], kmeans["stability_median_ari"], "s--", color=COLORS[1], label="Median refit ARI")
    curve.set(title="Quality and stability by k", xlabel="K-Means clusters", ylabel="Score")
    curve.xaxis.set_major_locator(MaxNLocator(integer=True))
    curve.legend(loc="best")
    assigned = selected.labels != -1
    silhouettes = silhouette_samples(selected.matrix[assigned], selected.labels[assigned])
    ids = pd.Series(selected.labels[assigned]).map(label_map).to_numpy()
    y = 0
    ticks, labels = [], []
    for cluster, color in palette.items():
        scores = np.sort(silhouettes[ids == cluster])
        positions = np.arange(y, y + len(scores))
        samples.barh(positions, scores, color=color, height=0.97, linewidth=0)
        ticks.append(positions.mean())
        labels.append(cluster)
        y += len(scores) + 3
    samples.axvline(0, color=GRAY, lw=0.7)
    samples.axvline(silhouettes.mean(), color="#172554", ls="--", label="Overall mean")
    samples.set(title=f"Silhouette per variant · {selected.candidate.name}", xlabel="Silhouette coefficient")
    samples.set_yticks(ticks, labels)
    samples.invert_yaxis()
    samples.legend(loc="best")
    paths["silhouette"] = save_figure(fig, directory, "silhouette_analysis")

    hierarchical = metrics.loc[metrics["algorithm"].eq("Hierarchical")]
    best = hierarchical.sort_values("selection_score", ascending=False).drop_duplicates("linkage")
    fig, axes = plt.subplots(1, len(best), figsize=(12.3, 4.2), layout="constrained", sharey=False)
    for ax, row in zip(axes, best.itertuples()):
        tree = linkage(selected.matrix, method=row.linkage)
        dendrogram(tree, ax=ax, no_labels=True, color_threshold=0, above_threshold_color=COLORS[0])
        ax.set(
            title=f"{row.linkage.capitalize()} linkage",
            xlabel=f"{len(selected.matrix)} variants in leaf order",
            ylabel="Euclidean linkage distance",
        )
        ax.set_xticks([])
    paths["dendrogram"] = save_figure(fig, directory, "hierarchical_dendrograms")

    fig, (radii, fits) = plt.subplots(1, 2, figsize=(11.7, 4.3), layout="constrained")
    density = metrics.loc[metrics["algorithm"].eq("DBSCAN")]
    for i, (minimum, distances) in enumerate(selected.neighbors.items()):
        color = COLORS[i]
        radii.plot(np.arange(1, len(distances) + 1), distances, color=color, label=f"min_samples={minimum}")
        group = density.loc[density["min_samples"].eq(minimum)].sort_values("eps")
        fits.plot(group["eps"], group["coverage"] * 100, color=color, alpha=0.80)
        valid = group["silhouette"].notna()
        fits.scatter(group.loc[valid, "eps"], group.loc[valid, "coverage"] * 100, color=color, s=26, zorder=3)
    radii.set(title="Sorted DBSCAN neighbor distances", xlabel="Profiles sorted by distance", ylabel="Distance including self")
    radii.legend()
    fits.set(title="DBSCAN assignment coverage", xlabel="Epsilon", ylabel="Profiles assigned (%)", ylim=(-3, 104))
    fits.text(0.98, 0.06, "Dots indicate ≥2 scorable clusters", ha="right", transform=fits.transAxes, color="#334155")
    paths["dbscan"] = save_figure(fig, directory, "dbscan_diagnostics")

    pca = PCA(n_components=2)
    coordinates = pca.fit_transform(selected.matrix)
    fig, ax = plt.subplots(figsize=(7.7, 5.0), layout="constrained")
    for cluster, color in palette.items():
        mask = pd.Series(selected.labels).map(label_map).eq(cluster).to_numpy()
        ax.scatter(*coordinates[mask].T, color=color, s=49, alpha=0.84, ec="white", lw=0.4, label=cluster)
    if (~assigned).any():
        ax.scatter(*coordinates[~assigned].T, color=GRAY, marker="x", label="Noise")
    v1, v2 = pca.explained_variance_ratio_ * 100
    ax.set(title="PCA view of the selected clusters", xlabel=f"PC1 · {v1:.1f}% variance", ylabel=f"PC2 · {v2:.1f}% variance")
    ax.legend(title="Cluster")
    paths["pca"] = save_figure(fig, directory, "pca_projection")

    composition = assignments[CLUSTER].fillna("Unassigned").value_counts().reindex([*palette, "Unassigned"], fill_value=0)
    fig, ax = plt.subplots(figsize=(7.6, 4.1), layout="constrained")
    bars = ax.bar(composition.index, composition, color=[palette.get(group, GRAY) for group in composition.index], width=0.68)
    ax.bar_label(bars, padding=4)
    ax.set(title=f"Reference assignments · {reference_label}", ylabel="Model variants", ylim=(0, max(composition) * 1.18))
    paths["distribution"] = save_figure(fig, directory, "cluster_distribution")
    return paths, palette


def interpretation(directory, medium, palette, reference_label):
    paths = {}
    measures = [ENERGY, CARBON, WATER]
    fig, axes = plt.subplots(1, len(measures), figsize=(11.8, 4.4), layout="constrained")
    for ax, measure in zip(axes, measures):
        values = [medium.loc[medium[CLUSTER].eq(cluster), measure].dropna() for cluster in palette]
        boxes = ax.boxplot(values, tick_labels=list(palette), patch_artist=True, widths=0.62)
        for box, color in zip(boxes["boxes"], palette.values()):
            box.set(facecolor=color, alpha=0.72)
        for median in boxes["medians"]:
            median.set(color="#152536", linewidth=1.6)
        ax.set(title=SHORT[measure], xlabel="Cluster", yscale="log")
    fig.suptitle("Cloud environmental estimates within each cluster", x=0.02, ha="left", weight="bold")
    paths["environment"] = save_figure(fig, directory, "environmental_characteristics")

    frontier = medium[f"pareto_{PRIMARY_PARETO}"].fillna(False)
    legend = [
        Line2D([], [], marker="o", ls="none", color=color, label=name) for name, color in palette.items()
    ]
    if medium[CLUSTER].isna().any() and medium.loc[medium[CLUSTER].isna(), INTELLIGENCE].notna().any():
        legend.append(Line2D([], [], marker="o", ls="none", color=GRAY, label="Unassigned"))
    for measure, name in zip(measures, ("intelligence_vs_energy", "intelligence_vs_carbon", "intelligence_vs_water")):
        fig, ax = plt.subplots(figsize=(8.0, 5.1), layout="constrained")
        present = medium[medium[measure].gt(0) & medium[INTELLIGENCE].notna()]
        for cluster, group in present.groupby(present[CLUSTER].fillna("Unassigned")):
            ax.scatter(group[INTELLIGENCE], group[measure], color=palette.get(cluster, GRAY),
                       s=42, ec="white", lw=0.5, alpha=0.84)
        handles = legend.copy()
        if measure == ENERGY:
            front = present.loc[frontier.reindex(present.index)]
            outline = ax.scatter(front[INTELLIGENCE], front[measure], s=100, facecolors="none",
                                 edgecolors="#162334", linewidth=1.05, label="Energy / quality / latency Pareto front")
            handles.append(outline)
        ax.set(title=f"{SHORT[measure].split(' (')[0]} versus intelligence · {reference_label}",
               xlabel=SHORT[INTELLIGENCE], ylabel=SHORT[measure], yscale="log")
        ax.legend(handles=handles, loc="best")
        paths[name] = save_figure(fig, directory, name)

    measures += [INTELLIGENCE, LATENCY, THROUGHPUT]
    medians = medium.groupby(CLUSTER)[measures].median().reindex(palette)
    cohort = medium.dropna(subset=[CLUSTER])[measures]
    percentiles = np.array([
        [(cohort[metric].lt(medians.loc[cluster, metric]).sum()
          + 0.5 * cohort[metric].eq(medians.loc[cluster, metric]).sum()) / cohort[metric].count()
         for metric in measures]
        for cluster in medians.index
    ])
    fig, ax = plt.subplots(figsize=(10.5, max(3.2, 0.60 * len(palette) + 1.2)), layout="constrained")
    heatmap = ax.imshow(percentiles, cmap="YlGnBu", aspect="auto", vmin=0, vmax=1)
    for row in range(medians.shape[0]):
        for column in range(medians.shape[1]):
            color = "white" if percentiles[row, column] > 0.62 else "#172554"
            ax.text(column, row, f"{medians.iloc[row, column]:.3g}", color=color, ha="center", va="center")
    ax.set_xticks(range(len(measures)), [SHORT[measure].replace(" (", "\n(") for measure in measures])
    ax.set_yticks(range(len(medians)), medians.index)
    ax.set(title=f"Cluster medians in original units · {reference_label}")
    ax.grid(False)
    fig.colorbar(heatmap, ax=ax, label="Percentile among assigned variants")
    paths["heatmap"] = save_figure(fig, directory, "cluster_comparison_heatmap")

    listing = medium.assign(group=medium[CLUSTER].fillna("Unassigned")).sort_values(["group", ENERGY, VARIANT])
    panel_size = ceil(len(listing) / 2)
    fig, axes = plt.subplots(1, 2, figsize=(14.4, max(6, panel_size * 0.24 + 1.5)), sharex=True, layout="constrained")
    for ax, group in zip(axes, (listing.iloc[:panel_size], listing.iloc[panel_size:])):
        y = np.arange(len(group))
        ax.scatter(group[ENERGY], y, color=group["group"].map(palette).fillna(GRAY).tolist(), s=30)
        prefix = group["group"].replace("Unassigned", "—")
        ax.set_yticks(y, (prefix + "  " + group[VARIANT]).tolist(), fontsize=7.5)
        ax.set(xscale="log", xlabel=SHORT[ENERGY], ylim=(len(group) - 0.3, -0.7))
        ax.grid(axis="y", alpha=0.41)
    fig.suptitle(f"Model-level assignments · {reference_label}", x=0.01, ha="left", weight="bold")
    paths["assignments"] = save_figure(fig, directory, "model_level_assignments")
    return paths


def plot_query_length(directory, effects, reference_label):
    measures = [ENERGY, LATENCY, THROUGHPUT]
    fig, axes = plt.subplots(1, len(measures), figsize=(12.2, 3.7), layout="constrained")
    for ax, measure in zip(axes, measures):
        data = effects.loc[effects["metric"].eq(measure)].sort_values(TOKENS)
        points = np.arange(len(data))
        errors = np.vstack([data["median_ratio"] - data["q25_ratio"], data["q75_ratio"] - data["median_ratio"]])
        ax.errorbar(points, data["median_ratio"], yerr=errors, fmt="o", color=COLORS[0], capsize=4)
        ax.axhline(1, color=GRAY, ls="--")
        ax.set_xticks(points, [f"{tokens:,}\n(n={count})" for tokens, count in zip(data[TOKENS], data["paired_models"])])
        ax.set(title=SHORT[measure], ylabel=f"Ratio to {reference_label}", xlabel="Input tokens (paired variants)", yscale="log")
    return save_figure(fig, directory, "query_length_matched_effect")


def create_figures(directory: Path, tables, selected, label_map, query_effect):
    """Write the requested PNGs using a consistent figure style."""
    directory.mkdir(parents=True, exist_ok=True)
    metrics = tables["clustering_metrics"].loc[lambda x: x["feature_set"].eq(PRIMARY)]
    assignments = tables["cluster_assignments"]
    medium = tables["model_profiles"].loc[lambda x: x[SCENARIO].eq(REFERENCE)]
    reference_label = f"{assignments[TOKENS].iloc[0]:,} tokens"
    with plt.rc_context(STYLE):
        paths, palette = diagnostics(directory, metrics, selected, assignments, label_map, reference_label)
        paths.update(interpretation(directory, medium, palette, reference_label))
        paths["query_length"] = plot_query_length(directory, query_effect, reference_label)
    return paths
