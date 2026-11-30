# Agent Instructions — devops-projects

This file is the entry point for AI agents working in this
repository. Shared, repo-agnostic standards live in
`docs/agent-rules/` and apply in full; this file holds only what is
specific to the `devops-projects` repository.

## Shared standards

Read these first — they are not restated below.

| File | Covers |
|---|---|
| [`docs/agent-rules/coding-rules.md`](docs/agent-rules/coding-rules.md) | Engineering principles: correctness, simplicity, surgical changes, testing, error handling, code review |
| [`docs/agent-rules/security-rules.md`](docs/agent-rules/security-rules.md) | Secrets, credentials, authentication, input validation, least privilege, logging |
| [`docs/agent-rules/repository-rules.md`](docs/agent-rules/repository-rules.md) | Git workflow, PR process, commit authorship, CI/CD change approval |
| [`docs/agent-rules/azure-terraform-rules.md`](docs/agent-rules/azure-terraform-rules.md) | Terraform/Azure operating mode, restrictions, region/tags, cost controls, PR requirements for infra changes |
| [`docs/agent-rules/project-knowledge.md`](docs/agent-rules/azure-terraform-rules.md) | Preserve project knowledge and reduce regressions when making changes. |

## Purpose

Mini-projects/apps repository. It has no Ansible provisioning of its
own and never touches VM/cluster setup — that lives in `homelab`. It
onboards and deploys its own apps, within limits the homelab sets.

## Layout

- One folder per app under `apps/<app>/`.
- Pipeline: `pr-checks.yml` (lint/validate on PR) and `apps.yml`
  (onboard + deploy on merge, using `homelab`'s OpenBao login roles
  `projects-onboard` / `projects-dev` / `projects-prd`).
- Images are published to `ghcr.io/zulhardy-lab/<app>`.
- Deploys run on the shared self-hosted org runner on `ops01`
  (labels `self-hosted`/`homelab`/`ops01`) — registered in `homelab`,
  not here.
- Environments: `dev` (no reviewers) and `prd` (reviewer required,
  no admin bypass); both deploy from `main` only.
- Adding an app is just a folder under `apps/<app>/` (without
  `deploy.disabled`); no `homelab` PR. The `apps.yml` job `onboarded`
  runs `homelab`'s `scripts/onboard-app.sh` (checked out from
  `homelab` main into `.homelab/`) as the Kubernetes account
  `app-onboarder`, which the homelab restricts (RBAC + admission policy
  `homelab-app-onboarder`) to the app's `<app>-dev`/`<app>-prd`
  namespaces and fixed accounts. What an app gets is decided in
  `homelab`; changing that still needs platform approval there.
- Deploys use the shared OpenBao roles `dev-deployer`/`prd-deployer`
  (no per-app roles). Never use the old `projects-check` or
  `<env>-<app>` roles.

## Change Tracking

All significant repository changes must be recorded in:

- `docs/changelog/changelog.md`
- `docs/changelog/bugfixes.md`

When making changes:
- New features go to "Added"
- Behavior changes go to "Changed"
- Defects go to "Fixed"
- Removed functionality goes to "Removed"

Bug investigations and remediations should also be recorded in `bugfixes.md`.
