#!/usr/bin/env python3
"""Prepare a private PDF Hub Stage runtime plan; never mutate a Docker host.

The candidate verifier's signed source and 3-component receipt are reused.
A plan is NOT a deployment approval, host preflight, or recovery receipt.
"""
from __future__ import annotations

import argparse
import contextlib
import http.client
import importlib.util
import json
from pathlib import Path
import re
import sys
import stat
import tarfile

ROOT = Path(__file__).resolve().parents[1]
PROJECT = "rcat-pdfhub-stage"
PORT = 18080  # proposed loopback-only; verify free on the authorized target
QUEUE_NAMES = ("pdf-stage-interactive", "pdf-stage", "pdf-stage-heavy")
VOLUME_KEYS = ("postgres_data", "valkey_data", "pdf_data")
VENDOR_NAMES = ("postgres", "valkey", "caddy")
OCI_ID = re.compile(r"sha256:[0-9a-f]{64}\Z")

spec = importlib.util.spec_from_file_location("pdfhub_stage_oci", ROOT / "scripts/pdfhub-stage-oci.py")
assert spec is not None and spec.loader is not None
oci = importlib.util.module_from_spec(spec)
spec.loader.exec_module(oci)


class StageError(ValueError):
    pass


def need(condition: bool, message: str) -> None:
    if not condition:
        raise StageError(message)


def image_ids(directory: Path, trusted_key: Path) -> dict[str, str]:
    """Verify exact private receipt and derive Engine image IDs from signed OCI manifests."""
    need(directory.is_dir() and not directory.is_symlink() and stat.S_IMODE(directory.stat().st_mode) == 0o700,
         "Require local private candidate directory, mode 0700")
    for path in (directory / "candidate.json", directory / "candidate.sig", trusted_key):
        need(path.is_file() and not path.is_symlink(), "Candidate evidence and trusted public key must be regular files")
    with contextlib.redirect_stdout(sys.stderr):
        receipt = oci.verify_candidate(directory, trusted_key)
    need(receipt.get("schema_version") == 1 and receipt.get("staging_only") is True
         and receipt.get("production_unchanged") is True and receipt.get("source_repository") == oci.SOURCE_REPO
         and receipt["institutional_font_bundle"].get("font_binaries_public") is False,
         "Signed receipt must explicitly be private Stage only")
    ids = {}
    for component in oci.COMPONENTS:
        digest = receipt["components"][component]["image_manifest_digest"]
        need(OCI_ID.fullmatch(digest) is not None, "Invalid signed manifest digest")
        with tarfile.open(directory / f"{component}.oci.tar", "r:") as archive:
            manifest = archive.getmember("blobs/sha256/" + digest.removeprefix("sha256:"))
            item = oci.object_json(archive, {"digest": digest, "size": manifest.size})
            config = item["config"]
            # Verify the config content addressed by the signed manifest, not a mutable tag.
            oci.object_blob(archive, config, collect=False)
            value = config["digest"]
            need(OCI_ID.fullmatch(value) is not None, "Invalid signed image config digest")
            ids[component] = value
    return ids


def required_secret(name: str) -> str:
    # The plan contains only Compose interpolation, never the stage secret itself.
    return "$" + "{" + name + ":?set dedicated Stage secret}"


