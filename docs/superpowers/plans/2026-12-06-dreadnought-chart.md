# Dreadnought Helm Chart (step 1 of the ArgoCD design) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `dreadnought` is deployed from a Helm chart that the existing push pipeline renders with `helm template`, with no change to what runs in UAT or PRD, and the repo's scripts and checks understand apps that have `chart/` instead of `k8s/`.

**Architecture:** An app is a folder under `apps/` with exactly one of `k8s/` (placeholders, as today) or `chart/` (Helm). For chart apps, `scripts/deploy.sh` renders the chart (`helm template`) and pipes it to `kubectl apply`, so ArgoCD (later steps) and push apply the *same* manifests. A new `scripts/chart-check.sh` enforces the README's manifest rules on rendered output. Helm is pinned by version and checksum like Trivy.

**Tech Stack:** bash, Helm (pinned), kubectl, yamllint, shellcheck, the repo's `scripts/tests/*-test.sh` style (fake binaries, no cluster).

**Spec:** `docs/superpowers/specs/2026-12-06-argocd-coexisting-deploy-design.md` (sections 1 and 2, delivery step 1). Nothing in this plan touches `.github/workflows/`, ArgoCD, `private-homelab`, secrets or credentials.

## Global Constraints

- Branch `feat/dreadnought-chart`; never push to `main`; never merge or approve the PR. **No AI co-author or attribution lines in commits or the PR** (`docs/agent-rules/repository-rules.md`; this overrides any default trailer). Commit only when the owner has asked.
- The agent does not run `terraform`, creates no credentials, and changes no GitHub setting.
- One chart per app at `apps/<app>/chart/` (Chart.yaml, `values.yaml`, `values-uat.yaml`, `values-prd.yaml`, `templates/`); an app has `k8s/` **or** `chart/`, never both.
- Apps without `chart/` behave exactly as today (placeholders `APP_IMAGE`, `APP_INGRESS_HOST`, `APP_ENV`, `APP_NAME` unchanged).
- Chart rules (README "Rules for your Kubernetes files"): no `Namespace` object and no `namespace:` line; allowed kinds only (Deployment, StatefulSet, Service, ConfigMap, PersistentVolumeClaim, Ingress, HorizontalPodAutoscaler, Job, CloudNativePG `Cluster`); **no `Secret` in a chart**; at least 2 replicas (unless an HPA exists) with `topologySpreadConstraints` on `kubernetes.io/hostname`, `DoNotSchedule`; no `nodeSelector` / `nodeName`.
- The image is the single value `image` (full reference, e.g. `ghcr.io/zulhardy-lab/dreadnought:sha-<40 hex>`), **no default** (`required`), so a missing image fails closed. Ingress host is `ingress.host`: uat `<app>.192.168.0.120.nip.io`, prd `<app>.192.168.0.121.nip.io` (`scripts/lib/envs.sh`).
- Helm pinned by version and SHA-256 recorded in `scripts/lib/install-helm.sh`, same major version as the Helm bundled in ArgoCD v3.6.4's repo-server. Helm is a new dependency: the PR says so.
- Run the checks on Linux (WSL or CI): the pinned binaries are `Linux-64bit`. Trivy runs in CI only.
- Update `docs/changelog/changelog.md` (Added/Changed). Nothing here is a bug fix.

## Review Focus

- An app with both `k8s/` and `chart/`: must fail loudly, never deploy one silently. (Task 1, Task 3 tests)
- `image` missing or empty: render must fail, not produce `image: ""`. (Task 3 test)
- A chart that renders a `Secret`, a `Namespace` or a `namespace:` line: `chart-check.sh` must fail. (Task 3 tests)
- `values-<env>.yaml` host drifting from `scripts/lib/envs.sh`, which would break the smoke test. (Task 3 test)
- A chart-only app (no `k8s/`) in `dispatch`, `push`, `deployable` modes and the smoke test's Ingress detection, plus a deleted app and `apps/template` staying ignored. (Tasks 1, 5 tests)

## File Structure

