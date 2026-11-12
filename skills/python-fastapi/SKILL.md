---
name: python-fastapi
description: Use when implementing, testing or reviewing code in a FastAPI / Pydantic / SQLAlchemy / SQLModel project — it carries version-aware traps, defaults for new code, and test patterns. Applies only to a project that actually uses FastAPI. Triggers on "FastAPI", "Pydantic v2", "SQLModel", "lifespan", "TestClient", "async SQLAlchemy", "dependency_overrides", "response_model", "pytest-asyncio".
user-invocable: true
---

# Python FastAPI stack

## The gate — read this before anything else

**This skill applies only when the project uses FastAPI.** Detect it from facts,
not from the task wording:

- `fastapi` appears in `pyproject.toml`, `requirements*.txt`, `uv.lock` or another lockfile
- `from fastapi import ...` or `FastAPI(` appears in the source

No signal, no skill: stop here. A Pydantic-only or SQLAlchemy-only project is out
of scope except for the rows of the traps tables that name those packages and
that the project actually imports. See "Detection signals" at the end.

## Precedence and scope

1. **Existing code wins.** Match the conventions already in the repo, even where
   this skill prefers something else.
2. **The lockfile wins over this skill.** Read the real versions of `fastapi`,
   `pydantic`, `starlette`, `sqlalchemy`, `sqlmodel`, `httpx`, `pytest-asyncio`
   from `pyproject.toml` / the lockfile / the installed package before applying
   any row below. Apply only the rows that match the pinned version.
3. **Never upgrade a dependency or migrate existing usages** (v1 validators,
   `on_event`, `session.query`) unless that is the task. Traps tell you what
   breaks; they are not a to-do list.
4. **If a pin is newer than the table below, this skill has no authority over
   that package.** Read its installed source or changelog instead of trusting
   the rows here.
5. The "Defaults" section applies to **new code with no local precedent** only.

## Verified as of 2026-11-12

Latest releases at that date (PyPI). Pins newer than these: see rule 4 above.

| Package | Version | Notes |
|---|---|---|
| fastapi | 0.162.5 | needs Python >=3.10, pydantic >=2.9, starlette >=0.46 |
| pydantic | 2.14.3 | |
| pydantic-settings | 2.16.2 | |
| starlette | 1.10.0 | >=1.8 needs Python >=3.11 |
| sqlalchemy | 2.1.8 | 2.1 drops Python 3.10 |
| sqlmodel | 0.0.49 | 0.0.48 added SQLAlchemy 2.1 support; pins SQLAlchemy >=2.0.14,<2.2 |
| httpx | 0.28.1 | |
| httpx2 | 2.16.0 | import name `httpx2`; Python >=3.11 |
| pytest | 9.2.0 | |
| pytest-asyncio | 1.4.1 | |
| anyio | 4.16.0 | |

`fastapi[standard]` includes httpx and httpx2, uvicorn, pydantic-settings,
pydantic-extra-types, python-multipart, email-validator, jinja2, fastapi-cli.
`fastapi[all]` still exists. (fastapi.tiangolo.com)

## Traps — apply whenever the pinned version matches

These break or misbehave at the version shown. Old to current, with the boundary.

### Pydantic v1 to v2

Applies when `pydantic >=2` is installed. FastAPI no longer works with
`pydantic.v1` models. `from pydantic.v1 import ...` in a v2 install means legacy
code kept on purpose: leave it, and do not mix it into FastAPI models.
(pydantic.dev/docs/validation/latest/get-started/migration/)

| v1 (breaks on v2) | v2 |
|---|---|
| `class Config:` | `model_config = ConfigDict(...)` |
| `orm_mode` | `from_attributes` |
| `allow_population_by_field_name` | `populate_by_name` |
| `schema_extra` | `json_schema_extra` |
| `validate_all` | `validate_default` |
| `allow_mutation = False` | `frozen=True` |
| `.dict()` / `.json()` | `model_dump()` / `model_dump_json()` |
| `.copy()` | `model_copy()` |
| `.construct()` | `model_construct()` |
| `parse_obj` / `parse_raw` | `model_validate` / `model_validate_json` |
| `from_orm(obj)` | `model_validate(obj)` with `from_attributes` |
| `update_forward_refs` | `model_rebuild` |
| `__fields__` | `model_fields` |
| `@validator` | `@field_validator` (add `@classmethod`) |
| `@root_validator` | `@model_validator(mode="before" \| "after")` |
| `each_item` | `Annotated` item constraints |
| `@validate_arguments` | `@validate_call` |
| `parse_obj_as` / `schema_of` | `TypeAdapter` |
| `__root__` | `RootModel` |
| `regex=` | `pattern=` |
| `min_items` / `max_items` | `min_length` / `max_length` |
| `constr` / `conlist` | `Annotated[..., Field(...)]` / `StringConstraints` |
| `from pydantic import BaseSettings` | `from pydantic_settings import BaseSettings, SettingsConfigDict` |

