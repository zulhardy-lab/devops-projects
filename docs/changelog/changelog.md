# Changelog

## Unreleased

### Added

- `restock` app (`apps/restock`): automatic stock replenishment for a café, a case study for interviews. **Why:** shows a real
  "a person copies data from system A to system B" problem solved, with the DevOps behind it (pipeline, PRD approval, a database that
  survives a worker loss). **Behavior:** a background check drafts one purchase order per supplier for low products; the manager
  approves, the app emails the supplier (to Mailpit, a test inbox at `/mailpit/`), and marking it received adds the stock back; every
  step is in an audit log. Flask, a two-instance CloudNativePG database, 2 app pods, 1 Mailpit pod; the check runs on a thread in each
  gunicorn worker and runs once across pods through a Postgres advisory lock. Prices in SGD, times in Singapore time.
  **Constraints:** about 544Mi requested, 1.6 Gi limits; mail never leaves Mailpit; no backups; the PostgreSQL-only tests do not
  run in CI.

- `restock` **Spending** page and waste. **Why:** the app said what to order but not what it costs, and stock thrown away
  could only be recorded as a correction. **Behavior:** `/spending` shows spend today, this week and this month (against the
  same days of the last week and month), orders still to arrive, waste and stock value, then a chart, suppliers with
  deliveries on time, top products and waste for a week, a month or 3 months; Stock has a fifth tile, "Spent this month".
  **Record stock change** takes waste with a reason, at the unit cost of that day. The demo shop comes with 13 weeks of
  sample orders and waste. **Constraints:** migration `0002_waste` (two nullable columns on `stock_movements`, so old pods
  keep working during the rollout); going back to an older image needs `flask --app wsgi db downgrade 0001_initial`
  first; a shop that already has products gets the sample history only after **Reset demo data**; no revenue or profit, and
  a waste entry cannot be removed.

