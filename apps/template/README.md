# App template

A small working Python web app to copy when you start a new app: a one-page site, a health check, a container
image, Kubernetes files and tests. Python standard library only.

The pipeline tests this folder on pull requests but **never publishes or deploys it**.

## Create a new app

Replace `my-app` with your app's name: lowercase letters, digits and `-`, up to 40 characters; not `template`,
`default`, `openbao` or `kube-*`. Run the commands from the repository root.

**1. Start a branch.**

```powershell
git switch -c feat/my-app
```

**2. Copy the template.**

```powershell
Copy-Item -Recurse apps/template apps/my-app
```

**3. Make it yours.** Edit `app/` (the page and the server) and the tests to match. Replace this `README.md` with
a description of your app. Nothing in `k8s/` needs changing: the pipeline fills in the app's name.

**4. Add new files to the image.** If the server needs files outside `app/static/`, add a `COPY` line for them in
`app/Dockerfile`.

**5. Try it,** then open <http://127.0.0.1:8080>. Stop it with Ctrl+C.

```powershell
python apps/my-app/app/server.py
```

**6. Test it.**

```powershell
python -m unittest discover -s apps/my-app/tests
```

**7. Record it.** Add your app to the project table in the root `README.md`, and an entry in
`docs/changelog/changelog.md`.

**8. Stage the files and mark the integration test as executable.** Windows doesn't do this by itself, and the PR
check fails without it.

```powershell
git add apps/my-app README.md docs/changelog/changelog.md
```

```powershell
git update-index --chmod=+x apps/my-app/tests/integration.sh
```

**9. Commit, push and open a pull request.** Wait for `lint` and `quality` to pass, then merge.

```powershell
git commit -m "feat: add my-app"
```

```powershell
git push -u origin feat/my-app
```

**10. DEV deploys by itself.** On GitHub open **Actions** → **apps**, wait for `deploy-dev`, then open
`http://my-app.192.168.0.104.nip.io`.

**11. PRD waits for you.** In the same run choose **Review deployments**, tick `prd` and approve. Then open
`http://my-app.192.168.0.103.nip.io`.

The addresses work on the home network only. To merge without deploying yet, add a file
`apps/my-app/deploy.disabled` with a short reason, and delete it when you're ready.

## Run and test

Needs Python 3. There are no packages to install.

| What | Command (from the repository root) |
|---|---|
| Run | `python apps/<name>/app/server.py` |
| Unit tests | `python -m unittest discover -s apps/<name>/tests` |
| Integration test (needs Docker and Bash) | `bash scripts/integration-test.sh <name>` |

## What's where

| Path | What it holds |
|---|---|
| `app/server.py` | The web server: serves `app/static/` and answers `/healthz` |
| `app/static/` | The page and its look |
| `app/Dockerfile` | The container image |
| `k8s/` | Deployment, Service and Ingress |
| `tests/` | Server tests and the integration test |

The rules your app has to follow are in the root [README](../../README.md#rules-for-your-kubernetes-files).
