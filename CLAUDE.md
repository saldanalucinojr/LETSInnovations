# CLAUDE.md

SaaS / web app. Monorepo: `backend/` (Django REST API) and `frontend/` (plain HTML, CSS, JavaScript).

## Stack

- Backend: Python, Django, Django REST Framework, Django ORM
- Database: PostgreSQL
- Frontend: HTML + CSS + JavaScript (no framework, no build step)
- Package manager: `uv` (backend)
- Containers: Docker
- Deployment: Vercel (frontend), Render or other Docker-based hosting (backend)

## Repository layout

```
backend/    Django project (manage.py, apps, pyproject.toml, uv.lock, .venv)
frontend/   Static site (index.html, css/, js/)
```

Commit `uv.lock`. Never edit lock files by hand.

## Commands

Backend (run in `backend/`):

- Install: `uv sync`
- Run server: `uv run python manage.py runserver`
- Migrations: `uv run python manage.py makemigrations` then `uv run python manage.py migrate`
- Tests: `uv run python manage.py test`
- Add dependency: `uv add <pkg>` (dev only: `uv add --dev <pkg>`)

Frontend (run in `frontend/`):

- Dev server: Django (`manage.py runserver`, port 8000) serves `frontend/` too, through WhiteNoise, so site and API share one origin. Open http://localhost:8000.
- No install or build step.

Do not use `pip`, `poetry`, `npm`, `pnpm` or `yarn`.

## Environment

- Python virtualenv lives in `backend/.venv`.
- Config comes from environment variables in `.env`, loaded with `django-environ`.
- Never commit `.env`. Keep `.env.example` current with every variable the code reads.
- Django uses a single `settings.py`. Every environment-specific value (DEBUG, SECRET_KEY, DATABASE_URL, ALLOWED_HOSTS, CORS origins) is read from env. No hardcoded secrets.

## Backend conventions

### Models

- Custom `User` model with email login (`AUTH_USER_MODEL`), created before the first migration.
- Default integer primary keys.
- Multi-tenancy: shared schema. Every tenant-owned model has a foreign key to the tenant model (organization). Every queryset that returns tenant data must filter by the requesting user's tenant. Never return unscoped querysets from views.
- Use the Django ORM only. No raw SQL unless the ORM cannot express the query; explain why in a comment.
- Avoid N+1 queries: use `select_related` and `prefetch_related`.

### Code organization

Each Django app follows this split:

- `models.py`: data and simple invariants.
- `selectors.py`: read logic (query functions, filtering, tenant scoping).
- `services.py`: write logic and business rules (create, update, delete, side effects). Wrap multi-step writes in `transaction.atomic`.
- `serializers.py`: input validation and output shape only.
- `views.py`: thin. Parse request, call a selector or service, return a response. No business logic or direct ORM queries in views or serializers.

### API

- DRF for all endpoints. URLs are versioned under `/api/v1/`.
- Authentication: JWT via `djangorestframework-simplejwt` (access + refresh tokens).
- Default permission is authenticated. Open endpoints must opt out explicitly.
- OpenAPI schema generated with `drf-spectacular`. Annotate views so the schema stays accurate.

### Testing

- Use Django's built-in `TestCase` and DRF's `APITestCase`. Run with `manage.py test`.
- New services, selectors and endpoints need tests. Cover tenant isolation: one tenant must never read or write another tenant's data.
- Tests run against PostgreSQL, not SQLite.

## Frontend conventions

- Plain HTML, CSS and JavaScript (ES modules). No framework, bundler or transpiler.
- Semantic HTML first. Keep CSS in `css/` and JavaScript in `js/`.
- Talk to the backend only through `/api/v1/`. Keep the base URL in one place, `js/config.js`.
- JWTs live in HttpOnly cookies (decision recorded): never in localStorage or JS. Writes send `X-CSRFToken`. Site and API must share a parent domain in production.
- Roles are Django Groups (School admin, Registrar, Cashier, Teacher, Student, Parent). Dashboard access is `is_superuser` only, never group membership.
- Dev test data: `uv run python manage.py seed_demo` (DEBUG only; prints the super admin password once).

## Docker and deployment

- Backend has a `Dockerfile` using `uv` to install from `uv.lock`. The container reads all config from env vars.
- Frontend deploys as static files (Vercel or any static host); backend on Render or other Docker-based hosting.
- Run `migrate` as a release step on deploy, not at container start.

## Working rules

- Keep changes small and scoped to the request.
- Never commit secrets, `.env`, or `.venv`.
- Do not add background-job infrastructure (Celery, Redis, queues) until a feature needs it.
- Ask before adding a new dependency.
- Make it compatible with PC, Laptop and Mobile
