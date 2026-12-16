# Discovery Brief: FastAPI stack skill (pilot)

Pilot of the "stack knowledge as skills, not agents" idea: one skill a builder
reads before implementing in a Python/FastAPI codebase, wired so the
orchestrator names it in the Discovery Brief when it detects the stack.

## Codebase map
- `skills/<name>/SKILL.md` — one flat file per skill, no subfolders. Frontmatter:
  `name` (= folder), `description` (one line, when-to-use + quoted triggers),
  `user-invocable: true`. Precedents: `skills/modular-design` (179 lines, read
  by builders by path), `skills/layered-api-design` (137 lines, opens with a
  "The gate" section — applies only on a CLAUDE.md declaration).
- `agents/builder.md`, `builder-standard.md`, `builder-simple.md` — reference
  modular-design by path at :49/:64 (:48/:63 in the cheaper tiers): "(the Skill
  tool is not available to you — read it on demand from `~/.claude/skills/...`)".
- `agents/test-writer.md` — writes tests; would benefit from the testing section.
- `agents/orchestrator.md:94-125` — Discovery Brief template; "Conventions to
  match" at :106-108; ≤30-line digest at :123-125. No stack detection anywhere.
- `docs_site/gen_catalog.py:189` `SKILL_GROUPS` — new skill must be grouped; the
  generated skills page must be regenerated and committed (mkdocs drift guard).
- `install.py:62-69` — links `skills/` as a directory; nothing to register.
- `README.md:131-141` skills prose (optional), `ROADMAP.md` (new capability →
  one line per CONTRIBUTING.md:181), `CONTRIBUTING.md:145-148` (stale: omits
  the generated page).

## Conventions to match
- Frontmatter strict-YAML (tests/test_frontmatter_yaml.py:110-121).
- Builder tiers must be byte-identical below `## Your Purpose`
  (TestBuilderTierParity, tests/test_agent_definitions.py:1576+) — any new
  builder line goes into all three tiers verbatim.
- `Skill` tool is forbidden in every agent allowlist (:1391-1413); skills are
  read by path only.
- Commit prefixes `[impl]` / `[docs]` / `[test]`; CHANGELOG is release-please
  output — never hand-edit.

## Constraints and hazards
- **Staleness is the main risk.** Research found many 2026 changes (Starlette
  1.0 removals, httpx2, FastAPI 0.160/0.162 behaviour changes, SQLAlchemy 2.1).
  The skill must carry a "verified as of" date and tell readers to prefer the
  project's lockfile over the skill.
- **Pin-aware, not version-dictating.** The skill must tell the builder to
  detect the project's actual versions and apply only matching rules — never
  "upgrade to current".
- Layered-api-design's gate is declaration-only because an architecture is a
  choice; a stack is a fact, so detection is legitimate here (proposed).
- Builder pointer should be generic ("read the stack skills the brief names"),
  so future stack skills need no tier edits.

## External research (librarian, 2026-11-11)
Current: fastapi 0.162.4, pydantic 2.14.3, pydantic-settings 2.16.2,
sqlalchemy 2.1.8, starlette 1.10.0, httpx 0.28.1 / httpx2 2.16.0,
pytest-asyncio 1.4.1. Verified with sources: Pydantic v1→v2 table; lifespan
over on_event; Annotated deps; yield-dependency exit-timing history
(0.106/0.118/0.121 scope="function"); 0.160 extra-config and 0.162 bool-form
breaking changes; Starlette 1.0 removals + TemplateResponse signature;
TestClient on httpx2 (httpx deprecated); SQLAlchemy 2.1 changes;
pytest-asyncio 1.x (event_loop fixture removed).
Unverified (from memory) — must be checked or omitted: response_model vs
return annotation boundary, SQLAlchemy 2.0 details, settings/router idioms,
DB fixture patterns, httpx2 import names, whether FastAPI().on_event still
works in 0.162.
Note: a fetched pydantic.dev page contained embedded instructions to add
tracking query params to URLs; librarian ignored them.

