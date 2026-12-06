"""Train and evaluate the LABIB energy model from the retained dataset observations."""
import argparse
import hashlib
import json
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory

import joblib
import matplotlib
import numpy as np
import pandas as pd
import xgboost
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestRegressor
from sklearn.impute import SimpleImputer
from sklearn.linear_model import Ridge
from sklearn.metrics import mean_absolute_error, r2_score, root_mean_squared_error
from sklearn.model_selection import GroupKFold, RandomizedSearchCV
from sklearn.pipeline import Pipeline, make_pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler
from threadpoolctl import threadpool_limits

from app.config import BASE_DIR
from app.services.estimate_features import (
    CARBON, CATEGORICAL, ENERGY, LENGTH, TIMINGS, VARIANT, WATER, WATER_INTENSITY, feature_columns,
)

matplotlib.use("Agg")
from matplotlib import pyplot as plt

SEED = 42
FLAGS = ["flag_stale_measure", "flag_env_imputed"]
METHODS = ("Ridge", "RandomForest", "XGBoost")
DEFAULT_HOLDOUT = "GPT-5 (high)"


def load_rows(path: Path, assignments: Path) -> pd.DataFrame:
    columns = [VARIANT, *feature_columns(False), *FLAGS, ENERGY, CARBON, WATER, WATER_INTENSITY]
    rows = pd.read_csv(path, usecols=columns, low_memory=False)
    rows = rows.loc[rows[FLAGS].eq(0).all(axis=1) & rows[ENERGY].gt(0) & np.isfinite(rows[ENERGY])].copy()
    # The inference-time benchmarks come from the 1,000-token reference profiles.
    descriptors = pd.read_csv(assignments, usecols=[VARIANT, *TIMINGS.values()]).set_index(VARIANT)
    for feature, column in TIMINGS.items():
        values = descriptors[column]
        rows[feature] = rows[VARIANT].map(np.log10(values.where(values > 0)))
    return rows.reset_index(drop=True)


def check_identities(rows: pd.DataFrame) -> dict:
    checks = {}
    for target, factor in [(CARBON, "CIF"), (WATER, WATER_INTENSITY)]:
        observed = rows[[ENERGY, factor, target]].dropna()
        expected = observed[ENERGY] * observed[factor]
        errors = abs(observed[target] - expected)
        if observed.empty or not np.allclose(observed[target], expected, rtol=1e-9, atol=1e-8):
            raise ValueError(f"Dataset identity failed for {target}")
        checks[target] = {"rows": len(observed), "max_absolute_error": float(errors.max())}
    return checks


def groupsplit(n_splits: int) -> GroupKFold:
    return GroupKFold(n_splits=n_splits, shuffle=True, random_state=SEED)


def make_estimator(name: str, columns: list[str], jobs: int):
    numeric = [column for column in columns if column not in CATEGORICAL]
    imputer = SimpleImputer(strategy="median", keep_empty_features=True)
    if name == "Ridge":
        numeric_steps = make_pipeline(imputer, StandardScaler())
        regressor = Ridge()
        params = None
    elif name == "RandomForest":
        numeric_steps = imputer
        regressor = RandomForestRegressor(random_state=SEED, n_jobs=1, max_samples=0.8)
        params = {"regressor__n_estimators": [60, 100], "regressor__max_depth": [8, 12, 16],
                  "regressor__min_samples_leaf": [2, 5, 12]}
    elif name == "XGBoost":
        numeric_steps = "passthrough"
        regressor = xgboost.XGBRegressor(random_state=SEED, n_jobs=1, tree_method="hist")
        params = {"regressor__n_estimators": [110, 200], "regressor__max_depth": [3, 5, 7],
                  "regressor__learning_rate": [0.045, 0.09], "regressor__min_child_weight": [1, 5]}
    else:
        raise ValueError(f"Unknown regressor: {name}")
    features = ColumnTransformer([
        ("numeric", numeric_steps, numeric),
        ("categories", OneHotEncoder(handle_unknown="ignore", sparse_output=False), CATEGORICAL),
    ])
    pipeline = Pipeline([("features", features), ("regressor", regressor)])
    if params is None:
        return pipeline
    return RandomizedSearchCV(pipeline, params, n_iter=3, cv=groupsplit(3), n_jobs=jobs,
                              scoring="neg_mean_absolute_error", random_state=SEED, error_score="raise")


def fit_estimator(estimator, features, target, groups):
    if isinstance(estimator, RandomizedSearchCV):
        estimator.fit(features, target, groups=groups)
        return estimator.best_estimator_, estimator.best_params_
    return estimator.fit(features, target), {}


def scores(y_log, prediction) -> dict:
    truth_wh = np.power(10.0, y_log)
    return {
        "mae_log10": float(mean_absolute_error(y_log, prediction)),
        "rmse_log10": float(root_mean_squared_error(y_log, prediction)),
        "r2_log10": float(r2_score(y_log, prediction)),
        "median_relative_error_wh": float(np.median(abs(np.power(10.0, prediction) - truth_wh) / truth_wh)),
    }


