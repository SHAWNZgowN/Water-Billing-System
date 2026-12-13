# Cortes WaterWorks — Django Backend

Django 5.2 + DRF + SimpleJWT + drf-spectacular backend for municipal water billing.

## Navigation

- **Domain Glossary**: [`docs/CONTEXT.md`](docs/CONTEXT.md)
- **ADRs**:
  - [`docs/adr/0001-csv-batch-offline-meter-readings.md`](docs/adr/0001-csv-batch-offline-meter-readings.md)
  - [`docs/adr/0002-mobile-sync-alongside-csv-import.md`](docs/adr/0002-mobile-sync-alongside-csv-import.md)
  - [`docs/adr/0003-separate-mobile-repository.md`](docs/adr/0003-separate-mobile-repository.md)
  - [`docs/adr/0004-mobile-api-documentation-first.md`](docs/adr/0004-mobile-api-documentation-first.md)
- **Mobile API Contract**: [`docs/openapi.yaml`](docs/openapi.yaml) (machine-readable source of truth) and [`docs/PLUMBER_API_CONTRACT.md`](docs/PLUMBER_API_CONTRACT.md)

## Canonical Virtual Environment

Use the Python 3.13 virtual environment at `venv/` (`venv\Scripts\python.exe` on Windows, `venv/bin/python` on POSIX). Do not use `.venv/`.

## 8-Gate Verification Pipeline

```bash
# 1-2. Lint & format
ruff check .
ruff format --check .

# 3. OpenAPI schema validation & zero drift
python manage.py spectacular --file docs/openapi.yaml --validate
git diff --exit-code -- docs/openapi.yaml

# 4. Migration integrity
python manage.py makemigrations --check --dry-run

# 5. Django system & production deploy checks
python manage.py check
DJANGO_SECRET_KEY="ci-check-secret-key-at-least-50-chars-long-random-value-0123456789" \
  ALLOWED_HOSTS="example.com" \
  python manage.py check --deploy --fail-level WARNING --settings=config.settings.production

# 6. Full test suite with coverage floor
pytest --cov=apps --cov-report=term-missing --cov-fail-under=85

# 7. Bandit static analysis
bandit -r apps config -x apps/billing/tests -q

# 8. Dependency vulnerability audit
pip-audit
```