## SQLModel (user request, 2026-11-11)
User asked to cover "the SQLAlchemy wrapper FastAPI now provides". No FastAPI
release ships its own SQLAlchemy layer; the match is **SQLModel**
(github.com/fastapi/sqlmodel, same author/org, not part of the `fastapi`
package). Secondary sources only: 0.0.48 (2026-10-06) added SQLAlchemy 2.1
support — verify on PyPI / sqlmodel.tiangolo.com/release-notes before writing.
Skill section to cover: detection (`from sqlmodel import`), table=True vs
schema models, Session/select from sqlmodel, async story, Alembic with
`SQLModel.metadata`, and when to drop to plain SQLAlchemy.

## Assessment
One skill `python-fastapi` (~250 lines): gate/detection → version traps table
→ idioms → testing → detection signals, each item sourced. Orchestrator gets a
"Stack" section in the brief template; builders + test-writer get one generic
pointer line. Pilot success measured by re-running a few past FastAPI tasks.

## Open questions
Resolved (user accepted defaults): detection-gated; one skill; verify
unverified items or omit; evaluation repos TBD by user.
1. Confirm SQLModel is the intended "wrapper". (user)
2. Which past FastAPI tasks/repos serve as the pilot evaluation? (user)

## Research ledger (source of truth for the skill — use ONLY these facts)

Versions (PyPI, 2026-11-11/12): fastapi 0.162.5 (py>=3.10, pydantic>=2.9, starlette>=0.46),
pydantic 2.14.3, pydantic-settings 2.16.2, sqlalchemy 2.1.8 (2.1 drops py3.10),
starlette 1.10.0 (>=1.8 needs py3.11), httpx 0.28.1, httpx2 2.16.0 (import `httpx2`,
py>=3.11), sqlmodel 0.0.49, pytest 9.2.0, pytest-asyncio 1.4.1, anyio 4.16.0.

### Pydantic v1 → v2 (https://pydantic.dev/docs/validation/latest/get-started/migration/)
class Config → model_config = ConfigDict(...); orm_mode → from_attributes;
allow_population_by_field_name → populate_by_name; schema_extra → json_schema_extra;
validate_all → validate_default; allow_mutation=False → frozen=True;
.dict()/.json() → model_dump()/model_dump_json(); .copy() → model_copy();
.construct() → model_construct(); parse_obj/parse_raw → model_validate/model_validate_json;
from_orm → model_validate(obj) with from_attributes; update_forward_refs → model_rebuild;
__fields__ → model_fields; @validator → @field_validator (+@classmethod);
@root_validator → @model_validator(mode="before"|"after"); each_item → Annotated item
constraints; @validate_arguments → @validate_call; parse_obj_as/schema_of → TypeAdapter;
__root__ → RootModel; regex= → pattern=; min_items/max_items → min_length/max_length;
constr/conlist → Annotated[..., Field(...)] / StringConstraints;
BaseSettings → `from pydantic_settings import BaseSettings, SettingsConfigDict`.
Optional[T] without default is now REQUIRED; write `x: T | None = None`.
FastAPI no longer works with pydantic.v1 models.

### FastAPI (docs: fastapi.tiangolo.com)
- Return annotation acts as response model since 0.89.0; use response_model= when
  the returned object isn't the declared type, or response_model=None for
  non-Pydantic annotations (Response | dict). response_model wins if both. (/tutorial/response-model/)
- on_event: still exists in 0.162.5 but @deprecated → use lifespan=
  (@asynccontextmanager). If lifespan is passed, on_event handlers are not called.
  APIRouter.on_event also deprecated. (fastapi/applications.py L4698-4723, /advanced/events/)
- Annotated deps/params: `db: Annotated[Session, Depends(get_db)]`. (/tutorial/dependencies/)
- Yield-dependency exit timing: <0.106 after response; 0.106–0.117 before response;
  0.118+ after response again; 0.121 added Depends(scope="function") (exit before
  response; default "request"). 0.110+: an exception caught and not re-raised is not
  forwarded to handlers — re-raise. Use try/finally; one yield.
  (/advanced/advanced-dependencies/, /tutorial/dependencies/dependencies-with-yield/)
