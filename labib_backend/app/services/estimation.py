"""Request footprint estimates backed by the trained model and the project catalogue."""
import asyncio
import csv
import json
import logging
from concurrent.futures import ThreadPoolExecutor
from math import ceil, isfinite
from threading import BoundedSemaphore
from time import monotonic

import joblib
import pandas as pd

from app.config import BASE_DIR, settings
from app.services import catalog
from app.services.artifacts import project_path, verified_path
from app.services.estimate_features import ENERGY, INTELLIGENCE, LENGTH, VARIANT, feature_columns, profile_features

logger = logging.getLogger(__name__)
TOKENIZER_HASH = "223921b76ee99bde995b7ff738513eef100fb51d18c93597a113bcffe865b2a7"
REFERENCE_TOKENS = 1000


def load_tokenizer():
    try:
        from tiktoken import Encoding
        from tiktoken.load import load_tiktoken_bpe

        vocab = verified_path(BASE_DIR / "data/cl100k_base.tiktoken", TOKENIZER_HASH)
        # Pattern from tiktoken_ext/openai_public.py for cl100k_base.
        pattern = (
            r"'(?i:[sdmt]|ll|ve|re)|[^\r\n\p{L}\p{N}]?+\p{L}++|\p{N}{1,3}+|"
            r" ?[^\s\p{L}\p{N}]++[\r\n]*+|\s++$|\s*[\r\n]|\s+(?!\S)|\s"
        )
        return Encoding(name="cl100k_base", pat_str=pattern, mergeable_ranks=load_tiktoken_bpe(str(vocab)),
                        special_tokens={})
    except (OSError, ImportError, ValueError):
        logger.info("Local tokenizer unavailable. Using the length approximation.")
        return None


def count_tokens(prompt: str, tokenizer=None) -> int:
    if tokenizer is not None:
        try:
            return len(tokenizer.encode_ordinary(prompt))
        except (ValueError, UnicodeError):
            pass
    return ceil(len(prompt) / 4)


def load_predictor():
    metadata = {}
    try:
        directory = project_path(settings.path(settings.estimate_model_dir))
        metadata = json.loads(project_path(directory / "metrics.json").read_text(encoding="utf-8"))
        columns = feature_columns(metadata["feature_mode"] == "avec_latence")
        if metadata["features"] != columns:
            raise ValueError("Saved predictor uses a different feature schema")
        predictor = joblib.load(verified_path(directory / "impact_model.joblib", metadata["artifact_sha256"]))
        if list(predictor.feature_names_in_) != columns:
            raise ValueError("Saved pipeline uses a different feature schema")
        return predictor, metadata
    except Exception:
        # A missing or incompatible optional artifact must leave the catalogue usable.
        logger.warning("Energy predictor unavailable. Using catalogue medians.")
        return None, metadata if isinstance(metadata, dict) else {}


