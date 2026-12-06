import csv
import json
from itertools import count
from types import SimpleNamespace

import pytest

from app.config import settings
from app.services import catalog, classification, providers, router
from app.services.analysis import analyze_prompt
from app.services.decision import decide

API = "/api/v1"
LOCAL = {"engine": "ollama", "model": "llama3.1:8b", "ready": True}


@pytest.mark.parametrize(("prompt", "task", "level"), [
    ("Translate hello into French.", "translation", "low"),
    ("Traduis bonjour en anglais.", "translation", "low"),
    ("Write a Python function that adds two numbers.", "coding", "medium"),
    ("Écris une fonction Python qui additionne deux nombres.", "coding", "medium"),
    ("Prove step by step why the square root of 2 is irrational.", "reasoning", "high"),
    ("Démontre étape par étape pourquoi la racine carrée de 2 est irrationnelle.", "reasoning", "high"),
])
def test_analysis_in_french_and_english(prompt, task, level):
    result = analyze_prompt(prompt)
    assert (result["task_type"], result["complexity"]) == (task, level)
    assert result["signals"]
    assert result["expected_tokens"] in catalog.LENGTHS
    assert (result["required_score"] == 0) == (level == "low")


def test_low_complexity_uses_local_first(fake_providers):
    analysis = analyze_prompt("Translate hello into French.")
    choice = decide(analysis, "auto", "quality", LOCAL, True)
    assert choice["allowed_clusters"] == ["C1", "C2"]
    assert choice["target"]["provider_model"] == LOCAL["model"]
    assert choice["target"]["mode"] == "local"
    assert not choice["cluster_widened"]


@pytest.mark.parametrize("priority", ["eco", "balanced", "quality"])
def test_ranking_stays_in_allowed_clusters(fake_providers, priority):
    analysis = analyze_prompt("Write a Python function that adds two numbers.")
    choice = decide(analysis, "auto", priority, LOCAL, True)
    profile = choice["target"]["profile"]
    assert choice["allowed_clusters"] == ["C2", "C3"]
    assert not choice["cluster_widened"]
    assert choice["target"]["mode"] == "cloud"
    assert profile["cluster_id"] in choice["allowed_clusters"]
    assert profile["scores"]["code"] >= analysis["required_score"]


def test_widens_to_next_executable_cluster(fake_providers, monkeypatch):
    monkeypatch.setattr(settings, "cloud_model_map", json.dumps({"GPT-5 (high)": {"model": "test-high"}}))
    analysis = analyze_prompt("Write a Python function that adds two numbers.")
    choice = decide(analysis, "auto", "eco", LOCAL, True)
    assert choice["allowed_clusters"] == ["C2", "C3"]
    assert choice["searched_clusters"] == ["C2", "C3", "C4"]
    assert choice["cluster_widened"]
    assert choice["target"]["profile"]["cluster_id"] == "C4"
    assert any("widened to C4" in reason for reason in choice["reasons"])


def test_configurable_clusters(fake_providers, monkeypatch):
    monkeypatch.setattr(settings, "allowed_clusters", {**settings.allowed_clusters, "low": ["C2"]})
    choice = decide(analyze_prompt("Translate hello into French."), "auto", "eco", LOCAL, True)
    assert choice["target"]["mode"] == "cloud"
    assert choice["target"]["profile"]["cluster_id"] == "C2"
    assert not choice["cluster_widened"]


def reference_profile():
    with settings.path(settings.cluster_assignments_path).open(newline="", encoding="utf-8") as file:
        return next(row for row in csv.DictReader(file) if row["Model Variant"] == "Llama 3.1 8B")