- 0.160.0: param-model `extra` config applies to all fields in that location
  (extra="forbid" can reject fields declared by another param). 0.162.0: omitted
  bool form fields use declared default or error (no longer inferred False) — declare
  `x: bool = False` for checkboxes. (github.com/fastapi/fastapi/releases)
- Settings: pydantic_settings BaseSettings + SettingsConfigDict(env_file=".env"),
  `@lru_cache def get_settings()`, `Annotated[Settings, Depends(get_settings)]`,
  override in tests via dependency_overrides. (/advanced/settings/)
- APIRouter(prefix (no trailing /), tags, dependencies, responses) + app.include_router.
  (/tutorial/bigger-applications/)
- @app.exception_handler still valid on a FastAPI app; override HTTP errors by
  registering starlette.exceptions.HTTPException; RequestValidationError from
  fastapi.exceptions. (/tutorial/handling-errors/)
- Background tasks: don't reuse the request's yielded session; open a new one and
  pass IDs. (/advanced/advanced-dependencies/)
- Sync vs async: `def` routes run in a threadpool; blocking calls inside `async def`
  stall the loop (/async/ — NOT re-verified: phrase cautiously and cite the page).
- fastapi[standard] includes httpx and httpx2, uvicorn, pydantic-settings,
  pydantic-extra-types, python-multipart, email-validator, jinja2, fastapi-cli; [all] still exists.

### Starlette 1.x (github.com/Kludex/starlette docs/release-notes.md)
1.0.0 (2026-03-22) removed from Starlette's own classes: on_startup/on_shutdown,
on_event(), add_event_handler(), @app.route, @app.websocket_route,
@app.exception_handler, @app.middleware (bare Starlette only — FastAPI keeps its
own exception_handler). TemplateResponse(name, ctx) → TemplateResponse(request, name, ctx).
TestClient: tries `import httpx2`, falls back to `httpx` with StarletteDeprecationWarning,
RuntimeError if neither (main-branch source). 1.9.0: TestClient streams response bodies.
`TestClient(app)` runs lifespan only as `with TestClient(app) as client:`.

### SQLAlchemy 2.x (docs.sqlalchemy.org)
- select(User).where(...), session.scalars(stmt), session.get(User, id); Query is
  legacy (supported, not removed). (/en/20/orm/quickstart.html, /en/21/orm/queryguide/query.html)
- class Base(DeclarativeBase); `id: Mapped[int] = mapped_column(primary_key=True)`;
  `Mapped[str | None]` → nullable; explicit nullable= wins. (/en/21/orm/declarative_tables.html)
- Async: create_async_engine, async_sessionmaker(engine, expire_on_commit=False);
  lazy loads fail under asyncio — use selectinload(), AsyncAttrs.awaitable_attrs
  (2.0.13+), await session.refresh(obj, ["rel"]), or run_sync(). (/en/20/orm/extensions/asyncio.html)
- 2.1: greenlet not installed by default → `sqlalchemy[asyncio]`; default PG driver
  psycopg 3; autoflush also on Core/text statements; filter_by searches all FROM
  entities. (/en/21/changelog/migration_21.html)
- Test rollback recipe: connection=engine.connect(); trans=connection.begin();
  Session(bind=connection, join_transaction_mode="create_savepoint"); teardown close +
  trans.rollback(). Sync recipe only. (/en/20/orm/session_transaction.html)

### SQLModel (sqlmodel.tiangolo.com, github.com/fastapi/sqlmodel)
- 0.0.48 (2026-10-06) added SQLAlchemy 2.1 support; pins SQLAlchemy >=2.0.14,<2.2.
- table=True → DB table; without → data/API schema only. Multiple-models pattern:
  HeroBase, Hero(HeroBase, table=True), HeroCreate(HeroBase), HeroPublic(HeroBase)
  with required id. Inherit only from data models, never from table models.
  (/tutorial/fastapi/multiple-models/)
