# Design: Linux Troubleshooting Academy (`apps/linux-quiz/`)

Date: 2026-12-04. Status: **approved** (2026-12-04). Size: project.
UI mockup (approved direction): <https://claude.ai/artifact/5VYdZFMYLszFC1wr9aJEoJ>

## 1. Intent

A public web app that teaches Linux troubleshooting through realistic production incidents: "LeetCode for
Linux", "TryHackMe for sysadmins". It teaches **method, not memorisation**: every question is an incident
("the site is slow, SSH still works: what do you run first?"), and the learner answers by **typing a command**.

Audience: Linux admins, cloud/DevOps engineers, SREs, students preparing for Linux interviews.

Why here: it is a showcase app in `devops-projects`, deployed to the homelab k3s cluster through the existing
pipeline (UAT, then PRD after approval), and later published (optionally through a Cloudflare Tunnel).

### Goals (v1)

- About 100 incident questions across 11 categories, 40 beginner / 40 intermediate / 20 advanced.
- Study Mode (hints, explanation, unlimited retries, ×1.0) and Incident Mode (no hints, timer, ×1.5).
- Typed answers validated generously: many accepted answers, case/whitespace-insensitive, regex, aliases.
- Hint-based scoring shown as XP; ranks; day and answer streaks; completed/failed/skipped counts.
- Analytics: per-category and per-difficulty performance, strong/weak areas, a recommended learning path.
- A daily challenge.
- No registration: an automatic guest account per browser, persisted in PostgreSQL, that can later become a
  registered account **without migrating data**.
- Progress survives app restarts, pod/container restarts, node reboots and host shutdown.

### Non-goals (v1; the schema leaves room for each)

- Simulated terminal / multi-step incident engine (the "Incident Mode B" from the UI doc): next release.
- Registration, login, cross-device sync, OAuth.
- Leaderboard, public profiles, achievements, skill tree, activity heatmap.
- Multiple-choice questions (ruled out: it turns diagnosis back into recognition).
- Executing anything the user types. Answers are only ever compared as text.

### Anti-goals (it fails even if it "works")

- Questions that are command trivia ("which command shows memory?") instead of incidents.
- Penalising a valid alternative command (e.g. `journalctl -u nginx` when the author thought of
  `systemctl status nginx`).
- A guest losing progress because a pod restarted or a deploy rolled out.
- Leaking answers or hints to the browser before the learner asks for them.

## 2. Constraints (from this repository and the platform repo)

**Platform: `zulhardy-lab/private-homelab`** (decided 2026-12-04). The app's code stays in `devops-projects`
(`apps/linux-quiz/`) and is built and deployed by this repo's `apps.yml`, into the cluster that
`private-homelab` manages (same machines and onboarding model as `homelab-V2`). Two prerequisites follow, both
outside this app's folder:

1. **Point the pipeline at `private-homelab`.** `apps.yml` checks out `onboard-app.sh` from
   `zulhardy-lab/homelab-V2`; it must use `private-homelab`. CI change: needs approval here. The OpenBao roles
   already match (`projects-uat` / `projects-prd`, environments `uat` / `prd`, in `private-homelab`'s
   `scripts/bootstrap-automation.sh`); only that repo's `AGENTS.md` still says `projects-dev` (stale).
2. **Allow deployers to create Secrets** (§10.1, option A chosen): a `private-homelab` PR with platform approval.

Both only block deploying; the app is built and tested without them.


| Constraint | Effect on the design |
|---|---|
| Deployed to **k3s** by `apps.yml`, namespaces `linux-quiz-uat` / `linux-quiz-prd` (decided 2026-12-04) | Kubernetes manifests in `k8s/`; Docker Compose only for local development |
| Deploy accounts may create only Deployment, StatefulSet, Service, ConfigMap, PVC, Ingress, HPA, Job | Postgres runs as a StatefulSet; no CronJob, NetworkPolicy, Role |
| Deploy accounts **cannot create Secrets** today (`ansible/files/k8s/app-platform.yaml` in the platform repo) | The Postgres password needs a decision (§10, open) |
| App Deployments: ≥2 replicas, `topologySpreadConstraints` on hostname, `DoNotSchedule`, `nodeTaintsPolicy: Honor`, `matchLabelKeys: [pod-template-hash]` | The Flask app is stateless; anything shared between pods lives in Postgres |
| Storage is k3s `local-path` | The Postgres volume lives on one worker; Postgres is 1 replica and is down while that worker is (documented exception, like `profile-page`) |
| `scripts/integration-test.sh` runs the image **alone** (`docker run --read-only --cap-drop ALL`, no env, no database) | The image must start and serve pages with no `DATABASE_URL` (§8.3) |
| `deploy.sh` replaces `APP_IMAGE`, `APP_INGRESS_HOST`, `APP_ENV`, `APP_NAME` **anywhere** in manifests with `sed` | No env var or text in `k8s/` may contain those strings by accident (e.g. not `FLASK_APP_ENV`) |
| The pipeline never deletes objects; Job specs are immutable | Migrations run in an initContainer, not a Job |
| Pinned base images by digest; Trivy scans; non-root; read-only root filesystem | Same Python base image digest as `profile-page`; Postgres image pinned by digest |
| Tech stack (from the brief) | Flask, SQLAlchemy, PostgreSQL, Alembic, Bootstrap 5, Docker, Docker Compose |

