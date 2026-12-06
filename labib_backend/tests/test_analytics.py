from datetime import date, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import inspect

from app import main
from app.models import RoutingEvent
from app.services import analytics, catalog

API = "/api/v1"


def add_event(sessions, when, *, model="llama3.1:8b", mode="local", tier="light", **amounts):
    with sessions() as db:
        db.add(RoutingEvent(
            created_at=when, task_type="general", complexity="low", execution_mode=mode,
            model_name=model, quality_status="passed", tier=tier,
            impact_source="dataset_proxy" if mode == "local" else "dataset_profile", **amounts,
        ))
        db.commit()


def test_timeseries_zero_filling_and_model_filter(client, database, monkeypatch):
    monkeypatch.setattr(analytics, "today_utc", lambda: date(2026, 12, 6))
    endpoint = f"{API}/analytics/timeseries"
    empty = client.get(endpoint, params={"days": 7}).json()
    assert len(empty["series"]) == 7
    assert empty["series"][0]["date"] == "2026-11-30"
    assert empty["series"][-1]["label"] == "Dec 6"
    assert empty["total"]["count"] == 0
    assert empty["total"]["energy_wh"] == 0
    assert empty["total"]["sources"] == []

    _, sessions = database
    add_event(sessions, datetime(2026, 11, 29, 23, 59), energy_wh=50)
    add_event(sessions, datetime(2026, 11, 30), energy_wh=1, carbon_g=2, water_ml=3,
              baseline_energy_wh=4, baseline_carbon_g=5, baseline_water_ml=6)
    add_event(sessions, datetime(2026, 12, 6, 23, 59), model="cloud", mode="cloud", tier="powerful", energy_wh=7)
    add_event(sessions, datetime(2026, 12, 7), model="cloud", mode="cloud", tier="powerful", energy_wh=100)
    data = client.get(endpoint, params={"days": 7}).json()
    assert [row["count"] for row in data["series"]] == [1, 0, 0, 0, 0, 0, 1]
    assert data["total"]["baseline_energy_wh"] == 4
    assert data["total"]["baseline_carbon_g"] == 5
    assert data["total"]["baseline_water_ml"] == 6
    assert data["total"]["baseline_counts"]["baseline_energy_wh"] == 1
    assert data["total"]["energy_wh"] == 8
    assert set(data["total"]["sources"]) == {"dataset_proxy", "dataset_profile"}

    filtered = client.get(endpoint, params={"days": 7, "model": "cloud"}).json()
    assert filtered["total"]["count"] == 1
    assert filtered["total"]["energy_wh"] == 7
    assert client.get(endpoint, params={"days": 3}).status_code == 422
    usage = client.get(f"{API}/analytics/model-usage", params={"days": 7}).json()
    assert usage["tiers"] == {"light": 1, "medium": 0, "reasoning": 0, "powerful": 1}
    assert usage["local_share_pct"] == 50
    assert client.get(f"{API}/analytics/models").json() == ["cloud", "llama3.1:8b"]


def test_monthly_budget_projection_status_and_save(client, database, monkeypatch):
    monkeypatch.setattr(analytics, "today_utc", lambda: date(2026, 12, 6))
    _, sessions = database
    add_event(sessions, datetime(2026, 11, 30), energy_wh=10_000, carbon_g=10_000, water_ml=10_000)
    add_event(sessions, datetime(2026, 12, 1), energy_wh=40, carbon_g=200, water_ml=120)
    add_event(sessions, datetime(2026, 12, 7), energy_wh=10_000, carbon_g=10_000, water_ml=10_000)

    limits = {"energy_wh": 100, "carbon_g": 180, "water_ml": 1000}
    saved = client.put(f"{API}/budget", json=limits)
    assert saved.status_code == 200 and saved.json()["limits"] == limits
    budget = client.get(f"{API}/budget").json()
    assert budget["limits"] == limits
    assert (budget["period"], budget["day_of_month"], budget["days_in_month"]) == ("2026-12", 6, 31)
    assert budget["used"] == {"energy_wh": 40, "carbon_g": 200, "water_ml": 120}
    assert budget["projection"] == pytest.approx({key: amount / 6 * 31 for key, amount in budget["used"].items()})
    assert budget["status"] == {"energy_wh": "projected_to_exceed", "carbon_g": "over", "water_ml": "ok"}
    assert budget["alerts"] == ["carbon_g"]
    assert budget["sources"] == ["dataset_proxy"]

    monkeypatch.setattr(analytics, "today_utc", lambda: date(2026, 12, 31))
    add_event(sessions, datetime(2026, 12, 31), water_ml=1220)
    client.put(f"{API}/budget", json={**limits, "water_ml": 14_175, "energy_wh": 50_000})
    month_end = client.get(f"{API}/budget").json()
    assert month_end["status"]["water_ml"] == "approaching"
    assert month_end["used_pct"]["water_ml"] == 80