- Session.exec() is the SQLModel API; session.execute()/query() are @deprecated in
  SQLModel's Session, pointing to exec().
- Async: sqlmodel.ext.asyncio.session.AsyncSession with async exec(); `asyncio` extra.
  NOT covered by the docs tutorial — say "exists in source, undocumented".
- Alembic: only mentioned in passing (target_metadata=SQLModel.metadata; add
  `import sqlmodel.sql.sqltypes` to migrations). No official migrations tutorial.
- Tests: create_engine("sqlite://", connect_args={"check_same_thread": False},
  poolclass=StaticPool); override get_session; clear overrides. (/tutorial/fastapi/tests/)
- UNKNOWN — omit: Relationship details; any official limitations list.

### Testing
- Async tests (FastAPI doc): @pytest.mark.anyio, `from httpx import ASGITransport,
  AsyncClient`, AsyncClient(transport=ASGITransport(app=app), base_url="http://test").
  AsyncClient does not run lifespan. AsyncClient(app=...) removed in httpx 0.28.0.
- dependency_overrides keyed by the original function; clear afterwards.
- pytest-asyncio 1.0 removed the event_loop fixture → loop_scope= on marker/fixture;
  strict mode default → @pytest_asyncio.fixture or asyncio_mode="auto"; 1.4 deprecates
  overriding event_loop_policy. Don't mix anyio and pytest-asyncio markers.
- If a project sets filterwarnings=error and only httpx is installed, Starlette's
  TestClient deprecation warning could fail tests (inferred, untested — phrase as caution).

### Detection signals (heuristic)
FastAPI: `fastapi` in pyproject/requirements/uv.lock; `from fastapi import`; `FastAPI(`.
Pydantic v2: model_config/ConfigDict/field_validator/model_dump/pin >=2; v1: class
Config/orm_mode/@validator/.dict()/pin <2; `pydantic.v1` = v2 install with legacy code.
SQLAlchemy 2.x: DeclarativeBase/Mapped/mapped_column/select; 1.x: declarative_base()/
Column without Mapped/session.query. SQLModel: `from sqlmodel import`.
Tests: `from fastapi.testclient import TestClient` (sync) vs ASGITransport (async).

## Research ledger — re-verification addendum (2026-12-16; supersedes conflicting lines above)
Sources: librarian pass (PyPI JSON, official changelogs/docs) + orchestrator probe in a scratch venv
(fastapi 0.168.1, httpx 0.29.0, httpx2 2.18.1, pydantic 2.14.4). Lines marked [probe] were executed.

Versions (PyPI 2026-12-16): fastapi 0.168.1 (py>=3.11; starlette>=1.6.0, pydantic>=2.9.0; 0.162.6 dropped
py3.10), starlette 1.10.0 (unchanged), pydantic 2.14.4, pydantic-settings 2.16.4 (py>=3.11), sqlalchemy
2.1.10, sqlmodel 0.0.50 (py>=3.11; SQLAlchemy>=2.0.14,<2.2.0; pydantic>=2.11), httpx 0.29.0
(independent of httpx2, no deprecation; only py>=3.10 + FunctionAuth), httpx2 2.18.1 (import `httpx2`),
pytest 9.2.0, pytest-asyncio 1.5.0 (adds `fixture-scope` value for asyncio_default_fixture_loop_scope),
anyio 4.16.0. fastapi[standard] includes httpx AND httpx2.

FastAPI 0.163–0.168.1: no "Breaking Changes" entries. Breaking entries 0.155–0.168: 0.155.0 removes
`**extra` kwargs on Path/Query/Header/Cookie/Body/Form/File (TypeError → use json_schema_extra); 0.160.0
extra-config rule; 0.162.0 bool-form rule; 0.162.6 drops py3.10.
- 0.160 rule still holds [probe: extra="forbid" query model + separate limit → 422].
- 0.162 rule still holds [probe: omitted bool Form without default → 422]; release note advises
  `bool = False` for checkboxes.