**`Optional[T]` without a default is now required.** Write
`x: T | None = None` when the field may be omitted.

### FastAPI

| Version | Trap | What to do | Source |
|---|---|---|---|
| >=0.89.0 | A return annotation acts as the response model. Both given: `response_model=` wins. | Use `response_model=` when the returned object is not the declared type; `response_model=None` for non-Pydantic annotations such as `Response \| dict`. | /tutorial/response-model/ |
| deprecated, still present in 0.162.5 | `@app.on_event("startup"/"shutdown")` and `APIRouter.on_event` are `@deprecated`. If `lifespan=` is passed, `on_event` handlers are **not called**. | Use `lifespan=` with `@asynccontextmanager`; never mix both. In existing code that uses `on_event`, leave it. | /advanced/events/ |
| 0.110+ | In a `yield` dependency, an exception that is caught and not re-raised is not forwarded to exception handlers. | Re-raise. Use `try/finally`; one `yield` per dependency. | /tutorial/dependencies/dependencies-with-yield/ |
| <0.106 / 0.106-0.117 / 0.118+ | Yield-dependency exit code runs: after the response (<0.106); **before** the response (0.106-0.117); after the response again (0.118+). | Check the pin before relying on session state at teardown or on response-time behaviour. | /advanced/advanced-dependencies/ |
| 0.121+ | `Depends(scope="function")` makes the dependency exit before the response is sent; default is `"request"`. | Use only when the exit must precede the response. | /advanced/advanced-dependencies/ |
| 0.160.0 | A param model's `extra` config applies to **all fields in that location**: `extra="forbid"` can reject fields declared by another parameter. | When adding a query/header/cookie/form model with `extra="forbid"`, check that no other parameter in the same location is rejected. | github.com/fastapi/fastapi/releases |
| 0.162.0 | Omitted boolean form fields use the declared default or error; they are no longer inferred `False`. | Declare `x: bool = False` for checkboxes. | github.com/fastapi/fastapi/releases |

### Starlette 1.0 (2026-03-22) — applies when `starlette >=1.0`

FastAPI keeps its own `exception_handler`; the removals hit **Starlette's own
classes** (bare `Starlette(...)` apps and Starlette-level code).
(github.com/Kludex/starlette `docs/release-notes.md`)

