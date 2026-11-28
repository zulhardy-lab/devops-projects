# Agent Instructions — devops-projects

Coding, security, repository, and Azure/Terraform standards for this
repository are defined in the project's shared rule files
(`coding-rules.md`, `security-rules.md`, `repository-rules.md`,
`azure-terraform-rules.md`) and apply here without repetition. This
file holds only what is specific to the `devops-projects` repository.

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
