"""Classify profiles in the feature space fitted by the clustering export."""
import logging
import json
from functools import lru_cache
from pickle import UnpicklingError

import joblib
import numpy as np
import pandas as pd

from app.config import BASE_DIR, settings
from app.services import catalog
from app.services.artifacts import verified_path

FEATURES = [catalog.COLS["energy_wh"], catalog.METRICS["aaii"],
            catalog.COLS["ttft_s"], catalog.COLS["tokens_per_s"]]
logger = logging.getLogger(__name__)


def _centroids(preprocessor) -> dict[str, np.ndarray]:
    rows = pd.read_csv(settings.path(settings.cluster_assignments_path), usecols=["cluster_id", *FEATURES])
    rows = rows[rows["cluster_id"].isin(catalog.CLUSTER_TIERS)].dropna(subset=FEATURES)
    matrix = preprocessor.transform(rows[FEATURES])
    labels = rows["cluster_id"].to_numpy()
    return {key: matrix[labels == key].mean(axis=0) for key in rows["cluster_id"].unique()}


@lru_cache
def load():
    try:
        hashes = json.loads((BASE_DIR / "data/clustering_checksums.json").read_text(encoding="utf-8"))
        preprocessing = verified_path(settings.path(settings.clustering_preprocessing_path), hashes["clustering_preprocessing.joblib"])
        model = verified_path(settings.path(settings.clustering_model_path), hashes["clustering_model.joblib"])
        preprocessor = joblib.load(preprocessing)
        bundle = joblib.load(model)
        if bundle["features"] != FEATURES or list(preprocessor.feature_names_in_) != FEATURES:
            raise ValueError("The exported preprocessor and model must use energy_quality_inference features")
        estimator = bundle["estimator"]
        if callable(getattr(estimator, "predict", None)):
            return preprocessor, bundle, None
        centroids = _centroids(preprocessor)
        if not centroids:
            raise ValueError("There are no assigned profiles for the cluster centroids")
        return preprocessor, bundle, centroids
    except (OSError, ValueError, AttributeError, KeyError, ImportError, EOFError, UnpicklingError):
        logger.exception("Unable to load the clustering export")
        return None


def classify(energy_wh: float, intelligence_index: float | None, ttft_s: float, tokens_per_s: float) -> dict | None:
    fitted = load()
    if not fitted:
        return None
    preprocessor, bundle, centroids = fitted
    source = "provided"
    if intelligence_index is None:
        reference = catalog.cluster_median(catalog.LIGHT_CLUSTER, bundle["reference_query_tokens"])
        if not reference or reference["aaii"] is None:
            return None
        intelligence_index = reference["aaii"]
        source = "light_cluster_median"
    frame = pd.DataFrame([[energy_wh, intelligence_index, ttft_s, tokens_per_s]], columns=FEATURES)
    point = preprocessor.transform(frame)
    if centroids is None:
        native_id = int(bundle["estimator"].predict(point)[0])
        cluster_id = bundle["native_to_cluster_id"][native_id]
        method = "predict"
    else:
        cluster_id = min(centroids, key=lambda key: np.linalg.norm(point[0] - centroids[key]))
        method = "nearest_centroid"
    return {**catalog.cluster_details(cluster_id), "method": method,
            "intelligence_index_used": intelligence_index, "intelligence_index_source": source}
