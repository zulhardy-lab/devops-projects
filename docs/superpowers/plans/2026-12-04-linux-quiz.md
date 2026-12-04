# Linux Troubleshooting Academy (`apps/linux-quiz`) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build and package the Linux Troubleshooting Academy web app in `apps/linux-quiz/`: guest accounts, Study and Incident Modes with typed-command answers, hint-based XP, ranks, streaks, analytics, 100 incident questions, Docker/Compose and Kubernetes manifests, with deploys switched off until the platform prerequisites land.

**Architecture:** A Flask app factory with blueprints → services (own transactions) → repositories (queries); answer matching, scoring, ranks and streaks are pure modules. All state is in PostgreSQL (SQLite in unit tests and in the no-database image mode). Questions are YAML files in the image, synced into the database by a CLI step that runs in a Kubernetes initContainer.

**Tech Stack:** Python 3.13, Flask, Flask-SQLAlchemy, Flask-Migrate (Alembic), Flask-WTF, Flask-Limiter, psycopg 3, gunicorn, PyYAML, markdown-it-py, Bootstrap 5 (vendored), pytest, Docker, Docker Compose, k3s.

**Spec:** `docs/superpowers/specs/2026-12-04-linux-quiz-design.md` (approved 2026-12-04). UI reference: the mockup linked at the top of the spec.

## Global Constraints

- All work is in `apps/linux-quiz/`, plus `docs/changelog/changelog.md` and `README.md` (the projects table). **No changes** to `scripts/`, `.github/`, `.trivyignore` or any other app: those are CI changes that need separate approval.
- Branch: `feat/linux-quiz`. Commits are authored by the human operator: **no `Co-Authored-By` trailer and no AI attribution** in commits or the PR (`docs/agent-rules/repository-rules.md`). No "Generated with" line in the PR body.
- `apps/linux-quiz/deploy.disabled` exists from Task 1 to the end of this plan (text: "Waiting for private-homelab to allow Secrets and for apps.yml to use private-homelab; see the design, §2.").
- Dependencies are exactly the spec's list (§9), pinned with `==` in `app/requirements.txt`: Flask, Flask-SQLAlchemy, Flask-Migrate, Flask-WTF, Flask-Limiter, psycopg[binary], gunicorn, PyYAML, markdown-it-py (plus their transitive pins). Test-only: pytest. Adding any other package needs the owner's approval first.
- Base image: the same `python:3.13-slim` digest as `apps/profile-page/app/Dockerfile`. `USER 10001:10001`, `EXPOSE 8080`, works with `--read-only --cap-drop ALL`.
- Text in `k8s/` must not contain `APP_IMAGE`, `APP_INGRESS_HOST`, `APP_ENV` or `APP_NAME` except where the pipeline should substitute them (`deploy.sh` uses plain `sed`).
- Never execute, shell out with, or build SQL from what a learner types. Answers are compared as text only.
- Hints and accepted answers never appear in a response before the learner requests/earns them.
- Cookie `ltq_id`: 32 random bytes (`secrets.token_urlsafe(32)`), HttpOnly, SameSite=Lax, Path=/, Max-Age 400 days (34,560,000 s), `Secure` iff `COOKIE_SECURE=true`; the database stores only `sha256(token)` hex.
- Points: base 150 / 100 / 75 / 50 (0–3 hints), shown answer 25, everything else 0; × difficulty (beginner 1.0, intermediate 1.25, advanced 1.5) × mode (study 1.0, incident 1.5); round half up.
- Ranks (score, solved): 1 Help Desk Intern (0, 0); 2 Junior Sysadmin (400, 4); 3 Linux Administrator (1,250, 10); 4 Senior Linux Engineer (3,000, 25); 5 DevOps Engineer (4,750, 35); 6 Site Reliability Engineer (6,500, 45); 7 Principal Infrastructure Engineer (8,250, 50).
- Counting a question by its best status (order solved > revealed > failed > skipped): `solved` → completed; `revealed`, `failed`, `timed_out` → failed; `skipped` → skipped; `abandoned` → not counted.
- Incident time limits: content `time_limit` if set, else beginner 600 s, intermediate 900 s, advanced 1,200 s.
- Answers: max 200 characters after stripping control characters; longer input is rejected with HTTP 400, not truncated.
- Colours/type from the mockup (spec §14): `#0B0F14` bg, `#0E131A` sidebar, `#141B23` card, `#1B2430` surface, `#293341` border, `#8995A3` muted, `#E8EDF3` text, `#43D9A3` green, `#60A5FA` blue, `#A78BFA` purple, `#F5B942` amber, `#F16B72` red; Inter / JetBrains Mono; card radius 10px.
- Each task ends with `bash apps/linux-quiz/tests/unit.sh` passing.

## Review Focus

1. **Two gunicorn workers with the in-memory database.** Each worker would get its own in-memory SQLite, so the integration test's cookie created on one worker is unknown to the other. Expected: with no `DATABASE_URL` the entrypoint runs **one** worker. Test in Task 1 (`test_entrypoint_uses_one_worker_without_database`) and exercised by Task 11's round-trip.
2. **Answers with odd characters**: tabs, a pasted `\r\n`, a leading `$ ` or `sudo sudo`, Unicode quotes (`’`), 10 KB of text, an empty string. Expected: normalised or rejected cleanly (400 for >200 chars), never a 500, empty never counts as a wrong submission. Tests in Task 3 and Task 7.
3. **Double submit / two tabs**: the same correct answer posted twice, or Study and Incident open on the same question. Expected: the second submit on a closed attempt returns the existing result without adding points again; the partial unique index allows one open attempt per (user, question, mode). Test in Task 7 (`test_double_submit_awards_once`).
4. **Incident deadline from the server, not the browser**: a submit 1 s after `deadline_at`, and a page reload after the deadline. Expected: `timed_out`, 0 points, even with a correct answer. Test in Task 8.
5. **A bad content file in the image**: a regex that does not compile, two files with one slug, a missing hint. Expected: unit tests fail in CI; `flask ltq prepare` exits non-zero before touching the database, so the initContainer fails and the old pods keep serving. Tests in Task 5.

