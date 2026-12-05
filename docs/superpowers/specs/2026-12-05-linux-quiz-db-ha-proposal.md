# Proposal: linux-quiz survives the loss of a worker

Status: **approved** (option A), 2026-12-05. Implemented by private-homelab#13 (platform) and the devops-projects
PR that adds `apps/linux-quiz/k8s/10-db-cluster.yaml`; where the build differs from this text, §9 says how.

## 1. What happened

In UAT, the worker running `linux-quiz-db-0` was shut down. The app failed and stayed down until that worker came
back. This is the documented v1 exception ("If the pod's node goes down, the app waits until it is back",
`apps/linux-quiz/k8s/10-db-statefulset.yaml`), and the test confirmed it.

The failure happens in three steps:

1. **The data lives on one node.** The PVC uses k3s `local-path`, the only StorageClass in the cluster. The volume is
   a directory on one worker's disk, and its PV has node affinity to that worker. A new Postgres pod can only start
   there.
2. **The StatefulSet waits for the old pod.** When a node stops answering, Kubernetes evicts its pods after 30 s
   (`node_failure_toleration_seconds` in private-homelab). That is why the app's Deployment pods move. A StatefulSet
   pod is different: it stays `Terminating` until the kubelet confirms it stopped, because a StatefulSet promises at
   most one `linux-quiz-db-0`. Even with shared storage, nothing would start until someone deleted the pod by force
   or tainted the node `node.kubernetes.io/out-of-service`.
3. **The app depends on the database.** `/readyz` checks the database, so both app pods go NotReady and the Ingress
   returns 503. The app pods themselves were fine.

So the fix is a database that has a second copy of the data on another worker and switches to it automatically.
Making the app pods sturdier would not help.

## 2. Goal and limits

**Goal:** when any one worker (k8s01, k8s02 or k8s03) is shut down or crashes, linux-quiz keeps serving reads and
writes within about a minute, without anyone acting by hand, and loses no answers that were already confirmed.

**Non-goals:**
- Surviving the loss of master01. That takes down the control plane, OpenBao and the pipeline anyway.
- Surviving two workers lost at once.
- Backups. They are still needed, but they are a separate proposal (§7).

**Constraints:**
- Each worker has 2 GB RAM and 4 vCPU.
- `local-path` is the only storage.
- App deploy accounts can only create the kinds `homelab-app-deployer` allows. A new kind needs a private-homelab
  change and platform approval.
- The deploy accounts cannot delete anything.
- UAT and PRD share the same three workers.

## 3. Options

| | Option | How it survives a worker loss | Cost on 2 GB workers | Verdict |
|---|---|---|---|---|
| **A** | **CloudNativePG operator**, with 2 Postgres instances per environment on `local-path` and streaming replication | The replica on another worker is promoted. The `-rw` Service follows the new primary. | Operator about 100–200 MB, once per cluster. One extra Postgres pod per environment. | **Recommended** |
| B | Replicated block storage (Longhorn) under the existing single Postgres pod | The volume has copies on other nodes, and the pod restarts elsewhere | Longhorn runs a manager and engine on every node (several hundred MB each) plus iSCSI. Too heavy for 2 GB. Still needs the out-of-service taint (§1 step 2), so recovery takes minutes and is not automatic. | Rejected |
| C | Hand-built replication: a 2-pod StatefulSet with Patroni | Patroni elects a new leader | Patroni needs write access to the Kubernetes API from the database pods, which goes against the app's no-API-token rule. It is the same job as A, done by hand. | Rejected |
| D | Postgres outside Kubernetes, on master01, installed by private-homelab's Ansible | A worker loss doesn't touch it | Cheapest and simplest. But apps would then depend on master01 for serving, which they don't today: running pods keep serving while the control plane is down. master01 already carries k3s, OpenBao, the runner and Prometheus in 4 GB. The database leaves devops-projects' control. | Viable fallback |
| E | Degrade gracefully: serve the question bank read-only while the database is down | It doesn't. It only softens the outage. | Real app work, for a partial result | Not on its own |

