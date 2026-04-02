.PHONY: up slim tier3 down logs test

# Full stack: infra + collector + api + dashboard + analyzer + eval-engine
up:
	docker compose --profile full up --build -d

# Slim: infra + collector + api + dashboard (no model containers)
slim:
	docker compose --profile slim up --build -d

# Tier 3: full stack + NLI eval container (Phase 2)
tier3:
	docker compose --profile full --profile tier3 up --build -d

down:
	docker compose --profile full --profile tier3 down

logs:
	docker compose logs -f

test:
	cd ../sdks/pulsetrace-core && pytest tests/
	cd ../api && pytest tests/