---

### Task 1: App skeleton, container and test harness

**Files:**
- Create: `apps/linux-quiz/app/requirements.txt`, `app/wsgi.py`, `app/entrypoint.sh`, `app/Dockerfile`
- Create: `app/linux_quiz/__init__.py`, `config.py`, `extensions.py`, `blueprints/health/__init__.py`, `blueprints/health/routes.py`
- Create: `apps/linux-quiz/tests/unit.sh`, `tests/conftest.py`, `tests/test_app_factory.py`, `tests/integration.sh`
- Create: `apps/linux-quiz/deploy.disabled`, `apps/linux-quiz/README.md` (stub: what it is, run/test commands; completed in Task 11)

**Interfaces:**
- Produces: `linux_quiz.create_app(config_name: str | None = None) -> Flask` (`None` → from env `LTQ_CONFIG`, default `production`); config classes `BaseConfig`, `DevelopmentConfig`, `TestingConfig`, `ProductionConfig` in `linux_quiz.config`, chosen by `get_config(name: str) -> type[BaseConfig]`; `linux_quiz.extensions.db`, `migrate`, `csrf`, `limiter`; `app.config["LTQ_EPHEMERAL_DB"]: bool` (True when `DATABASE_URL` was unset).
- Env read by config: `DATABASE_URL`, `REQUIRE_DATABASE` (`true`/`false`), `SECRET_KEY`, `COOKIE_SECURE`, `STREAK_TIMEZONE` (default `UTC`), `TRUST_CLOUDFLARE` (default `false`), `LOG_LEVEL` (default `INFO`).
- `tests/conftest.py` fixtures used by every later task: `app` (TestingConfig, SQLite in a temp file, schema created), `client`, `db_session`.

- [ ] **Step 1: Write the failing tests** in `tests/test_app_factory.py`:
  - `test_healthz_ok`: `GET /healthz` → 200, JSON `{"status": "ok"}`.
  - `test_readyz_checks_database`: `GET /readyz` → 200 with the test DB; with the engine pointed at an unreachable Postgres URL → 503.
  - `test_require_database_refuses_to_start`: env `REQUIRE_DATABASE=true`, no `DATABASE_URL` → `create_app("production")` raises `RuntimeError` mentioning `DATABASE_URL`.
  - `test_ephemeral_mode_without_database_url`: no `DATABASE_URL`, `REQUIRE_DATABASE` unset → app starts, `LTQ_EPHEMERAL_DB` is True, a warning containing "in-memory" is logged.
  - `test_entrypoint_uses_one_worker_without_database`: run `sh app/entrypoint.sh --print-command` (a dry-run flag that echoes the gunicorn command and exits 0) with and without `DATABASE_URL`; assert `--workers 1` without, `--workers 2` with.
  - `test_unknown_path_404`.