def compose_plan(app_ids: dict[str, str], vendor_ids: dict[str, str]) -> dict:
    """Generate a standalone Compose model, not a production-file override."""
    need(set(app_ids) == set(oci.COMPONENTS), "Require exactly API, Web, Gotenberg image IDs")
    need(set(vendor_ids) == set(VENDOR_NAMES), "Require Stage-approved PostgreSQL, Valkey, Caddy image IDs")
    images = {**app_ids, **vendor_ids}
    need(all(OCI_ID.fullmatch(v) for v in images.values()), "Require full immutable local image IDs, never tags")
    need(len(set(images.values())) == len(images), "Do not substitute or alias unrelated component images")
    base_url = f"http://127.0.0.1:{PORT}"

    def service(component: str, **options) -> dict:
        return {
            "image": images[component], "pull_policy": "never",
            "restart": "no", "security_opt": ["no-new-privileges:true"],
            "logging": {"driver": "json-file", "options": {"max-size": "10m", "max-file": "3"}},
            **options,
        }

    database_password = required_secret("PDFHUB_STAGE_POSTGRES_PASSWORD")
    app_env = {
        "PDFHUB_DATABASE_URL": f"postgresql+psycopg://pdfhub_stage:{database_password}@postgres:5432/pdfhub_stage",
        "PDFHUB_REDIS_URL": "redis://valkey:6379/0",
        "PDFHUB_GOTENBERG_URL": "http://gotenberg:3000",
        "PDFHUB_DATA_DIR": "/data",
        "PDFHUB_STORAGE_BACKEND": "local",
        "PDFHUB_RQ_INTERACTIVE_QUEUE": QUEUE_NAMES[0],
        "PDFHUB_RQ_QUEUE": QUEUE_NAMES[1],
        "PDFHUB_RQ_HEAVY_QUEUE": QUEUE_NAMES[2],
        "PDFHUB_PUBLIC_BASE_URL": base_url,
        "PDFHUB_ALLOWED_ORIGINS": base_url,
        "PDFHUB_SESSION_COOKIE_NAME": "pdfhub_stage_session",
        "PDFHUB_SESSION_COOKIE_SECURE": "false",  # loopback HTTP only
        "PDFHUB_WEB_CONSOLE_WORKSPACE_ID": PROJECT,
        "PDFHUB_WEB_CONSOLE_AUTO_LOGIN": "false",
        "PDFHUB_LOCAL_ADMIN_USERNAME": "stage-admin",
        "PDFHUB_LOCAL_ADMIN_PASSWORD_HASH": required_secret("PDFHUB_STAGE_LOCAL_ADMIN_PASSWORD_HASH"),
        "PDFHUB_WEBHOOK_MASTER_SECRET": required_secret("PDFHUB_STAGE_WEBHOOK_MASTER_SECRET"),
        "PDFHUB_API_KEY_PEPPER": required_secret("PDFHUB_STAGE_API_KEY_PEPPER"),
        "PDFHUB_ADMIN_API_KEY": required_secret("PDFHUB_STAGE_ADMIN_API_KEY"),
        "PDFHUB_DOWNLOAD_SIGNING_SECRET": required_secret("PDFHUB_STAGE_DOWNLOAD_SIGNING_SECRET"),
        "PDFHUB_AUTH_TOKEN_SECRET": required_secret("PDFHUB_STAGE_AUTH_TOKEN_SECRET"),
        "PDFHUB_OIDC_ENABLED": "false",
        "PDFHUB_LDAP_ENABLED": "false",
        "PDFHUB_RCAT_INSTITUTIONAL_ONLY": "false",
        "PDFHUB_RCAT_ROLE_REGISTRY_ENABLED": "false",
        "PDFHUB_S3_ENDPOINT_URL": "",
        "PDFHUB_PAPERLESS_ENABLED": "false",
        "PDFHUB_PAPERLESS_AUTO_ARCHIVE": "false",
        "PDFHUB_WEBHOOK_ALLOWED_HOSTS": "",
        "PDFHUB_WEBHOOK_ALLOW_PRIVATE_NETWORKS": "false",
        "PDFHUB_OTEL_ENDPOINT": "",
        # Synthetic, non-public smoke target; not a Production scanning acceptance.
        "PDFHUB_CLAMAV_ENABLED": "false",
        "PDFHUB_CLAMAV_FAIL_CLOSED": "true",
    }
    dependencies = {
        "postgres": {"condition": "service_healthy"},
        "valkey": {"condition": "service_healthy"},
        "gotenberg": {"condition": "service_started"},
    }
    app = {
        "environment": app_env, "volumes": ["pdf_data:/data"], "networks": ["stage_data"],
        "depends_on": dependencies, "cap_drop": ["ALL"],
        "read_only": True, "tmpfs": ["/tmp:size=512m,mode=1777"],
    }
    services = {
        "postgres": service(
            "postgres", environment={"POSTGRES_DB": "pdfhub_stage", "POSTGRES_USER": "pdfhub_stage",
                                     "POSTGRES_PASSWORD": database_password,
                                     "POSTGRES_INITDB_ARGS": "--auth-local=scram-sha-256 --auth-host=scram-sha-256"},
            volumes=["postgres_data:/var/lib/postgresql"], networks=["stage_data"],
            healthcheck={"test": ["CMD", "pg_isready", "-U", "pdfhub_stage", "-d", "pdfhub_stage"],
                         "interval": "10s", "timeout": "5s", "retries": 10},
        ),
        "valkey": service(
            "valkey", command=["valkey-server", "--appendonly", "yes"],
            volumes=["valkey_data:/data"], networks=["stage_data"],
            healthcheck={"test": ["CMD", "valkey-cli", "ping"], "interval": "10s", "timeout": "5s", "retries": 10},
        ),
        "gotenberg": service(
            "gotenberg", command=["gotenberg", "--api-timeout=300s",
                                    "--libreoffice-restart-after=20", "--chromium-restart-after=50"],
            tmpfs=["/tmp:size=2g"], networks=["stage_data"],
        ),
        "api": service("api", **{**app, "networks": ["stage_app", "stage_data"]},
                       healthcheck={"test": ["CMD", "curl", "-fsS", "http://localhost:8000/readyz"],
                                    "interval": "15s", "timeout": "10s", "retries": 10}),
        "web": service("web", environment={"NODE_ENV": "production"}, networks=["stage_app"],
                       depends_on={"api": {"condition": "service_healthy"}}, cap_drop=["ALL"],
                       read_only=True, tmpfs=["/tmp:size=256m,mode=1777"]),
        "caddy": service("caddy", networks=["stage_app", "stage_edge"], ports=[f"127.0.0.1:{PORT}:80"],
                         depends_on={"web": {"condition": "service_started"}, "api": {"condition": "service_healthy"}},
                         configs=[{"source": "stage_caddy", "target": "/etc/caddy/Caddyfile"}]),
    }
    for worker, queue in zip(("worker-interactive", "worker", "worker-heavy"), QUEUE_NAMES):
        services[worker] = service(
            "api", **app, command=["rq", "worker", "--url", app_env["PDFHUB_REDIS_URL"], queue]
        )
    # No webhook dispatcher, cleanup timer, external auth, NAS/S3, observability
    # egress, or Production backup/restore entrypoint in this synthetic pilot.
    return {
        "name": PROJECT,
        "services": services,
        "volumes": {name: {"labels": {"rcat.target": PROJECT}} for name in VOLUME_KEYS},
        "networks": {"stage_data": {"internal": True}, "stage_app": {"internal": True}, "stage_edge": {}},
        "configs": {"stage_caddy": {"content": (
            "{\n  auto_https off\n}\n:80 {\n"
            "  @api path /api/* /healthz /readyz /docs* /openapi.json\n"
            "  handle @api {\n    reverse_proxy api:8000\n  }\n"
            "  handle {\n    reverse_proxy web:3000\n  }\n"
            "  header {\n    X-Content-Type-Options nosniff\n    X-Frame-Options DENY\n"
            "    Referrer-Policy no-referrer\n  }\n}\n"
        )}},
    }