- `linux-quiz` feedback on a question. **Why:** learners had no way to report a problem or suggest an improvement.
  **Behavior:** each question page has a "Submit here" form with a simple sum; feedback is saved in the new table
  `suggestions` (migration `0002_suggestions`) and read with SQL (see the app's README). **Constraints:** a host without an init
  step needs `RUN_PREPARE=1` so the migration runs; there is no notification when feedback arrives.

### Fixed

- `restock` answered a sale of 0 or less with a server error. **Why:** the form's check raised `ValueError`, which WTForms 3 does
  not turn into a message. **Behavior:** the form says "A sale must be at least 1.". **Constraints:** none.

- `restock` test `test_app_uses_stored_key_without_env` hung forever on PostgreSQL. **Why:** it called `db.drop_all()` while its own
  session still held a lock on `app_settings`; SQLite takes no such lock, so CI never saw it. **Behavior:** the test releases the
  session first; the full unit suite passes on PostgreSQL 17.6 (195 passed, 0 skipped). **Constraints:** test only; the app is
  unchanged.

- `linux-quiz` requests could get 502 during an update, failing the UAT smoke test. **Why:** the old pod stopped accepting before
  Traefik stopped sending to it. **Behavior:** the old pod waits 10 s before shutting down (`preStop`). **Constraints:** none.

- `linux-quiz` "Next question" served the same question again. **Why:** `recommend_next` kept returning the first
  failed or skipped question: difficulty was ranked before "never attempted", and retries were always the same one, so skipping or
  escalating it just brought it back (only a correct answer moved on).
  **Behavior:** never-attempted questions come first (weakest category with one, easiest first); when all are tried, the one tried longest ago. **Constraints:** none.

### Changed

- `restock` looks like finished software and explains itself: it is called **RestockR** on screen. **Why:** it is
  shown to interviewers, and the Bootstrap-starter look undersold it; a first-time viewer had to read the README to use
  it. **Behavior:** a logo and wordmark, a dark teal sidebar with the draft count on Orders, a branded sign-in page,
  cards and status chips on every page; the Stock page has four tiles (active, low, waiting approval with its S$
  total, on the way), a banner naming each draft's supplier and total, filters (`?show=low|ordered|ok`), days-left
  bars, and is sorted by days left; a guide at `/help` ("How to use RestockR"), linked from the sidebar and a ?
  button; order emails come from `RestockR <orders@restock.example>`. **Constraints:** the Content-Security-Policy is
  unchanged, so every style is in `static/css/app.css` (a test rejects inline `style` or `<script>`); Inter (text) and
  Space Grotesk (headings) are served from the app (`static/vendor/fonts/`, OFL, sources in `SOURCES.md`); nothing behind the scenes is renamed (folder, image, namespaces, hostname, CLI stay `restock`); no database
  change.

- `restock` deploys are switched on (`apps/restock/deploy.disabled` removed). **Why:** the reserved-memory check passed: each
  worker has about 1.9 GiB, with 548, 384 and 176 Mi requested on k8s01, k8s02 and k8s03, so Restock's 544Mi still fits with
  one worker down. **Behavior:** merging to `main` now onboards it, deploys UAT, then waits for PRD approval. **Constraints:** the
  UAT acceptance steps in `apps/restock/README.md` (including shutting down the worker with the database primary) are run by
  the owner after the UAT deploy.

- `linux-quiz` `entrypoint.sh`: new optional `RUN_PREPARE=1`. **Why:** a host with no init step (a free Render web service with a
  Neon database) started gunicorn on an empty database and every page returned 500 (`relation "categories" does not exist`).
  **Behavior:** with `RUN_PREPARE=1` and `DATABASE_URL` set, the container runs `flask --app wsgi ltq prepare` (migrations and question sync,
  under the same advisory lock) before gunicorn, and does not start if it fails. Unset by default, so the image, the cluster Deployment
  (its initContainer already prepares) and CI are unchanged. **Constraints:** none.

- `hpa-demo` is deployed by ArgoCD: `apps/hpa-demo/argocd.yaml` (opt-in marker) added. **Why:** step 2 of moving it, after the chart (#52)
  and the seeded image tags (`devops-projects-env`, `uat/hpa-demo/image.yaml`, `prd/hpa-demo/image.yaml`). **Behavior:** after the merge
  the ApplicationSet creates `hpa-demo-uat` (syncs and heals by itself) and `hpa-demo-prd` (waits for `approver` to press Sync); the `apps`
  workflow still builds and onboards it but no longer deploys it. The live objects are adopted in place (same names, labels, namespaces).
  **Constraints:** `scripts/hpa-demo.sh deploy` is for your own cluster only; on the homelab never `kubectl apply` this app by hand.

- `hpa-demo` is deployed from a Helm chart (`apps/hpa-demo/chart`) instead of `k8s/`. **Why:** first step of moving it to ArgoCD;
  the chart rules (`chart-check.sh`) are the same ones `dreadnought` follows. **Behavior:** the same Deployment, Service, Ingress and
  HorizontalPodAutoscaler (no `replicas`: the autoscaler decides), now with the `Prune=false` annotation; still deployed by the `apps`
  workflow until `argocd.yaml` is added. `load-generator.yaml` and `rbac-app-reader.yaml` moved to `apps/hpa-demo/extras/` (not deployed
  by the pipeline, as before) and `scripts/hpa-demo.sh` reads them there. `apps-on-argocd-rules.md` no longer says `hpa-demo` must stay
  on push (its read-only account is created by onboarding). **Constraints:** none; the live objects keep their names and labels, so the
  next deploy updates them in place.
- `docs/agent-rules/apps-on-argocd-rules.md`: rollback of a PRD app is now recorded as tested. **Why:** History and Rollback
  as `approver` was tried on `dreadnought-prd` (two sources) and worked. **Behavior:** documentation only; adds that a
  recreated PRD Application has an empty History and that deleting an Application by hand does not stop an app. **Constraints:** none.
- `apps/dreadnought/app/Dockerfile`: one comment line, no runtime change. **Why:** gives `dreadnought` a new image tag to test the
  ArgoCD flow end to end (Image Updater commit, UAT auto-sync, PRD OutOfSync, Sync as `approver`, then History and Rollback).
  **Behavior:** the `apps` workflow builds the image but does not deploy it (ArgoCD app). **Constraints:** none.

### Added

- `docs/STOP-AN-APP.md`: how to stop an app from deploying, by push or by ArgoCD (rename `argocd.yaml` to `argocd.yaml.disable` and add
  `deploy.disabled`), what keeps running, and how to start again. **Why:** the two files interact (renaming alone hands the app to the push
  pipeline), which was not written down in one place. **Behavior:** documentation only. **Constraints:** none.
- `dreadnought` is deployed by ArgoCD: `apps/dreadnought/argocd.yaml` (opt-in marker), `Prune=false` on its chart
  objects, and `deployable-by push|argocd` in `scripts/changed-apps.sh`. **Why:** step 3 of the ArgoCD co-existence design;
  apps choose one deploy method and the others keep the push pipeline. **Behavior:** after the merge `dreadnought` is no longer
  deployed by the `apps` workflow: the workflow still tests, scans, builds and onboards it, then ArgoCD deploys UAT by
  itself and PRD waits for a person to press Sync as `approver`. `onboarded` outputs `ready_push` and the deploy jobs use
  it, so only push apps are deployed there. `deploy.sh` and `ci-apps.sh deploy` refuse an app with `argocd.yaml`.
  **Constraints:** `chart-check.sh` requires `argocd.yaml` to be exactly `app: <folder>`, not beside `deploy.disabled`, a
  chart to exist, and every rendered object to carry `argocd.argoproj.io/sync-options: Prune=false`. Needs the
  private-homelab ArgoCD apps change applied and `uat/` and `prd/dreadnought/image.yaml` in `devops-projects-env`. README section
  "Deploying with ArgoCD". Tests: `changed-apps-test.sh`, `chart-check-test.sh`, `deploy-chart-test.sh`.
- `docs/agent-rules/apps-on-argocd-rules.md`, listed in `AGENTS.md`: the steps for a new app (or an app moved) that ArgoCD
  deploys instead of the `apps` workflow. **Purpose:** future ArgoCD apps are built the same way without re-deriving the
  design. **Behavior:** covers what an ArgoCD app may and may not be, the chart rules, the config repo
  (`zulhardy-lab/devops-projects-env`) that holds the image tags, the opt-in file, day-to-day PRD sync and rollback,
  and what an agent must not do. **Constraints:** documentation only; it says to check that the platform side
  (private-homelab) and step 3 here are merged before relying on it. The design now keeps image tags in that separate
  repo (ArgoCD refuses a chart and its values from two revisions of one repository).

- Apps can deploy from a Helm chart (`apps/<app>/chart/`) instead of plain manifests (`k8s/`); `dreadnought` is the
  first. **Why:** first step towards deploying some apps with ArgoCD while the others keep the push pipeline
  (`docs/superpowers/specs/2026-12-06-argocd-coexisting-deploy-design.md`): one chart, two possible deployers.
  **Behavior:** `scripts/deploy.sh` renders the chart with `helm template` (values `image` and `ingress.host` passed
  in) and applies it to the same namespace; what runs in UAT and PRD is unchanged (the rendered objects were compared
  with the old manifests: identical). `scripts/chart-check.sh` checks the rendered chart against the manifest rules
  (allowed kinds, no Secret, no namespace, 2+ replicas spread over the workers, host from `scripts/lib/envs.sh`, image
  required) and runs from `unit-test.sh`, so in the PR checks and the `apps` workflow without changing them.
  **Constraints:** an app has `k8s/` or `chart/`, never both (`changed-apps.sh` and `deploy.sh` refuse); no `Secret` in
  a chart; Helm 4.3.2 pinned by checksum (`scripts/lib/install-helm.sh`, the version ArgoCD v3.6.4 bundles). No
  workflow, secret or platform change. ArgoCD itself is not involved yet. `scripts/security-scan.sh` gives Trivy
  placeholder `image` and `ingress.host` values (`--helm-set`) so it can render the charts; without them Trivy skips a
  chart that requires `image`, and the misconfiguration gate would stop looking at the Deployment.

### Changed

- Apps are reached at floating IPs: UAT `<app>.192.168.0.120.nip.io`, PRD `<app>.192.168.0.121.nip.io` (was
  k8s01's `.111` and k8s02's `.112`; `scripts/lib/envs.sh`). **Why:** with k8s01 shut down, linux-quiz UAT was
  unreachable although its app and database pods were running on the other workers. **Behavior:** each address is
  held by one healthy worker and moves within seconds when it goes down. The smoke test (`ci-apps.sh`) uses the
  same addresses. Merging redeploys every app (scripts changed), so each Ingress gets its new host name; the old
  `.111` / `.112` addresses stop working. **Constraints:** needs private-homelab#17 applied and the addresses
  checked first, or every deploy's smoke test fails.

- linux-quiz's database is a CloudNativePG `Cluster` with **two instances on different workers**
  (`k8s/10-db-cluster.yaml`, replacing the single-pod StatefulSet and its Service). **Why:** in UAT, shutting down
  the worker that held the only PostgreSQL pod took the app down until the worker came back; a `local-path`
  volume can't move. **Behavior:** synchronous replication (`any 1`, `dataDurability: preferred`); losing the
  primary's worker promotes the standby and the app reconnects through `linux-quiz-pg-rw` (`connect_timeout=5`).
  The password is the operator's Secret `linux-quiz-pg-app`, so `apps/linux-quiz/generated-secrets` is removed.
  `scripts/deploy.sh` waits for every Cluster in the namespace to be Ready (300 s) before the app rollout.
  **Constraints:** needs private-homelab#13 (operator, deployer RBAC, admission policy `homelab-app-postgres`)
  applied first. The old StatefulSet, Service, PVC and Secret are removed by a platform admin (runbook in the app's
  README). No backups yet. Proposal: `docs/superpowers/specs/2026-12-05-linux-quiz-db-ha-proposal.md`.

- linux-quiz deploys are switched on (`apps/linux-quiz/deploy.disabled` removed). Behavior: merging to `main` now
  onboards it, deploys UAT, then waits for PRD approval; the first deploy to each environment creates the Secret
  `linux-quiz-db`. Constraints: needs private-homelab's create-only Secret permission for `homelab-app-deployer`
  (private-homelab#12, applied by `homelab.yml` on 2026-12-05) and the generated-secrets deploy step.

- The `apps` pipeline's `onboarded` job checks out `scripts/onboard-app.sh` and its template from
  `zulhardy-lab/private-homelab` (was `homelab-V2`), the platform repo that runs the cluster and OpenBao. Both repos
  are public and the two files were identical when this changed, so onboarding behaves the same. `AGENTS.md`, the
  README, `ci-apps.sh`, `hpa-demo.sh`, `ci-openbao-login.sh` and hpa-demo's README now name private-homelab for
  onboarding; lines about which repos share the org runner are unchanged.

- Wording only: the platform rule is now "at least 2 pods per app" (no longer "one per node"), matching `homelab-V2`.
  Comments and docs in `template`, `dreadnought`, `hpa-demo` and the README say "spread across the workers". No
  manifest behaviour changed; `topologySpreadConstraints` stay as they are.

### Added

- `docs/agent-rules/apps-with-db-ha-rules.md`, listed in `AGENTS.md`: the steps for a new app whose PostgreSQL
  database must survive a worker loss. **Purpose:** such apps are built the same way as linux-quiz without
  re-deriving the design each time. **Behavior:** covers the platform pieces it relies on, the CloudNativePG `Cluster`
  (what may and must not change), app wiring (`-pg-rw`, `-pg-app`, `connect_timeout`, `pool_pre_ping`, locked
  migrations, `/readyz`), tests to copy, docs, and a worker-loss acceptance test. **Constraints:** documentation
  only; the floating IPs it names need private-homelab#17 applied.

- `scripts/deploy.sh` creates the Secrets an app lists in `apps/<app>/generated-secrets` (`<secret-name> <key>` per
  line) before applying its manifests (`scripts/lib/generated-secrets.sh`). **Behavior:** a missing Secret gets 48
  random hex characters, passed to kubectl on stdin (never printed or on a command line); an existing one is kept and
  never replaced. Invalid lines fail the deploy before anything is created. **Constraints:** needs private-homelab's
  `homelab-app-deployer` to allow creating Secrets. `linux-quiz` lists `linux-quiz-db password`. Tested by
  `scripts/tests/generated-secrets-test.sh` (fake kubectl), which `scripts/lint.sh` now shellchecks and runs.
- linux-quiz: every content regex must stay fast on crafted 200-character answers (a time budget per regex in
  `test_content_files.py`), so a slow pattern can't reach production. The README notes that the app expects exactly
  one reverse proxy in front of it.

- New app `apps/linux-quiz`: Linux Troubleshooting Academy. Purpose: teach Linux troubleshooting through realistic
  incidents. Behaviour: learners type the command they would run first; answers are matched generously (case,
  spacing, `$ `/`sudo ` prefixes and global aliases ignored) and never executed. Study Mode has 3 hints that lower
  the XP; Incident Mode has a server-side countdown, no hints and ×1.5 XP. Guest accounts live in an `HttpOnly`
  cookie (only its SHA-256 is stored). Dashboard, question bank, progress, ranks, streaks, recommendations and a
  daily challenge. Questions are YAML files synced on every deploy by an initContainer. Constraints: PostgreSQL is
  a one-replica StatefulSet (one ReadWriteOnce volume; no backups in v1); the app needs the Secret
  `linux-quiz-db`, which deploy accounts can't create yet, so deploys are switched off (`deploy.disabled`) until
  the platform and pipeline changes land. 100 questions across 11 categories (40 beginner, 40 intermediate,
  20 advanced), each with near-miss answers that the tests check are rejected.

- New app `apps/profile-page`: the Flask profile site (profile, blog, comments, replies, login) imported from the
  author's separate project. Purpose: deploy the personal site to the homelab. Behaviour: served by gunicorn; SQLite
  database and a generated session key live on a 1 Gi PersistentVolumeClaim; one replica. Constraints: no Secret
  objects are allowed for deploys, so `SECRET_KEY` is generated on first start; DEV and PRD keep separate data.

- New app `apps/template-test`: an unchanged copy of `apps/template`. Purpose: test deploying a new app to DEV and
  PRD. Constraints: temporary; removing what it deploys is a manual step.

- `apps/template`: a Python web app to copy when starting a new app, with instructions from branch to DEV and PRD.
  Purpose: a new app that passes the pipeline without writing it from scratch. Behaviour: PR checks test it; the
  `apps` pipeline never publishes or deploys it (`scripts/changed-apps.sh releasable`). `scripts/deploy.sh` now also
  replaces `APP_NAME` in manifests with the app's folder name. Constraints: standard library only, no database or
  secrets; the app name `template` is reserved.

- New app `apps/dreadnought`: The Dreadnought, a 5-day browser game demo (12 events, 4 officers, standing
  orders). Purpose: a second showcase app. Behaviour: static files served by a standard-library Python server;
  the game runs in the browser. Constraints: no saves, database, secrets or new packages.

- The `apps` pipeline onboards its own apps: the `onboarded` job runs the homelab repo's `scripts/onboard-app.sh`
  as the limited Kubernetes account `app-onboarder` (OpenBao login role `projects-onboard`), after checking that
  the homelab's admission policy `homelab-app-onboarder` is enforcing. Adding an app is now just a folder under
  `apps/` (without `deploy.disabled`); no homelab pull request.

### Changed

- `template`, `dreadnought` and `hpa-demo` spread pods with `whenUnsatisfiable: DoNotSchedule` and
  `nodeTaintsPolicy: Honor` (was `ScheduleAnyway`). Purpose: at least one pod on each worker for high availability,
  and the autoscaler can still add pods, kept even across the workers. Constraints: needs Kubernetes 1.26+ (the
  cluster runs 1.37).

- Moved to the homelab-V2 platform (hosts master01 / k8s01 / k8s02, Debian 13). The `dev` environment is now `uat`:
  GitHub environment `uat`, workflow job `deploy-uat`, OpenBao login role `projects-uat` and Kubernetes role
  `uat-deployer`, namespaces `<app>-uat`. `apps.yml` now checks out the onboarding script from `zulhardy-lab/homelab-V2`,
  and the onboarding guard probes `kube-guard-uat`.
- Ingress addresses: UAT `<app>.192.168.0.111.nip.io` (k8s01), PRD `<app>.192.168.0.112.nip.io` (k8s02); Traefik answers
  on both workers. Both environments run on both workers: no node pinning (the namespace node-selector no longer exists).
- `template`, `dreadnought` and `hpa-demo` run at least 2 replicas, one per worker (`topologySpreadConstraints` on
  `kubernetes.io/hostname`, `ScheduleAnyway`); hpa-demo's autoscaler `minReplicas` is 2. `profile-page` stays at 1 replica (SQLite on a
  single volume): an exception to the platform rule until a separate database exists.
- Deploys use the shared OpenBao roles `uat-deployer` / `prd-deployer` instead of per-app `<env>-<app>` roles.

### Fixed

- `docs/agent-rules/apps-with-db-ha-rules.md`'s acceptance test no longer names the rebuilt database copy `-pg-3`: it
  can come back under the lost copy's name (seen in UAT as `linux-quiz-pg-1` on k8s02). It now says a new copy comes
  up about 10 minutes after the worker went down.

- linux-quiz's smoke test no longer fails on `/questions` with `curl: (23)`: it reads the page before matching
  instead of piping curl into `grep -q` under `pipefail` (`apps/linux-quiz/tests/integration.sh`).

- A pull request or merge that removes an app no longer fails app detection (`scripts/changed-apps.sh push`).

- A merge that changes one app plus docs (`README.md`, `docs/changelog/`, ...) no longer redeploys every app: only
  `scripts/`, `.github/` and `.trivyignore` count as shared files (`scripts/changed-apps.sh`).

- The smoke test's readiness wait (`scripts/ci-apps.sh deploy`) now waits until the Ingress answers with something
  other than 000 / 404, so an app's first deploy no longer fails on Traefik's 404 before the route is loaded.

- The same wait now also keeps waiting on 5xx (Traefik's error page while it doesn't have the new pod yet) and logs
  the HTTP code it ended on.

### Removed

- `apps/template-test`: the temporary copy of the app template. Its deployment test is done. What it deployed
  (namespaces, image) is removed by hand.

- dreadnought: the three reply buttons on each hearing witness (take the blame, defend the choice, name the
  officer). They only showed a line of text and did not affect the ending.

- The homelab allowlist onboarding step (a homelab pull request per app) and the read-only `projects-check` role use.
