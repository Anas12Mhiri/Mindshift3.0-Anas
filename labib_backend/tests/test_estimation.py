import json
import time
from types import SimpleNamespace

import pytest

from app.config import settings
from app.services import catalog
from app.services.estimate_features import ENERGY, WATER_INTENSITY, feature_columns, profile_features
from app.services.estimation import count_tokens

API = "/api/estimate"
PROMPT_1000 = " hello" * 1000


def test_inference_feature_contract_and_missing_scores():
    profile = catalog.get("Llama 3.2 3B", 1000)
    base = profile_features(profile, 300, profile, False)
    timings = profile_features(profile, 300, profile, True)
    assert list(base) == feature_columns(False)
    assert list(timings) == feature_columns(True)
    assert set(timings) - set(base) == {"Log Latency", "Log Throughput"}
    assert base["Query Length"] == 300
    assert base["Artificial Analysis Intelligence Index"] != base["Artificial Analysis Intelligence Index"]
    forbidden = {ENERGY, WATER_INTENSITY, "Days Since Start", "Month", "Day Of Week", "Model Days Tracked",
                 "flag_stale_measure", "flag_env_imputed", "Model Variant"}
    assert forbidden.isdisjoint(timings)


@pytest.mark.parametrize(("variant", "energy_limits", "group"), [
    ("Llama 3.1 8B", (0.12, 0.24), "C1"),
    ("GPT-5 (high)", (15, 27), "C4"),
])
def test_model_estimation_and_environmental_identities(client, variant, energy_limits, group):
    response = client.post(API, json={"prompt": PROMPT_1000, "model_variant": variant})
    assert response.status_code == 200
    result = response.json()
    assert result["source"] == "ml_prediction"
    assert result["tokens"] == 1000 and not result["extrapolated"]
    energy = result["energy_wh"]
    assert energy_limits[0] < energy < energy_limits[1]
    assert result["intervalle"]["min_energy_wh"] < energy < result["intervalle"]["max_energy_wh"]
    assert result["cluster"]["id"] == group
    profile = catalog.get(variant, 1000)
    factors = client.app.state.estimator.metadata["host_factors"][profile["host"]]
    assert result["water_ml"] == pytest.approx(energy * factors["water_ml_per_wh"])
    assert result["carbon_g"] == pytest.approx(energy * profile["cif"])
    if group == "C4":
        assert result["suggestion"]["cluster"]["id"] != group
        assert result["suggestion"]["energy_savings_pct"] > 0
        assert result["suggestion"]["reference_tokens"] == 1000


@pytest.mark.parametrize("prompt", ["", "  \n\t", "SECRET_ESTIMATE_" * 1400])
def test_rejects_empty_or_oversized_prompts_without_echo(client, prompt):
    response = client.post(API, json={"prompt": prompt, "model_variant": "Llama 3.1 8B"})
    assert response.status_code == 422
    assert "SECRET_ESTIMATE_" not in response.text
    assert all("input" not in error for error in response.json()["detail"])


def test_unknown_model_and_unclassified_variant(client):
    get_estimate = lambda variant: client.post(API, json={"prompt": "Bonjour !", "model_variant": variant}).json()
    unknown = get_estimate("unknown model")
    assert unknown["model_variant"] == settings.estimate_default_variant
    assert unknown["message"]
    unclassified = get_estimate("Llama 3.2 3B")
    assert unclassified["cluster"]["id"] is None
    assert unclassified["cluster"]["nom"] == "Non classé"
    assert unclassified["suggestion"] is None


@pytest.mark.parametrize(("prompt", "bound"), [("Bonjour !", 300), ("hello " * 2101, 2000)])
def test_extrapolation_and_simple_token_fallback(client, prompt, bound):
    response = client.post(API, json={"prompt": prompt, "model_variant": "Llama 3.1 8B"})
    data = response.json()
    assert response.status_code == 200
    assert data["extrapolated"] and data["tokens_used"] == bound
    assert data["tokens"] != bound
    assert count_tokens("Bonjour !") == 3


@pytest.mark.parametrize("failure", ["missing", "exception", "timeout"])
def test_falls_back_on_predictor_failure(client, monkeypatch, failure):
    service = client.app.state.estimator
    if failure == "missing":
        monkeypatch.setattr(service, "predictor", None)
    elif failure == "exception":
        def fail(_):
            raise ValueError("invalid model")
        monkeypatch.setattr(service, "predictor", SimpleNamespace(predict=fail))
    else:
        monkeypatch.setattr(settings, "estimate_timeout_ms", 10)
        monkeypatch.setattr(service, "_predict", lambda row: time.sleep(0.2))

    result = client.post(API, json={"prompt": "hello " * 480, "model_variant": "Llama 3.1 8B"}).json()
    assert result["source"] == "dataset_profile"
    assert result["energy_wh"] == catalog.get("Llama 3.1 8B", 300)["energy_wh"]
    assert result["intervalle"] is None


def test_model_info_health_and_rate_limit(client, monkeypatch):
    assert client.get("/api/health").json()["model_loaded"]
    info = client.get("/api/model-info").json()
    assert info["version"] and len(info["family_plot"]["points"]) == 72
    assert info["metrics"]["group_column"] == "Model Variant"
    assert info["metrics"]["leave_one_model_out"]["model_variant"] == "GPT-5 (high)"
    monkeypatch.setattr(client.app.state.estimator.limit, "limit", 1)
    body = {"prompt": "Un texte à traiter.", "model_variant": "Llama 3.1 8B"}
    assert client.post(API, json=body).status_code == 200
    limited = client.post(API, json=body)
    assert limited.status_code == 429
    assert limited.headers["Retry-After"]


def test_prompt_privacy_and_streaming_router(client):
    prompt = "Translate my secret phrase 4ce7 into French."
    response = client.post("/api/v1/route", json={"prompt": prompt},
                           headers={"Accept": "application/x-ndjson"})
    assert response.status_code == 200
    selected, final = [json.loads(line) for line in response.text.splitlines()]
    assert selected["type"] == "selected"
    assert selected["routing"]["catalog_variant"] == "Llama 3.1 8B"
    assert final["type"] == "result" and final["result"]["executed"]
    history = client.get("/api/v1/analytics/history").json()
    assert history[0]["prompt_preview"] == ""
    assert "4ce7" not in json.dumps(history)
