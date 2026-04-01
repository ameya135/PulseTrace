.PHONY: up down logs test

up:
	docker compose up -d

down:
	docker compose down

logs:
	docker compose logs -f

test:
	cd ../sdks/pulsetrace-core && pytest tests/
	cd ../collector/placeholder && pytest tests/
	cd ../api && pytest tests/