**Why A:** it is the only option that meets the goal automatically, keeps the database inside Kubernetes and inside
this repo, and fits in the memory. It also matches what the homelab is for, which is practising how this is done on
real clusters.

## 4. The recommended design (option A)

### 4.1 Platform (private-homelab, needs platform approval)

1. **Install the CloudNativePG operator.** Pin the version and use the manifest checksum, like the other components
   in `ansible/files/k8s/`. It runs in its own namespace `cnpg-system` with 1 replica. If its node dies, it is
   rescheduled within 30 s like any Deployment.
2. **Let app deployers manage Postgres clusters.** Add a rule to `homelab-app-deployer`:
   `postgresql.cnpg.io` → `clusters`, with verbs get, list, watch, create, update and patch.
   No delete, same as every other kind.
3. **Limit what an app's `Cluster` may set.** Add a ValidatingAdmissionPolicy, like the existing
   `homelab-app-onboarder` policy, that refuses:
   - `enableSuperuserAccess: true`;
   - `bootstrap.initdb.postInitSQL` and the other `*SQL` hooks;
   - `externalClusters` to anything outside the namespace;
   - more than 3 instances;
   - storage above a set limit.

   Without this, a deploy account could use the operator to run SQL as a superuser. (Built differently; see §9.)
4. Run Trivy over the new manifests. Add any accepted findings to `.trivyignore.yaml` with a statement, as for
   KSV-0041.

### 4.2 linux-quiz (this repo)

1. **Replace `10-db-statefulset.yaml` and `20-db-service.yaml` with one `Cluster`:**
   - `instances: 2`, image pinned by digest (Postgres 17), `storage.storageClass: local-path`, `size: 5Gi`;
   - database `linuxquiz`, owner `linuxquiz`;
   - `affinity.enablePodAntiAffinity: true` with `podAntiAffinityType: required` and
     `topologyKey: kubernetes.io/hostname`, so the two instances are always on different workers;
   - requests and limits equal to today's (50m and 128Mi, up to 500m and 512Mi);
   - **synchronous replication**, `method: any`, `number: 1`, `dataDurability: preferred`. A confirmed answer is
     then on both workers, and writes still work while only one instance is left. Verify the field names against
     the pinned CNPG version.

   This is still the documented exception to the 2-replica rule, but now it is 2 instances.
2. **Connection.** The app connects to `linux-quiz-db-rw`, the primary Service that CNPG keeps up to date, instead of
   `linux-quiz-db`. CNPG creates the Secret `linux-quiz-db-app` with the app user's password. The app reads it with
   `secretKeyRef`, as now. The deploy accounts still never read it. The `linux-quiz-db password` line leaves
   `generated-secrets`.
3. **Reconnecting after a failover.** `pool_pre_ping` is already on. Add `connect_timeout` (5 s) to
   `DATABASE_URL`, so a request during failover fails fast instead of hanging.
4. **`deploy.sh`.** After applying the manifests, wait for the cluster to be healthy:
   `kubectl wait cluster.postgresql.cnpg.io/<app>-db --for=condition=Ready`. Only then wait for the app rollout.
   This is generic: it runs only if the app has a `Cluster`.
5. **Tests.** Update `test_manifests.py` for the `Cluster`:
   - 2 instances;
   - required anti-affinity;
   - synchronous replication on;
   - no superuser access;
   - image pinned by digest.

### 4.3 Moving the existing data

- **UAT:** start fresh. It holds only test visitors.
- **PRD:** if it has real learners when this lands, dump the data with a one-off `pg_dump` from `linux-quiz-db-0` and
  load it with `pg_restore` into the new primary. This is done by a platform admin, because deploy accounts can't
  exec into pods. Otherwise, start fresh.
- **Cleanup:** the old StatefulSet, Service and PVC must be deleted by a platform admin (deploy accounts can't
  delete). Write this as a short runbook in the linux-quiz README.

## 5. What a worker loss looks like afterwards

