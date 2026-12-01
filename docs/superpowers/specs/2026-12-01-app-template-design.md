# Design: Python app template (`apps/template/`)

Date: 2026-12-01. Status: **approved** (2026-12-01). Size: small change.

## Why

Starting a new app should be: copy one folder, change what the app does, open a pull request. The pipeline
then takes it to DEV, and to PRD after the manual approval.

## What gets added

```
apps/template/
  README.md                how to create a new app from this folder (below), then how to run and test it
  app/server.py            Python standard library only: serves static/ and answers /healthz
  app/static/index.html    one-page "it works" site
  app/static/app.css
  app/Dockerfile           same pinned Python base image as the other apps, runs as non-root
  k8s/10-deployment.yaml   one pod, resource limits, health probes, locked-down security settings
  k8s/20-service.yaml
  k8s/30-ingress.yaml
  tests/test_server.py     unit tests for the server
  tests/integration.sh     checks a running container (also the smoke test after each deploy)
```

The server and Kubernetes files follow `apps/dreadnought`, which already passes the pipeline.

## Pipeline changes

| File | Change | Why |
|---|---|---|
| `scripts/deploy.sh` | Replace `APP_NAME` in the Kubernetes files with the folder name | A copy needs no renaming in `k8s/` |
| `scripts/changed-apps.sh` | New mode `releasable`: removes `template` from a list of apps | The template must never be published or deployed |
| `.github/workflows/apps.yml` | The `detect` job runs the app list through `releasable` | Applies the rule after merge and on manual runs |

PR checks are unchanged, so the template is unit-tested, built, integration-tested and scanned whenever it or
the shared pipeline files change. The name `template` becomes reserved: no real app can use it.

Also updated: root `README.md` (the "Add your own project" section points to the template, and the placeholder
table gains `APP_NAME`) and `docs/changelog/changelog.md`.

These are build and deploy pipeline changes, which the repository rules require approval for. Approving this
design is that approval.

## Create a new app (goes into `apps/template/README.md`)

Replace `my-app` with your app's name: lowercase letters, digits and `-`, up to 40 characters; not `template`,
`default`, `openbao` or `kube-*`. Run the commands from the repository root.

1. Start a branch: `git switch -c feat/my-app`
2. Copy the template: `Copy-Item -Recurse apps/template apps/my-app`
3. Make it yours: edit `app/` (the page and the server) and the tests to match. Replace `README.md` with a
   description of your app. Nothing in `k8s/` needs changing.
4. If you add files the server needs, add a `COPY` line for them in `app/Dockerfile`.
5. Try it: `python apps/my-app/app/server.py`, then open <http://127.0.0.1:8080>.
6. Test it: `python -m unittest discover -s apps/my-app/tests`
7. Add your app to the project table in the root `README.md`, and an entry in `docs/changelog/changelog.md`.
8. Stage the files, then mark the integration test as executable. Windows doesn't do this by itself, and the
   PR check fails without it:
   - `git add apps/my-app README.md docs/changelog/changelog.md`
   - `git update-index --chmod=+x apps/my-app/tests/integration.sh`
9. Commit, push and open a pull request. Wait for `lint` and `quality` to pass, then merge.
10. **DEV deploys by itself.** In **Actions** → **apps**, wait for `deploy-dev`, then open
    `http://my-app.192.168.0.104.nip.io`.
11. **PRD waits for you.** In the same run, choose **Review deployments**, tick `prd` and approve. Then open
    `http://my-app.192.168.0.103.nip.io`.

The addresses work on the home network only. To merge without deploying yet, add a file
`apps/my-app/deploy.disabled` with a short reason, and delete it when ready.

## Approaches considered

| Approach | Trade-off | Decision |
|---|---|---|
| `apps/template/`, excluded by name from publishing and deploying | Two small script changes and one workflow line; the name is reserved | **Chosen**: the location you suggested, and PR checks keep it working |
| `apps/_template/` | Docker image names can't start with `_`, so the test scripts and PR workflow would need changes too | Rejected. This was my earlier suggestion |
| `templates/app/` | No pipeline change, but nothing tests it | Rejected: it could break unnoticed |
| `apps/template/` with `deploy.disabled` | No pipeline change, but the image is still published and every copy starts with deploys off | Rejected |

## Not included

A database, secrets, extra Python packages, autoscaling, other languages, or a script that does the copying.

## Effect of merging

Because `scripts/` and `.github/` change, the pipeline redeploys `hpa-demo` and `dreadnought` to DEV with their
existing images, and asks for PRD approval as usual.

## How it will be checked

- Template unit tests, container build and integration test pass locally.
- `releasable` removes `template` and keeps the other apps.
- A test copy with a different name renders its Kubernetes files with that name and no `APP_` placeholders left.
- Lint and the PR checks pass.