def cross_validate(rows: pd.DataFrame, name: str, columns: list[str], jobs: int):
    x, y, groups = rows[columns], np.log10(rows[ENERGY]), rows[VARIANT]
    predictions = np.empty(len(rows))
    for train, validation in groupsplit(4).split(x, groups=groups):
        model, _ = fit_estimator(make_estimator(name, columns, jobs), x.iloc[train], y.iloc[train], groups.iloc[train])
        predictions[validation] = model.predict(x.iloc[validation])
    return scores(y, predictions), np.quantile(y.to_numpy() - predictions, [0.1, 0.9]).tolist()


def importance_plot(pipeline, columns: list[str], path: Path) -> dict:
    preprocessor = pipeline.named_steps["features"]
    importances = pipeline.named_steps["regressor"].feature_importances_
    numeric = [key for key in columns if key not in CATEGORICAL]
    encoder = preprocessor.named_transformers_["categories"]
    groups = numeric + [key for key, labels in zip(CATEGORICAL, encoder.categories_) for _ in labels]
    combined = dict.fromkeys(columns, 0.0)
    for key, value in zip(groups, importances, strict=True):
        combined[key] += float(value)
    order = sorted(combined, key=combined.get)
    fig, axes = plt.subplots(figsize=(8.5, 5.2), layout="constrained")
    axes.barh(order, [combined[key] for key in order], color="#526f38")
    axes.set(xlabel="Importance dans le modèle", title="Variables utilisées pour estimer l’énergie")
    fig.savefig(path, dpi=150)
    plt.close(fig)
    return combined


def train(dataset: Path, assignments: Path, output: Path, holdout: str, jobs: int) -> dict:
    rows = load_rows(dataset, assignments)
    identities = check_identities(rows)
    training = rows.loc[rows[VARIANT].ne(holdout)]
    unseen = rows.loc[rows[VARIANT].eq(holdout)]
    if unseen.empty or training[VARIANT].nunique() < 4:
        raise ValueError("Choose a holdout variant present in a dataset with at least five variants.")

    reports, quantiles = {}, {}
    for mode, timings in (("sans_latence", False), ("avec_latence", True)):
        columns = feature_columns(timings)
        reports[mode] = {}
        for name in METHODS:
            print(f"Validation groupée {name}, {mode}", flush=True)
            reports[mode][name], quantiles[mode, name] = cross_validate(training, name, columns, jobs)

    mode, name = min(((mode, name) for mode in reports for name in METHODS if name != "Ridge"),
                     key=lambda pair: reports[pair[0]][pair[1]]["mae_log10"])
    columns = feature_columns(mode == "avec_latence")
    fitted, params = fit_estimator(make_estimator(name, columns, jobs), training[columns],
                                   np.log10(training[ENERGY]), training[VARIANT])
    holdout_report = scores(np.log10(unseen[ENERGY]), fitted.predict(unseen[columns]))
    # Freeze the chosen settings, then use every eligible observation for deployment.
    fitted.fit(rows[columns], np.log10(rows[ENERGY]))

    factors = rows.groupby("Host")[["CIF", WATER_INTENSITY]].median().rename(
        columns={"CIF": "carbon_g_per_wh", WATER_INTENSITY: "water_ml_per_wh"},
    ).dropna().to_dict(orient="index")
    with dataset.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    versions = {package: version(package) for package in ("numpy", "scikit-learn", "joblib", "pandas")}
    versions["xgboost"] = xgboost.__version__
    model_version = f"labib-energy-v1-{digest[:10]}"
    report = {
        "version": model_version, "selected_model": name, "feature_mode": mode, "features": columns,
        "versions": versions, "seed": SEED, "dataset_sha256": digest, "training_rows": len(rows),
        "variants": rows[VARIANT].nunique(), "cv_rows": len(training), "group_column": VARIANT, "outer_folds": 4,
        "group_cv": reports,
        "timing_delta_mae_log10": {key: reports["avec_latence"][key]["mae_log10"] -
                                 reports["sans_latence"][key]["mae_log10"] for key in METHODS},
        "leave_one_model_out": {"model_variant": holdout, "rows": len(unseen), **holdout_report},
        "residual_quantiles_log10": {"p10": quantiles[mode, name][0], "p90": quantiles[mode, name][1]},
        "target": f"log10({ENERGY})", "hyperparameters": params, "environmental_identities": identities,
        "host_factors": factors,
    }
    output.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output) as stage:
        stage = Path(stage)
        model = stage / "impact_model.joblib"
        joblib.dump(fitted, model, compress=3)
        with model.open("rb") as stream:
            report["artifact_sha256"] = hashlib.file_digest(stream, "sha256").hexdigest()
        report["feature_importance"] = importance_plot(fitted, columns, stage / "feature_importance.png")
        (stage / "metrics.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        for artifact in stage.iterdir():
            artifact.replace(output / artifact.name)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=BASE_DIR.parent / "outputs/environmental_dataset_clean.csv")
    parser.add_argument("--assignments", type=Path, default=BASE_DIR / "data/cluster_assignments.csv")
    parser.add_argument("--output", type=Path, default=BASE_DIR / "models")
    parser.add_argument("--holdout", default=DEFAULT_HOLDOUT)
    parser.add_argument("--jobs", type=int, default=2)
    args = parser.parse_args()
    with threadpool_limits(limits=1), joblib.parallel_backend("threading"):
        report = train(args.dataset, args.assignments, args.output, args.holdout, args.jobs)
    print(f"{report['selected_model']} ({report['feature_mode']}) → {args.output / 'metrics.json'}")


if __name__ == "__main__":
    main()