| Removed in 1.0 (on Starlette's own classes) | Use instead |
|---|---|
| `on_startup` / `on_shutdown`, `on_event()`, `add_event_handler()` | `lifespan=` |
| `@app.route`, `@app.websocket_route` | not in the verified notes — read the installed Starlette |
| `@app.exception_handler`, `@app.middleware` on a bare Starlette app | not in the verified notes — read the installed Starlette |
| `TemplateResponse(name, ctx)` | `TemplateResponse(request, name, ctx)` |

Starlette `TestClient` tries `import httpx2` first, falls back to `httpx` with a
`StarletteDeprecationWarning`, and raises `RuntimeError` if neither is installed
(main-branch source). 1.9.0: `TestClient` streams response bodies. See "Testing".

### SQLAlchemy 1.x to 2.0 / 2.1

| Version | Trap | What to do | Source |
|---|---|---|---|
| 2.x | `Query` / `session.query` is legacy: supported, **not removed**. | In 2.x code write `select(User).where(...)`, `session.scalars(stmt)`, `session.get(User, id)`. Leave existing `session.query` calls alone. | docs.sqlalchemy.org /en/20/orm/quickstart.html, /en/21/orm/queryguide/query.html |
| 2.x | Typed declarative style. | `class Base(DeclarativeBase)`; `id: Mapped[int] = mapped_column(primary_key=True)`; `Mapped[str \| None]` is nullable; an explicit `nullable=` wins. | /en/21/orm/declarative_tables.html |
| 2.x async | Lazy loads **fail** under asyncio. | `selectinload()`, `AsyncAttrs.awaitable_attrs` (2.0.13+), `await session.refresh(obj, ["rel"])`, or `run_sync()`. Create sessions with `async_sessionmaker(engine, expire_on_commit=False)` on `create_async_engine`. | /en/20/orm/extensions/asyncio.html |
| 2.1 | `greenlet` is no longer installed by default. | Async needs `sqlalchemy[asyncio]`. | /en/21/changelog/migration_21.html |
| 2.1 | Default PostgreSQL driver is psycopg 3. | Check the URL scheme and installed driver before assuming psycopg2. | /en/21/changelog/migration_21.html |
| 2.1 | Autoflush also triggers on Core/`text()` statements. `filter_by` searches all FROM entities. | Re-check raw-SQL sequences that relied on no flush; re-check multi-entity `filter_by`. | /en/21/changelog/migration_21.html |

### httpx and pytest-asyncio

| Version | Trap | What to do | Source |
|---|---|---|---|
| httpx >=0.28.0 | `AsyncClient(app=app)` was removed. | `AsyncClient(transport=ASGITransport(app=app), base_url="http://test")`. | FastAPI docs, async tests page |
| pytest-asyncio >=1.0 | The `event_loop` fixture was removed. | Use `loop_scope=` on the marker or fixture. | pytest-asyncio changelog |
| pytest-asyncio >=1.0 | Strict mode is the default. | `@pytest_asyncio.fixture`, or `asyncio_mode = "auto"` in config. | pytest-asyncio changelog |
| pytest-asyncio >=1.4 | Overriding `event_loop_policy` is deprecated. | Leave existing overrides unless warnings fail the run. | pytest-asyncio changelog |

## SQLModel (FastAPI usage only)

Applies when `from sqlmodel import` appears. SQLModel is a **separate package**
(github.com/fastapi/sqlmodel, sqlmodel.tiangolo.com), not part of `fastapi`. This
section covers its use in FastAPI only; for deeper ORM or migration concerns read
the SQLAlchemy docs (docs.sqlalchemy.org).

- `table=True` makes a database table; without it the class is a data/API schema only.
- **Multiple-models pattern**: `HeroBase` (shared fields), `Hero(HeroBase, table=True)`,
  `HeroCreate(HeroBase)`, `HeroPublic(HeroBase)` with a required `id`. Inherit only
  from data models, **never from table models**. Use the data models as request
  bodies and `response_model`. (/tutorial/fastapi/multiple-models/)
- The SQLModel API is `Session.exec(select(...))`. `session.execute()` and
  `session.query()` are `@deprecated` in SQLModel's `Session` and point to `exec()`.
- Async: `sqlmodel.ext.asyncio.session.AsyncSession` with an async `exec()`, and an
  `asyncio` extra. **It exists in the source but is undocumented** in the tutorial;
  verify against the installed version before relying on it.
- Alembic is mentioned only in passing: `target_metadata = SQLModel.metadata`, and add
  `import sqlmodel.sql.sqltypes` to migration files. There is no official migrations
  tutorial; follow what the repo's existing migrations do.
- Version coupling: `sqlmodel` pins SQLAlchemy (`>=2.0.14,<2.2` as of 0.0.48/0.0.49);
  do not bump SQLAlchemy past the pin without checking the SQLModel release notes
  (sqlmodel.tiangolo.com/release-notes/).
- Test fixture (sync):

```python
engine = create_engine(
    "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
)
SQLModel.metadata.create_all(engine)
with Session(engine) as session:
    app.dependency_overrides[get_session] = lambda: session
    ...
app.dependency_overrides.clear()
```
  (/tutorial/fastapi/tests/)

## Defaults — new code with no local precedent only

Never a reason to rewrite existing code. If the repo already has a different
working convention, follow the repo.

| Area | Default | Source |
|---|---|---|
| Dependencies | `Annotated` form: `db: Annotated[Session, Depends(get_db)]`. | /tutorial/dependencies/ |
| Startup/shutdown | `lifespan=` with `@asynccontextmanager`, not `on_event`. | /advanced/events/ |
| Settings | `pydantic_settings.BaseSettings` with `SettingsConfigDict(env_file=".env")`; `@lru_cache def get_settings()`; consume as `Annotated[Settings, Depends(get_settings)]`; override in tests via `dependency_overrides`. | /advanced/settings/ |
| Layout | `APIRouter(prefix=..., tags=..., dependencies=..., responses=...)` and `app.include_router(...)`. `prefix` must not end with `/`. | /tutorial/bigger-applications/ |
| Errors | `@app.exception_handler(...)` on a FastAPI app is valid. To override HTTP errors register `starlette.exceptions.HTTPException`; `RequestValidationError` comes from `fastapi.exceptions`. | /tutorial/handling-errors/ |
| Background tasks | Do **not** reuse the request's yielded session in a background task. Open a new session inside the task and pass IDs, not ORM objects. | /advanced/advanced-dependencies/ |
| Sync vs async | `def` routes run in a threadpool; blocking calls inside `async def` can stall the event loop. Pick per route according to what it calls; do not convert existing routes. (Not re-verified in detail — read the page before making a performance claim.) | /async/ |
| Yield deps | One `yield`, wrapped in `try/finally`; re-raise caught exceptions. | /tutorial/dependencies/dependencies-with-yield/ |

## Testing

| Need | Pattern | Source |
|---|---|---|
| Sync tests | `from fastapi.testclient import TestClient`; `client = TestClient(app)`. | FastAPI docs, testing tutorial |
| Lifespan in tests | `TestClient(app)` runs lifespan **only** as a context manager: `with TestClient(app) as client:`. | Starlette docs |
| Async tests | `@pytest.mark.anyio`; `from httpx import ASGITransport, AsyncClient`; `AsyncClient(transport=ASGITransport(app=app), base_url="http://test")`. **`AsyncClient` does not run lifespan**; use the `TestClient` with-block when a test needs lifespan. `AsyncClient(app=...)` no longer exists (httpx >=0.28.0). | FastAPI docs, async tests page |
| Overriding dependencies | `app.dependency_overrides[original_func] = replacement`. The key is the **original function object**. Clear afterwards (`app.dependency_overrides.clear()`), in a fixture's teardown. | FastAPI docs, testing dependencies |
| Async test runner | Use **either** `anyio` markers **or** `pytest-asyncio`, not both in one suite. With pytest-asyncio 1.x: `@pytest_asyncio.fixture` or `asyncio_mode="auto"`; `loop_scope=` replaces the `event_loop` fixture. Follow what the repo already uses. | pytest-asyncio changelog |
| TestClient backend | Starlette `TestClient` prefers `httpx2`, falls back to `httpx` with a `StarletteDeprecationWarning`. Caution (inferred, untested): a project with `filterwarnings = error` and only `httpx` installed could fail on that warning. Check before changing dependencies or warning filters. | Starlette release notes |
| In-memory DB | `create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)`, plus a `get_session` override and cleanup. | sqlmodel.tiangolo.com /tutorial/fastapi/tests/ |
| Per-test rollback (SQLAlchemy, **sync only**) | `connection = engine.connect()`; `trans = connection.begin()`; `session = Session(bind=connection, join_transaction_mode="create_savepoint")`; on teardown close the session, then `trans.rollback()`. No verified async equivalent here: read the SQLAlchemy asyncio docs. | docs.sqlalchemy.org /en/20/orm/session_transaction.html |

## Detection signals

Heuristics, also used by the orchestrator to name this skill. A pin in the
lockfile outranks any source-level hint.

| Question | Signals |
|---|---|
| Is it FastAPI? | `fastapi` in `pyproject.toml` / `requirements*` / `uv.lock`; `from fastapi import`; `FastAPI(` |
| Pydantic v2 | `model_config`, `ConfigDict`, `field_validator`, `model_dump`; pin `>=2` |
| Pydantic v1 | `class Config`, `orm_mode`, `@validator`, `.dict()`; pin `<2` |
| `pydantic.v1` imports | A v2 install running legacy code; leave alone |
| SQLAlchemy 2.x style | `DeclarativeBase`, `Mapped`, `mapped_column`, `select(...)` |
| SQLAlchemy 1.x style | `declarative_base()`, `Column` without `Mapped`, `session.query` |
| SQLModel | `from sqlmodel import` |
| Sync tests | `from fastapi.testclient import TestClient` |
| Async tests | `ASGITransport`, `AsyncClient`, `@pytest.mark.anyio` or `@pytest.mark.asyncio` |