def verify_health(health: dict, ready: dict) -> None:
    need(health.get("status") == "ok" and ready.get("status") == "ready",
         "Stage health/readiness status not accepted")
    for payload, required in ((health, ("database", "redis")),
                              (ready, ("database", "redis", "storage", "gotenberg"))):
        services = payload.get("services", {})
        need(isinstance(services, dict) and all(services.get(x) is True for x in required),
             "Stage health/readiness dependency missing or unhealthy")


def verify_idle(queues: dict, active_jobs: int) -> None:
    """Future adapter must supply *observed* Stage state, never requester claims."""
    need(set(queues) == set(QUEUE_NAMES), "Missing or foreign Stage queue")
    need(all(type(n) is int and n == 0 for n in queues.values()), "Stage queues must be idle")
    need(type(active_jobs) is int and active_jobs == 0, "Stage active jobs must be zero")


def verify_recovery_preconditions(previous_plan: dict, *, observed_project: str,
                                  observed_image_ids: dict, observed_volume_names: set,
                                  queues: dict, active_jobs: int,
                                  verified_backup_digest: str, verified_restore_receipt_digest: str) -> None:
    """A shape/identity guard for a future trusted Stage adapter, not a proof issuer.

    The caller MUST independently verify the backup bytes and isolated restore
    receipt, and obtain current observations from the protected Stage target.
    This helper does not authenticate user-supplied evidence or perform rollback.
    """
    need(previous_plan.get("name") == PROJECT and observed_project == PROJECT, "Wrong Stage project")
    services = previous_plan.get("services", {})
    expected_names = set(oci.COMPONENTS) | set(VENDOR_NAMES) | {"worker", "worker-interactive", "worker-heavy"}
    need(isinstance(services, dict) and set(services) == expected_names
         and all(isinstance(svc, dict) and isinstance(svc.get("image"), str) for svc in services.values()),
         "Incomplete or foreign Stage rollback lock")
    expected_images = {name: svc["image"] for name, svc in services.items()}
    # Require the original unexpanded Stage-only plan, including worker identity,
    # network and volume boundaries, rather than accepting arbitrary assertions.
    canonical = compose_plan(
        {name: expected_images[name] for name in oci.COMPONENTS},
        {name: expected_images[name] for name in VENDOR_NAMES},
    )
    need(previous_plan == canonical, "Previous rollback lock differs from dedicated Stage plan")
    need(observed_image_ids == expected_images, "Current Stage images differ from rollback lock")
    need(observed_volume_names == {f"{PROJECT}_{name}" for name in VOLUME_KEYS},
         "Current Stage volumes differ from isolated rollback scope")
    verify_idle(queues, active_jobs)
    need(isinstance(verified_backup_digest, str) and OCI_ID.fullmatch(verified_backup_digest) is not None,
         "Independently verified Stage backup is required")
    need(isinstance(verified_restore_receipt_digest, str)
         and OCI_ID.fullmatch(verified_restore_receipt_digest) is not None,
         "Independently verified Stage isolated restore receipt is required")


