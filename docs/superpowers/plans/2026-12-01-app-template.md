# Python App Template Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A folder `apps/template/` that can be copied to start a new Python app which passes the pipeline.

**Architecture:** A standard-library web server with Kubernetes files that use an `APP_NAME` placeholder, filled in
by `scripts/deploy.sh`. The pipeline tests the template on pull requests; a new `releasable` filter in
`scripts/changed-apps.sh` keeps it from being published or deployed.

**Tech Stack:** Python 3.13 standard library, Docker, Kubernetes (k3s, Traefik), Bash, GitHub Actions.

**Spec:** `docs/superpowers/specs/2026-12-01-app-template-design.md`

## Global Constraints

- No new packages, database, secrets or autoscaling.
- The reserved name is exactly `template`.
- Follow `apps/dreadnought` for the server, Dockerfile, manifests and tests, including the pinned base image digest,
  user `10001`, port `8080` and the pod security settings.
- Pipeline changes are limited to `scripts/deploy.sh`, `scripts/changed-apps.sh`, `.github/workflows/apps.yml`.
- Work on branch `feat/app-template`. No commit or push until the user asks; never add AI co-author trailers
  (`docs/agent-rules/repository-rules.md`).

## Review Focus

- An app whose name only contains the word (`my-template`, `templates`) is still published and deployed.
- Existing apps' rendered manifests are identical before and after the `APP_NAME` change.
- A manual run for `template` or `all` publishes and deploys nothing for the template.
- A copy made on Windows keeps working: the README's `git update-index --chmod=+x` step is correct and present.
- A copied app that only changes its page text still passes the integration test.

---

### Task 1: Keep the template out of releases

**Files:**
- Modify: `scripts/changed-apps.sh`
- Modify: `.github/workflows/apps.yml` (job `detect`, step `list`, and the header comment)

**Interfaces:**
- Produces: `changed-apps.sh releasable JSON` prints the JSON list without the entry `template`.

- [ ] **Step 1: Run the check and see it fail**

Run: `bash scripts/changed-apps.sh releasable '["template","my-template","templates","hpa-demo"]'`
Expected: `unknown mode releasable`, exit 1.

- [ ] **Step 2: Add the `releasable` mode**, same style as `deployable`, matching the whole name only. Document it in
  the script's header comment.

- [ ] **Step 3: Run the checks**

The command above prints `["hpa-demo", "my-template", "templates"]`.
`releasable '["template"]'` and `releasable '[]'` print `[]`.

- [ ] **Step 4: In `apps.yml`**, pass `apps` through `releasable` before `deployable` is computed and before it is
  written to the step outputs. This covers both push and manual runs. `pr-checks.yml` stays unchanged.

### Task 2: `APP_NAME` placeholder

**Files:**
- Modify: `scripts/deploy.sh`

**Interfaces:**
- Produces: every `APP_NAME` in a numbered manifest becomes the app's folder name.

- [ ] **Step 1: Save the current rendering** of both existing apps. Run `deploy.sh` for `hpa-demo` and `dreadnought`
  with a stand-in `kubectl` (a script in the scratchpad, first on `PATH`, that prints stdin for `apply` and nothing
  otherwise) and `APP_IMAGE=example/image:1`. Keep the output in the scratchpad.

- [ ] **Step 2: Add the substitution** to the `sed` call and list it in the header comment.

- [ ] **Step 3: Render again.** Expected: output identical to step 1 (`diff` prints nothing).

### Task 3: The template app

**Files:**
- Create: `apps/template/app/server.py`, `app/static/index.html`, `app/static/app.css`, `app/Dockerfile`
- Create: `apps/template/k8s/10-deployment.yaml`, `20-service.yaml`, `30-ingress.yaml`
- Create: `apps/template/tests/test_server.py`, `tests/integration.sh`

**Interfaces:**
- Consumes: `APP_NAME` from Task 2, plus `APP_IMAGE` and `APP_INGRESS_HOST`.
- Produces: `make_server(host: str, port: int) -> ThreadingHTTPServer`, `Handler`, `STATIC`; environment variables
  `HOST` (default `127.0.0.1`) and `PORT` (default `8080`).

- [ ] **Step 1: Write `tests/test_server.py`** with the same loading and `get` helper as dreadnought's, and:
  - `test_healthz`: `/healthz` returns `(200, "ok")`.
  - `test_page_has_security_headers`: `/` returns 200, a body containing `<title>`, `Content-Security-Policy`
    containing `default-src 'self'`, `X-Content-Type-Options` equal to `nosniff`.
  - `test_stylesheet_is_served_as_css`: `/app.css` returns 200 with a `Content-Type` starting `text/css`.
  - `test_no_directory_listing_and_nothing_outside_static`: `/../server.py`, `/%2e%2e/server.py`, `/server.py`
    return 404.

- [ ] **Step 2: Run it and see it fail**

Run: `python -m unittest discover -s apps/template/tests -v`
Expected: error, `server.py` not found.

- [ ] **Step 3: Write the server, page and stylesheet.** The page says the app works and that the file to edit is
  `app/static/index.html`.

- [ ] **Step 4: Run the tests.** Expected: 4 tests, `OK`.

- [ ] **Step 5: Write `tests/integration.sh`** (`BASE_URL [HOST_HEADER]`): `/healthz` is `ok`; `/` is 200 and
  `text/html`; `/does-not-exist` is 404; prints `PASS`. It must not depend on the page's text.

- [ ] **Step 6: Write the Dockerfile and manifests.** Names, labels, selectors and the Ingress backend use
  `APP_NAME`.

- [ ] **Step 7: Stage the template and set the executable bit**

Run: `git add apps/template` then `git update-index --chmod=+x apps/template/tests/integration.sh`
Expected: `git ls-files -s apps/template/tests/integration.sh` starts with `100755`.

- [ ] **Step 8: Build and integration-test**

Run: `bash scripts/integration-test.sh template`
Expected: `PASS`. If Docker is not available, run `integration.sh` against `python apps/template/app/server.py`
and report that the container was not tested.

### Task 4: Instructions and records

**Files:**
- Create: `apps/template/README.md`
- Modify: `README.md` ("Add your own project", the placeholder table, "What's in this repo")
- Modify: `docs/changelog/changelog.md` (under "Added")

- [ ] **Step 1: Write the template README** from the spec's section "Create a new app" (all 11 steps, with commands
  in fenced `powershell` blocks), followed by run and test instructions.

- [ ] **Step 2: Update the root README**: link the template, add the `APP_NAME` row, add `template` to the names an
  app can't use, and note that `apps/template` is not published or deployed.

- [ ] **Step 3: Add the changelog entry**: purpose, behaviour, constraints.

- [ ] **Step 4: Rehearse the instructions.** In a temporary clone in the scratchpad (with the working changes), run
  the README's copy, test and `chmod` steps for `my-app`. Expected: tests pass; `git ls-files -s` shows `100755`;
  rendering with the stand-in `kubectl` contains `my-app` and no `APP_` text;
  `changed-apps.sh releasable "$(bash scripts/changed-apps.sh dispatch all)"` includes `my-app` and not `template`.

- [ ] **Step 5: Run lint**

Run: `bash scripts/lint.sh` (install nothing; report any tool that is missing)
Expected: `All checks passed.`