| File | Responsibility |
|---|---|
| `scripts/changed-apps.sh` (modify) | What counts as an app: `k8s/` xor `chart/` |
| `scripts/lib/install-helm.sh` (create) | `install_helm`: verified Helm on PATH |
| `scripts/chart-check.sh` (create) | `chart-check.sh APP`: lint + render both envs + rule checks |
| `scripts/unit-test.sh` (modify) | Also runs `chart-check.sh` for chart apps |
| `scripts/lint.sh` (modify) | yamllint ignores `apps/*/chart/templates/` |
| `scripts/deploy.sh` (modify) | Chart apps: render and apply instead of `sed` + apply |
| `scripts/lib/envs.sh` (modify) | `app_has_ingress APP` used by the smoke test |
| `scripts/ci-apps.sh` (modify, one line) | Smoke test uses `app_has_ingress` |
| `apps/dreadnought/chart/**` (create), `apps/dreadnought/k8s/` (delete) | The chart |
| `scripts/tests/*-test.sh` (create) | One test file per script above |
| `apps/dreadnought/README.md`, `README.md`, `docs/changelog/changelog.md` (modify) | Docs |

---

### Task 1: An app is `k8s/` xor `chart/`

**Files:**
- Modify: `scripts/changed-apps.sh` (header comment, `all_apps`, `dispatch`, `push`)
- Test: `scripts/tests/changed-apps-test.sh` (create)

**Interfaces:**
- Produces: in every mode, an app is any `apps/NAME` having `k8s/` or `chart/`. Having both exits 1 with `apps/NAME has both k8s/ and chart/ (use one)` on stderr. Output format and `deployable` / `releasable` behaviour unchanged.

- [ ] **Step 1: Write the failing test** in `scripts/tests/changed-apps-test.sh`, using the `check` / scratch-repo style of `generated-secrets-test.sh`. It copies `scripts/changed-apps.sh` into a scratch git repo (so its `cd` works) with apps `old` (k8s/), `new` (chart/), `both` (k8s/ and chart/ in a *separate* scratch repo so the other cases are clean), `template` (k8s/), `gone`. Assertions: `dispatch all` prints `["new","old","template"]`; `dispatch new` prints `["new"]`; `push` after a commit changing only `apps/new/chart/values.yaml` prints `["new"]`; a commit deleting `apps/gone/` prints `[]`; `deployable '["new","old"]'` drops `new` when `apps/new/deploy.disabled` exists; `releasable '["new","template"]'` prints `["new"]`; in the `both` repo `dispatch all` and `push` exit non-zero with the message above.
- [ ] **Step 2: Run** `bash scripts/tests/changed-apps-test.sh`. Expected: FAIL (chart-only app not listed; `both` not rejected).
- [ ] **Step 3: Implement** in `changed-apps.sh`: `app_kind NAME` echoes `k8s`, `chart` or nothing, and exits 1 for both; `all_apps` and the `dispatch` and `push` branches use it instead of testing `apps/*/k8s`. Update the header comment ("An app is any folder apps/NAME that has a k8s/ or a chart/ folder").
- [ ] **Step 4: Run** `bash scripts/tests/changed-apps-test.sh` then `bash scripts/lint.sh`. Expected: all `ok`, lint passes (shellcheck clean).
- [ ] **Step 5: Commit** `feat(scripts): an app can have a chart/ folder instead of k8s/`

---

### Task 2: Pinned Helm installer

**Files:**
- Create: `scripts/lib/install-helm.sh`
- Test: `scripts/tests/install-helm-test.sh` (create)

**Interfaces:**
- Produces: sourced file defining `HELM_VERSION`, `HELM_SHA256`, and `install_helm` (no args; puts a checksum-verified `helm` first on PATH, in `${RUNNER_TEMP:-/tmp}/helm-${HELM_VERSION}`; returns 1 and prints `Helm checksum mismatch, refusing to run it.` on a bad download). Consumed by Tasks 3 and 5.