def read_health(path: str) -> dict:
    need(path in ("/healthz", "/readyz"), "Unexpected health path")
    conn = http.client.HTTPConnection("127.0.0.1", PORT, timeout=5)
    try:
        conn.request("GET", path)
        response = conn.getresponse()
        need(response.status == 200, "Stage health request did not return HTTP 200")
        data = response.read(65537)
        need(len(data) <= 65536, "Stage health evidence oversized")
        value = json.loads(data)
        need(isinstance(value, dict), "Invalid Stage health response")
        return value
    finally:
        conn.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="mode", required=True)
    plan = sub.add_parser("plan", help="Read-only verify signed candidate and print standalone Compose JSON")
    plan.add_argument("candidate", type=Path)
    plan.add_argument("trusted_public_key", type=Path)
    for vendor in VENDOR_NAMES:
        plan.add_argument("--" + vendor + "-image-id", required=True)
    sub.add_parser("health", help="Read-only check proposed Stage loopback endpoint, not deployment identity")
    args = parser.parse_args()
    if args.mode == "plan":
        result = compose_plan(image_ids(args.candidate, args.trusted_public_key),
                              {vendor: getattr(args, vendor + "_image_id") for vendor in VENDOR_NAMES})
        print(json.dumps(result, indent=2))
        print("PDFHUB_STAGE_PLAN=PREPARATION_ONLY; HOST_ADMISSION=BLOCKED; DEPLOY=NOT_EXECUTED", file=sys.stderr)
    else:
        verify_health(read_health("/healthz"), read_health("/readyz"))
        print("PDFHUB_STAGE_HTTP_HEALTH=PASS; RUNTIME_IDENTITY_NOT_CLAIMED")


if __name__ == "__main__":
    try:
        main()
    except (StageError, oci.EvidenceError, OSError, ValueError, KeyError, TypeError, tarfile.TarError,
            http.client.HTTPException) as exc:
        print("PDFHUB_STAGE_RUNTIME_BLOCKED: " + str(exc), file=sys.stderr)
        raise SystemExit(1) from exc
