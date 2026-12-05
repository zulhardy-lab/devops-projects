# Apps With a Database That Survives a Worker Loss

## Purpose

How to build an app in this repository whose PostgreSQL database keeps working when one worker goes down (database
failover). Follow these steps for any new app, or app change, that asks for a database that "survives a worker
loss", "fails over" or "is highly available". `apps/linux-quiz` is the reference implementation: copy from it and
change only what these rules say may change.

An app that can lose its data on a worker loss, or that has no database, does not need this file.

## What the platform gives you (private-homelab, already in place)

Don't rebuild any of this in devops-projects. If one is missing or broken, the fix is a private-homelab PR (platform
approval), never a workaround here.

| Piece | What it does | Where |
|---|---|---|
| CloudNativePG operator | Runs PostgreSQL `Cluster`s: replication, failover, the app user's Secret | `ansible/playbooks/cnpg.yml`, `docs/POSTGRES.md` |
| Deployer RBAC | `uat-deployer` / `prd-deployer` may create and update `clusters.postgresql.cnpg.io`, not delete them | `ansible/files/k8s/app-platform.yaml` |
| Admission policy `homelab-app-postgres` | Refuses superuser access, SQL run as superuser at bootstrap, and any data copied in or out | same file |
| CronJob `cnpg-rebuild` | Rebuilds a standby lost with its worker after 10 minutes, so there are 2 copies again | `ansible/files/k8s/cnpg-rebuild.yaml` |
| Floating IPs | `192.168.0.120` (uat) and `192.168.0.121` (prd) move to a healthy worker, so the app's address survives too | `ansible/playbooks/keepalived.yml`, `docs/FLOATING-IPS.md` |

How it behaves when a worker goes down:

1. About 30 s later, the app pods on that worker are replaced on the others (Deployment).
2. If the lost worker held the primary, the operator promotes the standby within seconds and points `<app>-pg-rw` at
   it. The app's next connection goes there.
3. The floating IP moves within seconds if that worker held it.
4. After 10 minutes, `cnpg-rebuild` replaces the lost copy on the free worker, cloned from the primary.
5. Pods on the lost worker stay listed as `Terminating` until it comes back. That is normal: they don't run.

## Steps for a new app

### 1. Check there is room

Each database copy requests 128 Mi and may use 512 Mi. Workers have 2 GB. Before adding an app, ask the user for
`kubectl top nodes` and `kubectl describe nodes | grep -A8 "Allocated resources"`. With one worker lost, everything
must still fit on two. If memory requests would pass about 75% of a worker after a loss, say so and stop.

### 2. The database: `apps/<app>/k8s/10-db-cluster.yaml`

Copy `apps/linux-quiz/k8s/10-db-cluster.yaml`. Change only:

- `bootstrap.initdb.database` and `owner`: the app's database and user name (lowercase letters, digits and `_`).
- `storage.size`: what the app needs. `local-path` is the only storage class.
- `resources`, if the app really needs more. Keep requests and limits both set.
- `imageName`: keep a `ghcr.io/cloudnative-pg/postgresql:<major>.<minor>-minimal-trixie@sha256:...` image pinned by
  digest. Look the digest up from the registry and write down the date. Never use a tag alone.

Must stay exactly as in linux-quiz, with the reason in a comment:

| Field | Value | Why |
|---|---|---|
| `metadata.name` | `APP_NAME-pg` | `deploy.sh` fills in the app name; Services and the Secret are named from it |
| `instances` | `2` | One copy per surviving worker. 3 would need all three workers and leave no room for a rebuild |
| `affinity` | `enablePodAntiAffinity: true`, `podAntiAffinityType: required`, `topologyKey: kubernetes.io/hostname` | Two copies on one worker would both be lost together |
| `postgresql.synchronous` | `method: any`, `number: 1`, `dataDurability: preferred` | A committed write is on both workers; when only one is left, writes go on instead of hanging |
| `enableSuperuserAccess` | `false` | Required by the platform policy |
| `bootstrap` | `initdb` only | `import`, `postInit*SQL`, `recovery` and `pg_basebackup` are refused |

Never set these (the platform refuses them): `superuserSecret`, `externalClusters`, `replica`, `backup`, `plugins`,
`managed`, and under `postgresql`: `pg_hba`, `pg_ident`, `ldap`, `shared_preload_libraries`. There are **no
backups** yet. Say so in the app's README.

### 3. The app: `apps/<app>/k8s/30-app-deployment.yaml`