## 3. Approaches considered

**Deployment target.**
- *k3s through this repo's pipeline* (**chosen**): automatic UAT → PRD, same as every other app, pods spread
  across two workers. Cost: no Secrets, Postgres pinned to one node.
- *Docker Compose on a separate VM* (the brief's original target): simpler to grasp, but needs a deploy path
  this repo does not have and skips UAT/PRD. Kept only for local development.

**Incident Mode in v1.**
- *A: timed, no hints, ×1.5, same question format* (**chosen**): ships fastest; the question engine and progress
  tracking get solid first.
- *B: simulated terminal with scripted command output, evidence, root cause and remediation*: the most
  compelling feature, but each incident needs output for every command a learner might try, so v1 would ship
  ~10–15 incidents. Next release; the schema leaves room (§5.4).

**Styling.** Bootstrap 5 themed with CSS variables (**chosen**, from the brief) over TailwindCSS (from the UI
doc), which would add a Node build step to the image.

**Answer format.** Typed commands (**chosen**) over multiple choice.

## 4. Architecture

```
 Browser ──HTTPS (Cloudflare Tunnel, optional)──▶ Traefik Ingress (k3s)
                                                      │
                                       Service linux-quiz:80
                                          ┌───────────┴───────────┐
                                   pod (k8s01)              pod (k8s02)     Deployment, 2 replicas
                                   gunicorn + Flask         gunicorn + Flask   initContainer: migrate + seed
                                          └───────────┬───────────┘
                                       Service linux-quiz-db:5432
                                                      │
                                   StatefulSet linux-quiz-db (1 replica)
                                   postgres:17, PVC 5Gi (local-path)
```

- One container image (`ghcr.io/zulhardy-lab/linux-quiz`) holds the app, the question content and the
  migrations. The same image runs as the web server and as the initContainer (`flask db upgrade` then
  `flask content sync`).
- Server-rendered pages (Jinja2 + Bootstrap 5). A little vanilla JS for the Incident timer display, Enter to
  submit, and fetch-based hint/submit without a page reload (forms still work without JS).
- All state is in Postgres: users, attempts, scores, the app's session-signing key (§6.3). Pods are
  interchangeable; a request can land on either.

### 4.1 Request flow: answering a question

1. `GET /play/<slug>?mode=study` → identity middleware resolves the guest (§6) → `PlayService.start()` finds or
   creates the open attempt for (user, question, mode) → page renders the incident **without** hints or
   answers.
2. `POST /play/<slug>/hint` → server increments `hints_used` (study only; incident returns 403) and returns that
   one hint.
3. `POST /play/<slug>/submit` → `AnswerMatcher.match()` (pure function) → on success `ScoringService` computes
   points, the attempt is closed, `user_stats` updated **in the same transaction** → response includes the
   explanation, all accepted answers and follow-up learning.
4. Incident Mode: the server stores `started_at` and `deadline_at`; a submit after the deadline closes the
   attempt as `timed_out`. The countdown in the browser is display only.

## 5. Data model (PostgreSQL)

Types use SQLAlchemy's portable types (`Uuid`, `JSON`, `String`, `Enum` as `VARCHAR` + CHECK) so the same models
run on SQLite in unit tests and in the no-database image mode (§8.3). Emails, when they exist, are stored
lower-cased so no `citext` is needed.

### 5.1 Identity

**`users`**: one row per person, guest or registered. Registration later is an `UPDATE` of this row, so every
attempt and score stays attached: no data migration.

| Column | Type | Notes |
|---|---|---|
| `id` | uuid PK | random, never shown in full, never put in the cookie |
| `token_hash` | char(64) unique, not null | SHA-256 of the cookie token (§6.1) |
| `kind` | `guest` \| `registered` \| `synthetic` | v1 creates `guest`; `synthetic` = smoke-test users (§11), left out of every aggregate and future leaderboard |
| `display_name` | varchar(60) null | |
| `email` | varchar(254) unique null | lower-cased; null for guests |
| `password_hash` | varchar(255) null | future; argon2 |
| `created_at`, `last_seen_at`, `registered_at` | timestamptz | `last_seen_at` updated at most once per hour |

Future (not in v1): `user_identities` (provider, subject) for OAuth; `merged_into_user_id` if a guest signs in
to an existing account on a second device.

### 5.2 Content

**`categories`**: `id`, `slug` (`logs`, `services`, `processes`, `cpu`, `memory`, `disk`, `networking`,
`permissions`, `packages`, `docker`, `kubernetes`), `name`, `sort_order`, `description`.

**`questions`**

| Column | Type | Notes |
|---|---|---|
| `id` | int PK | |
| `slug` | varchar unique | stable ID from the content file, e.g. `memory-slow-website` |
| `title`, `incident_md`, `prompt` | text | incident body is Markdown (rendered at sync time, HTML disabled) |
| `category_id` | FK | |
| `difficulty` | `beginner` \| `intermediate` \| `advanced` | |
| `hint_1`, `hint_2`, `hint_3` | text not null | exactly three |
| `explanation_md`, `follow_up` | text, JSON list | |
| `severity` | `SEV-1`..`SEV-4` | Incident Mode header |
| `environment` | JSON object | host facts, ≤6 keys |
| `incident_time_limit_s` | int | from `time_limit`, else by difficulty (600 / 900 / 1200) |
| `content_hash` | char(64) | to skip unchanged rows on sync |
| `is_active` | bool | a question removed from the content files is deactivated, never deleted (attempts reference it) |
| `created_at`, `updated_at` | timestamptz | |

**`accepted_answers`**: `id`, `question_id`, `kind` (`exact` \| `regex`), `value`, `display` (shown after
completion; regexes need a human-readable example), `sort_order`.

**`command_aliases`** (global, from `content/aliases.yaml`): `pattern` (regex), `replacement`, `note`. E.g.
`^service (\S+) (status|start|stop|restart)$` → `systemctl \2 \1`; `^ip a$` → `ip addr`.

**`daily_challenges`**: `day` date PK, `question_id`. Picked deterministically on first request of the day
(hash of the date over active questions), inserted with `ON CONFLICT DO NOTHING` so two pods agree.

### 5.3 Progress

**`attempts`**: one run of one question by one user in one mode.

| Column | Type | Notes |
|---|---|---|
| `id` | bigint PK | |
| `user_id`, `question_id` | FK | indexed together |
| `mode` | `study` \| `incident` | |
| `status` | `open` \| `solved` \| `revealed` \| `failed` \| `skipped` \| `timed_out` \| `abandoned` | |
| `hints_used` | smallint 0–3 | |
| `wrong_submissions` | smallint | |
| `started_at`, `deadline_at`, `finished_at` | timestamptz | `deadline_at` only in incident |
| `points` | int | points this attempt earned (§7) |
| `score_delta` | int | how much it raised the user's total (best-score rule, §7) |

At most one `open` attempt per (user, question, mode): partial unique index.

**`submissions`**: `id`, `attempt_id`, `raw` (varchar 200), `normalized`, `is_correct`,
`matched_answer_id` null, `created_at`. Kept so the author can find valid answers that were wrongly rejected
(an admin report is future work; v1 can query it by hand).

**`question_progress`**: one row per (user, question): `best_points`, `best_status`, `first_completed_at`,
`last_attempted_at`. Makes the bank's status column, the best-score rule and analytics cheap.

**`user_stats`**: one row per user, updated in the submit transaction: `total_score`, `completed`, `failed`,
`skipped`, `day_streak`, `longest_day_streak`, `last_active_day`, `answer_streak`, `longest_answer_streak`.

Category and difficulty performance are computed from `question_progress` joined to `questions` (≤100 rows per
user; no extra table needed).

### 5.4 Room for later (not built in v1)

- Incident simulator: `scenarios`, `scenario_commands` (command pattern → scripted output, evidence key),
  `scenario_steps`; an `attempts.scenario_state` JSON column.
- Achievements: `achievements`, `user_achievements`.
- Leaderboard: a view over `user_stats` for registered users only.

### 5.5 App settings

**`app_settings`**: `key` PK, `value`. Holds `secret_key` (§6.3). Inserted with `ON CONFLICT DO NOTHING` on first
start so every pod ends up with the same value.

## 6. Identity and security

### 6.1 Guest accounts

- First visit without a valid cookie: the server generates a 32-byte random **token** and sets cookie `ltq_id`
  (HttpOnly, SameSite=Lax, Path=/, Max-Age 400 days, `Secure` when `COOKIE_SECURE=true`). The `users` row is
  inserted on the visitor's **first write** (start of a question), not on the first page view, so crawlers and
  one-page visitors do not fill the table. To the user this is the same as "account created on arrival".
- Each request: SHA-256 the cookie token, look up `users.token_hash`. Only the hash is stored, so a database
  leak does not hand out usable cookies.
- The cookie is refreshed (Max-Age reset) at most once a day.
- A tampered or unknown token is treated as a new visitor (new token issued). No error.
- Upgrade path: registration sets `kind`, `email`, `password_hash`, `registered_at` on the same row and rotates
  the token.

### 6.2 Protections

- CSRF: Flask-WTF `CSRFProtect` on every POST (also the fetch calls, via header).
- Rate limits (Flask-Limiter, in memory per pod; good enough at this scale): submit 30/min per user, hint
  20/min, new identities 20/hour per IP.
- Input: answers capped at 200 characters, stripped of control characters; never executed, never used in a
  shell or SQL string; regexes only come from our content files.
- Content Security Policy: `default-src 'self'`, no inline scripts; Bootstrap and fonts (Inter, JetBrains
  Mono, both OFL) are **vendored** into `static/`, not loaded from a CDN.
- Hints and answers are never in the HTML before they are requested/earned.
- `ProxyFix` for one proxy hop (Traefik), so `request.scheme` is right behind the tunnel.
- Client IP for rate limits: `request.remote_addr` after ProxyFix in v1 (home network only). When the Cloudflare
  Tunnel goes live, `TRUST_CLOUDFLARE=true` makes the app use `CF-Connecting-IP`; that setting is part of the
  "go public" follow-up, not v1.
- The "new identities 20/hour per IP" limit applies to creating the `users` row (first question start), not to
  page views. Over the limit, the learner can still browse but gets a "try again shortly" message on start.

### 6.3 Session secret without Secrets

Flask needs a `SECRET_KEY` (CSRF tokens) that is the **same on both pods**. The app reads `SECRET_KEY` from the
environment if set; otherwise from `app_settings.secret_key`, generating it on first start. The database is the
only shared store, and it is already protected by its password. (The guest cookie itself is an opaque token
looked up in the database, so it needs no signing key.)

## 7. Scoring, ranks, streaks

### 7.1 Points for one attempt

| Outcome | Base |
|---|---|
| Correct, no hints | 150 |
| Correct after hint 1 / 2 / 3 | 100 / 75 / 50 |
| Answer shown | 25 |
| Skipped, failed, timed out, escalated | 0 |

`points = round_half_up(base × difficulty × mode)`; difficulty beginner ×1.0, intermediate ×1.25,
advanced ×1.5; mode study ×1.0, incident ×1.5. Incident Mode has no hints, so it pays the no-hint value or 0
(e.g. intermediate incident 281, advanced incident 338).

Study Mode: wrong submissions cost nothing; the attempt stays open. Incident Mode: wrong submissions cost
time only.

### 7.2 Best-score rule (anti-farming)

A user's score for a question is the **best** points earned on it in any mode. `total_score` is the sum of
those. Replaying a question only raises the total by the improvement (`score_delta`), e.g. solving in Study
with 2 hints (75) then in Incident (225 for a beginner) adds 75 then 150. Maximum possible total: 27,000.

**Accepted gap (decided 2026-12-04):** every finished attempt shows the accepted answers, so a learner can show
the answer in Study (25) and then type it in Incident Mode for the full Incident value. This is accepted for v1:
points are motivation, and there is no leaderboard. Revisit before any leaderboard ships.

### 7.3 Ending an attempt: the controls and the status each gives

| Mode | Control | Ends as | Points |
|---|---|---|---|
| Study | Submit, correct | `solved` | by hints used |
| Study | Submit, wrong | stays `open` | none, no penalty |
| Study | Show answer | `revealed` (whether or not there were wrong submissions) | 25 |
| Study | Skip, with no submissions | `skipped` | 0 |
| Study | Skip, after ≥1 wrong submission | `failed` | 0 |
| Incident | Submit, correct before the deadline | `solved` | no-hint value |
| Incident | Submit, wrong | stays `open` (costs time) | none |
| Incident | Escalate | `failed` | 0 |
| Incident | Deadline passes (checked on next request) | `timed_out` | 0 |
| Either | Open for more than 24 h | `abandoned` (closed on the next visit) | 0, not counted |

"Leaving the page" is not an action the server sees: the attempt stays open and is resumed when the learner
returns (until it is abandoned). There is no separate "give up" button.

### 7.4 Status of a question (for completed / failed / skipped)

| Final attempt status | Counts as |
|---|---|
| `solved` | completed |
| `revealed`, `failed`, `timed_out` | failed (`revealed` still earns its 25 XP; decided 2026-12-04) |
| `skipped` | skipped |
| `abandoned` (an `open` attempt older than 24 h, closed on next visit) | not counted |

`question_progress.best_status` uses the order solved > revealed > failed > skipped (`revealed` is kept as its
own status for analytics, but counts as failed). The counters in
`user_stats` count questions by their best status, so retrying a failed question and solving it moves it
from failed to completed.

### 7.5 Ranks

A rank needs **both** the score and the number of questions solved. Thresholds live in code (`ranks.py`),
tuned after content exists. Pace decided 2026-12-04: "faster", about half of the first proposal, so early ranks
come within the first session or two.

| # | Rank | Score | Solved |
|---|---|---|---|
| 1 | Help Desk Intern | 0 | 0 |
| 2 | Junior Sysadmin | 400 | 4 |
| 3 | Linux Administrator | 1,250 | 10 |
| 4 | Senior Linux Engineer | 3,000 | 25 |
| 5 | DevOps Engineer | 4,750 | 35 |
| 6 | Site Reliability Engineer | 6,500 | 45 |
| 7 | Principal Infrastructure Engineer | 8,250 | 50 |

### 7.6 Streaks

Two streaks, both shown (decided 2026-12-04):

- **Day streak:** consecutive calendar days with at least one solved question. Days are in `STREAK_TIMEZONE`
  (default `UTC`; a per-user timezone comes with registration). Resets when a day is missed. The mockup's
  "6-day streak" is this.
- **Answer streak:** consecutive attempts that ended `solved`, in any mode. An attempt ending `revealed`,
  `failed`, `timed_out` or `skipped` resets it to 0; `abandoned` attempts and wrong submissions inside an attempt
  that is later solved do not.

Each has a longest-ever record (`longest_day_streak`, `longest_answer_streak`).

## 8. Answer validation

### 8.1 Pipeline (pure function, unit-tested heavily)

1. Trim; collapse runs of whitespace to one space; lower-case (the brief asks to ignore capitalisation;
   question authors must not rely on case-sensitive flags).
2. Strip a leading prompt (`$ `, `# `) and a leading `sudo ` (repeatable), and trailing `;`.
3. Apply the global aliases from `command_aliases`, in order, once each.
4. Match against the question's `exact` answers (after the same normalisation of the stored value), then its
   `regex` answers with `re.fullmatch`.
5. Return the matched answer (or none). The normalised text is stored in `submissions`.

Equivalent commands are listed per question (`free -h`, `free -m`, `vmstat 1`…); aliases handle syntax that is
equivalent everywhere (`service x status` ≡ `systemctl status x`). Pipes and `&&` are allowed as typed; authors
add them to accepted answers where they make sense.

### 8.2 Content files

Questions live in the repo as YAML, one file each: `app/content/questions/<category>/<slug>.yaml`.

```yaml
slug: memory-slow-website
title: The website is extremely slow
category: memory
difficulty: beginner
severity: SEV-3                  # shown in Incident Mode's header: SEV-1..SEV-4
environment:                     # shown as "host facts"; free-form key/value, at most 6 entries
  host: web-01
  os: Ubuntu 24.04
  last change: none in 48 h
time_limit: 600                  # optional, seconds; default 600 beginner, 900 intermediate, 1200 advanced
incident: |
  Users report long page load times ... SSH access still works.
prompt: What command would you run first to find out whether memory pressure is causing this?
accepted:
  - exact: free -h
  - exact: free -m
  - exact: cat /proc/meminfo
  - regex: '^vmstat( \d+){0,2}$'
    display: vmstat 1
  - regex: '^h?top$'
    display: top
hints:
  - Start with the big picture: how much RAM is left, and is swap being used?
  - There is a classic one-word command that summarises memory and swap.
  - Run free with a flag that prints human-readable sizes.
explanation: |
  `free -h` shows ...
follow_up:
  - Why "available" matters more than "free"
  - Reading vmstat output
```

`flask content sync` loads every file, validates it, and upserts by `slug` (deactivating missing ones). It runs
in the initContainer after migrations, so content ships with the image and every deploy.

**Content tests** (unit tests, run in CI) for every file: required fields present, exactly 3 hints, ≥1 accepted
answer, every regex compiles and has a `display` that it matches, slugs unique, the category exists, and the
whole set meets the target breakdown.

### 8.3 Running without a database (CI integration test)

If `DATABASE_URL` is unset, the app uses an in-memory SQLite database (one shared connection), creates the
schema from the models, syncs the content, and logs a warning on every start. This is what
`scripts/integration-test.sh` exercises. In Kubernetes and Compose, `DATABASE_URL` is always set, and
`REQUIRE_DATABASE=true` makes the app refuse to start without it, so production can never fall back silently.

Alternative not taken: teaching `integration-test.sh` to start a Postgres sidecar (a CI change needing
approval, and other apps don't need it).

## 9. Application structure

```
apps/linux-quiz/
  README.md
  docker-compose.yml          local development: app + postgres + named volume
  .env.example
  app/
    Dockerfile                same pinned python:3.13-slim digest as profile-page; USER 10001; EXPOSE 8080
    entrypoint.sh             gunicorn --workers 2 --threads 4 (stateless, so >1 worker is fine)
    requirements.txt          pinned: Flask, Flask-SQLAlchemy, Flask-Migrate, Flask-WTF, Flask-Limiter,
                              psycopg[binary], gunicorn, PyYAML, markdown-it-py
    wsgi.py
    migrations/               Alembic (Flask-Migrate)
    content/
      aliases.yaml
      questions/<category>/<slug>.yaml   (100 files)
    linux_quiz/
      __init__.py             create_app(config_name)
      config.py               BaseConfig, DevelopmentConfig, TestingConfig, ProductionConfig (from env)
      extensions.py           db, migrate, csrf, limiter
      models/                 user.py, content.py, progress.py, settings.py
      repositories/           user_repo.py, question_repo.py, progress_repo.py
      services/
        identity.py           guest cookie, lookup, lazy creation
        answer_matcher.py     §8.1, pure
        scoring.py            §7, pure
        play.py               start / hint / submit / skip, transactions
        progress.py           stats, category & difficulty performance, strong/weak
        recommendations.py    next question, learning path, daily challenge
        ranks.py
        content_loader.py     YAML → validated objects → upsert
      blueprints/
        dashboard/            GET /
        play/                 /play/<slug> (study|incident), hint, submit, skip
        bank/                 GET /questions (filters: category, difficulty, status)
        progress/             GET /progress
        health/               /healthz (process up), /readyz (DB reachable)
      cli.py                  flask content sync, flask content check
      templates/              base.html (sidebar shell), per-blueprint templates, components/ (macros)
      static/
        css/theme.css         Bootstrap 5 CSS-variable overrides: the UI doc's tokens
        js/play.js, js/timer.js
        vendor/bootstrap/, fonts/
  k8s/
    10-db-statefulset.yaml    postgres, volumeClaimTemplates 5Gi, 1 replica
    20-db-service.yaml        linux-quiz-db:5432 (ClusterIP)
    30-app-deployment.yaml    2 replicas, spread, initContainer migrate + sync
    40-app-service.yaml
    50-ingress.yaml           host APP_INGRESS_HOST
  tests/
    unit.sh                   venv + pytest (like profile-page)
    test_answer_matcher.py, test_scoring.py, test_ranks.py, test_streaks.py,
    test_content.py, test_identity.py, test_routes.py, test_migrations.py
    integration.sh            against a running container (§11)
```

Layering rule: blueprints call services; services own transactions and call repositories; repositories hold
queries; `answer_matcher`, `scoring`, `ranks` are pure and have no database access.

**Configuration (environment variables).**

| Variable | Default | Meaning |
|---|---|---|
| `DATABASE_URL` | unset → in-memory SQLite (§8.3) | `postgresql+psycopg://…` |
| `REQUIRE_DATABASE` | `false` | `true` in k8s/Compose: refuse to start without `DATABASE_URL` |
| `SECRET_KEY` | unset → from `app_settings` (§6.3) | |
| `COOKIE_SECURE` | `false` | `true` once served over HTTPS (Cloudflare Tunnel) |
| `STREAK_TIMEZONE` | `UTC` | |
| `LOG_LEVEL` | `INFO` | JSON-ish single-line logs to stdout; never logs cookie tokens or raw answers at INFO |

## 10. Kubernetes and Docker

### 10.1 Postgres

- StatefulSet `linux-quiz-db`, 1 replica, `postgres:17` pinned by digest, `volumeClaimTemplates` 5Gi
  (`local-path`), `PGDATA=/var/lib/postgresql/data/pgdata`.
- Security: `runAsNonRoot`, `runAsUser/fsGroup: 999`, `readOnlyRootFilesystem: true` with `emptyDir` for
  `/var/run/postgresql` and `/tmp`, all capabilities dropped, seccomp RuntimeDefault, no service-account token.
- Probes: `pg_isready`. Requests 50m/128Mi, limits 500m/512Mi.
- Exception to the 2-replica rule (one RWO volume), stated in the manifest comment and README, as
  `profile-page` does.
- Persistence: survives pod restarts, deploys and node reboots; the data is lost only if the PVC or
  namespace is deleted (a manual step) or the node's disk dies.
- Backups: out of scope for v1 (no CronJob allowed). Recorded as a follow-up; an option is a homelab-level
  backup of the local-path directory.

**Decided 2026-12-04: option A.** Deploy accounts cannot create Secrets today.
- **A (chosen):** a `private-homelab` PR (platform approval) lets deployers *create* (not read) Secrets in their
  own namespace, and `scripts/deploy.sh` here (CI change approval) creates `linux-quiz-db` with a random
  password **only if it does not exist**. Postgres and the app read it with `secretKeyRef`.
- **B:** a fixed password in the manifest. The repo is public, and `scripts/security-scan.sh repo` (Trivy) would
  most likely fail CI on it unless a `.trivyignore` entry accepts it.
- Under every option, any pod in the cluster can reach `linux-quiz-db:5432` (NetworkPolicy is not allowed), so
  the password is the only barrier.
- C (rejected): Postgres inside the app pod; breaks the 2-replica rule.

The manifests are written for A; the build order (§12) puts the app code first, so the platform PR blocks only
the first deploy.

### 10.2 App

- Deployment `linux-quiz`, 2 replicas, RollingUpdate, spread constraints exactly as `apps/template`.
- initContainer `migrate` (same image): `flask db upgrade && flask content sync`. Two pods may run it at once:
  both commands take a Postgres advisory lock first, so the second waits and then finds nothing to do.
- Container: port 8080, `/readyz` readiness, `/healthz` liveness, requests 50m/128Mi, limits 500m/256Mi,
  non-root 10001, read-only root filesystem, `/tmp` emptyDir.
- Env: `DATABASE_URL` assembled from `DB_PASSWORD` (`$(DB_PASSWORD)` substitution), `REQUIRE_DATABASE=true`.

### 10.3 Local development

`docker compose up` starts `db` (postgres, named volume `pgdata`) and `app` (built from `app/Dockerfile`,
`DATABASE_URL` from `.env`), on <http://localhost:8080>. Data persists across `docker compose down/up` until
the volume is removed.

### 10.4 Public access (later)

Cloudflare Tunnel (in `private-homelab`, not here) points a public hostname at Traefik for the PRD ingress host;
then set `COOKIE_SECURE=true`. The PRD ingress host stays the pipeline's (`APP_INGRESS_HOST`); a second host
rule for the public name may be added then.

## 11. Testing

- **Unit (pytest, SQLite)**: answer matching (every content file's accepted answers match themselves; a corpus
  of near-misses must not), scoring table, best-score rule, rank thresholds, streak edges (midnight, missed
  day, same day twice), status transitions, identity (new cookie, tampered cookie, lazy creation), routes
  (hint/answer never in HTML before earned, CSRF enforced, incident deadline enforced server-side, Incident hint
  → 403), migrations (`upgrade head` then models and migrations agree).
- **Postgres tests**: the same suite runs against Postgres when `TEST_DATABASE_URL` is set (docker compose);
  not required in CI.
- **Integration (`tests/integration.sh BASE_URL [HOST]`)**: `/healthz` 200; `/` 200 HTML and sets `ltq_id`
  with HttpOnly; `/questions` lists questions; POST without CSRF → 400; a full Study round-trip using the
  cookie and CSRF token (start → wrong answer → correct answer → points); unknown path 404. Runs against the
  bare image in CI and as the smoke test after deploy. The script sends `X-LTQ-Synthetic: 1`, which makes the
  new user `kind = synthetic` so PRD stats stay clean. The header is not a secret: anyone sending it only
  excludes themselves from stats.

## 12. Build order (for the implementation plan)

1. Skeleton: app factory, config, models, Alembic, health endpoints, Dockerfile, Compose, CI passing.
2. Identity (guest cookie) and the theme/shell (sidebar, header) from the mockup.
3. Answer matcher + scoring + ranks + streaks (pure, test-first).
4. Content loader, content tests, and the first 10 questions (one per category plus one) to exercise it.
5. Play: Study Mode, then Incident Mode.
6. Dashboard, question bank, progress/analytics, recommendations, daily challenge.
7. Kubernetes manifests; `deploy.disabled` until both platform prerequisites (§2) land.
8. The remaining 90 questions, in batches by category, each batch reviewed by the owner.
9. Changelog entries, README, remove `deploy.disabled`.

## 13. Content plan (100 questions)

| Category | Beginner | Intermediate | Advanced | Total |
|---|---|---|---|---|
| Logs | 4 | 4 | 2 | 10 |
| Services (systemd) | 4 | 4 | 2 | 10 |
| Processes | 4 | 4 | 2 | 10 |
| CPU | 3 | 3 | 1 | 7 |
| Memory | 4 | 4 | 2 | 10 |
| Disk | 4 | 4 | 2 | 10 |
| Networking | 4 | 4 | 2 | 10 |
| Permissions | 4 | 4 | 2 | 10 |
| Package management | 3 | 3 | 1 | 7 |
| Docker | 3 | 3 | 2 | 8 |
| Kubernetes | 3 | 3 | 2 | 8 |
| **Total** | **40** | **40** | **20** | **100** |

Every question: an incident with symptoms and context (host, OS, what changed), a "what do you run first /
next" prompt, 3 hints that go from direction to near-answer, an explanation that says why it works and what to
do with the output, and follow-up topics. Commands assume a modern distro (Ubuntu 24.04 / RHEL 9, systemd,
`ip` not `ifconfig`); older equivalents are accepted where common.

## 14. UI

The mockup is the reference: graphite dark theme (`#0B0F14` background, `#141B23` cards, `#293341` borders,
`#43D9A3` green accent, `#60A5FA` info, `#F5B942` warning/hints, `#F16B72` danger/incident, `#A78BFA` daily
challenge), Inter for UI and JetBrains Mono for commands and numbers, 248px sidebar collapsing to a top bar plus
bottom navigation under 768px, 10px card radius, borders instead of shadows.

```
┌──────────┬──────────────────────────────────────────────────────────┐
│ $_ LTA   │ Learning / Dashboard                 6-day streak 4,275 XP│
│          ├──────────────────────────────────────────────────────────┤
│ Dashboard│ RANK 3 · LINUX ADMINISTRATOR       [Continue →]           │
│ Study    │ Welcome back. What's broken today?                        │
│ Incident │ [Score] [Streak] [Completed 38/100] [No-hint solves 61%]  │
│ Bank     │ [Recommended: weakest area   ] [Rank progress: XP + count]│
│ Progress │ [Category performance bars   ] [Strong ✓ | Needs work ✗]  │
│          │                                [Daily challenge]          │
│ Guest    │                                [Recent activity]          │
└──────────┴──────────────────────────────────────────────────────────┘
Question:  badges · title · incident card · "root@host:~# [answer]" · Submit / Hint n of 3 / Show answer
           · revealed hints · feedback (XP, explanation, also-accepted, follow-up) | side: XP ladder
Incident:  SEV header + countdown · same card · no hint button · Escalate (0 XP) | side: rules, host facts
```

Pages: Dashboard `/`, Study/Incident `/play/<slug>?mode=`, Question bank `/questions`, Progress `/progress`.
Accessibility: real buttons/labels, visible focus rings, colour never the only signal (✓/✗ text and labels with
every colour), 4.5:1 text contrast.

## 15. Calls made by the designer (check these)

- Guest row created on first question start, not first page view (§6.1).
- Cookie holds a random token; only its hash is stored (§6.1).
- Shared `SECRET_KEY` stored in Postgres (§6.3).
- Best-score-per-question rule instead of summing every attempt (§7.2).
- The end-of-attempt controls and statuses (§7.3, §7.4). (Owner decided: a shown answer counts as failed.)
- Severity, host facts and time limit as content fields (§8.2).
- Client IP and identity rate limit behaviour; Cloudflare IP trust deferred to going public (§6.2).
- Smoke-test users marked `synthetic` (§5.1, §11).
- Difficulty/mode multipliers (§7.1). (Owner decided rank pace: faster, §7.5.)
- Day streaks in UTC (§7.6). (Owner decided: both day and answer streaks.)
- Leading `sudo` and prompts ignored; answers lower-cased (§8.1).
- In-memory SQLite fallback for the CI integration test, guarded by `REQUIRE_DATABASE` (§8.3).
- Migrations in an initContainer with an advisory lock (§10.2).
- No backups in v1 (§10.1). (Owner confirmed 2026-12-04.)

## 16. Left to the builder

Exact templates and macros, JS details, query shapes, log format, the near-miss corpus for matcher tests,
resource numbers within the stated ranges, and the wording of the 100 questions (reviewed by the owner per
batch).
