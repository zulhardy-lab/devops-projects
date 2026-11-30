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

Mini-projects/apps repository. Deploy-only: it has no Ansible
provisioning of its own and never touches VM/cluster setup — that
lives in `homelab`.

## Layout

- One folder per app under `apps/<app>/`.
- Pipeline is deploy-only: `pr-checks.yml` (lint/validate on PR) and
  `apps.yml` (deploy on merge, using `homelab`'s `projects-check` /
  `projects-dev` / `projects-prd` roles).
- Images are published to `ghcr.io/zulhardy-lab/<app>`.
- Deploys run on the shared self-hosted org runner on `ops01`
  (labels `self-hosted`/`homelab`/`ops01`) — registered in `homelab`,
  not here.
- Environments: `dev` (no reviewers) and `prd` (reviewer required,
  no admin bypass); both deploy from `main` only.
- An app is onboarded (namespace, deployer account, OpenBao role) by
  adding it to `homelab`'s `homelab_apps` list — that change needs
  platform approval and happens in the `homelab` repo, not here.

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