- `replicas: 2` or more, with the same `topologySpreadConstraints` as linux-quiz (at least one pod on each worker).
- The password comes from the operator's Secret, never a literal and never `generated-secrets`:
  `DB_PASSWORD` from `secretKeyRef` `name: APP_NAME-pg-app`, `key: password`.
- The connection string goes to the read-write Service and gives up fast during a failover:
  `postgresql+psycopg://<owner>:$(DB_PASSWORD)@APP_NAME-pg-rw:5432/<database>?connect_timeout=5`
  (or the same host, port and timeout in the app's driver format).
- The app checks pooled connections before use (SQLAlchemy `pool_pre_ping=True`, or the driver's equivalent), so
  connections to the old primary are dropped instead of failing a request.
- The app never falls back to a local or in-memory database in Kubernetes (linux-quiz: `REQUIRE_DATABASE=true`).
- Migrations run in an `initContainer`, under a fixed Postgres advisory lock (`pg_advisory_lock`), so pods starting
  together don't migrate at once. See `apps/linux-quiz/app/linux_quiz/cli.py`, `prepare()`.
- Probes: `readinessProbe` on `/readyz`, which runs `SELECT 1` and returns 503 if it fails. `livenessProbe` on
  `/healthz`, which doesn't touch the database, so a failover never restarts the pods.

### 4. Deploy and tests

- `scripts/deploy.sh` already waits for every `Cluster` in the namespace to be Ready (300 s) before the app rollout.
  Don't add a second wait.
- Copy linux-quiz's manifest tests (`apps/linux-quiz/tests/test_manifests.py`) and adjust names:
  `ALLOWED_KINDS` with `Cluster`, `test_db_cluster_survives_a_worker`, `test_db_cluster_image_pinned`,
  `test_db_cluster_has_limits`, `test_db_cluster_passes_the_platform_policy` (with `REFUSED_SPEC_FIELDS` and
  `REFUSED_POSTGRESQL_FIELDS`), the app wiring test (`-pg-rw`, `-pg-app`, probes) and `test_no_literal_password`.
  When the platform policy changes, update both refused-field sets.
- The app's tests can also run against PostgreSQL, not only SQLite, so migrations and the advisory lock are
  exercised (linux-quiz: `TEST_DATABASE_URL=postgresql+psycopg://... tests/unit.sh`, with the database from
  `docker-compose.yml`).

### 5. Docs and change tracking

- The app's README has a Kubernetes section covering: the Cluster, what happens on a worker loss, no backups, and
  how to check it (`kubectl -n <app>-uat get cluster,pods -o wide`).
- An existing app moving from a single-pod database also needs a one-off migration runbook (`pg_dump` /
  `pg_restore`, then removing the old StatefulSet, Service, PVC and Secret by a platform admin). Copy linux-quiz's
  README section "Moving from the single-pod database".
- `docs/changelog/changelog.md` gets an entry with purpose, behavior and constraints.
- The root `README.md` row for the app.

### 6. Acceptance test (ask the user to run it in UAT)

Nothing here can reach the cluster: give the user these steps and ask for the output.

1. `kubectl -n <app>-uat get cluster,pods -o wide`: Cluster healthy, 2 instances on different workers, app pods
   spread.
2. Shut down the worker that holds the **primary**. Within about a minute the app answers on
   `http://<app>.192.168.0.120.nip.io/` and the Cluster shows the other instance as primary.
3. About 10 minutes after the worker went down, a new database copy is Running on the third worker, with a new
   PVC, and the Cluster is back to 2 ready instances. Don't go by its name: it may come back under the lost copy's
   name.
4. Start the worker again: everything stays healthy, the old pods leave `Terminating`.

If step 3 doesn't happen, look at `kubectl -n cnpg-system get cronjob,jobs,pods -o wide` and the latest job's log
(private-homelab `docs/POSTGRES.md`, "Rebuilding a lost copy"). The rebuild job runs on master01 only, so a lost
worker cannot hold it up.

## Don't

- Don't use a StatefulSet with a single PostgreSQL pod for an app that must survive a worker loss: a `local-path`
  volume can't move, so the app is down until that worker returns.
- Don't point the app at a pod name or `<app>-pg-r` / `-ro` for writes: only `-rw` follows the primary.
- Don't give the app's pods a ServiceAccount token, or the deployer `delete` on Clusters. Deleting a Cluster deletes
  its data, so that is a platform admin's job.
- Don't add an external database VM or another operator. That changes the platform: propose it in private-homelab.
- Don't change `REBUILD_AFTER_SECONDS`, the floating IPs or the admission policy from here: they live in
  private-homelab.