def read_reference_rows(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def load_family_view():
    default = BASE_DIR / "data/footprint_families.json"
    try:
        families = json.loads(settings.path(settings.footprint_families_path).read_text(encoding="utf-8"))
        if not all({"nom", "description", "couleur"} <= families[key].keys()
                   for key in (*catalog.CLUSTER_TIERS, "unclassified")):
            raise ValueError("Incomplete public family labels")
    except (OSError, ValueError, AttributeError, KeyError, TypeError):
        families = json.loads(default.read_text(encoding="utf-8"))
    points, assignments = [], {}
    try:
        reference = read_reference_rows(settings.path(settings.cluster_assignments_path))
        for row in reference:
            group = row["cluster_id"]
            if group not in catalog.CLUSTER_TIERS or not row[INTELLIGENCE] or not row[ENERGY]:
                continue
            energy, index = float(row[ENERGY]), float(row[INTELLIGENCE])
            if not (isfinite(energy) and energy > 0 and isfinite(index)):
                continue
            assignments[row[VARIANT]] = group
            points.append({"model_variant": row[VARIANT], "id": group, "energy_wh": energy, "intelligence_index": index})
    except (OSError, ValueError, KeyError):
        logger.warning("Family plot unavailable. Known families remain in the catalogue.")
        return families, {}, []
    return families, assignments, points


def load_rankings():
    try:
        rows = read_reference_rows(settings.path(settings.efficiency_ranking_path))
        rankings = {}
        for row in rows:
            key = (int(row[LENGTH]), row["cluster_id"])
            rank = (int(row["cluster_pareto_layer"]), int(row["rank_within_cluster"]), float(row[ENERGY]))
            rankings.setdefault(key, []).append((rank, row[VARIANT]))
        return {key: sorted(candidates) for key, candidates in rankings.items()}
    except (OSError, ValueError, KeyError):
        logger.warning("Eco suggestions unavailable. Missing or invalid rankings.")
        return {}


class EstimateRateLimit:
    """One bounded fixed window per worker, keyed by the request's client address."""

    def __init__(self, limit: int):
        self.limit = limit
        self.window = -1
        self.counts = {}

    def allow(self, client: str) -> bool:
        window = int(monotonic() // 60)
        if window != self.window:
            self.window = window
            self.counts.clear()
        if client not in self.counts and len(self.counts) >= 4096:
            return False
        count = self.counts.get(client, 0)
        if count >= self.limit:
            return False
        self.counts[client] = count + 1
        return True


class ImpactEstimator:
    def __init__(self):
        self.predictor, self.metadata = load_predictor()
        self.tokenizer = load_tokenizer()
        self.families, self.assignments, self.points = load_family_view()
        self.rankings = load_rankings()
        self.profiles = {}
        for (variant, _), profile in catalog.load().items():
            if catalog.complete_impact(profile) and profile["energy_wh"] > 0:
                self.profiles.setdefault(variant, []).append(profile)
        self.names = {variant.casefold(): variant for variant in self.profiles}
        self.limit = EstimateRateLimit(settings.estimate_rate_limit)
        self.executor = ThreadPoolExecutor(max_workers=settings.estimate_workers, thread_name_prefix="labib-impact")
        self.slots = BoundedSemaphore(settings.estimate_workers)

    def close(self):
        self.executor.shutdown(wait=False, cancel_futures=True)

    def model_info(self) -> dict:
        return {
            "version": self.metadata.get("version"),
            "model_loaded": self.predictor is not None,
            "metrics": self.metadata,
            "family_plot": {"reference_tokens": REFERENCE_TOKENS, "points": self.points, "families": self.families},
        }

    def _variant(self, name: str) -> str | None:
        variant = settings.local_map.get(name, name)
        return self.names.get(variant.casefold())

    def family(self, group: str | None) -> dict:
        return {"id": group, **self.families.get(group, self.families["unclassified"])}

    def family_for_variant(self, variant: str) -> dict:
        group = self.assignments.get(variant)
        if not self.assignments:
            reference = catalog.load().get((variant, REFERENCE_TOKENS))
            if reference and reference["scores"].get("aaii") is not None:
                group = reference["cluster_id"]
        return self.family(group)

    def _suggest(self, profile: dict, group: str | None) -> dict | None:
        order = list(catalog.CLUSTER_TIERS)
        if group not in order:
            return None
        for lower in reversed(order[:order.index(group)]):
            for (_, _, energy), variant in self.rankings.get((profile["length"], lower), ()):
                if 0 < energy < profile["energy_wh"]:
                    return {"model_variant": variant, "cluster": self.family(lower),
                            "energy_savings_pct": round(100 * (1 - energy / profile["energy_wh"]), 1),
                            "reference_tokens": profile["length"], "source": "dataset_profile"}
        return None

    def _predict(self, row: dict) -> tuple[float, dict]:
        prediction = float(self.predictor.predict(pd.DataFrame([row]))[0])
        energy = 10 ** prediction
        residuals = self.metadata["residual_quantiles_log10"]
        low, high = (10 ** (prediction + residuals[key]) for key in ("p10", "p90"))
        if not all(isfinite(v) and v > 0 for v in (energy, low, high)) or low > high:
            raise ValueError("Invalid energy prediction")
        return energy, {"min_energy_wh": low, "max_energy_wh": high, "coverage": 0.8}

    async def _in_worker(self, work, deadline: float, *args):
        timeout = deadline - monotonic()
        if timeout <= 0 or not self.slots.acquire(blocking=False):
            return None
        try:
            future = self.executor.submit(work, *args)
        except RuntimeError:
            self.slots.release()
            return None
        future.add_done_callback(lambda _: self.slots.release())
        try:
            return await asyncio.wait_for(asyncio.wrap_future(future), timeout)
        except Exception:
            return None

    async def estimate(self, prompt: str, name: str) -> dict | None:
        variant = self._variant(name)
        message = None
        if variant is None:
            variant = self._variant(settings.estimate_default_variant) or next(iter(self.profiles), None)
            if variant is None:
                return None
            message = f"Le modèle demandé est absent des données. L’estimation utilise {variant} comme référence."
        deadline = monotonic() + settings.estimate_timeout_ms / 1000
        counted = await self._in_worker(count_tokens, deadline, prompt, self.tokenizer) if self.tokenizer else None
        tokens = counted if counted is not None else count_tokens(prompt)
        bounded = min(max(tokens, catalog.LENGTHS[0]), catalog.LENGTHS[-1])
        profiles = self.profiles[variant]
        profile = min(profiles, key=lambda p: (abs(p["length"] - bounded), p["length"]))
        reference = min(profiles, key=lambda p: abs(p["length"] - REFERENCE_TOKENS))
        timings = self.metadata.get("feature_mode") == "avec_latence"
        row = profile_features(profile, bounded, reference, timings)
        predicted = await self._in_worker(self._predict, deadline, row) if self.predictor is not None else None

        energy, interval = predicted or (profile["energy_wh"], None)
        factors = self.metadata.get("host_factors", {}).get(profile["host"], {})
        cif = profile["cif"]
        if cif is None:
            cif = factors.get("carbon_g_per_wh", profile["carbon_g"] / profile["energy_wh"])
        intensity = factors.get("water_ml_per_wh")
        if intensity is None:
            intensity = profile["water_intensity"]
        if intensity is None:
            intensity = profile["water_ml"] / profile["energy_wh"]

        family = self.family_for_variant(variant)
        return {
            "energy_wh": energy, "water_ml": energy * intensity, "carbon_g": energy * cif,
            "intervalle": interval, "tokens": tokens, "tokens_used": bounded, "extrapolated": bounded != tokens,
            "model_variant": variant, "message": message, "cluster": family,
            "suggestion": self._suggest(profile, family["id"]),
            "source": "ml_prediction" if predicted else "dataset_profile",
        }