- [ ] **Step 1: Look up** the Helm release matching ArgoCD v3.6.4's bundled Helm major version (read it from the ArgoCD repo's `hack/tool-versions.sh` or its release notes), its `linux-amd64` tarball SHA-256 from the release's `.sha256sum` file, and the release date. Record all three as a comment, like `install-trivy.sh` does. If the owner's cluster uses a different Helm, stop and ask.
- [ ] **Step 2: Write the failing test** `install-helm-test.sh`: `HELM_VERSION` matches `^[0-9]+\.[0-9]+\.[0-9]+$` and `HELM_SHA256` matches `^[0-9a-f]{64}$`; with a fake `curl` on PATH that writes bytes not matching the checksum, `install_helm` returns non-zero, prints the mismatch message, and leaves no `helm` on PATH.
- [ ] **Step 3: Run** it. Expected: FAIL (file missing).
- [ ] **Step 4: Implement** `install_helm` by copying `install_trivy`'s structure (download `https://get.helm.sh/helm-v${HELM_VERSION}-linux-amd64.tar.gz`, `sha256sum -c`, extract `linux-amd64/helm`, `--max-time 300`).
- [ ] **Step 5: Run** the test and `bash scripts/lint.sh`. Expected: pass.
- [ ] **Step 6: Commit** `chore(scripts): pin Helm by version and checksum`

---

### Task 3: `chart-check.sh` and the lint/unit wiring

**Files:**
- Create: `scripts/chart-check.sh`
- Modify: `scripts/unit-test.sh` (call it), `scripts/lint.sh` (yamllint ignore)
- Test: `scripts/tests/chart-check-test.sh` (create)

**Interfaces:**
- Consumes: `install_helm` (Task 2); `env_host APP ENV` from `scripts/lib/envs.sh`.
- Produces: `bash scripts/chart-check.sh APP` exits 0 when `apps/APP/chart` passes, else 1 with one `FAIL: <reason>` line per problem. `unit-test.sh APP` runs it first when `apps/APP/chart` exists. Chart value contract used by Tasks 4 and 5: `image` (required), `ingress.host`.

Checks, for each of `uat` and `prd` (render: `helm template APP apps/APP/chart -f values.yaml -f values-ENV.yaml --set-string image=ghcr.io/zulhardy-lab/APP:sha-<40 zeros>`): `helm lint` passes; chart `name` equals the folder name; folder has no `k8s/`; rendered kinds are all in the allowed list; no `Secret`, `Namespace`, `namespace:` line, `APP_` placeholder, `nodeSelector` or `nodeName`; every Deployment has `replicas` ≥ 2 unless a HorizontalPodAutoscaler is rendered, and a `topologyKey: kubernetes.io/hostname` with `whenUnsatisfiable: DoNotSchedule`; any Ingress host equals `env_host APP ENV`; and, when `apps/APP/app/Dockerfile` exists, rendering **without** `image` fails.