def test_classification_uses_fitted_model(client):
    row = reference_profile()
    payload = dict(zip(("energy_wh", "intelligence_index", "ttft_s", "tokens_per_s"),
                       (float(row[key]) for key in classification.FEATURES)))
    response = client.post(f"{API}/clusters/classify", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["cluster_id"] == row["cluster_id"]
    assert data["cluster_label"] == row["cluster_label"]
    assert data["tier"] == "light"
    assert data["method"] == "predict"
    assert data["intelligence_index_source"] == "provided"
    payload["intelligence_index"] = None
    data = client.post(f"{API}/clusters/classify", json=payload).json()
    assert data["intelligence_index_source"] == "light_cluster_median"
    assert data["intelligence_index_used"] == catalog.cluster_median("C1", 1000)["aaii"]
    assert client.post(f"{API}/clusters/classify", json={**payload, "ttft_s": 0}).status_code == 422
    assert client.get(f"{API}/health").json()["clustering_model_loaded"] is True


def test_classification_without_predict_uses_transformed_centroids(client, monkeypatch):
    row = reference_profile()
    actual_load = classification.joblib.load

    def load_without_predict(path):
        value = actual_load(path)
        return {**value, "estimator": object()} if isinstance(value, dict) else value

    classification.load.cache_clear()
    try:
        with monkeypatch.context() as patch:
            patch.setattr(classification.joblib, "load", load_without_predict)
            data = client.post(f"{API}/clusters/classify", json={
                "energy_wh": float(row[classification.FEATURES[0]]),
                "intelligence_index": float(row[classification.FEATURES[1]]),
                "ttft_s": float(row[classification.FEATURES[2]]),
                "tokens_per_s": float(row[classification.FEATURES[3]]),
            }).json()
            assert data["method"] == "nearest_centroid"
            assert data["cluster_id"] == row["cluster_id"]
    finally:
        classification.load.cache_clear()


def test_route_end_to_end_records_baseline_and_tier(client):
    response = client.post(f"{API}/route", json={"prompt": "Translate this short message into French."})
    assert response.status_code == 200
    data = response.json()
    assert data["executed"] and data["quality_guardian"]["passed"]
    assert data["routing"]["tier"] == "light"
    assert data["routing"]["cluster_id"] == "C1"
    assert data["routing"]["cluster_label"] == catalog.cluster_labels()["C1"]
    assert data["environmental_impact"]["source"] == "dataset_proxy"
    assert data["baseline"]["source"] == "dataset_profile"
    [row] = client.get(f"{API}/analytics/history").json()
    assert row["id"] == data["request_id"]
    assert row["tier"] == data["routing"]["tier"]
    for key in catalog.IMPACT_KEYS:
        assert row[key] == data["environmental_impact"][key]
        assert row[f"baseline_{key}"] == data["baseline"][key]
    assert client.get(f"{API}/analytics/models").json() == [row["model"]]


def test_guardian_escalation_stores_final_cluster(client, fake_providers):
    response = client.post(f"{API}/route", json={"prompt": "Translate FAILME into French."})
    assert response.status_code == 200
    data = response.json()
    routed = data["routing"]
    first = routed["first_attempt"]
    assert routed["fallback_used"] and routed["execution_mode"] == "cloud"
    assert first["tier"] == "light" and first["cluster_id"] == "C1" and not first["quality"]["passed"]
    assert data["quality_guardian"]["passed"]
    profile = catalog.get(routed["catalog_variant"], data["analysis"]["expected_tokens"])
    assert (routed["cluster_id"], routed["tier"]) == (profile["cluster_id"], profile["tier"])
    assert routed["cluster_id"] != first["cluster_id"]
    assert set(data["environmental_impact"]["sources"]) == {"dataset_proxy", "dataset_profile"}
    assert data["environmental_impact"]["carbon_g"] > first["impact"]["carbon_g"]
    assert ("POST", "/api/chat") in fake_providers
    assert ("POST", "/v1/chat/completions") in fake_providers
    assert client.get(f"{API}/analytics/model-usage").json()["tiers"][routed["tier"]] == 1


def test_dry_run_skips_generation_and_history(client, fake_providers):
    response = client.post(f"{API}/route", json={"prompt": "Translate this sentence into French.", "dry_run": True})
    assert response.status_code == 200
    data = response.json()
    assert not data["executed"]
    assert data["answer"] is None and data["quality_guardian"] is None
    assert data["routing"]["tier"] == "light"
    assert data["environmental_impact"]["source"] == "dataset_proxy"
    assert not any(method == "POST" for method, _ in fake_providers)
    assert client.get(f"{API}/analytics/history").json() == []


def test_measured_unknown_freetoken_model_is_classified(client, monotonic_clock, monkeypatch):
    monkeypatch.setattr(settings, "local_engine", "freetoken")
    monkeypatch.setattr(settings, "freetoken_model", "a-model-not-in-the-dataset")

    class Meter:
        enabled = True

        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def result(self):
            return {"energy_wh": 0.2}

    monkeypatch.setattr(router, "GpuEnergyMeter", Meter)
    response = client.post(f"{API}/route", json={"prompt": "Translate hello into French."})
    assert response.status_code == 200
    data = response.json()
    routed = data["routing"]
    expected = classification.classify(0.2, None, 0.5, 238)
    assert routed["tier"] == "light"
    assert routed["selection_cluster_id"] == "C1"
    assert routed["cluster_classification"] == expected
    assert routed["cluster_id"] == expected["cluster_id"]
    assert routed["cluster_label"] == expected["cluster_label"]
    assert data["environmental_impact"]["source"] == "measured_gpu"


@pytest.fixture
def monotonic_clock(monkeypatch):
    ticks = count(0, 0.5)
    monkeypatch.setattr(providers, "time", SimpleNamespace(perf_counter=lambda: next(ticks)))
