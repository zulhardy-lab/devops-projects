# devops-projects

Small DevOps projects for **learning and showcasing skills**. Each project is an app that is tested, scanned and
built automatically on GitHub, then deployed to a home Kubernetes cluster with two environments: **UAT** (for
trying things) and **PRD** (production, the "real" one).

This page explains, step by step, **how a change travels from your code to a running app**, and how to add a project
of your own. Every term is explained the first time it appears, and there's a word list below.

> You don't need the author's homelab to **try** a project: each one runs on any Kubernetes cluster, and its own
> README says how. The homelab is only needed for the automatic deploys described here.

## Contents

- [The projects](#the-projects)
- [Words you'll see](#words-youll-see)
- [The big picture](#the-big-picture)
- [How a change gets deployed, step by step](#how-a-change-gets-deployed-step-by-step)
- [How the pipeline logs in, without passwords](#how-the-pipeline-logs-in-without-passwords)
- [Add your own project](#add-your-own-project)
- [Rules for your Kubernetes files](#rules-for-your-kubernetes-files)
- [Apps with a Helm chart](#apps-with-a-helm-chart)
- [Deploying with ArgoCD](#deploying-with-argocd)
- [One-time setup of this repo](#one-time-setup-of-this-repo)
- [What's in this repo](#whats-in-this-repo)
- [Security notes](#security-notes)

## The projects

| Project | What you'll learn from it | Folder and guide | Image |
|---|---|---|---|
| **hpa-demo** | Load balancing and autoscaling on Kubernetes: pods go 1 → 5 → 1 as load rises and falls, shown live on a dashboard with a load slider. Runs on any cluster with metrics-server | [apps/hpa-demo](apps/hpa-demo/README.md) | `ghcr.io/zulhardy-lab/hpa-demo` |
| **dreadnought** | A small browser game about commanding a starship, packaged as a container: a static site with a tiny Python server, tests in two languages and a locked-down pod | [apps/dreadnought](apps/dreadnought/README.md) | `ghcr.io/zulhardy-lab/dreadnought` |
| **linux-quiz** | Linux troubleshooting from realistic incidents: type the command you'd run, earn XP, track progress. A Flask app with a two-instance PostgreSQL database (CloudNativePG) that keeps running when a worker goes down, migrations in an initContainer, and a locked-down pod | [apps/linux-quiz](apps/linux-quiz/README.md) | `ghcr.io/zulhardy-lab/linux-quiz` |
| **restock** | Automatic stock replenishment for a café: a check drafts purchase orders, the manager approves, the supplier gets an email. Flask, two-instance PostgreSQL, a background job that runs once across pods, Mailpit | [apps/restock](apps/restock/README.md) | `ghcr.io/zulhardy-lab/restock` |

## Words you'll see

| Word | Meaning |
|---|---|
| **Branch** | Your own copy of the code to change safely. `main` is the real one: whatever is on `main` gets deployed |
| **Pull request (PR)** | "Here are my changes, please add them to `main`." Checks run on it automatically |
| **Merge** | Add a PR's changes to `main`. In this repo, merging is done manually after the checks pass |
| **Pipeline / workflow** | A list of automatic steps GitHub runs (`.github/workflows/*.yml`) |
| **Runner** | The computer that runs a pipeline's steps. *GitHub-hosted* runners are GitHub's machines; the *homelab runner* is a VM at home (master01) |
| **Image** | A packaged app, ready to run in a container. Stored in GitHub's registry, **GHCR** |
| **Kubernetes (k3s)** | Software that runs containers across several machines. k3s is a small version of it |
| **Namespace** | A separate area inside Kubernetes. Each app gets two: `<app>-uat` and `<app>-prd` |
| **Onboarding** | Giving an app its namespaces and permissions on the homelab. Decided in the private-homelab repo, not here |
| **OpenBao** | The homelab's secrets vault. The pipeline gets short-lived deploy credentials from it |
| **Smoke test** | A quick check after a deploy that the app answers |
| **Trivy** | A scanner that looks for leaked secrets, unsafe settings and known vulnerabilities |

## The big picture

```mermaid
flowchart LR
    A["You change code on a branch"] --> B["Pull request"]
    B --> C["Checks on GitHub's machines: lint, tests, scans"]
    C -->|"fail"| A
    C -->|"pass"| D["Review and merge (manual)"]
    D --> E["Build the image, test and scan it again, publish it"]
    E --> F{"Onboard the app (namespaces, deploy accounts)"}
    F -->|"failed"| W["Warning: not deployed"]
    F -->|"yes"| G["Deploy to UAT (k8s01 and k8s02) + smoke test"]
    G --> H["Approval for PRD (manual)"]
    H --> I["Deploy to PRD (k8s01 and k8s02) + smoke test"]
```

There are **two manual steps**: the review and merge, and the approval for PRD. Everything else runs by itself.

## How a change gets deployed, step by step

**Step 1: Open a pull request.** You change an app on a branch and open a PR. (New to branches and PRs? The
homelab-lite [laptop guide](https://github.com/zulhardy-lab/homelab-lite/blob/main/docs/LAPTOP.md) teaches it with
pictures.)

**Step 2: PR checks run** on GitHub's machines ([`pr-checks.yml`](.github/workflows/pr-checks.yml)), never at home:
- `lint`: checks the YAML and shell scripts are written correctly (yamllint, shellcheck);
- `repo-scan`: Trivy looks through the whole repo for secrets and unsafe settings;
- for each app you changed: its unit tests, an image build, an integration test against the running container, and
  an image scan;
- `quality`: passes only if all of the above passed.

✅ All green? Go on. Red? Open the failed check's log, fix it on the same branch, push again.

**Step 3: Review and merge (manual).** `main` is protected: you can't push to it directly, and a PR can only be
merged once `lint` and `quality` pass.

**Step 4: Build and publish** ([`apps.yml`](.github/workflows/apps.yml), on GitHub's machines). The same tests and
scans run again on the merged code. Then the image is built, tested and scanned, and only if all of that passes is
it pushed to GHCR, tagged with the commit it came from.

**Step 5: Onboard.** The homelab runner (master01) gets a 10-minute credential for the account `app-onboarder` and runs
the private-homelab repo's `scripts/onboard-app.sh` for the app: it creates (or re-applies) the namespaces `<app>-uat` and
`<app>-prd` and their deploy accounts. The homelab decides what an app gets and only lets `app-onboarder` create
exactly that. If onboarding fails, you get a warning and it stops here: nothing is deployed.

**Step 6: Deploy to UAT.** No approval needed. The runner gets a 10-minute deploy credential from OpenBao, applies
the app's Kubernetes files to `<app>-uat` (pods run on k8s01 and k8s02), waits for the rollout, and smoke-tests it through the
UAT address.

**Step 7: Approve PRD (manual).** The PRD job waits until it's approved in GitHub (**Actions** → the run → **Review
deployments**). Leave it unapproved if you only want UAT.

**Step 8: Deploy to PRD.** The same image as UAT, a 10-minute credential that only works in `<app>-prd` (pods on
k8s01 and k8s02), a rollout check and a smoke test.

| Step | Where it runs | Approval? |
|---|---|---|
| PR checks | GitHub's machines | No |
| Review and merge | GitHub | **Manual** |
| Build, test, scan, publish | GitHub's machines | No |
| Onboarded? | Homelab runner (master01) | No |
| Deploy to UAT | Homelab runner (master01) | No (environment `uat`) |
| Deploy to PRD | Homelab runner (master01) | **Manual** (environment `prd`) |

## How the pipeline logs in, without passwords

There are no stored passwords or keys for deploying. Instead:

1. Each pipeline run gets a short-lived **ID card from GitHub** (an *OIDC token*) that says which repo, branch,
   workflow and environment it is.
2. The deploy job shows that ID card to the homelab's **OpenBao**.
3. OpenBao checks it. It only accepts **this repo** (checked by its ID, so a renamed copy doesn't count), branch
   `main`, workflow `apps.yml`, and gives UAT credentials only to jobs in environment `uat`, and PRD credentials only
   to **approved** jobs in `prd`.
4. OpenBao hands back a Kubernetes credential that lasts **10 minutes** and works in **one namespace** only. It can
   create and update the app's objects, but it can't read Secrets or delete anything.

## Add your own project

**Quickest way (Python):** copy [`apps/template`](apps/template/README.md) and follow the steps in its README, from
your branch to UAT and PRD. The template itself is tested on pull requests but never published or deployed.

The same thing by hand, for any language:

**Step 1: Create the app's folder** under `apps/` in a pull request:

```
apps/<name>/
  app/Dockerfile          optional: if present, it's built into ghcr.io/zulhardy-lab/<name>:sha-<commit>; must EXPOSE a port
  k8s/10-*.yaml           Kubernetes files, NUMBERED: applied in order to <name>-uat, then <name>-prd
  k8s/<other>.yaml        not numbered = not deployed automatically (e.g. load-generator.yaml)
  chart/                  INSTEAD of k8s/: a Helm chart, see "Apps with a Helm chart" below (never both)
  tests/test_*.py         REQUIRED unit tests (Python unittest), or an executable tests/unit.sh for other languages
  tests/integration.sh    REQUIRED if there's a Dockerfile or an Ingress: integration.sh BASE_URL [HOST_HEADER]
  README.md               how to use it
  deploy.disabled         optional: if present, the app is tested, scanned and built, but NOT deployed
  argocd.yaml             optional, needs chart/: ArgoCD deploys the app instead of the workflow, see "Deploying with ArgoCD"
```

✅ The PR checks show a new `app (<name>)` check, and it passes.

**Step 2: Merge it.** That's all: there's no homelab pull request. The `apps` workflow onboards the app by itself
(namespaces `<name>-uat` and `<name>-prd`, deploy accounts), then deploys it to UAT, then to PRD once approved. To
deploy again later, merge any change to the app (or run the `apps` workflow by hand: **Actions** → **apps** →
**Run workflow**). What an app is allowed to get is still decided in the private-homelab repo.

✅ In the `apps` run, the `onboarded` job's log shows `Onboarded <name> (dev and prd).`

✅ The UAT smoke test passes, and the app answers at its UAT address.

**Switching deploys off and on:** add `apps/<name>/deploy.disabled` (with a short note why) to stop deploying; delete
it to start again. Do either in a pull request. Whatever is already running stays as it is. For an app deployed by ArgoCD
see [`docs/STOP-AN-APP.md`](docs/STOP-AN-APP.md) (rename `argocd.yaml` as well).

## Rules for your Kubernetes files

The deploy accounts are only allowed to do certain things, so your files have to follow these rules:

| Rule | Why |
|---|---|
| `<name>`: lowercase letters, digits and `-`; up to 40 characters; not `template`, `default`, `openbao` or `kube-*` | It becomes the namespaces `<name>-uat` and `<name>-prd` |
| No `Namespace` objects and no `namespace:` lines | The pipeline puts each file into the right environment's namespace |
| `image: APP_IMAGE` for your own image | The pipeline swaps in the exact image built for this commit, so UAT and PRD run the same thing |
| `host: APP_INGRESS_HOST` in an Ingress | The pipeline swaps in the environment's web address |
| `APP_ENV` anywhere | Swapped for `uat` or `prd`, if a file has to differ between them |
| `APP_NAME` anywhere | Swapped for the app's folder name, so a copied folder needs no renaming |
| No `nodeSelector` / `nodeName` | UAT and PRD both run on both workers (k8s01 and k8s02); nothing pins an app to a node, and a node label that no longer exists would leave the pod Pending |
| At least 2 replicas, spread across the workers (`topologySpreadConstraints` on `kubernetes.io/hostname`, `DoNotSchedule`, `nodeTaintsPolicy: Honor`) | Platform rule: losing or draining one worker must not take the app down. An app that can't (e.g. SQLite on a single volume, like `profile-page`) stays at 1 replica until it has a separate database |
| Only these object types: Deployment, StatefulSet, Service, ConfigMap, PersistentVolumeClaim, Ingress, HorizontalPodAutoscaler, Job, Secret (create only), and CloudNativePG Cluster (within private-homelab's policy `homelab-app-postgres`, its `docs/POSTGRES.md`) | That's what the deploy accounts may create. A Secret can be created once (see `generated-secrets` below) but never read back, changed or deleted by the pipeline. Need something else? Propose it in the private-homelab repo |
| Nothing gets deleted by the pipeline | Removing objects or a whole app is a manual step, on purpose |

## Apps with a Helm chart

An app can have a Helm chart in `apps/<name>/chart/` **instead of** `k8s/` (never both; `dreadnought` is the first). The
deploy renders it with `helm template` and applies the result to `<name>-uat` / `<name>-prd`, so what runs is the same as
with plain files. The same rules apply, checked on the rendered output by `scripts/chart-check.sh` (it runs with the
unit tests, in the PR checks and after the merge):

- Files: `Chart.yaml` (its `name` is the folder name), `values.yaml`, `values-uat.yaml`, `values-prd.yaml`, `templates/`.
- The image is the value `image` (the full reference). It has **no default**: a chart that renders without one fails.
- The Ingress host is `ingress.host` in `values-uat.yaml` / `values-prd.yaml`; it must be the address in `scripts/lib/envs.sh`.
- No placeholders (`APP_*`), no `Namespace`, no `namespace:` lines, no `nodeSelector` / `nodeName`.
- **No `Secret` in a chart.** Use one an operator makes (e.g. CloudNativePG's `<name>-pg-app`); `generated-secrets` is only for
  apps with `k8s/`.
- Helm is pinned by version and checksum in `scripts/lib/install-helm.sh`, the same version ArgoCD bundles.

## Deploying with ArgoCD

By default the `apps` workflow deploys an app (`kubectl apply`, UAT then PRD after approval). An app can choose
**ArgoCD** instead, by having a Helm chart and the file `apps/<name>/argocd.yaml` containing exactly `app: <name>`.
**An app is deployed by one method, never both.** `dreadnought` is the first app on ArgoCD; the others stay on the workflow.

| | Workflow (default) | ArgoCD (`argocd.yaml`) |
|---|---|---|
| Tests, scan, build, push image | the `apps` workflow | the `apps` workflow (same) |
| Namespaces and deploy accounts | the `apps` workflow (onboarding) | the `apps` workflow (same) |
| Deploy to UAT | the workflow, on merge | ArgoCD, by itself: Image Updater commits the new tag, ArgoCD syncs and heals drift |
| Deploy to PRD | the workflow, after the `prd` approval | ArgoCD shows `<name>-prd` as OutOfSync; a person presses **Sync** (account `approver`) |
| Roll back | merge a revert | PRD: History and Rollback in ArgoCD; UAT: revert in Git |

What the workflow still does for an ArgoCD app, and what it never does: it builds and pushes the image and onboards the
namespaces, but `deploy.sh` and the `deploy-uat` / `deploy-prd` jobs skip it (they would fight ArgoCD). The image tag is
not in this repository: Image Updater writes it to `zulhardy-lab/devops-projects-env` (`uat/<name>/image.yaml`,
`prd/<name>/image.yaml`), a separate repository because ArgoCD refuses a chart and its values from two revisions of one.

Extra rules for an ArgoCD app, checked by `scripts/chart-check.sh` in the PR checks:

- A chart (no `k8s/`), and `argocd.yaml` says exactly `app: <name>`. It is not placed next to `deploy.disabled` (that
  stops the workflow, not ArgoCD: delete `argocd.yaml` to take the app off ArgoCD).
- Every object in the chart has the annotation `argocd.argoproj.io/sync-options: Prune=false`, so ArgoCD never deletes it.
- No generated Secret (`generated-secrets`): no secret value lives in Git. An operator-made Secret is fine.
- When pressing Sync on a PRD app, leave **Prune**, **Force** and **Replace** unticked.

To move an app, or to add a new one, follow `docs/agent-rules/apps-on-argocd-rules.md`. The ArgoCD side (projects,
ApplicationSet, Image Updater, the `approver` account) is in the private-homelab repo (`docs/ARGOCD.md`).

## One-time setup of this repo

Done once, by hand, in GitHub's settings (the AI assistant working in this repo doesn't change settings):

| Where | What to set | Why |
|---|---|---|
| Repo → **Settings** → **Environments** | `uat`: no reviewers, deployment branches **Selected** → `main`. `prd`: required reviewer **yourself**, **Selected** → `main`, admin bypass **off**. The names must match exactly | This is what makes the PRD approval manual. OpenBao checks the names |
| Repo → **Settings** → **Rules** → **Rulesets** | A ruleset on `main`: pull request required, status checks `lint` and `quality`, block force pushes and deletion | Nothing reaches `main` without passing the checks |
| Repo → **Settings** → **Actions** → **General** | Fork pull request workflows: require approval for **all** outside collaborators | Strangers' PRs can't run pipelines without your OK |
| Repo → **Settings** → **Code security** | Secret scanning and push protection **on** | GitHub blocks pushes that contain secrets |
| Org → **Settings** → **Actions** → **Runner groups** | The group with the homelab runner allows **public repositories**, and only `homelab-V2` and `devops-projects` | Only these two repos can use the runner at home |
| On the homelab (master01) | Run the homelab bootstrap once more | So OpenBao knows this repo's login roles (`projects-onboard`, `projects-uat`, `projects-prd`) and the roles `app-onboarder`, `uat-deployer`, `prd-deployer` |

## What's in this repo

```
apps/                 One folder per project (e.g. apps/hpa-demo)
apps/template/        Copy this to start a new app (never published or deployed)
scripts/              What the pipelines actually do: tests, Trivy scans, image build, deploy
scripts/lib/          OpenBao login, UAT/PRD addresses, the pinned Trivy install
.github/workflows/    pr-checks.yml (every pull request) and apps.yml (after a merge)
AGENTS.md             Rules for the AI assistant working in this repo
```

The workflow files are kept short on purpose: they only call the scripts in `scripts/`. That way the real logic can
be read, tested and moved to another CI system (e.g. Azure DevOps) without rewriting it.

## Security notes

- **Pull requests never run at home.** PR checks run on GitHub's machines; the homelab runner only runs after a
  merge to `main`.
- **No long-lived secrets.** Publishing images uses GitHub's per-run token; deploying uses 10-minute OpenBao
  credentials.
- **Everything is pinned.** Actions by commit SHA, base images by digest, Trivy by checksum, so a build can't
  silently pick up something different.
- **Emergency stop:** disable Actions for this repo, or stop the shared runner on master01 with
  `sudo systemctl stop 'actions.runner.*'` (that also stops the homelab-V2 repo's pipelines).
