"""The Kubernetes manifests follow the platform's rules (spec §2, §10)."""
from pathlib import Path

import yaml

K8S = Path(__file__).resolve().parent.parent / "k8s"
FILES = sorted(K8S.glob("[0-9][0-9]-*.yaml"))
DOCS = [(f.name, doc) for f in FILES for doc in yaml.safe_load_all(f.read_text(encoding="utf-8")) if doc]
ALLOWED_KINDS = {"Cluster", "Service", "Deployment", "Ingress"}


def by_kind(kind: str) -> list[dict]:
    return [doc for _, doc in DOCS if doc["kind"] == kind]


def walk(node):
    """Every (key, value) pair anywhere in a document."""
    if isinstance(node, dict):
        for key, value in node.items():
            yield key, value
            yield from walk(value)
    elif isinstance(node, list):
        for item in node:
            yield from walk(item)


def pod_spec(doc: dict) -> dict:
    return doc["spec"]["template"]["spec"]


def all_containers(doc: dict) -> list[dict]:
    spec = pod_spec(doc)
    return spec.get("initContainers", []) + spec["containers"]


def test_files_parse_and_kinds_allowed():
    assert [f.name for f in FILES] == ["10-db-cluster.yaml", "20-mailpit.yaml", "30-app-deployment.yaml",
                                       "40-app-service.yaml", "50-ingress.yaml"]
    assert {doc["kind"] for _, doc in DOCS} <= ALLOWED_KINDS


def deployment(name: str) -> dict:
    (found,) = [d for d in by_kind("Deployment") if d["metadata"]["name"] == name]
    return found


def test_no_namespace_or_node_pinning():
    for name, doc in DOCS:
        keys = {key for key, _ in walk(doc)}
        assert "namespace" not in keys, name
        assert not keys & {"nodeSelector", "nodeName"}, name


def test_app_deployment_spread():
    app = deployment("APP_NAME")
    assert app["spec"]["replicas"] == 2
    (spread,) = pod_spec(app)["topologySpreadConstraints"]
    assert spread["topologyKey"] == "kubernetes.io/hostname"
    assert spread["whenUnsatisfiable"] == "DoNotSchedule"
    assert spread["nodeTaintsPolicy"] == "Honor"
    assert spread["matchLabelKeys"] == ["pod-template-hash"]


def test_mailpit_single_replica_on_purpose():
    mailpit = deployment("APP_NAME-mailpit")
    assert mailpit["spec"]["replicas"] == 1
    # The reason is written down next to the number.
    text = (K8S / "20-mailpit.yaml").read_text(encoding="utf-8")
    assert "two replicas would split" in text
    (container,) = pod_spec(mailpit)["containers"]
    image = container["image"]
    assert image.startswith("docker.io/axllent/mailpit:v") and "@sha256:" in image, image
    env = {e["name"]: e["value"] for e in container["env"]}
    assert env["MP_WEBROOT"] == "mailpit"
    assert env["MP_DATABASE"] == "/data/mailpit.db"
    assert {"name": "data", "emptyDir": {}} in pod_spec(mailpit)["volumes"]
    assert {"name": "data", "mountPath": "/data"} in container["volumeMounts"]
    assert container["resources"] == {"requests": {"cpu": "10m", "memory": "32Mi"},
                                      "limits": {"cpu": "100m", "memory": "128Mi"}}


def test_mailpit_service():
    (service,) = [d for d in by_kind("Service") if d["metadata"]["name"] == "APP_NAME-mailpit"]
    assert {p["name"]: p["port"] for p in service["spec"]["ports"]} == {"smtp": 1025, "http": 8025}
    assert service["spec"]["selector"] == {"app": "APP_NAME-mailpit"}


def test_app_wiring():
    app = deployment("APP_NAME")
    spec = pod_spec(app)
    assert [c["image"] for c in all_containers(app)] == ["APP_IMAGE", "APP_IMAGE"]
    (init,) = spec["initContainers"]
    assert init["command"] == ["flask", "--app", "wsgi", "restock", "prepare"]
    container = spec["containers"][0]
    env = {e["name"]: e for e in container["env"]}
    assert env["REQUIRE_DATABASE"]["value"] == "true"
    assert env["DATABASE_URL"]["value"] == (
        "postgresql+psycopg://restock:$(DB_PASSWORD)@APP_NAME-pg-rw:5432/restock?connect_timeout=5")
    assert env["DB_PASSWORD"]["valueFrom"]["secretKeyRef"] == {"name": "APP_NAME-pg-app", "key": "password"}
    assert env["MANAGER_PASSWORD"]["valueFrom"]["secretKeyRef"] == {"name": "restock-manager", "key": "password"}
    assert env["SMTP_HOST"]["value"] == "APP_NAME-mailpit"
    assert env["SMTP_PORT"]["value"] == "1025"
    assert env["RESTOCK_ENV"]["value"] == "APP_ENV"
    assert env["RESTOCK_CONFIG"]["value"] == "production"
    # Only the web container runs the stock check; prepare must not.
    assert env["RUN_CHECKER"]["value"] == "true"
    assert "RUN_CHECKER" not in {e["name"] for e in init["env"]}
    # prepare needs the database and the manager password check (REQUIRE_DATABASE), like the app.
    assert {"DATABASE_URL", "DB_PASSWORD", "MANAGER_PASSWORD", "REQUIRE_DATABASE"} <= {e["name"] for e in init["env"]}
    assert container["readinessProbe"]["httpGet"]["path"] == "/readyz"
    assert container["livenessProbe"]["httpGet"]["path"] == "/healthz"