- [ ] **Step 2: Run** `bash apps/linux-quiz/tests/unit.sh` → FAIL (module not found).
- [ ] **Step 3: Implement.**
  - `unit.sh`: copy of `apps/profile-page/tests/unit.sh` (throwaway venv, `pip install -r app/requirements.txt pytest`, `pytest -p no:cacheprovider tests -q`).
  - Ephemeral DB: `sqlite://` with `poolclass=StaticPool`, `connect_args={"check_same_thread": False}`; tables via `db.create_all()` at startup (Task 2 adds the content sync to this path).
  - `ProxyFix(x_for=1, x_proto=1, x_host=1)`.
  - `entrypoint.sh`: `exec gunicorn --bind 0.0.0.0:${PORT:-8080} --workers N --threads 4 --worker-tmp-dir /dev/shm --access-logfile - wsgi:app`, N = 2 if `DATABASE_URL` set else 1; `--print-command` echoes instead of exec.
  - Dockerfile: as profile-page's (pinned digest, pip install, copy `wsgi.py entrypoint.sh linux_quiz/ migrations/ content/`, `USER 10001:10001`, `ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PORT=8080`, `EXPOSE 8080`, `CMD ["/app/entrypoint.sh"]`). Missing folders at this point (`migrations/`, `content/`) are created empty with a `.gitkeep`.
  - `tests/integration.sh BASE_URL [HOST_HEADER]` (profile-page's shape): `/healthz` 200 JSON; unknown path 404. Task 11 extends it.
- [ ] **Step 4: Run** `bash apps/linux-quiz/tests/unit.sh` → all pass. Then `docker build -t local/linux-quiz apps/linux-quiz/app && docker run -d --rm --read-only --cap-drop ALL -p 18080:8080 --name ltq local/linux-quiz && bash apps/linux-quiz/tests/integration.sh http://127.0.0.1:18080; docker stop ltq` → `PASS`.
- [ ] **Step 5: Commit** `feat(linux-quiz): app skeleton, container and test harness`.

### Task 2: Data model, migrations and shared secret key

**Files:**
- Create: `app/linux_quiz/models/__init__.py`, `models/user.py`, `models/content.py`, `models/progress.py`, `models/settings.py`
- Create: `app/migrations/` (Flask-Migrate init, `render_as_batch=True`) with one revision `0001_initial`
- Create: `app/linux_quiz/services/app_settings.py`, `app/linux_quiz/cli.py`
- Test: `tests/test_models.py`, `tests/test_migrations.py`, `tests/test_secret_key.py`

**Interfaces:**
- Produces models exactly as spec §5.1–5.3, 5.5: `User`, `Category`, `Question`, `AcceptedAnswer`, `CommandAlias`, `DailyChallenge`, `Attempt`, `Submission`, `QuestionProgress`, `UserStats`, `AppSetting`. Enum-like columns are `String` + `CheckConstraint` with these values: `User.kind` {guest, registered, synthetic}; `Question.difficulty` {beginner, intermediate, advanced}; `Question.severity` {SEV-1..SEV-4}; `AcceptedAnswer.kind` {exact, regex}; `Attempt.mode` {study, incident}; `Attempt.status` {open, solved, revealed, failed, skipped, timed_out, abandoned}. Partial unique index `uq_attempt_open` on (user_id, question_id, mode) `WHERE status = 'open'` (`sqlite_where` and `postgresql_where`). Unique (user_id, question_id) on `QuestionProgress`.
- `get_or_create_secret_key() -> str` (insert `secret_key` = `secrets.token_urlsafe(64)` with insert-if-absent, then read back).
- CLI group `ltq`: `flask ltq prepare` = take Postgres advisory lock `pg_advisory_lock(424242)` (skipped on SQLite) → `alembic upgrade head` → content sync (wired in Task 5; until then a no-op hook `run_content_sync()` in `cli.py`) → release lock. Exit non-zero on any error. (The spec's `flask db upgrade && flask content sync` become this one command so both run under one lock.)
- `create_app` sets `SECRET_KEY` from env, else `get_or_create_secret_key()` (after the ephemeral schema is created in ephemeral mode).

- [ ] **Step 1: Write the failing tests.**
  - `test_one_open_attempt_per_mode`: inserting a second `open` attempt for the same (user, question, mode) raises `IntegrityError`; a second one in the other mode, or after the first is `solved`, succeeds.
  - `test_kind_check_constraint`: `User(kind="admin")` fails on flush.
  - `test_migrations_match_models`: on a fresh SQLite file, `alembic upgrade head` then compare `MetaData.reflect()` table and column names with `db.metadata` → equal.
  - `test_secret_key_shared`: two calls to `get_or_create_secret_key()` (second in a new session) return the same 80+ char value; with env `SECRET_KEY=x` the app uses `x` and writes nothing.
  - `test_prepare_runs_upgrade_on_empty_db`: `flask ltq prepare` via `app.test_cli_runner()` on an empty SQLite file → exit 0, tables exist; run again → exit 0.
- [ ] **Step 2: Run** unit tests → FAIL.
- [ ] **Step 3: Implement** models, the `0001_initial` migration (generate with `flask db migrate`, then check the partial index and check constraints are in it), `app_settings.py`, `cli.py`.
- [ ] **Step 4: Run** unit tests → PASS. Optional, if Docker is available: `docker run -d --rm -e POSTGRES_PASSWORD=dev -p 15432:5432 postgres:17` and `TEST_DATABASE_URL=postgresql+psycopg://postgres:dev@127.0.0.1:15432/postgres bash apps/linux-quiz/tests/unit.sh` → PASS (conftest uses `TEST_DATABASE_URL` when set).
- [ ] **Step 5: Commit** `feat(linux-quiz): data model, migrations and shared secret key`.

### Task 3: Answer matcher (pure)

**Files:**
- Create: `app/linux_quiz/services/answer_matcher.py`
- Test: `tests/test_answer_matcher.py`

**Interfaces:**
- Produces:
  - `@dataclass(frozen=True) AnswerSpec(id: int | None, kind: Literal["exact", "regex"], value: str, display: str)`
  - `@dataclass(frozen=True) Alias(pattern: str, replacement: str)` (pattern compiled lazily and cached)
  - `@dataclass(frozen=True) MatchResult(normalized: str, matched: AnswerSpec | None)`
  - `class AnswerTooLong(ValueError)`; `MAX_ANSWER_LEN = 200`
  - `clean(raw: str) -> str` (remove control chars except space/tab, map `’‘` → `'` and `“”` → `"`, raise `AnswerTooLong` if > 200 after this)
  - `normalize(raw: str) -> str` (spec §8.1 steps 1–2: trim, collapse whitespace, lower-case, strip leading `$ `/`# ` and any number of leading `sudo `, strip trailing `;`)
  - `apply_aliases(text: str, aliases: Sequence[Alias]) -> str` (each alias once, in order, `re.fullmatch` then `expand`)
  - `match(raw: str, answers: Sequence[AnswerSpec], aliases: Sequence[Alias]) -> MatchResult` (exact answers compared after `normalize`+`apply_aliases` of the stored value too; then regex answers with `re.fullmatch`; returns first match by list order)

- [ ] **Step 1: Write the failing tests** (parametrised):
  - `test_normalize`: `"  FREE   -h "` → `"free -h"`; `"$ sudo sudo free -h;"` → `"free -h"`; `"# systemctl status nginx"` → `"systemctl status nginx"`; `"free\t-h\r\n"` → `"free -h"`.
  - `test_clean_rejects_long`: 201 chars → `AnswerTooLong`; 200 → ok; `"grep ’error’ x"` → `"grep 'error' x"`.
  - `test_aliases`: with `Alias(r"^service (\S+) (status|start|stop|restart)$", r"systemctl \2 \1")`, `"service nginx status"` → `"systemctl status nginx"`; `Alias(r"^ip a$", "ip addr")`, `"ip a"` → `"ip addr"`, `"ip addr show"` unchanged.
  - `test_match_exact_and_regex`: answers [exact `free -h`, regex `^vmstat( \d+){0,2}$`]: `"Free -H"` matches the exact; `"vmstat 1 5"` matches the regex; `"vmstat -s"` and `""` → `matched is None`.
  - `test_alias_makes_equivalent_match`: answer exact `systemctl status nginx`; `"sudo service nginx status"` matches.
  - `test_no_partial_regex_match`: regex `^free -h$` does not match `"free -h; rm -rf /"`.
- [ ] **Step 2: Run** `pytest tests/test_answer_matcher.py` (via unit.sh) → FAIL.
- [ ] **Step 3: Implement** the functions above (no database access, no I/O).
- [ ] **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `feat(linux-quiz): answer matcher`.

### Task 4: Scoring, statuses, ranks and streaks (pure)

**Files:**
- Create: `app/linux_quiz/services/scoring.py`, `services/ranks.py`, `services/streaks.py`
- Test: `tests/test_scoring.py`, `tests/test_ranks.py`, `tests/test_streaks.py`

**Interfaces:**
- `scoring.py`: `BASE_POINTS = (150, 100, 75, 50)`, `REVEAL_POINTS = 25`, `DIFFICULTY_MULT = {"beginner": 1.0, "intermediate": 1.25, "advanced": 1.5}`, `MODE_MULT = {"study": 1.0, "incident": 1.5}`; `attempt_points(status: str, hints_used: int, difficulty: str, mode: str) -> int` (only `solved` and `revealed` pay); `score_delta(previous_best: int, new_points: int) -> int` (= `max(0, new - previous)`); `STATUS_ORDER = ("solved", "revealed", "failed", "skipped")` (`timed_out` ranks with `failed`); `better_status(a: str | None, b: str) -> str`; `counts_as(status: str) -> Literal["completed", "failed", "skipped"] | None`; `max_points(difficulty: str, mode: str) -> int`.
- `ranks.py`: `@dataclass(frozen=True) Rank(number: int, name: str, min_score: int, min_solved: int)`; `RANKS: tuple[Rank, ...]` (values in Global Constraints); `rank_for(score: int, solved: int) -> Rank`; `next_rank(score: int, solved: int) -> Rank | None`.
- `streaks.py`: `@dataclass(frozen=True) DayStreak(current: int, longest: int, last_day: date | None)`; `record_solve_day(s: DayStreak, today: date) -> DayStreak`; `current_day_streak(s: DayStreak, today: date) -> int` (0 if `last_day` older than yesterday, for display); `@dataclass(frozen=True) AnswerStreak(current: int, longest: int)`; `record_attempt_end(s: AnswerStreak, status: str) -> AnswerStreak` (`solved` +1; `revealed`/`failed`/`timed_out`/`skipped` → 0; `abandoned` unchanged); `today_in(tz_name: str, now: datetime) -> date`.

- [ ] **Step 1: Write the failing tests.**
  - `test_points_table`: (solved,0,beginner,study)=150; (solved,1,..)=100; (solved,2)=75; (solved,3)=50; (revealed,0,beginner,study)=25; (solved,0,intermediate,study)=188; (solved,0,intermediate,incident)=281; (solved,0,advanced,incident)=338; (solved,0,beginner,incident)=225; failed/skipped/timed_out/abandoned → 0.
  - `test_score_delta`: (75, 225) → 150; (225, 75) → 0; (0, 25) → 25.
  - `test_counts_as`: solved→completed; revealed, failed, timed_out→failed; skipped→skipped; abandoned, open→None.
  - `test_better_status`: better_status("failed", "solved")="solved"; better_status("solved","revealed")="solved"; better_status("skipped","revealed")="revealed"; better_status(None,"skipped")="skipped".
  - `test_max_total_is_27000`: Σ over 40/40/20 of `max_points(d, "incident")` = 27,000.
  - `test_rank_needs_both`: (4,275, 38) → rank 4; (10,000, 3) → rank 1 (solved < 4); (400, 4) → rank 2; (8,250, 50) → rank 7; `next_rank(8250, 50) is None`; `next_rank(4275, 38).number == 5`.
  - `test_day_streak`: solve on D, D (same day) → current 1; D+1 → 2; D+3 → 1, longest 2; `current_day_streak` on D+5 for last_day D+3 → 0.
  - `test_today_in_timezone`: 2026-12-04T23:30Z in `UTC` → Dec 4; in `Asia/Kuala_Lumpur` → Dec 5.
  - `test_answer_streak`: solved, solved, revealed → (0, 2); abandoned leaves it unchanged.
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement.** `round_half_up` via `decimal.Decimal(...).quantize(Decimal("1"), ROUND_HALF_UP)`. Timezone via `zoneinfo`.
- [ ] **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `feat(linux-quiz): scoring, ranks and streaks`.

### Task 5: Content format, loader, sync and the first 11 questions

**Files:**
- Create: `app/content/categories.yaml`, `app/content/aliases.yaml`, `app/content/questions/<category>/<slug>.yaml` × 11 (one beginner question per category; the first is the spec's `memory-slow-website` example)
- Create: `app/linux_quiz/services/content_loader.py`
- Modify: `app/linux_quiz/cli.py` (`run_content_sync()` calls the loader), `app/linux_quiz/__init__.py` (ephemeral mode syncs content at startup)
- Test: `tests/test_content_loader.py`, `tests/test_content_files.py`

**Interfaces:**
- YAML question fields (spec §8.2): `slug, title, category, difficulty, severity, environment (map, ≤6), time_limit (optional int), incident, prompt, accepted (list of {exact: str} or {regex: str, display: str}), hints (exactly 3), explanation, follow_up (list)`. `categories.yaml`: list of `{slug, name, description}` in display order, the 11 slugs of spec §5.2. `aliases.yaml`: list of `{pattern, replacement, note}`.
- `@dataclass QuestionSpec(...)` mirroring the fields; `class ContentError(Exception)` (message names the file and field).
- `load_question_file(path: Path) -> QuestionSpec`; `load_all(root: Path) -> ContentSet` (`ContentSet(categories, questions, aliases)`; raises `ContentError` on duplicate slugs, unknown category, slug ≠ file stem); `sync(content: ContentSet) -> SyncReport(created: int, updated: int, deactivated: int)` (upsert by slug, skip rows whose `content_hash` = sha256 of the canonical JSON of the spec is unchanged, replace that question's accepted answers on update, deactivate questions not in content, render `incident`/`explanation` with `MarkdownIt("commonmark", {"html": False})`).
- `TARGET_BREAKDOWN: dict[str, dict[str, int]]` in `content_loader.py`: spec §13's table.

- [ ] **Step 1: Write the failing tests.**
  - `test_rejects_bad_files` (tmp dir fixtures): 2 hints → `ContentError` naming `hints`; regex `"("` → `ContentError` naming `accepted`; regex whose `display` it does not fullmatch → `ContentError`; two files with one slug → `ContentError`; `environment` with 7 keys → `ContentError`.
  - `test_sync_is_idempotent`: sync twice → second report (0, 0, 0); edit one hint → (0, 1, 0); remove a file → deactivated 1, its attempts untouched.
  - `test_markdown_html_disabled`: incident `"<script>x</script> **b**"` renders with the tag escaped and `<strong>b</strong>`.
  - `test_prepare_fails_before_db_on_bad_content`: with a broken file under a temp content root, `flask ltq prepare` exits non-zero and no table is created.
  - `test_content_files.py` (runs over the real `app/content`): every file loads; every `exact` answer and every regex `display` matches its own question through `answer_matcher.match` with the real aliases; slugs unique; `test_breakdown_not_exceeded`: per category/difficulty counts ≤ `TARGET_BREAKDOWN` (Task 12 tightens this to ==).
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement** the loader and sync; write the 11 questions following spec §13's quality bar (incident with symptoms + host/OS/what changed, "what do you run first/next" prompt, 3 hints from direction to near-answer, explanation of why and what to do with the output, follow-ups; modern distro commands, common older equivalents accepted). Validate the content files *before* opening the DB in `prepare`.
- [ ] **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `feat(linux-quiz): content loader and first questions`.

### Task 6: Guest identity, security headers and the app shell

**Files:**
- Create: `app/linux_quiz/services/identity.py`, `app/linux_quiz/repositories/user_repo.py`, `app/linux_quiz/security.py`
- Create: `app/linux_quiz/templates/base.html`, `templates/components/` (macros: `badge`, `metric_card`, `progress_bar`), `app/linux_quiz/static/css/theme.css`, `static/vendor/bootstrap/` (bootstrap.min.css, bootstrap.bundle.min.js, LICENSE), `static/fonts/` (Inter and JetBrains Mono woff2 + OFL.txt)
- Test: `tests/test_identity.py`, `tests/test_security_headers.py`

**Interfaces:**
- `identity.py`: `COOKIE_NAME = "ltq_id"`; `hash_token(token: str) -> str`; `@dataclass Visitor(token: str, user: User | None, issue_cookie: bool)`; `load_visitor() -> Visitor` (registered as `before_request`, stored on `flask.g.visitor`); `ensure_user() -> User` (creates the `users` row with `kind="synthetic"` if the request has header `X-LTQ-Synthetic: 1`, else `guest`, plus its `UserStats` row; limited to 20 creations/hour per client IP, raising `TooManyNewVisitors`); `after_request` sets/refreshes the cookie (new token, or `last_seen_at` older than 1 day), updates `last_seen_at` at most hourly.
- `security.py`: `client_ip() -> str` (`CF-Connecting-IP` only if `TRUST_CLOUDFLARE=true`, else `request.remote_addr`); `after_request` headers: `Content-Security-Policy: default-src 'self'; img-src 'self' data:; object-src 'none'; base-uri 'self'; frame-ancestors 'none'; form-action 'self'`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: same-origin`.
- `base.html`: the mockup's shell: sidebar (brand `$_`, nav Dashboard / Study Mode / Incident Mode / Question Bank / Progress with active state, mode multipliers card, guest footer with the disabled "Create account · coming soon" button), header bar with breadcrumb + streak + XP chips, bottom nav under 768px. Blocks: `title`, `breadcrumb`, `content`. No inline `<script>` or `style=` attributes that CSP would block (CSP has no `'unsafe-inline'`; all styling via classes in `theme.css`).

- [ ] **Step 1: Write the failing tests.**
  - `test_first_visit_sets_cookie_no_row`: `GET /healthz`-free page (`GET /` placeholder route returning the shell) → `Set-Cookie: ltq_id=…; HttpOnly; SameSite=Lax; Path=/; Max-Age=34560000`, no `Secure` by default; `User` count 0.
  - `test_secure_flag`: `COOKIE_SECURE=true` → cookie has `Secure`.
  - `test_ensure_user_creates_once`: two `ensure_user()` calls in two requests with the same cookie → one row; `token_hash` = sha256 of the cookie, raw token not stored anywhere in the row.
  - `test_tampered_cookie_is_new_visitor`: cookie `ltq_id=garbage` → 200, a new cookie value issued.
  - `test_synthetic_header`: with `X-LTQ-Synthetic: 1` the created user has `kind == "synthetic"`.
  - `test_new_visitor_limit`: 21st creation from one IP within an hour → `TooManyNewVisitors` (limiter enabled in this test only).
  - `test_csp_and_headers`: every HTML response carries the three headers; rendered `base.html` contains no `<script>` without `src` and no `style="`.
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement.** Vendoring needs downloads: **ask the owner first** (file names, source and size), then fetch Bootstrap 5.3 `dist` from its GitHub release and the two fonts from their official GitHub releases; record each file's SHA-256 and source URL in `static/vendor/SOURCES.md`.
- [ ] **Step 4: Run** → PASS; open `/` in the browser pane against `flask --app wsgi run` and compare with the mockup's dashboard shell (sidebar, header, colours, fonts).
- [ ] **Step 5: Commit** `feat(linux-quiz): guest identity, security headers and app shell`.

### Task 7: Play service and Study Mode

**Files:**
- Create: `app/linux_quiz/repositories/question_repo.py`, `repositories/progress_repo.py`, `app/linux_quiz/services/play.py`
- Create: `app/linux_quiz/blueprints/play/__init__.py`, `routes.py`, `templates/play/question.html`, `templates/play/_feedback.html`, `static/js/play.js`
- Test: `tests/test_play_service.py`, `tests/test_play_routes.py`

**Interfaces:**
- `play.py` (each function commits one transaction):
  - `start(user: User, question: Question, mode: str, now: datetime) -> Attempt` (closes the user's open attempts older than 24 h as `abandoned` first; returns the existing open attempt for (user, question, mode) or creates one; incident sets `deadline_at = now + incident_time_limit_s`)
  - `request_hint(attempt: Attempt) -> str` (study only, raises `HintsNotAllowed` in incident, `NoHintsLeft` after 3; increments `hints_used`)
  - `submit(attempt: Attempt, raw: str, now: datetime) -> SubmitResult` where `SubmitResult(correct: bool, attempt: Attempt, points_awarded: int, normalized: str)`. Empty answer (after `normalize`) → `EmptyAnswer`, nothing recorded. Records a `Submission`. Correct → `finish(attempt, "solved")`. Wrong → `wrong_submissions += 1`. On a closed attempt → returns the stored result, no new submission, no points.
  - `reveal(attempt) -> SubmitResult` (study only → `revealed`, 25 × difficulty); `skip(attempt)` (study only → `skipped` if `wrong_submissions == 0` else `failed`); `escalate(attempt)` (incident only → `failed`)
  - `finish(attempt, status, now)`: sets `points` via `scoring.attempt_points`, updates `QuestionProgress` (`best_points`, `best_status` via `better_status`, `first_completed_at` on first `solved`), sets `score_delta`, updates `UserStats` (`total_score += score_delta`; `completed/failed/skipped` recomputed from the user's `QuestionProgress` rows with `counts_as`; day streak on `solved` with `today_in(STREAK_TIMEZONE)`; answer streak via `record_attempt_end`).
- Routes (blueprint `play`): `GET /play/<slug>?mode=study|incident` (default study; calls `ensure_user()` and `start`; 404 for unknown/inactive slug); `POST /play/<slug>/hint|submit|reveal|skip` (+ `escalate` in Task 8), form field `answer`; JSON (`Accept: application/json`) returns `{"status", "correct", "points", "hint"?, "feedback_html"?}`, else 303 redirect back to the GET. Rate limits: submit 30/minute, hint 20/minute, keyed by user id. Over-long answer → 400.
- `question.html`: the mockup's Study screen: badges, title, incident card (severity, host facts), prompt, `root@<host>:~#` answer box, Submit / "Hint n of 3 (max X XP)" / "Show answer (25 XP)" / Skip, revealed hints, feedback block (title, +XP, explanation, also-accepted list from `display`, follow-up), side panel XP ladder for this question's difficulty and mode. The feedback block and hint texts render **only** from server state.
- `play.js`: Enter submits; fetch-based hint/submit replacing the feedback/hints regions with returned HTML; works without JS (plain form posts).

- [ ] **Step 1: Write the failing tests.**
  - Service: `test_solve_no_hints_beginner` → status solved, points 150, `UserStats.total_score` 150, completed 1, day streak 1, answer streak 1. `test_hints_reduce_points` (2 hints → 75). `test_wrong_then_skip_is_failed` (failed 1, answer streak 0). `test_skip_without_submissions_is_skipped`. `test_reveal_counts_as_failed_with_25`. `test_best_score_rule`: study 2 hints (75) then incident beginner (225) → `score_delta` 75 then 150, total 225; then a worse study solve → delta 0. `test_retry_failed_then_solve_moves_counts` (failed 1 → 0, completed 1). `test_double_submit_awards_once`. `test_empty_answer_not_recorded`. `test_abandoned_after_24h`.
  - Routes: `test_get_has_no_hints_or_answers` (HTML for a fresh attempt contains none of the question's hints, `display` values or explanation). `test_hint_flow` (3 hints returned in order, 4th → 409). `test_csrf_required` (POST without token → 400). `test_answer_too_long_400`. `test_unknown_slug_404`. `test_submit_json_and_form` (both paths award the same points).
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** → PASS; play `memory-slow-website` in the browser pane end to end.
- [ ] **Step 5: Commit** `feat(linux-quiz): play service and Study Mode`.

### Task 8: Incident Mode

**Files:**
- Modify: `app/linux_quiz/services/play.py`, `blueprints/play/routes.py`, `templates/play/question.html`
- Create: `app/linux_quiz/static/js/timer.js`
- Test: `tests/test_incident.py`

**Interfaces:**
- `play.expire_if_due(attempt: Attempt, now: datetime) -> bool` (open incident attempt past `deadline_at` → `finish(..., "timed_out")`); called at the start of every incident GET/POST.
- `POST /play/<slug>/escalate`. Hint and reveal and skip in incident → 403.
- Incident view: SEV badge header with countdown (`timer.js` reads `data-deadline` ISO timestamp and server `data-now`; display only), no hint or show-answer buttons, "Escalate (give up, 0 XP)", rules panel (time limit, hints disabled, multipliers, payout = `max_points(difficulty, "incident")`, 0 on timeout/escalate), host-facts panel from `environment`, "Simulated incident" note.

- [ ] **Step 1: Write the failing tests.** `test_incident_correct_pays_full` (intermediate → 281). `test_incident_hint_forbidden_403`. `test_submit_after_deadline_times_out` (correct answer 1 s after `deadline_at` → `timed_out`, 0 points, failed +1). `test_reload_after_deadline_shows_timeout`. `test_escalate_is_failed`. `test_incident_resumes_same_attempt` (second GET before deadline returns the same `deadline_at`). `test_time_limit_defaults` (600/900/1200 by difficulty, content `time_limit` overrides).
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** → PASS; play one incident in the browser pane and let one time out.
- [ ] **Step 5: Commit** `feat(linux-quiz): Incident Mode`.

### Task 9: Progress, recommendations, daily challenge and the pages

**Files:**
- Create: `app/linux_quiz/services/progress.py`, `services/recommendations.py`
- Create: blueprints `dashboard` (`GET /`), `bank` (`GET /questions`), `progress` (`GET /progress`) with templates matching the mockup screens
- Test: `tests/test_progress.py`, `tests/test_recommendations.py`, `tests/test_pages.py`

**Interfaces:**
- `progress.py`: `@dataclass CategoryPerf(slug, name, attempted: int, solved: int, failed: int, avg_hints: float, xp: int, mastery_pct: int, label: Literal["strong", "weak", ""])`; `category_performance(user: User | None) -> list[CategoryPerf]` (every category, in `categories.yaml` order); `mastery_pct` = round(100 × Σ min(best_points, max_points(d, "study")) / Σ max_points(d, "study")) over the category's attempted questions, 0 if none; label strong ≥ 70, weak < 50, only when attempted ≥ 3, else ""; `difficulty_performance(user) -> list[DifficultyPerf(difficulty, solved, total, attempted, pct)]` (pct = solved/attempted); `summary(user) -> Summary(total_score, completed, failed, skipped, day_streak, longest_day_streak, answer_streak, longest_answer_streak, no_hint_pct, rank: Rank, next_rank: Rank | None)`. A visitor with no user row gets zeros and rank 1. `synthetic` users are excluded from nothing user-facing (they see their own stats) but from any cross-user aggregate.
- `recommendations.py`: `recommend_next(user: User | None) -> Question | None` (the weakest category among those with unsolved active questions: lowest `mastery_pct`, ties by category order; within it the lowest difficulty, then a question never attempted, else one whose best status is failed; new visitor → first beginner question of the first category); `learning_path(user, n: int = 3) -> list[PathStep(category, remaining_by_difficulty, failed_to_retry)]` (the n weakest categories); `daily_challenge(day: date) -> Question` (`DailyChallenge` row for `day`, else pick `active_questions_sorted_by_slug[int(sha256(day.isoformat()).hexdigest(), 16) % count]`, insert-if-absent, read back).
- Pages per the mockup: dashboard (rank line, welcome, 4 metric cards: total score, day streak + best, completed / total active, no-hint %; recommended card with Study/Incident links showing `max_points` for each; rank progress with both bars; category bars; strong/needs-work lists; daily challenge (no bonus XP: the spec defines none, so the mockup's "+50 XP bonus" label is dropped); recent activity = last 3 finished attempts), bank (filter chips category/difficulty/status via query string `?category=&difficulty=&status=`, table status/title/category/difficulty/best XP/Study·Incident links), progress (6 metric tiles incl. answer streak, category table, difficulty bars, learning path). Statuses shown in the bank: New, Solved, Failed (best status revealed/failed/timed_out), Skipped.

- [ ] **Step 1: Write the failing tests.** `test_mastery_caps_incident_points`. `test_strong_weak_need_three_attempts`. `test_recommend_new_visitor` (first beginner of `logs`). `test_recommend_weakest_category`. `test_daily_challenge_stable` (two calls same day → same question; different day may differ; works with two app contexts). `test_pages_render_for_new_visitor` (`/`, `/questions`, `/progress` → 200, no user row created). `test_bank_filters` (`?category=memory&status=solved`). `test_dashboard_shows_rank_and_next` (user with 4,275 / 38 → "Senior Linux Engineer", next "DevOps Engineer").
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** → PASS; compare the three pages with the mockup in the browser pane, desktop and 390px wide.
- [ ] **Step 5: Commit** `feat(linux-quiz): progress, recommendations and pages`.

### Task 10: Kubernetes manifests and Docker Compose

**Files:**
- Create: `apps/linux-quiz/k8s/10-db-statefulset.yaml`, `20-db-service.yaml`, `30-app-deployment.yaml`, `40-app-service.yaml`, `50-ingress.yaml`
- Create: `apps/linux-quiz/docker-compose.yml`, `apps/linux-quiz/.env.example`
- Test: `tests/test_manifests.py`

**Interfaces:**
- Secret (created by the platform-side change, not here): name `linux-quiz-db`, key `password`. Referenced via `secretKeyRef` by Postgres (`POSTGRES_PASSWORD`) and the app (`DB_PASSWORD`).
- DB: StatefulSet `APP_NAME-db`, `serviceName: APP_NAME-db`, 1 replica, postgres:17 pinned by digest (record the digest from `docker pull postgres:17` at execution), `POSTGRES_USER=linuxquiz`, `POSTGRES_DB=linuxquiz`, `PGDATA=/var/lib/postgresql/data/pgdata`, `volumeClaimTemplates` `data` 5Gi RWO, securityContext per spec §10.1 (`runAsUser/runAsGroup/fsGroup 999`, `readOnlyRootFilesystem`, drop ALL, RuntimeDefault, `automountServiceAccountToken: false`), emptyDirs `/var/run/postgresql` and `/tmp`, `pg_isready -U linuxquiz` probes, requests 50m/128Mi, limits 500m/512Mi; comment explaining the 1-replica exception (one RWO volume on local-path).
- App: Deployment `APP_NAME`, 2 replicas, the spread block copied from `apps/template/k8s/10-deployment.yaml` (with `matchLabelKeys: [pod-template-hash]`), initContainer `prepare` (same image, `command: ["flask", "--app", "wsgi", "ltq", "prepare"]`), env `DB_PASSWORD` (secretKeyRef), `DATABASE_URL=postgresql+psycopg://linuxquiz:$(DB_PASSWORD)@APP_NAME-db:5432/linuxquiz`, `REQUIRE_DATABASE=true`, `LTQ_CONFIG=production`; probes `/readyz` and `/healthz`; requests 50m/128Mi, limits 500m/256Mi; non-root 10001, read-only root, `/tmp` emptyDir.
- Compose: services `db` (same postgres image, named volume `pgdata`, healthcheck `pg_isready`) and `app` (build `./app`, `depends_on: db: condition: service_healthy`, command runs `flask --app wsgi ltq prepare` then the entrypoint, ports `8080:8080`, env from `.env`). `.env.example` holds `POSTGRES_PASSWORD=change-me` and the derived `DATABASE_URL` — a placeholder, never a real value; `.env` is git-ignored (check `apps/.gitignore`).

- [ ] **Step 1: Write the failing tests** in `test_manifests.py` (PyYAML): every file parses; kinds ⊆ {StatefulSet, Service, Deployment, Ingress}; no `namespace:` keys, no `nodeSelector`/`nodeName`; app Deployment replicas == 2 and has the spread constraint with `DoNotSchedule`, `nodeTaintsPolicy: Honor`, `matchLabelKeys`; `image: APP_IMAGE` for app and initContainer; Ingress host `APP_INGRESS_HOST`; no literal password anywhere (no `value:` under a `*PASSWORD` env name); every container has `readOnlyRootFilesystem: true` and drops ALL.
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement** the manifests and Compose files.
- [ ] **Step 4: Run** unit tests → PASS. Then `cp apps/linux-quiz/.env.example apps/linux-quiz/.env && docker compose -f apps/linux-quiz/docker-compose.yml up -d --build`; play one question at http://localhost:8080; `docker compose … down && docker compose … up -d`; the score is still there (persistence check); `down` again.
- [ ] **Step 5: Commit** `feat(linux-quiz): Kubernetes manifests and Docker Compose`.

### Task 11: Integration test, README and changelog

**Files:**
- Modify: `apps/linux-quiz/tests/integration.sh`, `apps/linux-quiz/README.md`
- Modify: `README.md` (projects table: linux-quiz row, marked "deploys switched off for now"), `docs/changelog/changelog.md` (Unreleased → Added: purpose, behaviour, constraints)

**Interfaces:**
- `integration.sh BASE_URL [HOST_HEADER]` (bash + curl + a cookie jar in `mktemp`; every request sends `X-LTQ-Synthetic: 1`): `/healthz` 200 JSON; `/` 200 `text/html` and `Set-Cookie: ltq_id` with `HttpOnly`; `/questions` lists `memory-slow-website`; `POST /play/memory-slow-website/submit` without CSRF → 400; then a Study round-trip with the cookie and the CSRF token scraped from the page: GET the question → POST wrong answer `ls` → `"correct": false` → POST `free -h` → `"correct": true`, `"points": 150`; unknown path 404; prints `PASS`.

- [ ] **Step 1: Write the new checks** into `integration.sh`.
- [ ] **Step 2: Run** against the bare image (`docker run --read-only --cap-drop ALL`, as Task 1 Step 4) → PASS; and against Compose → PASS.
- [ ] **Step 3: Write** the README (what it is, mockup link, run with Compose, run tests, configuration table from spec §9, how it runs on Kubernetes incl. the Postgres 1-replica exception, `deploy.disabled` and the two prerequisites, content authoring guide: file format, quality bar, `flask --app wsgi ltq prepare`) and the changelog entry.
- [ ] **Step 4: Run** `bash apps/linux-quiz/tests/unit.sh` → PASS.
- [ ] **Step 5: Commit** `feat(linux-quiz): integration test, README and changelog`.

### Tasks 12–16: The remaining 89 questions, one batch per task

Each batch task: write the files, run `bash apps/linux-quiz/tests/unit.sh` (the content tests validate every file and that every accepted answer matches its own question), commit `content(linux-quiz): <batch>`, then **stop for the owner's review of that batch** before the next one. Counts per batch are what remains of spec §13's table after Task 5's one beginner question per category.

| Task | Categories | Beginner | Intermediate | Advanced | Files |
|---|---|---|---|---|---|
| 12 | Logs, Services (systemd) | 3 + 3 | 4 + 4 | 2 + 2 | 18 |
| 13 | Processes, CPU | 3 + 2 | 4 + 3 | 2 + 1 | 15 |
| 14 | Memory, Disk | 3 + 3 | 4 + 4 | 2 + 2 | 18 |
| 15 | Networking, Permissions | 3 + 3 | 4 + 4 | 2 + 2 | 18 |
| 16 | Package management, Docker, Kubernetes | 2 + 2 + 2 | 3 + 3 + 3 | 1 + 2 + 2 | 20 |

Task 16 also changes `test_breakdown_not_exceeded` to `test_breakdown_exact` (counts == `TARGET_BREAKDOWN`, total 100).

Each question also gets 3–6 near-miss answers added to `tests/near_misses.yaml` (`slug: [answers that must NOT match]`, e.g. `free` for a question about disk), checked by `test_content_files.py::test_near_misses_rejected`.

---

## After this plan (separate changes, each with its own approval)

1. `private-homelab` PR (platform approval): deployers may **create** Secrets in their namespace (template + admission policy in step).
2. `devops-projects` CI change (approval): `apps.yml` checks out `zulhardy-lab/private-homelab` instead of `homelab-V2`; `scripts/deploy.sh` creates the Secret `linux-quiz-db` (key `password`, random value) **only if absent**. How an app declares the Secrets it needs is designed in that change.
3. Remove `apps/linux-quiz/deploy.disabled`; watch the UAT deploy and smoke test; approve PRD.