| Lost worker runs | What happens | Expected outage |
|---|---|---|
| The replica | The primary keeps serving. Synchronous writes fall back to one copy (`preferred`). When the worker returns, the replica catches up. | None |
| The primary | CNPG sees the primary is unreachable, promotes the replica and points `-rw` at it. The app's next connection goes to the new primary. When the old worker returns, its instance rejoins as a replica (`pg_rewind`). | Measure it. Expect well under a minute. |
| One app pod | The other app pod serves. The lost one is recreated on another worker after 30 s. | None |

**Acceptance test.** Do this in UAT, repeated with the worker holding the primary, the worker holding the replica,
and the worker holding neither:
- shut down the worker;
- check that answering a question works again within 60 s;
- check that an answer confirmed before the shutdown is still there;
- check that the cluster returns to 2 healthy instances after the worker is back.

## 6. Risks and costs

- **Memory.** Per environment this adds one more Postgres pod (128 Mi request, up to 512 Mi), plus the operator
  once. Before starting, check `kubectl top nodes` with UAT and PRD both running. If a worker would go above about
  80 % of its 2 GB, lower the Postgres limits, or run 2 instances in PRD only (UAT would keep today's behaviour).
- **Failover is asynchronous at the edge.** With `dataDurability: preferred`, if the primary dies while it was
  writing alone (the replica already lost), the last answers could be lost. That needs two failures in a row, which
  is acceptable here.
- **A new platform component to keep up to date:** the operator version and its CRDs. It is upgraded by
  private-homelab like the other pinned components.
- **Split brain** is handled by CNPG fencing. The old primary does not accept writes when it returns. It is still
  worth checking in the acceptance test.

## 7. Follow-ups (not in this proposal)

- **Backups.** CNPG can back up to S3-compatible storage (for example MinIO on master01), with point-in-time
  recovery. That would close the "no backups in v1" gap. It needs object storage that the platform doesn't have yet.
- Use the same pattern for other apps that need a database (`profile-page` uses SQLite on one volume and has the
  same single-worker problem).

## 8. Order of work

1. private-homelab PR: operator, deployer RBAC, admission policy, docs. Needs platform approval.
   `homelab.yml` applies it.
2. devops-projects PR: linux-quiz `Cluster`, connection change, `deploy.sh` wait, tests, README runbook,
   changelog.
3. Platform admin removes the old StatefulSet, Service and PVC in UAT, and in PRD after any data move.
4. Run the acceptance test in UAT, then approve PRD.

## 9. As built (differences from the text above)

- **Names.** The Cluster is `linux-quiz-pg` (not `linux-quiz-db`), so it can't be confused with the old StatefulSet,
  which stays until an admin deletes it. The app connects to `linux-quiz-pg-rw` and reads the Secret
  `linux-quiz-pg-app`. `apps/linux-quiz/generated-secrets` is removed (no generated Secret is needed any more);
  the generic generated-secrets step in `deploy.sh` stays for other apps.
- **Admission policy (§4.1 step 3).** `homelab-app-postgres` refuses:
  - superuser access;
  - SQL run as the superuser;
  - copying data in or out: `recovery`, `pg_basebackup`, `import`, `externalClusters`, `replica`, `backup`,
    `plugins`;
  - `pg_hba`, `pg_ident`, `ldap` and `shared_preload_libraries`;
  - `managed` (roles, Services).

  It does **not** cap instances or storage size: deployers can already create StatefulSets and PVCs of any size,
  so a cap there would protect nothing.
- **Image.** CloudNativePG's `ghcr.io/cloudnative-pg/postgresql:17.12-minimal-trixie`, pinned by digest. The
  minimal variant has no backup tools; backups are refused anyway.
- **`deploy.sh`.** It waits for every Cluster in the namespace to be Ready, with a 300 s timeout, before the app
  rollout. The timeout keeps the deploy within the pipeline's 10-minute token.
- **Moving the data** (§4.3) is a runbook in `apps/linux-quiz/README.md`.
