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

## Feedback on a question

Every question page ends with "Suggestions or feedback on this question? Submit here". A simple sum, a hidden
trap field and a limit of 5 saved per hour per visitor keep generic bots out (the limit is counted per web
worker and resets on restart). Only the question, the mode, the message and the time are stored, in the table
`suggestions`. There is no page for reading them: run this on the database (on Neon, in the SQL editor):

```sql
SELECT s.created_at, q.slug, s.mode, s.message
FROM suggestions s JOIN questions q ON q.id = s.question_id
ORDER BY s.created_at DESC;
```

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
| `RUN_PREPARE` | unset | `1` (with `DATABASE_URL`): migrate and sync the question files before starting, for hosts with no init step such as a free Render web service. Not set on Kubernetes, where the initContainer does it |
| `LTQ_CONTENT_DIR` | `app/content` | where the question files are read from |

The app trusts exactly **one** reverse proxy in front of it (the Ingress controller): it takes the client address,
scheme and host from that proxy's `X-Forwarded-*` headers. Don't expose the container directly to users, and don't
add a second proxy without changing `ProxyFix` in `linux_quiz/__init__.py`.

## Kubernetes

`k8s/` holds the PostgreSQL database (a CloudNativePG `Cluster`), and the app's Deployment, Service and Ingress.
`scripts/deploy.sh` fills in the app name, image and ingress host, and waits for the database before the app.

- **App:** 2 replicas spread across the workers, exactly as `apps/template`. An initContainer runs
  `flask --app wsgi ltq prepare`: it migrates the database and syncs the question files under a Postgres advisory
  lock, so two pods can start at once. A broken question file makes it fail before touching the database, so
  the old pods keep serving.
- **Database:** `linux-quiz-pg`, run by the CloudNativePG operator that private-homelab installs (its
  `docs/POSTGRES.md`). **Two instances on different workers**, each with a 5 Gi `local-path` volume, with
  synchronous replication. If a worker goes down, the app keeps working: losing the standby changes nothing, and
  losing the primary makes the operator promote the standby and point `linux-quiz-pg-rw` at it (the app reconnects
  on its next request). Design and options: `docs/superpowers/specs/2026-12-05-linux-quiz-db-ha-proposal.md`.
  There are no backups yet: both copies are on the cluster's own disks.
- **Database password:** CloudNativePG creates the Secret `linux-quiz-pg-app` (user `linuxquiz` and its password)
  on the first deploy to each environment. The deploy accounts can't read it; the app reads it with
  `secretKeyRef`. There is no database superuser reachable over the network.
- **Locked down:** the app runs non-root, with a read-only root filesystem, all capabilities dropped and no
  service-account token. The database pods are run by the operator, which gives them a token limited to their own
  Cluster's objects (the instance manager needs it).

### Moving from the single-pod database (once per environment, platform admin)

Before this change the database was the StatefulSet `linux-quiz-db` (one pod, one volume). The first deploy with
`10-db-cluster.yaml` creates the new database next to it and moves the app over; the old one keeps running,
unused, because the deploy accounts can't delete anything. With an admin kubeconfig, per environment
(`ns=linux-quiz-uat` or `ns=linux-quiz-prd`):

1. **Only if the old database holds data worth keeping** (PRD with real learners): stop the app, copy the data
   across, start it again.

   ```bash
   kubectl -n "$ns" scale deployment linux-quiz --replicas=0
   primary="$(kubectl -n "$ns" get cluster linux-quiz-pg -o jsonpath='{.status.currentPrimary}')"
   kubectl -n "$ns" exec linux-quiz-db-0 -- pg_dump -U linuxquiz -Fc linuxquiz      | kubectl -n "$ns" exec -i "$primary" -c postgres --          pg_restore -d linuxquiz --clean --if-exists --no-owner --role=linuxquiz
   kubectl -n "$ns" scale deployment linux-quiz --replicas=2
   ```

   Otherwise skip it: the new database starts empty and the app fills in the questions. Guests from before get a
   new guest account (their cookie no longer matches).
2. **Remove the old database** (this deletes its data):

   ```bash
   kubectl -n "$ns" delete statefulset linux-quiz-db
   kubectl -n "$ns" delete service linux-quiz-db
   kubectl -n "$ns" delete pvc data-linux-quiz-db-0
   kubectl -n "$ns" delete secret linux-quiz-db
   ```

   Do this soon: while the old StatefulSet exists, `deploy.sh` still waits for it, and a deploy fails if its
   worker is down.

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
