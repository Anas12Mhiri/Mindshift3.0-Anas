import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import main
from app.config import settings
from tests.fake_engines import app as fake_engines


@pytest.fixture
def database(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'labib.db'}")
    sessions = sessionmaker(bind=engine)

    def get_db():
        with sessions() as session:
            yield session

    monkeypatch.setattr(main, "engine", engine)
    monkeypatch.setitem(main.app.dependency_overrides, main.get_db, get_db)
    yield engine, sessions
    engine.dispose()


@pytest.fixture
def fake_providers(monkeypatch):
    calls = []
    async_client = httpx.AsyncClient

    class EngineTransport(httpx.ASGITransport):
        async def handle_async_request(self, request):
            calls.append((request.method, request.url.path))
            return await super().handle_async_request(request)

    def engine_client(*args, **kwargs):
        return async_client(*args, **kwargs, transport=EngineTransport(app=fake_engines))

    monkeypatch.setattr(httpx, "AsyncClient", engine_client)
    monkeypatch.setattr(settings, "local_engine", "ollama")
    monkeypatch.setattr(settings, "ollama_base_url", "http://engines")
    monkeypatch.setattr(settings, "ollama_default_model", "llama3.1:8b")
    monkeypatch.setattr(settings, "freetoken_base_url", "http://engines/v1")
    monkeypatch.setattr(settings, "freetoken_reference_variant", "")
    monkeypatch.setattr(settings, "cloud_base_url", "http://engines/v1")
    monkeypatch.setattr(settings, "cloud_api_key", "test")
    monkeypatch.setattr(settings, "cloud_model_map", "")
    monkeypatch.setattr(settings, "measure_gpu_energy", False)
    return calls


@pytest.fixture
def client(database, fake_providers):
    with TestClient(main.app) as client:
        yield client
