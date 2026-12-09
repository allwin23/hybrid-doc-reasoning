# Deployment & Operations Guide

## 1. Local Development (Django)
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
python manage.py migrate
python manage.py runserver 0.0.0.0:8000
```

## 2. Docker Compose (Production-Style Gunicorn)
```bash
docker compose up --build -d
```
- Readiness probe: `GET /health/ready`
- Liveness probe: `GET /health/live`
- Prometheus metrics: `GET /api/metrics`

## 3. API Key Authentication & Rate Limiting
Enable API key enforcement by setting `REQUIRE_API_KEY=true`:
```bash
python manage.py create_api_key prod-reader --collection default --rpm 120
```
Pass the issued token via `X-API-Key: hdr_...` or `Authorization: Bearer hdr_...`. Revoke keys anytime:
```bash
python manage.py revoke_api_key hdr_xxxx
```

## 4. Maintenance & Profiling Commands
```bash
python manage.py profile_engine --iterations 3
python manage.py cleanup_orphans
python manage.py sync_index_db
python manage.py export_corpus --output corpus_snapshot.json
```