@pytest.mark.parametrize("length", catalog.LENGTHS)
def test_simulator_uses_cluster_medians_and_100_percent(client, length):
    payload = {"requests_count": 2000, "lightweight_pct": 60, "medium_pct": 30, "powerful_pct": 10,
               "reply_length": length}
    result = client.post(f"{API}/simulator", json=payload)
    assert result.status_code == 200
    data = result.json()
    assert data["reply_length"] == length
    assert sum(data["distribution_pct"].values()) == pytest.approx(100)
    assert data["impact_source"] == "cluster_proxy"
    factors = data["tier_factors_per_request"]
    assert factors["light"]["cluster_ids"] == ["C1"]
    assert factors["medium"]["cluster_ids"] == ["C2", "C3"]
    assert factors["powerful"]["cluster_ids"] == ["C4"]
    assert all(tier["source"] == "cluster_proxy" for tier in factors.values())
    for key in catalog.IMPACT_KEYS:
        expected = (catalog.cluster_median("C2", length)[key] + catalog.cluster_median("C3", length)[key]) / 2
        assert factors["medium"][key] == pytest.approx(expected)
        assert data["scenario"][key] == round(2000 * sum(
            data["distribution_pct"][tier] / 100 * values[key] for tier, values in factors.items()), 3)
    assert client.post(f"{API}/simulator", json={**payload, "powerful_pct": 20}).status_code == 422


def test_simulator_zero_volume(client):
    data = client.post(f"{API}/simulator", json={"requests_count": 0}).json()
    assert data["scenario"] == dict.fromkeys(catalog.IMPACT_KEYS, 0)
    assert data["estimated_savings_pct"] == dict.fromkeys(catalog.IMPACT_KEYS, 0)


@pytest.mark.parametrize("origin", ["http://127.0.0.1:5500", "null"])
def test_frontend_cors(client, origin):
    response = client.options(f"{API}/budget", headers={
        "Origin": origin, "Access-Control-Request-Method": "PUT", "Access-Control-Request-Headers": "content-type",
    })
    assert response.status_code == 200
    assert response.headers["Access-Control-Allow-Origin"] == origin


def test_startup_migrates_old_sqlite(database, fake_providers, monkeypatch):
    engine, _ = database
    monkeypatch.setattr(analytics, "today_utc", lambda: date(2026, 12, 6))
    with engine.begin() as connection:
        connection.exec_driver_sql("""
            CREATE TABLE routing_events (
                id INTEGER PRIMARY KEY, created_at DATETIME NOT NULL,
                task_type VARCHAR(40) NOT NULL, complexity VARCHAR(20) NOT NULL,
                execution_mode VARCHAR(20) NOT NULL, engine VARCHAR(20) NOT NULL,
                model_name VARCHAR(120) NOT NULL, catalog_variant VARCHAR(160) NOT NULL,
                quality_status VARCHAR(40) NOT NULL, escalated BOOLEAN NOT NULL,
                energy_wh FLOAT NOT NULL, carbon_g FLOAT NOT NULL, water_ml FLOAT NOT NULL,
                baseline_carbon_g FLOAT NOT NULL, latency_ms FLOAT NOT NULL,
                impact_source VARCHAR(60) NOT NULL, prompt_preview TEXT NOT NULL
            )
        """)
        connection.exec_driver_sql("""
            INSERT INTO routing_events VALUES
            (7, '2026-12-06 01:00:00.000000', 'general', 'low', 'local', 'ollama', 'llama3.1:8b',
              'Llama 3.1 8B', 'passed', 0, 2, 3, 4, 5, 100, 'dataset_proxy', 'Old request')
        """)
    for _ in range(2):
        with TestClient(main.app) as client:
            [row] = client.get(f"{API}/analytics/history").json()
            assert row["id"] == 7 and row["tier"] == "light"
            assert row["baseline_carbon_g"] == 5
            assert row["baseline_energy_wh"] is None and row["baseline_water_ml"] is None
            total = client.get(f"{API}/analytics/timeseries").json()["total"]
            assert total["baseline_counts"]["baseline_carbon_g"] == 1
            assert total["baseline_counts"]["baseline_water_ml"] == 0
    columns = {col["name"] for col in inspect(engine).get_columns("routing_events")}
    assert {"baseline_energy_wh", "baseline_water_ml", "tier"} <= columns
    with TestClient(main.app) as client:
        assert client.post(f"{API}/route", json={"prompt": "Translate hello into French."}).status_code == 200
        assert len(client.get(f"{API}/analytics/history").json()) == 2
