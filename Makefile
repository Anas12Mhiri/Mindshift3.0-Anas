PYTHON := $(abspath .venv/bin/python)
FRONTEND_PORT ?= 5500
DEMO ?= 0

.PHONY: train run test

train:
	"$(PYTHON)" labib_backend/train.py

run:
	@set -eu; \
	"$(PYTHON)" -m http.server "$(FRONTEND_PORT)" --bind 127.0.0.1 --directory frontend & \
	frontend_pid=$$!; \
	engine_pid=; \
	trap 'kill "$$frontend_pid" 2>/dev/null || true; if [ -n "$$engine_pid" ]; then kill "$$engine_pid" 2>/dev/null || true; fi' EXIT; \
	cd labib_backend; \
	if [ "$(DEMO)" = "1" ]; then \
		"$(PYTHON)" -m uvicorn tests.fake_engines:app --port 9100 & \
		engine_pid=$$!; \
		export DATABASE_URL=sqlite:///./labib-demo.db LOCAL_ENGINE=ollama OLLAMA_DEFAULT_MODEL=llama3.1:8b; \
		export OLLAMA_BASE_URL=http://127.0.0.1:9100 CLOUD_BASE_URL=http://127.0.0.1:9100/v1 CLOUD_API_KEY=test MEASURE_GPU_ENERGY=false; \
	fi; \
	"$(PYTHON)" -m uvicorn app.main:app --reload

test:
	"$(PYTHON)" -m pytest -q labib_backend/tests
