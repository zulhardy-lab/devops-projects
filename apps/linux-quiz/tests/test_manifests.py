"""The Kubernetes manifests follow the platform's rules (spec §2, §10)."""
from pathlib import Path

import pytest
import yaml

K8S = Path(__file__).resolve().parent.parent / "k8s"
FILES = sorted(K8S.glob("[0-9][0-9]-*.yaml"))
DOCS = [(f.name, doc) for f in FILES for doc in yaml.safe_load_all(f.read_text(encoding="utf-8")) if doc]
ALLOWED_KINDS = {"StatefulSet", "Service", "Deployment", "Ingress"}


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
    assert [f.name for f in FILES] == ["10-db-statefulset.yaml", "20-db-service.yaml", "30-app-deployment.yaml",
                                       "40-app-service.yaml", "50-ingress.yaml"]
    assert {doc["kind"] for _, doc in DOCS} <= ALLOWED_KINDS


def test_no_namespace_or_node_pinning():
    for name, doc in DOCS:
        keys = {key for key, _ in walk(doc)}
        assert "namespace" not in keys, name
        assert not keys & {"nodeSelector", "nodeName"}, name


def test_app_deployment_spread():
    (app,) = by_kind("Deployment")
    assert app["metadata"]["name"] == "APP_NAME"
    assert app["spec"]["replicas"] == 2
    (spread,) = pod_spec(app)["topologySpreadConstraints"]
    assert spread["topologyKey"] == "kubernetes.io/hostname"
    assert spread["whenUnsatisfiable"] == "DoNotSchedule"
    assert spread["nodeTaintsPolicy"] == "Honor"
    assert spread["matchLabelKeys"] == ["pod-template-hash"]


def test_app_image_and_prepare_init_container():
    (app,) = by_kind("Deployment")
    spec = pod_spec(app)
    assert [c["image"] for c in all_containers(app)] == ["APP_IMAGE", "APP_IMAGE"]
    (init,) = spec["initContainers"]
    assert init["command"] == ["flask", "--app", "wsgi", "ltq", "prepare"]
    env = {e["name"]: e for e in spec["containers"][0]["env"]}
    assert env["REQUIRE_DATABASE"]["value"] == "true"
    assert env["DATABASE_URL"]["value"] == "postgresql+psycopg://linuxquiz:$(DB_PASSWORD)@APP_NAME-db:5432/linuxquiz"
    assert env["DB_PASSWORD"]["valueFrom"]["secretKeyRef"] == {"name": "linux-quiz-db", "key": "password"}
    probes = spec["containers"][0]
    assert probes["readinessProbe"]["httpGet"]["path"] == "/readyz"
    assert probes["livenessProbe"]["httpGet"]["path"] == "/healthz"


def test_db_statefulset():
    (db,) = by_kind("StatefulSet")
    assert db["metadata"]["name"] == "APP_NAME-db" and db["spec"]["serviceName"] == "APP_NAME-db"
    assert db["spec"]["replicas"] == 1
    (container,) = pod_spec(db)["containers"]
    assert container["image"].startswith("postgres:17@sha256:")
    env = {e["name"]: e for e in container["env"]}
    assert env["POSTGRES_PASSWORD"]["valueFrom"]["secretKeyRef"] == {"name": "linux-quiz-db", "key": "password"}
    assert env["PGDATA"]["value"] == "/var/lib/postgresql/data/pgdata"
    (claim,) = db["spec"]["volumeClaimTemplates"]
    assert claim["spec"]["resources"]["requests"]["storage"] == "5Gi"
    security = pod_spec(db)["securityContext"]
    assert (security["runAsUser"], security["runAsGroup"], security["fsGroup"]) == (999, 999, 999)


def test_ingress_host():
    (ingress,) = by_kind("Ingress")
    assert [rule["host"] for rule in ingress["spec"]["rules"]] == ["APP_INGRESS_HOST"]


def test_no_literal_password():
    for name, doc in DOCS:
        for key, value in walk(doc):
            if key == "env":
                for entry in value:
                    if "PASSWORD" in entry["name"]:
                        assert "value" not in entry, (name, entry["name"])


@pytest.mark.parametrize("kind", ["Deployment", "StatefulSet"])
def test_containers_locked_down(kind):
    for doc in by_kind(kind):
        assert pod_spec(doc)["automountServiceAccountToken"] is False
        assert pod_spec(doc)["securityContext"]["runAsNonRoot"] is True
        for container in all_containers(doc):
            security = container["securityContext"]
            assert security["readOnlyRootFilesystem"] is True, container["name"]
            assert security["capabilities"]["drop"] == ["ALL"], container["name"]
            assert security["allowPrivilegeEscalation"] is False, container["name"]
            assert "limits" in container["resources"], container["name"]
