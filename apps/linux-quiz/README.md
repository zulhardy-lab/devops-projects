# Linux Troubleshooting Academy

Learn Linux troubleshooting from realistic production incidents: read the incident, type the command you'd run
first, and earn XP for solving it without hints. Built with Flask, PostgreSQL and Bootstrap 5.

- **Study Mode:** up to 3 hints, unlimited retries, an explanation at the end. Each hint lowers the XP.
- **Incident Mode:** a server-side countdown (10 / 15 / 20 minutes by difficulty), no hints, ×1.5 XP, and an
  "Escalate" button that gives up for 0 XP.
- **Progress:** a dashboard, a question bank with filters, per-category mastery, ranks, day and answer streaks,
  a recommended next question and a daily challenge.
- **No sign-up:** a guest account lives in an `HttpOnly` cookie. The database keeps only the token's SHA-256, and
  the row is created on the first question started, not on the first page view.

Design: [docs/superpowers/specs/2026-12-04-linux-quiz-design.md](../../docs/superpowers/specs/2026-12-04-linux-quiz-design.md).
Plan: [docs/superpowers/plans/2026-12-04-linux-quiz.md](../../docs/superpowers/plans/2026-12-04-linux-quiz.md).

> **Deploying is switched off** (`deploy.disabled`) until a private-homelab permission change is applied; see
> [Kubernetes](#kubernetes).

## Run it locally

With Docker Compose (Postgres plus the app on <http://localhost:8080>):

```bash
cd apps/linux-quiz
cp env.example .env          # then change the password in both lines; .env is git-ignored
docker compose up -d --build
```

Progress lives in the named volume `pgdata` and survives `docker compose down`; `docker compose down -v`
deletes it.

Without a database, for a quick look (in-memory, everything is lost when it stops):

```bash
cd apps/linux-quiz/app
pip install -r requirements.txt
flask --app wsgi run --port 8080
```

## Test it

```bash
bash apps/linux-quiz/tests/unit.sh                          # unit tests, content checks, manifest checks
bash apps/linux-quiz/tests/integration.sh http://localhost:8080   # against a running instance
```

`unit.sh` uses SQLite; set `TEST_DATABASE_URL` to a PostgreSQL URL to run the same tests on Postgres. The
integration test plays one Study question end to end (cookie, CSRF, a wrong and a right answer); its visitor is
marked synthetic with the `X-LTQ-Synthetic: 1` header. CI runs it against the bare image (no database) before
deploying, and through the Ingress after.

## Configuration

| Variable | Default | Notes |
|---|---|---|
| `DATABASE_URL` | unset: in-memory SQLite, one worker | `postgresql+psycopg://…` |
| `REQUIRE_DATABASE` | `false` | `true` in Kubernetes and Compose: refuse to start without `DATABASE_URL` |
| `SECRET_KEY` | unset: generated once and stored in the database, shared by every pod | |
| `COOKIE_SECURE` | `false` | `true` once served over HTTPS (the guest and session cookies get `Secure`) |
| `STREAK_TIMEZONE` | `UTC` | the day boundary for day streaks and the daily challenge |
| `TRUST_CLOUDFLARE` | `false` | `true` behind Cloudflare: rate limits use `CF-Connecting-IP` |
| `LOG_LEVEL` | `INFO` | |
| `LTQ_CONTENT_DIR` | `app/content` | where the question files are read from |

The app trusts exactly **one** reverse proxy in front of it (the Ingress controller): it takes the client address,
scheme and host from that proxy's `X-Forwarded-*` headers. Don't expose the container directly to users, and don't
add a second proxy without changing `ProxyFix` in `linux_quiz/__init__.py`.

## Kubernetes

`k8s/` holds a PostgreSQL StatefulSet with its Service, and the app's Deployment, Service and Ingress.
`scripts/deploy.sh` fills in the app name, image and ingress host.

- **App:** 2 replicas spread across the workers, exactly as `apps/template`. An initContainer runs
  `flask --app wsgi ltq prepare`: it migrates the database and syncs the question files under a Postgres advisory
  lock, so two pods can start at once. A broken question file makes it fail before touching the database, so
  the old pods keep serving.
- **Database:** `postgres:17` pinned by digest, **one replica** on a 5 Gi `local-path` volume. This is an exception
  to the 2-replica rule, as with `profile-page`: one ReadWriteOnce volume can't be shared by a second pod. Data
  survives restarts and deploys, and is lost only if the PVC or namespace is deleted or the node's disk fails.
  There are no backups in v1.
- **Locked down:** non-root, read-only root filesystem, all capabilities dropped, no service-account token.

- **Database password:** the Secret `linux-quiz-db` (key `password`), listed in `generated-secrets`.
  `scripts/deploy.sh` creates it with a random value on the first deploy to each environment and never replaces it
  (the deploy accounts may create Secrets but can't read, change or delete them). Postgres and the app read it with
  `secretKeyRef`. To change the password you'd have to change it in PostgreSQL too, so it's a manual job.

Deploying is off until private-homelab lets deploy accounts create Secrets (its `homelab-app-deployer` role) and
`homelab.yml` has applied that. Then delete `deploy.disabled`.

## Writing questions

Each question is one YAML file, `app/content/questions/<category>/<slug>.yaml`, where the file name is the slug:

```yaml
slug: memory-slow-website
title: The website is extremely slow
category: memory                # one of app/content/categories.yaml
difficulty: beginner            # beginner | intermediate | advanced
severity: SEV-3                 # SEV-1 .. SEV-4, shown in Incident Mode
environment:                    # host facts, at most 6
  host: web-01
  os: Ubuntu 24.04
time_limit: 600                 # optional; default 600 / 900 / 1200 s by difficulty
incident: |                     # Markdown; raw HTML is escaped
  Users report long page load times ...
prompt: What command would you run first to find out whether memory pressure is causing this?
accepted:                       # matched after lower-casing, collapsing spaces, stripping "$ ", "sudo " and ";"
  - exact: free -h
  - regex: '^vmstat( \d+){0,2}$'
    display: vmstat 1           # a regex needs an example that it matches
hints:                          # exactly 3, from a direction to nearly the answer
  - Start with the big picture: how much RAM is left, and is swap being used?
  - There is a classic one-word command that summarises memory and swap.
  - Run free with a flag that prints human-readable sizes.
explanation: |                  # Markdown: why it works and what to do with the output
  `free -h` shows ...
follow_up:
  - Why "available" matters more than "free"
```

The quality bar: an incident with symptoms and context (host, OS, what changed), a "what do you run first or
next" prompt with one clearly best step, hints that lead without giving the answer away, and an explanation of
why it works and what to look for in the output. Assume a modern distro (Ubuntu 24.04 or RHEL 9, systemd, `ip`
rather than `ifconfig`), and accept the common older equivalents. Matching ignores case, but an
`exact` answer and every `display` are shown to the learner, so write them as you would type them
(`find / -size +1G`, not `+1g`); write `regex` patterns in lower case.

`app/content/aliases.yaml` holds rewrites that apply to every answer, such as `service nginx status` →
`systemctl status nginx`. Keep them to forms that are equivalent everywhere.

Check your files with `bash apps/linux-quiz/tests/unit.sh`. The content tests load every file, check every field,
and check that every accepted answer matches its own question. Load them into a database with
`flask --app wsgi ltq prepare`; this runs on every deploy. A question removed from the files is switched off,
never deleted, because attempts refer to it.