- [ ] **Step 1: Write the failing test** `chart-check-test.sh`: builds a scratch repo (copies `scripts/`), a minimal good chart `good` (Deployment with 2 replicas and the spread constraint, Service, Ingress with the right host in both values files, `apps/good/app/Dockerfile`), and one broken copy per rule: `bad-secret`, `bad-namespace-line`, `bad-replicas` (1), `bad-no-spread`, `bad-host` (uat host wrong), `bad-image-default` (a default `image` in `values.yaml`), `bad-kind` (a `DaemonSet`), `bad-both` (also has `k8s/`). Assertions: `good` exits 0; each bad chart exits non-zero and its output contains the matching `FAIL:` reason. Calls `install_helm` first.
- [ ] **Step 2: Run** `bash scripts/tests/chart-check-test.sh`. Expected: FAIL (`scripts/chart-check.sh` missing).
- [ ] **Step 3: Implement** `scripts/chart-check.sh APP` as described. Rules are checked on rendered text with `grep`/`awk` (no YAML library needed); collect all failures, then exit 1.
- [ ] **Step 4: Wire** `unit-test.sh`: if `apps/${app}/chart` exists, `bash scripts/chart-check.sh "${app}"` before the app's own tests. `lint.sh`: replace `yamllint -d relaxed .` with `yamllint -d "{extends: relaxed, ignore: ['apps/*/chart/templates/']}" .`.
- [ ] **Step 5: Run** `bash scripts/tests/chart-check-test.sh` and `bash scripts/lint.sh`. Expected: all `ok`; lint passes.
- [ ] **Step 6: Commit** `feat(scripts): check Helm charts against the manifest rules`

---

### Task 4: The dreadnought chart

**Files:**
- Create: `apps/dreadnought/chart/Chart.yaml`, `values.yaml`, `values-uat.yaml`, `values-prd.yaml`, `templates/deployment.yaml`, `templates/service.yaml`, `templates/ingress.yaml`
- Keep (for now): `apps/dreadnought/k8s/`

**Interfaces:**
- Consumes: `chart-check.sh` (Task 3). Produces: chart with values `image` (required), `ingress.host`, `replicas` (default 2); object names exactly as today (`dreadnought`), labels `app: dreadnought`.

- [ ] **Step 1: Run the failing check:** `bash scripts/chart-check.sh dreadnought`. Expected: FAIL (chart missing).
- [ ] **Step 2: Create the chart** as a 1:1 translation of `apps/dreadnought/k8s/10-deployment.yaml`, `20-service.yaml`, `30-ingress.yaml`: replace `APP_IMAGE` with `{{ required "image is required (full image reference)" .Values.image }}`, `APP_INGRESS_HOST` with `{{ .Values.ingress.host }}`, `replicas: 2` with `{{ .Values.replicas }}`. Keep every comment, security setting, probe and resource value. `values-uat.yaml` / `values-prd.yaml` hold only `ingress.host` (`dreadnought.192.168.0.120.nip.io` / `.121`). `Chart.yaml`: `apiVersion: v2`, `name: dreadnought`, `type: application`, `version: 0.1.0`.
- [ ] **Step 3: Run** `bash scripts/chart-check.sh dreadnought` and `bash scripts/unit-test.sh dreadnought`. Expected: both pass.
- [ ] **Step 4: Commit** `feat(dreadnought): add a Helm chart next to the manifests`

---

### Task 5: Push path renders charts

**Files:**
- Modify: `scripts/deploy.sh`, `scripts/lib/envs.sh`, `scripts/ci-apps.sh:71`
- Test: `scripts/tests/deploy-chart-test.sh` (create)

**Interfaces:**
- Consumes: `install_helm` (Task 2), the chart value contract (Task 3).
- Produces: `deploy.sh APP ENV` for an app with `chart/`: runs `helm template APP apps/APP/chart -n APP-ENV -f values.yaml -f values-ENV.yaml --set-string image=<image> --set-string ingress.host=<host>` and pipes it to `kubectl apply -n APP-ENV -f -`; then the existing waits. `SKIP_INGRESS=1` still works: for a chart app, drop the rendered documents whose `kind` is `Ingress` before applying. `app_has_ingress APP` in `envs.sh`: true if `apps/APP/k8s/[0-9][0-9]-*ingress*.yaml` or `apps/APP/chart/templates/*ingress*.yaml` exists. Apps with `k8s/` follow the old code path byte for byte.

- [ ] **Step 1: Write the failing test** `deploy-chart-test.sh`: scratch repo with the real `scripts/` and a copy of `apps/dreadnought/chart`; fake `kubectl` (records args and stdin; answers empty to every `get`) and the real Helm via `install_helm`; run `APP_IMAGE=ghcr.io/zulhardy-lab/dreadnought:sha-abc bash scripts/deploy.sh dreadnought uat`. Assertions: `kubectl apply -n dreadnought-uat -f -` was called once; the piped YAML contains `image: ghcr.io/zulhardy-lab/dreadnought:sha-abc` and `host: dreadnought.192.168.0.120.nip.io` and no `APP_`; with `SKIP_INGRESS=1` it contains no `kind: Ingress`; for `prd` the host ends `.121.nip.io`; a `k8s/`-only scratch app still produces the old `sed` substitution (regression guard); `app_has_ingress` is true for dreadnought (chart) and for an app with `k8s/30-ingress.yaml`, false otherwise.
- [ ] **Step 2: Run** it. Expected: FAIL.
- [ ] **Step 3: Implement** the chart branch in `deploy.sh` (when `apps/${app}/chart` exists) and `app_has_ingress`; in `ci-apps.sh` replace the `compgen -G "apps/${app}/k8s/..."` test with `app_has_ingress "${app}"`.
- [ ] **Step 4: Run** the test and `bash scripts/lint.sh`. Expected: pass.
- [ ] **Step 5: Commit** `feat(scripts): deploy.sh renders chart apps with helm template`

---

### Task 6: Prove equivalence, remove the old manifests, document

**Files:**
- Delete: `apps/dreadnought/k8s/`
- Modify: `apps/dreadnought/README.md` (the table row `k8s/` → `chart/`, one line on Helm), `README.md` (a short "Apps with a Helm chart" note under *Rules for your Kubernetes files*: `chart/` instead of `k8s/`, `image` and `ingress.host`, no Secret), `docs/changelog/changelog.md`

- [ ] **Step 1: Equivalence check (scratch, not committed).** In a temp dir outside the repo: render the old files with the same `sed` substitutions as `deploy.sh` (image `ghcr.io/zulhardy-lab/dreadnought:sha-0`, host per env) and render the chart for `uat` and `prd`; parse both with PyYAML in a throwaway virtualenv and compare the sets of objects (kind, name, full spec) ignoring order and comments. Expected: identical for both environments. Any difference stops the plan: report it.
- [ ] **Step 2: Delete** `apps/dreadnought/k8s/` and run `bash scripts/unit-test.sh dreadnought`, `bash scripts/chart-check.sh dreadnought`, `bash scripts/changed-apps.sh dispatch all`. Expected: pass; the list still contains `dreadnought`.
- [ ] **Step 3: Docs.** Changelog "Added": purpose (the first chart app, one source for push and ArgoCD), behavior (push renders it; nothing changes at runtime), constraints (an app has `k8s/` or `chart/`; no Secret in a chart; Helm pinned). README note as above.
- [ ] **Step 4: Full check:** `bash scripts/lint.sh`; build and integration-test the image locally if Docker is available (`bash scripts/integration-test.sh dreadnought`); the PR's CI (`lint`, `repo-scan`, `app (dreadnought)`, `quality`) must be green, including Trivy's scan of the chart.
- [ ] **Step 5: Commit** `feat(dreadnought): deploy from the Helm chart, remove the plain manifests`

---

## After the PR (owner steps, not agent steps)

The PR description states: Helm is a new dependency; no workflow, secret or platform change; the equivalence result. After merge, the `apps` run deploys `dreadnought` to UAT (then PRD after approval) through the new render path. **Acceptance:** the `deploy-uat` log shows `Deploying dreadnought to uat` with the same image, pods are not restarted (`kubectl -n dreadnought-uat get pods` ages unchanged, since the objects are identical), the smoke test passes, then the same for PRD. Steps 2 and 3 of the design (private-homelab ArgoCD side; the marker file and the one `apps.yml` change) get their own plans, step 2 starting with the Image Updater spike.

## Self-review

- **Spec coverage:** design section 1 (`k8s/` xor `chart/`, Task 1; the `argocd.yaml` marker and `deployable-by` are step 3, out of scope here), section 2 (chart per app, push renders it, Helm pinned, PR checks and no-Secret check: Tasks 2-6). Anti-goals: no workflow, secret or ArgoCD change here.
- **Types:** `install_helm`, `app_has_ingress APP`, `chart-check.sh APP`, values `image` / `ingress.host` / `replicas` are used with the same names in every task.
- **PR checks:** `chart-check.sh` runs through `unit-test.sh`, which both `pr-checks.yml` and `apps.yml` already call, so no workflow edit is needed in this step.
