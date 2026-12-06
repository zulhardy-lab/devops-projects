# Apps Deployed by ArgoCD

## Purpose

How to create a new app, or move an existing one, so that **ArgoCD** deploys it instead of the `apps` workflow. Follow
these steps for any app that is asked to "deploy with ArgoCD" or "use GitOps". Every other app keeps the default:
the `apps` workflow pushes it with `kubectl apply`, and this file does not apply.

Design and reasons: `docs/superpowers/specs/2026-12-06-argocd-coexisting-deploy-design.md`. `apps/dreadnought` is the
reference chart and the first ArgoCD app.

**Status (2026-12-06):** the platform side (the ArgoCD projects `apps-uat` and `apps-prd`, the ApplicationSet, Image Updater,
the config repo) is built in private-homelab (`docs/ARGOCD.md`, "Phase 2: apps"), and the opt-in mechanism
(`argocd.yaml`, `changed-apps.sh deployable-by`) is here, with `dreadnought` as the first ArgoCD app. Before relying on
this file, check both are applied: `kubectl -n argocd get applicationset apps` exists, and `scripts/changed-apps.sh` knows
`deployable-by`. If not, the app can only use the push method.

## How an ArgoCD app is deployed

| Part | Where | What it does |
|---|---|---|
| The app and its chart | `devops-projects`, `apps/<app>/app` and `apps/<app>/chart` | CI tests, scans, builds and pushes `ghcr.io/zulhardy-lab/<app>:sha-<commit>` |
| The marker | `apps/<app>/argocd.yaml` (`app: <name>`) | Tells the ApplicationSet to create `<app>-uat` and `<app>-prd` |
| The image tag | `zulhardy-lab/devops-projects-env`, files `uat/<app>/image.yaml` and `prd/<app>/image.yaml` | Image Updater writes the newest tag here (one line, `image: <full reference>`) |
| UAT | Application `<app>-uat` | Syncs by itself and heals drift |
| PRD | Application `<app>-prd` | Shows OutOfSync with a diff; changes only when the `approver` account presses Sync |

The image tags are in a separate repository because ArgoCD refuses an Application whose chart and values come from two
revisions of the same repository. Never move them into `devops-projects`.

## What an ArgoCD app may and may not be

- It may be: stateless or with a PersistentVolumeClaim, a Deployment, Service, Ingress, ConfigMap, HorizontalPodAutoscaler,
  Job, or StatefulSet, as the README's manifest rules allow.
- It may not use a **Secret created by the chart or by `generated-secrets`**. No Secret value lives in Git, and ArgoCD
  has no equivalent of the generated-secrets step. A Secret the platform or an operator creates (for example
  CloudNativePG's `<app>-pg-app`) is fine. An app that needs its own generated Secret stays on push for now.
- It may not need anything the `apps` project refuses: cluster-scoped objects, Namespaces, RBAC, Secrets.
  `linux-quiz` (database cluster plus generated Secret) stays on push until checked. `hpa-demo`'s read-only account
  (ServiceAccount, Role) is created by onboarding, not by the chart, so it can use ArgoCD.
- An app uses **one** method. Never `kubectl apply` an ArgoCD app by hand: UAT undoes it, PRD turns OutOfSync.

## Steps for a new ArgoCD app

1. **Pick the method.** If the app breaks any rule above, use push (README, "Adding an app") and stop.
2. **Create the folder** by copying `apps/dreadnought`: `app/` (Dockerfile, tests), `chart/`, `README.md`. No `k8s/`
   folder (an app has `k8s/` or `chart/`, never both).
3. **Write the chart** so `scripts/chart-check.sh` passes: chart name equals the folder name; `image` is a required value
   with no default (`required "..." .Values.image`); the Ingress host comes from the value `ingress.host`; at least 2
   replicas spread over the workers (`topologySpreadConstraints`, `kubernetes.io/hostname`, `DoNotSchedule`); no `Secret`,
   no `namespace:`, no `nodeSelector`; only the allowed kinds; `values-uat.yaml` and `values-prd.yaml` exist; every object
   has the metadata annotation `argocd.argoproj.io/sync-options: Prune=false` (checked once `argocd.yaml` exists).
4. **Open the PR.** CI renders the chart for both environments and builds the image. Merge. The first merge builds and
   pushes the image but deploys nothing yet: there is no `argocd.yaml`.
5. **Seed the config repo.** In `devops-projects-env`, add `uat/<app>/image.yaml` and `prd/<app>/image.yaml`, each one
   line `image: ghcr.io/zulhardy-lab/<app>:sha-<the tag CI pushed>` (look it up in the package's page on GitHub).
   Open it as a pull request there; the owner merges it. Without these files the Application shows a
   `ComparisonError` (missing values file). After that, Image Updater keeps the tags current by itself.
6. **Opt in.** Add `apps/<app>/argocd.yaml` containing `app: <app>`, in a PR to `devops-projects`. After the merge the
   ApplicationSet creates `<app>-uat` and `<app>-prd`. If the namespaces do not exist yet, the first sync retries
   until onboarding has created them (the `apps` workflow still onboards ArgoCD apps).
7. **Check.** In the ArgoCD UI: `<app>-uat` is Synced and Healthy; `<app>-prd` is Synced after its first Sync (press it
   as `approver`). The app answers at its hosts (`<app>.192.168.0.120.nip.io` for uat, `.121` for prd).

## Day to day

- **A new build** reaches UAT by itself. PRD shows OutOfSync: read the diff, compare the tag with the one UAT runs,
  then Sync as `approver`. PRD gets the newest build, which is not always the one UAT ran.
- **Sync dialog on PRD:** leave Prune, Force and Replace unticked (and the chart's `Prune=false` annotation backs that up).
- **A chart change** (merged to `main`) also shows as OutOfSync in PRD and syncs in UAT.
- **Roll back PRD** with History and Rollback in ArgoCD (works for `approver`; tried on `dreadnought-prd`, a two-source
  Application, 2026-12-06; leave Prune off). The app then shows OutOfSync against Git: make Git agree by reverting the
  tag commit in the config repo (a pull request there), then Sync. A PRD Application that was deleted and recreated has an
  empty History, so there is nothing to roll back to until it has been synced again. To roll back UAT, use Git (auto-sync is on, so the button is off). For a bad *build*, revert the code on `main`.
- **Stop the app from deploying.** Delete `apps/<app>/argocd.yaml` (a PR): the app returns to the push pipeline, the
  Applications go away, and the workloads keep running. `deploy.disabled` still stops everything. Deleting the
  Application by hand does not stop it: the ApplicationSet creates it again from Git.

## For an AI agent working here

- The platform side (project, ApplicationSet, Image Updater, accounts) is private-homelab's. A change there is a
  private-homelab PR with platform approval, never a workaround in this repo.
- Never create, print or store a credential (the GitHub App key, the `approver` password). The owner does.
- Never merge or approve a PR, and never press Sync or sync an Application for the owner.
- Never edit the config repo by hand to "fix" a tag without telling the owner: Image Updater writes it and a manual
  edit shows in Git history as the source of a deploy.
- Update `docs/changelog/changelog.md` for the app and `docs/changelog/bugfixes.md` for any fix.