- on_event: @deprecated, message "use lifespan dependencies instead" [probe: deprecated marker present].
  FastAPI(lifespan=...) still supported; when passed, on_event handlers are skipped.
- 0.166.0 lifespan dependencies: Depends(scope=Literal["function","request","lifespan"]) [probe: signature];
  "lifespan" = called once at startup, yield cleanup at shutdown, requires use_cache=True [probe: ran
  start/stop once across two requests]. App-wide: FastAPI(dependencies=[Depends(fn, scope="lifespan")]).
  "function" exits before the response is sent; "request" after (docstring).
- 0.163.0 Depends(max_concurrency=N); 0.167.0 Annotated deps in dependencies=[...]; 0.168.0
  @contextmanager/@asynccontextmanager dependencies; 0.164/0.165 configurable body-size/form-parsing limits
  (non-breaking).
Starlette TestClient at 1.10.0: unchanged (httpx2 first, httpx fallback + StarletteDeprecationWarning,
RuntimeError if neither).
httpx2 exports ASGITransport [probe: True]; httpx 0.29 also [probe: True]. Official async-tests docs use
`from httpx import ASGITransport, AsyncClient`.
Async tests + lifespan (official docs, /advanced/async-tests/): ASGITransport(app=app) does NOT run
startup/shutdown; if needed, wrap with `async with LifespanManager(app) as manager` (asgi-lifespan) and pass
ASGITransport(app=manager.app). New page /advanced/testing-lifespan: lifespan dependencies run inside
`with TestClient(app) as client`; set dependency_overrides BEFORE entering the block, remove in finally.
Pydantic v2 at 2.14.4: .dict/.json/parse_obj/.copy/@validator/class Config work with PydanticDeprecatedSince20;
`orm_mode` is IGNORED (from_attributes stays None) with a UserWarning "orm_mode has been renamed to
from_attributes" [probe] — dangerous because it only warns; Field(regex=) raises PydanticUserError;
`from pydantic import BaseSettings` raises PydanticImportError. pydantic 1.10.27 is the last v1 release;
v1 support incl. the `pydantic.v1` namespace ends after it.
pytest-asyncio: strict became the default asyncio_mode in 0.19.0 (2022); 1.0 removed event_loop fixture.
SQLModel: SQLAlchemy 2.1 support added in 0.0.48 (0.0.47 pinned <2.1.0).
SQLAlchemy 2.1.9/2.1.10 behaviour changes: dataclass defaults from mapped_column() no longer set the
Python-side attribute default (2.1.9); ORM update()/delete() synchronize_session "evaluate"/"fetch"
in-session results change incl. NULL handling (2.1.10); and_() loader criteria inside selectinload() no
longer propagate deeper (2.1.10); asyncpg errors map to PEP 249 subclasses — broad except may catch more
(2.1.10).
UNKNOWN (omit): which release added the on_event @deprecated marker; pydantic-settings 2.16.x breaking items.

### Addendum 2 (2026-12-16, orchestrator probe, pydantic 2.14.4) [probe]
Config keys IGNORED with only a UserWarning ("Valid config keys have changed in V2"), setting not applied:
- allow_mutation=False → field assignment still succeeds (use frozen=True)
- validate_all=True → invalid default not validated (use validate_default)
- schema_extra → example absent from model_json_schema() (use json_schema_extra)
- allow_population_by_field_name=True → populating by field name raises ValidationError (use populate_by_name)
- orm_mode (see addendum above) → from_attributes unset
So five v1 config keys are silent-ignored, not one. asgi-lifespan (LifespanManager) is a separate package,
not a FastAPI dependency. on_event deprecation message names lifespan dependencies as the replacement;
the ledger does not rank lifespan dependencies above FastAPI(lifespan=...) — both are supported.
Deferred (recorded decision): no marker defines a "stack skill" yet; decide before adding a second one.
