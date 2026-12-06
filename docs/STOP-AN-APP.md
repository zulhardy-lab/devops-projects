# Stopping an app from deploying

How to pause an app so no merge deploys it, and how to start it again. Do all of it in a pull request.

An app is deployed by **one** method:

- **Push** (the default): the `apps` workflow runs `kubectl apply` after a merge.
- **ArgoCD**: the app has `apps/<app>/argocd.yaml`, and ArgoCD deploys it.

Two files control this:

| File | Effect |
|---|---|
| `apps/<app>/argocd.yaml` | Opts the app in to ArgoCD. The ApplicationSet only looks for this exact name, so a renamed file does not count |
| `apps/<app>/deploy.disabled` | Stops the `apps` workflow from onboarding and deploying the app. It is still tested, scanned and built. Put a line inside saying why |

## An app deployed by push

Add `apps/<app>/deploy.disabled`. To start again, delete it.

## An app deployed by ArgoCD

Do **both** in one pull request:

1. Rename `apps/<app>/argocd.yaml` to `apps/<app>/argocd.yaml.disable`. ArgoCD stops deploying it and the two
   Applications (`<app>-uat`, `<app>-prd`) disappear.
2. Add `apps/<app>/deploy.disabled`. Without it the app falls back to the push method, and the next merge deploys it again.

One alone is not enough: renaming without `deploy.disabled` hands the app to the push pipeline, and `deploy.disabled`
without the rename changes nothing for ArgoCD (the check also refuses both files being active together).

**What stays as it is:** the pods, Service, Ingress and volumes keep running. Nothing is deleted. To stop the pods too,
after the merge:

```bash
kubectl -n <app>-uat scale deploy --all --replicas=0
```

```bash
kubectl -n <app>-prd scale deploy --all --replicas=0
```

An app with a HorizontalPodAutoscaler (`hpa-demo`) brings its pods back to the autoscaler's minimum, so delete the
autoscaler as well: `kubectl -n <app>-uat delete hpa <app>` (and `-prd`).

## Starting again

In a pull request, delete `apps/<app>/deploy.disabled` and rename `apps/<app>/argocd.yaml.disable` back to
`apps/<app>/argocd.yaml`. The ApplicationSet creates the Applications again: UAT syncs by itself; PRD shows OutOfSync until
the `approver` presses Sync. A recreated PRD Application has an empty History, so there is nothing to roll back to
until it has been synced once more. The image tag files in `devops-projects-env` are kept, so nothing needs seeding.

## Do not

- Delete an Application in the ArgoCD UI to stop an app: the ApplicationSet creates it again from Git.
- Scale down with `kubectl` and leave the files as they are: UAT heals itself back, and a push deploy resets the count.

See also: `docs/agent-rules/apps-on-argocd-rules.md` (moving an app to ArgoCD) and the README, "Switching deploys off
and on".