def test_db_cluster_survives_a_worker():
    (db,) = by_kind("Cluster")
    assert db["apiVersion"] == "postgresql.cnpg.io/v1"
    assert db["metadata"]["name"] == "APP_NAME-pg"
    spec = db["spec"]
    assert spec["instances"] == 2
    assert spec["affinity"] == {"enablePodAntiAffinity": True, "podAntiAffinityType": "required",
                                "topologyKey": "kubernetes.io/hostname"}
    assert spec["postgresql"]["synchronous"] == {"method": "any", "number": 1, "dataDurability": "preferred"}
    assert spec["storage"] == {"storageClass": "local-path", "size": "1Gi"}
    assert spec["bootstrap"] == {"initdb": {"database": "restock", "owner": "restock"}}


def test_db_cluster_image_pinned():
    (db,) = by_kind("Cluster")
    image = db["spec"]["imageName"]
    assert image.startswith("ghcr.io/cloudnative-pg/postgresql:17.") and "@sha256:" in image, image


def test_db_cluster_has_limits():
    (db,) = by_kind("Cluster")
    resources = db["spec"]["resources"]
    assert resources["requests"] == {"cpu": "50m", "memory": "128Mi"}
    assert resources["limits"] == {"cpu": "500m", "memory": "512Mi"}


# What private-homelab's admission policy homelab-app-postgres refuses (its docs/POSTGRES.md).
REFUSED_SPEC_FIELDS = {"superuserSecret", "externalClusters", "replica", "backup", "plugins", "managed"}
REFUSED_POSTGRESQL_FIELDS = {"pg_hba", "pg_ident", "ldap", "shared_preload_libraries"}


def test_db_cluster_passes_the_platform_policy():
    (db,) = by_kind("Cluster")
    spec = db["spec"]
    assert spec.get("enableSuperuserAccess", False) is False
    assert not REFUSED_SPEC_FIELDS & set(spec)
    assert not REFUSED_POSTGRESQL_FIELDS & set(spec.get("postgresql", {}))
    assert set(spec["bootstrap"]) == {"initdb"}
    assert not {k for k in spec["bootstrap"]["initdb"] if k.startswith("postInit") or k == "import"}


def test_ingress_routes():
    (ingress,) = by_kind("Ingress")
    assert ingress["spec"]["ingressClassName"] == "traefik"
    (rule,) = ingress["spec"]["rules"]
    assert rule["host"] == "APP_INGRESS_HOST"
    routes = [(p["path"], p["pathType"], p["backend"]["service"]["name"], p["backend"]["service"]["port"])
              for p in rule["http"]["paths"]]
    # The longer /mailpit prefix is listed before /.
    assert routes == [("/mailpit", "Prefix", "APP_NAME-mailpit", {"number": 8025}),
                      ("/", "Prefix", "APP_NAME", {"name": "http"})]


def test_no_literal_password():
    for name, doc in DOCS:
        for key, value in walk(doc):
            if key == "env":
                for entry in value:
                    if "PASSWORD" in entry["name"]:
                        assert "value" not in entry, (name, entry["name"])


def test_containers_locked_down():
    for doc in by_kind("Deployment"):
        assert pod_spec(doc)["automountServiceAccountToken"] is False
        assert pod_spec(doc)["securityContext"]["runAsNonRoot"] is True
        for container in all_containers(doc):
            security = container["securityContext"]
            assert security["readOnlyRootFilesystem"] is True, container["name"]
            assert security["capabilities"]["drop"] == ["ALL"], container["name"]
            assert security["allowPrivilegeEscalation"] is False, container["name"]
            assert "limits" in container["resources"], container["name"]


def test_mailpit_runs_as_a_fixed_non_root_user():
    security = pod_spec(deployment("APP_NAME-mailpit"))["securityContext"]
    assert security["runAsUser"] == security["runAsGroup"] == security["fsGroup"] == 10002
    assert security["seccompProfile"] == {"type": "RuntimeDefault"}


def test_old_pod_keeps_serving_while_the_ingress_drops_it():
    """Traefik learns a pod is going a moment after the SIGTERM: pause first, and leave room in the grace period."""
    for doc in by_kind("Deployment"):
        grace = pod_spec(doc).get("terminationGracePeriodSeconds", 30)
        for container in pod_spec(doc)["containers"]:
            pre_stop = container["lifecycle"]["preStop"]
            # The Mailpit image has no shell or sleep binary, so it uses the built-in sleep action.
            seconds = pre_stop["sleep"]["seconds"] if "sleep" in pre_stop else int(pre_stop["exec"]["command"][1])
            if "exec" in pre_stop:
                assert pre_stop["exec"]["command"][0] == "sleep", container["name"]
            assert 5 <= seconds < grace, container["name"]


def test_generated_secrets_file():
    text = (K8S.parent / "generated-secrets").read_text(encoding="utf-8")
    assert text.splitlines() == ["restock-manager password"]
