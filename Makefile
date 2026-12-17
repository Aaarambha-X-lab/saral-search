.PHONY: help sync build-web init seed-quickstart demo serve test lint sbom

help:
	@echo "Anvi Search (`csearch`) — Developer & Evaluation Commands"
	@echo ""
	@echo "  make demo             One-command local setup: dependencies, web UI, DB, Solr configset & instant demo catalog"
	@echo "  make serve            Start FastAPI + Next.js Showroom + Wagtail Workbench on http://localhost:8080"
	@echo "  make build-web        Build static Warm-Paper Next.js UI into web/out/"
	@echo "  make test             Run full pytest suite against live PostgreSQL 17 + Solr 10 (and restore dev schema)"
	@echo "  make lint             Run ruff linter across src/ and tests/"
	@echo "  make sbom             Generate CycloneDX 1.6 runtime SBOM and run pip-audit CVE check"
	@echo "  docker compose up     Zero-dependency containerized quickstart on http://localhost:8080"

sync:
	uv sync --frozen

build-web:
	cd web && NEXT_PUBLIC_API_URL="" npx pnpm@10.15.1 install --frozen-lockfile && NEXT_PUBLIC_API_URL="" npx pnpm@10.15.1 run build

init: sync
	./ops/bin/start-dev.sh
	./ops/bin/push-solr-config.sh
	./ops/bin/init-db.sh
	./ops/bin/init-workbench.sh
	.venv/bin/python manage.py collectstatic --noinput

seed-quickstart:
	.venv/bin/python ./ops/bin/seed-quickstart-catalog.py

demo: init build-web seed-quickstart
	@echo ""
	@echo "Anvi Search demo environment is ready!"
	@echo "Run 'make serve' and open:"
	@echo "  Showroom  : http://localhost:8080/"
	@echo "  Workbench : http://localhost:8080/workbench/  (login: demo / demo-anvi-2026)"
	@echo "  OpenAPI   : http://localhost:8080/docs"
	@echo "  License   : http://localhost:8080/license"

serve:
	uv run uvicorn csearch.api.app:app --host 0.0.0.0 --port 8080

lint:
	uv run ruff check src/ tests/ ops/bin/license.py ops/bin/seed-quickstart-catalog.py

test:
	NO_PROXY=localhost,127.0.0.1 uv run pytest
	./ops/bin/init-db.sh
	./ops/bin/init-workbench.sh

sbom:
	./ops/bin/sbom.sh
