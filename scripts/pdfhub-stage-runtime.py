#!/usr/bin/env python3
"""Plan or explicitly deploy the initial private PDF Hub Stage runtime.

Plan and health remain read-only. Initial deployment requires the local root
operator, exact approved candidate, existing private secrets and local images.
"""
from __future__ import annotations

import argparse
import fcntl
import hashlib
from datetime import datetime, timedelta, timezone
import os
import socket
import subprocess
import contextlib
import http.client
import io
import importlib.util
import json
from pathlib import Path
import re
import sys
import stat
import tarfile
import tempfile
import time
from urllib.parse import unquote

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
    """Verify private receipt and derive containerd target IDs from signed runnable manifests."""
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
            need(OCI_ID.fullmatch(config["digest"]) is not None, "Invalid signed image config digest")
            ids[component] = digest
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


STAGE_ROOT = Path("/etc/rcat-pdfhub-stage")
STAGE_KEY = Path("/etc/rcat-stage-exec/pdf-l3-public.pem")
STAGE_KEY_SHA256 = "8e8ec5bcd4158413f33df62051ffc368cc509235986faaa1ef1def299a1d7cb5"
SECRET_KEYS = {"PDFHUB_STAGE_" + name for name in (
    "POSTGRES_PASSWORD", "LOCAL_ADMIN_PASSWORD_HASH", "WEBHOOK_MASTER_SECRET",
    "API_KEY_PEPPER", "ADMIN_API_KEY", "DOWNLOAD_SIGNING_SECRET", "AUTH_TOKEN_SECRET")}


def _protected(path: Path, *, directory=False, private=True):
    need(path.is_absolute() and path == path.resolve(strict=True), "Untrusted Stage path")
    for parent in path.parents:
        st = parent.lstat()
        need(stat.S_ISDIR(st.st_mode) and st.st_uid == 0 and not st.st_mode & 0o022,
             "Untrusted Stage ancestor")
    st = path.lstat()
    need(st.st_uid == 0 and not st.st_mode & 0o022
         and (stat.S_ISDIR(st.st_mode) if directory else stat.S_ISREG(st.st_mode) and st.st_nlink == 1)
         and (not private or stat.S_IMODE(st.st_mode) == (0o700 if directory else 0o600)),
         "Protected Stage input required")


def _docker(*args, timeout=30, env=None):
    environment = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LANG": "C",
                   "HOME": "/nonexistent", "DOCKER_CONFIG": "/nonexistent"}
    if env:
        environment.update(env)
    try:
        return subprocess.run(["/usr/bin/docker", "--host", "unix:///var/run/docker.sock", *args],
                              env=environment, cwd="/", stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                              text=True, timeout=timeout, check=True).stdout.strip()
    except subprocess.TimeoutExpired:
        raise StageError("Fixed Stage Docker operation timed out: " + " ".join(args[:2])) from None
    except (OSError, subprocess.SubprocessError):
        raise StageError("Fixed Stage Docker operation failed: " + " ".join(args[:2])) from None


def _require_containerd():
    status = json.loads(_docker("info", "--format", "{{json .DriverStatus}}"))
    need(["driver-type", "io.containerd.snapshotter.v1"] in status,
         "Require existing local containerd image store")


def _fresh_target():
    # Refuse all existing resources, including stopped containers and
    # unlabelled collisions with the fixed Compose-generated names.
    for args, key in ((("ps", "-a"), "Names"), (("volume", "ls"), "Name"), (("network", "ls"), "Name")):
        names = _docker(*args, "--format", "{{." + key + "}}").splitlines()
        need(not any(n.startswith(PROJECT + "-") or n.startswith(PROJECT + "_") for n in names),
             "Stage resources already exist; do not use first deployment")
        need(not _docker(*args, "--filter", "label=com.docker.compose.project=" + PROJECT, "-q"),
             "Existing Stage project labels; do not overwrite")
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        try:
            listener.bind(("127.0.0.1", PORT))
        except OSError:
            raise StageError("Stage loopback port unavailable") from None


def _stage_env(path):
    _protected(path)
    need(0 < path.stat().st_size <= 16384, "Stage secrets file invalid")
    values = {}
    # Treat values literally (including $ in password hashes), never source
    # shell code or accept arbitrary COMPOSE/DOCKER environment settings.
    for line in path.read_text("utf-8").splitlines():
        key, sep, value = line.partition("=")
        need(sep == "=" and key in SECRET_KEYS and key not in values and value
             and not any(ch in value for ch in ("\r", "\n", "\0")),
             "Require only existing dedicated Stage secret assignments")
        if key == "PDFHUB_STAGE_POSTGRES_PASSWORD":
            need(re.fullmatch(r"[A-Za-z0-9._~-]{16,256}", value) is not None,
                 "Stage database password must be URI-safe")
        values[key] = value
    need(set(values) == SECRET_KEYS, "Existing dedicated Stage secrets incomplete")
    return values


def _validate_loaded(plan):
    for image in set(service["image"] for service in plan["services"].values()):
        rows = json.loads(_docker("image", "inspect", image))
        need(isinstance(rows, list) and len(rows) == 1
             and rows[0].get("Id") == image and rows[0].get("Os") == "linux"
             and rows[0].get("Architecture") == "amd64",
             "Exact approved local Stage image not available")


def _observe_deployed(plan):
    expected = plan["services"]
    ids = _docker("ps", "-aq", "--no-trunc", "--filter",
                  "label=com.docker.compose.project=" + PROJECT).splitlines()
    need(len(ids) == len(expected) and len(set(ids)) == len(ids)
         and all(re.fullmatch(r"[a-f0-9]{64}", x) for x in ids),
         "Unexpected Stage container inventory")
    observed = {}
    for item in json.loads(_docker("container", "inspect", *ids)):
        labels = item["Config"]["Labels"]
        name = labels.get("com.docker.compose.service")
        need(name in expected and name not in observed
             and labels.get("com.docker.compose.project") == PROJECT
             and item["State"]["Running"] is True
             and item["Image"] == expected[name]["image"]
             and item["HostConfig"]["Privileged"] is False
             and item["HostConfig"]["NetworkMode"] != "host",
             "Stage deployed container differs")
        bindings = item["HostConfig"]["PortBindings"] or {}
        need(bindings == ({"80/tcp": [{"HostIp": "127.0.0.1", "HostPort": str(PORT)}]}
                          if name == "caddy" else {}), "Unexpected Stage port binding")
        observed[name] = item["Image"]
    need(set(observed) == set(expected), "Incomplete deployed Stage")
    verify_health(read_health("/healthz"), read_health("/readyz"))


def _docker_archive(source, destination, manifest_digest, tag):
    """Retain exact signed runnable OCI manifest for the containerd store."""
    need(OCI_ID.fullmatch(manifest_digest) is not None, "Invalid runnable manifest")
    need(re.fullmatch(r"rcat-pdf-hub/(api|web|gotenberg):stage-[0-9a-f]{40}", tag) is not None,
         "Require fixed private Stage tag")
    with tarfile.open(source, "r:") as archive, tarfile.open(destination, "w", format=tarfile.USTAR_FORMAT) as out:
        name = "blobs/sha256/" + manifest_digest.removeprefix("sha256:")
        item = archive.getmember(name)
        manifest_descriptor = {"digest": manifest_digest, "size": item.size,
                               "mediaType": "application/vnd.oci.image.manifest.v1+json"}
        manifest = oci.object_json(archive, manifest_descriptor)
        config = manifest["config"]
        layers = manifest["layers"]
        need(isinstance(layers, list) and 0 < len(layers) <= 256, "Invalid runnable layer set")
        descriptors = [manifest_descriptor, config, *layers]
        names = []
        written = {}

        def add_json(filename, value):
            raw = json.dumps(value, separators=(",", ":")).encode("ascii")
            entry = tarfile.TarInfo(filename)
            entry.size = len(raw)
            entry.mode = 0o600
            out.addfile(entry, io.BytesIO(raw))

        for position, descriptor in enumerate(descriptors):
            digest = descriptor["digest"]
            need(OCI_ID.fullmatch(digest) is not None, "Invalid runnable blob")
            blob_name = "blobs/sha256/" + digest.removeprefix("sha256:")
            # Repeated layer references are valid: preserve their positions in
            # the signed manifest and legacy Layers list, but emit one CAS member.
            # Never permit a layer to alias the manifest/config or conflicting metadata.
            if blob_name in written:
                prior_position, prior_descriptor = written[blob_name]
                need(position >= 2 and prior_position >= 2
                     and descriptor == prior_descriptor, "Conflicting runnable blob reference")
                names.append(blob_name)
                continue
            oci.object_blob(archive, descriptor, collect=False)
            member = archive.getmember(blob_name)
            entry = tarfile.TarInfo(blob_name)
            entry.size = member.size
            entry.mode = 0o600
            with archive.extractfile(member) as stream:
                out.addfile(entry, stream)
            written[blob_name] = (position, descriptor)
            names.append(blob_name)
        add_json("oci-layout", {"imageLayoutVersion": "1.0.0"})
        add_json("index.json", {"schemaVersion": 2, "mediaType": "application/vnd.oci.image.index.v1+json",
                 "manifests": [{**manifest_descriptor,
                    "platform": {"os": "linux", "architecture": "amd64"},
                    "annotations": {"io.containerd.image.name": "docker.io/" + tag,
                                    "org.opencontainers.image.ref.name": tag}}]})
        add_json("manifest.json", [{"Config": names[1], "RepoTags": [tag], "Layers": names[2:]}])
    return manifest_digest


def _import_stage_images(directory, receipt_sha256):
    """Explicit root-only import of the existing exact private signed candidate."""
    _protected(STAGE_ROOT, directory=True)
    _protected(STAGE_KEY)
    need(oci.sha256_path(STAGE_KEY) == STAGE_KEY_SHA256, "Existing enrolled signer differs")
    _protected(directory, directory=True)
    need(Path("/var/lib/rcat-pdfhub-stage-intake") in directory.parents,
         "Require existing private Stage custody")
    for name in ("candidate.json", "candidate.sig", *(f"{n}.oci.tar" for n in oci.COMPONENTS)):
        _protected(directory / name)
    need(OCI_ID.fullmatch("sha256:" + receipt_sha256) is not None
         and oci.sha256_path(directory / "candidate.json") == receipt_sha256,
         "Approved signed candidate differs")
    with contextlib.redirect_stdout(sys.stderr):
        receipt = oci.verify_candidate(directory, STAGE_KEY)
    need(receipt.get("staging_only") is True and receipt.get("production_unchanged") is True,
         "Private Stage signature scope differs")
    sock = Path("/var/run/docker.sock").stat()
    need(stat.S_ISSOCK(sock.st_mode) and sock.st_uid == 0, "Local Docker socket required")
    # Do not overwrite any existing tag. Verify actual Engine image ID after
    # native load; do not infer an ID from an OCI manifest or tag.
    ids = {}
    fd = os.open(STAGE_ROOT, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        _require_containerd()
        _fresh_target()
        for name in oci.COMPONENTS:
            component = receipt["components"][name]
            source = directory / f"{name}.oci.tar"
            tag = f"rcat-pdf-hub/{name}:stage-{receipt['reviewed_source_sha']}"
            tags = _docker("image", "ls", "--format", "{{.Repository}}:{{.Tag}}").splitlines()
            need(oci.sha256_path(source) == component["archive_sha256"], "Signed archive changed")
            if tag in tags:
                # Resume a partial import only after exact signed config and
                # native Engine identity verification below. Never overwrite.
                with tarfile.open(source, "r:") as archive:
                    digest = component["image_manifest_digest"]
                    member = archive.getmember("blobs/sha256/" + digest.removeprefix("sha256:"))
                    manifest = oci.object_json(archive, {"digest": digest, "size": member.size})
                    oci.object_blob(archive, manifest["config"], collect=False)
                    expected = digest
            else:
                with tempfile.TemporaryDirectory(prefix="pdfhub-load-", dir=STAGE_ROOT) as temp:
                    dest = Path(temp) / "image.tar"
                    expected = _docker_archive(source, dest, component["image_manifest_digest"], tag)
                    need(oci.sha256_path(source) == component["archive_sha256"], "Signed archive changed")
                    print("PDFHUB_STAGE_IMPORT_COMPONENT=" + name, file=sys.stderr, flush=True)
                    _docker("image", "load", "--input", str(dest), timeout=900)
            rows = json.loads(_docker("image", "inspect", tag))
            need(len(rows) == 1 and rows[0].get("Id") == expected
                 and rows[0].get("Os") == "linux" and rows[0].get("Architecture") == "amd64",
                 "Engine image ID differs from signed manifest; preserve loaded tag for reconciliation")
            labels = rows[0].get("Config", {}).get("Labels", {})
            need(labels.get("org.opencontainers.image.revision") == receipt["reviewed_source_sha"]
                 and labels.get("org.opencontainers.image.source") == oci.SOURCE_REPO,
                 "Loaded Stage source identity differs")
            ids[name] = expected
        return {"status": "loaded", "image_ids": ids, "receipt_sha256": receipt_sha256,
                "production_execution_enabled": False}
    finally:
        os.close(fd)


def deploy_initial(directory, receipt_sha256, machine_id, vendor_ids):
    """Explicit local operator action, never default or automatic approval.

    Only already-loaded immutable images and existing Stage secrets; this
    does not import an OCI archive, provision credentials, or upgrade data.
    """
    need(os.geteuid() == 0 and sys.flags.isolated and sys.dont_write_bytecode,
         "Explicit isolated local root action required")
    need(re.fullmatch(r"[a-f0-9]{32}", machine_id) is not None
         and Path("/etc/machine-id").read_text("ascii").strip() == machine_id,
         "Wrong explicitly approved Stage host")
    need(re.fullmatch(r"[a-f0-9]{64}", receipt_sha256) is not None, "Exact approved receipt required")
    _protected(STAGE_ROOT, directory=True)
    _protected(STAGE_KEY, private=True)
    need(oci.sha256_path(STAGE_KEY) == STAGE_KEY_SHA256, "Existing enrolled signer differs")
    _protected(directory, directory=True)
    need(Path("/var/lib/rcat-pdfhub-stage-intake") in directory.parents,
         "Require existing private Stage custody")
    for name in ("candidate.json", "candidate.sig", *(f"{n}.oci.tar" for n in oci.COMPONENTS)):
        _protected(directory / name)
    need(oci.sha256_path(directory / "candidate.json") == receipt_sha256,
         "Approved signed candidate differs")
    env = _stage_env(STAGE_ROOT / "stage.env")
    sock = Path("/var/run/docker.sock").stat()
    need(stat.S_ISSOCK(sock.st_mode) and sock.st_uid == 0, "Local Docker socket required")
    _require_containerd()
    plan = compose_plan(image_ids(directory, STAGE_KEY), vendor_ids)
    need(oci.sha256_path(directory / "candidate.json") == receipt_sha256, "Signed receipt changed")
    # Reuse protected directory lock; no service, timer, or new credential.
    fd = os.open(STAGE_ROOT, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        config = STAGE_ROOT / "initial-compose.json"
        _fresh_target()
        _validate_loaded(plan)
        with config.open("x", encoding="utf-8") as stream:
            os.fchmod(stream.fileno(), 0o600)
            json.dump(plan, stream, sort_keys=True)
            stream.flush()
            os.fsync(stream.fileno())
        os.fsync(fd)
        prefix = ("compose", "--project-name", PROJECT, "--project-directory", str(STAGE_ROOT),
                  "--env-file", "/dev/null", "-f", str(config))
        _docker(*prefix, "config", "--quiet", env=env)
        _fresh_target()
        _docker(*prefix, "up", "--detach", "--no-build", "--pull", "never", "--wait",
                "--wait-timeout", "180", timeout=210, env=env)
        _observe_deployed(plan)
        return {"status": "healthy", "project": PROJECT, "receipt_sha256": receipt_sha256,
                "production_execution_enabled": False}
    finally:
        os.close(fd)


# Exact repair of the observed failed Web slot, not a generic rotation policy.
WEB_REPAIR_APPS = {
    "api": "sha256:8d6a94d0f0572588dc47439647e284bd061172503b455b7b1629c2705630c77f",
    "web": oci.WEB_BASELINE_IMAGE,
    "gotenberg": "sha256:9566ad4813d5b89527052fff841276e94239ad30ed51391ad50cd6364b87e38c",
}
WEB_REPAIR_VENDORS = {
    "postgres": "sha256:3725f4e2499eef5134592b3b4ab79a543ed7f8e533b05b5b637af926630f6650",
    "valkey": "sha256:4934d214fd7e091d4ee77b398945b3fd62c6dd0ac71d8b79e2e3cbad8364f3b1",
    "caddy": "sha256:6aeddd44c3078b0f9a35206472a11420648a79c184603ef95957d0a20044cb2b",
}
WEB_REPAIR_IPAM = {"networks": {"stage_data": {"internal": True, "ipam": {
    "driver": "default", "config": [{"subnet": "172.16.0.0/27"}]}}}}


API_SERVICES = ("api", "worker-interactive", "worker", "worker-heavy")


def api_update_plan(old_plan, image):
    """Only the four consumers of the signed API image can change."""
    services = old_plan["services"]
    expected = set(API_SERVICES) | {"web", "gotenberg", *VENDOR_NAMES}
    need(old_plan["name"] == PROJECT and set(services) == expected
         and OCI_ID.fullmatch(image) is not None, "Unexpected Stage API plan")
    old = services["api"]["image"]
    need(all(services[name]["image"] == old for name in API_SERVICES)
         and image not in {value["image"] for value in services.values()},
         "API baseline or sibling image differs")
    override = {"services": {name: {"image": image} for name in API_SERVICES}}
    new = {**old_plan, "services": {
        name: {**value, **override["services"].get(name, {})}
        for name, value in services.items()}}
    return new, override


def verify_api_replaced(before, after):
    expected = set(API_SERVICES) | {"web", "gotenberg", *VENDOR_NAMES}
    need(set(before) == set(after) == expected
         and len(set(before.values())) == len(set(after.values())) == len(expected)
         and all(type(v) is str and re.fullmatch(r"[a-f0-9]{64}", v)
                 for v in (*before.values(), *after.values())),
         "Incomplete Stage API container inventory")
    need(all(after[name] not in before.values() if name in API_SERVICES
             else after[name] == before[name] for name in expected),
         "API replacement changed a sibling or failed to replace a target")


API_AUTHORITY = "api-update-authorization.json"
API_CONSUMED = "api-update-consumed.json"
API_ACCEPTED = "api-update-accepted.json"
API_OVERRIDE = "stage-api-update.json"
API_CUSTODY = Path("/var/lib/rcat-pdfhub-stage-intake/pending-v1")
API_WEB_ANCHOR = "32f8973d86e43ecf29743d6eb912faa35a8e4809702e7df0f87d88bc82bcfba1"
# This exact single change only; new API releases require separate review.
API_REVIEWED_TREE = "3bf09bf79e7ff306c676b7ab02ff63e61faa0cc7"
API_MAIN_BASE = "30977cd42df1b235896fe23f644e2fbb59553ea5"


def _api_json(path):
    _protected(path)
    need(0 < path.stat().st_size <= 16384, "Invalid API evidence size")
    def unique(pairs):
        need(len(dict(pairs)) == len(pairs), "Duplicate API evidence field")
        return dict(pairs)
    raw = path.read_bytes()
    return raw, json.loads(raw, object_pairs_hook=unique)


def _api_time(value):
    need(type(value) is str and re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", value),
         "Invalid API authority timestamp")
    return datetime.strptime(value,"%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def api_authorization(value, machine, *, now=None):
    fields = {"kind","request_id","machine_id","source","tree","run_id","artifact_id",
              "wrapper_digest","baseline_api_image","baseline_web_receipt",
              "receipt_sha256","manifest","issued_at","expires_at"}
    need(type(value) is dict and set(value) == fields
         and value["kind"] == "rcat.pdfhub.stage.exact-api-update.v1", "Invalid API authority shape")
    for k,size in (("request_id",32),("machine_id",32),("source",40),("tree",40),("receipt_sha256",64)):
        need(type(value[k]) is str and re.fullmatch(r"[a-f0-9]{%d}" % size,value[k])
             and value[k] != "0"*size, "Invalid API authority identity")
    need(value["machine_id"] == machine and all(type(value[k]) is int and value[k] > 0
         for k in ("run_id","artifact_id")), "API authority machine or source publication differs")
    for k in ("wrapper_digest","baseline_api_image","manifest"):
        need(type(value[k]) is str and OCI_ID.fullmatch(value[k]), "Invalid API authority digest")
    need(value["tree"] == API_REVIEWED_TREE
         and value["source"] != API_MAIN_BASE
         and value["baseline_api_image"] == WEB_REPAIR_APPS["api"]
         and value["baseline_web_receipt"] == API_WEB_ANCHOR
         and value["manifest"] != value["baseline_api_image"],
         "Wrong exact accepted API/Web predecessor")
    start,end = _api_time(value["issued_at"]),_api_time(value["expires_at"])
    need(start < end <= start + timedelta(minutes=30), "Invalid API authority window")
    if now is not None:
        need(start <= now < end, "Inactive API authority")
    return value


def _api_pins(q):
    return {k:q[k] for k in ("source","tree","run_id","artifact_id","wrapper_digest",
                             "baseline_api_image","baseline_web_receipt")}


def _api_candidate(q):
    directory = API_CUSTODY / q["receipt_sha256"]
    _protected(directory,directory=True)
    _protected(STAGE_KEY)
    for name in ("api-replacement.json","api-replacement.sig","api.oci.tar"):
        _protected(directory/name)
    need(oci.sha256_path(directory/"api-replacement.json")==q["receipt_sha256"],
         "Exact signed API receipt differs")
    value=oci.verify_api_update(directory,STAGE_KEY,**_api_pins(q))
    need(value["image"]["image_manifest_digest"]==q["manifest"], "API signed image differs")
    return directory,value


def _api_candidate_identity(directory):
    result={}
    for path in (STAGE_KEY, *(directory/name for name in
                              ("api-replacement.json","api-replacement.sig","api.oci.tar"))):
        _protected(path)
        st=path.lstat()
        result[str(path)]=(st.st_dev,st.st_ino,st.st_size,st.st_ctime_ns,st.st_mtime_ns)
    return result


def _api_write(path,value):
    with path.open("x",encoding="ascii") as stream:
        os.fchmod(stream.fileno(),0o600)
        json.dump(value,stream,sort_keys=True,separators=(",",":"))
        stream.flush()
        os.fsync(stream.fileno())
    fd=os.open(path.parent,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def accepted_api(machine):
    """Read-only exact one-time API history; never infer a new baseline from Docker."""
    accepted=STAGE_ROOT/API_ACCEPTED
    consumed=STAGE_ROOT/API_CONSUMED
    override=STAGE_ROOT/API_OVERRIDE
    if not os.path.lexists(accepted):
        need(not os.path.lexists(consumed) and not os.path.lexists(override),
             "Unsettled native API transition")
        return WEB_REPAIR_APPS["api"], ()
    _,record=_api_json(accepted)
    _,q=_api_json(consumed)
    api_authorization(q,machine)
    _,value=_api_candidate(q)
    observed_raw,observed=_api_json(STAGE_ROOT/API_OBSERVATION)
    need(type(record) is dict and set(record)=={"kind","authorization","independent_health_verified",
         "thai_upload_verified","unchanged_sibling_count","production_execution_enabled",
         "observation_sha256","runtime_ids","resource_digest"}
         and record["kind"]=="rcat.pdfhub.stage.accepted-api.v1" and record["authorization"]==q
         and record["independent_health_verified"] is True and record["thai_upload_verified"] is True
         and record["unchanged_sibling_count"]==5 and record["production_execution_enabled"] is False
         and record["observation_sha256"]==hashlib.sha256(observed_raw).hexdigest()
         and observed["request_id"]==q["request_id"] and observed["web"]["receipt_sha256"]==q["baseline_web_receipt"]
         and record["resource_digest"]==observed["resources"], "API accepted record differs")
    verify_api_replaced(observed["containers"],record["runtime_ids"])
    _,actual=_api_json(override)
    need(actual=={"services":{name:{"image":q["manifest"]} for name in API_SERVICES}},
         "API accepted override differs")
    return value["image"]["image_manifest_digest"], (override,)


API_RECURRING_KIND = "rcat.pdfhub.stage.reviewed-processing-api-update.v2"
API_COMPONENT_KIND = "rcat.pdfhub.stage.reviewed-component-api-update.v3"
API_RECURRING_ROOT = "api-recurring-v2"
API_REC_MAX_GENERATIONS = 64
API_REC_FILES = {"consumed.json", "observation.json", "override.json", "accepted.json"}


def recurring_api_authorization(q, machine, *, now=None):
    """Validate envelope only; no artifact, current source or authority implied."""
    fields = {"kind","request_id","machine_id","source","tree","source_parent","run_id",
              "artifact_id","wrapper_digest","baseline_api_source","baseline_api_receipt",
              "baseline_api_image","baseline_web_receipt","receipt_sha256","manifest",
              "issued_at","expires_at"}
    need(type(q) is dict and set(q) == fields and q["kind"] in (API_RECURRING_KIND, API_COMPONENT_KIND),
         "Recurring API envelope shape differs")
    for k,n in (("request_id",32),("machine_id",32),("source",40),("tree",40),
                ("source_parent",40),("baseline_api_source",40),("baseline_api_receipt",64),
                ("baseline_web_receipt",64),("receipt_sha256",64)):
        v=q[k]
        need(type(v) is str and re.fullmatch(r"[a-f0-9]{%d}" % n,v) and v!="0"*n,
             "Invalid recurring API identity")
    need(q["machine_id"]==machine and all(type(q[k]) is int and q[k]>0
         for k in ("run_id","artifact_id")), "Wrong recurring API machine/publication")
    for k in ("wrapper_digest","baseline_api_image","manifest"):
        need(type(q[k]) is str and OCI_ID.fullmatch(q[k]) and q[k]!="sha256:"+"0"*64,
             "Invalid recurring API digest")
    need(q["manifest"]!=q["baseline_api_image"]
         and q["receipt_sha256"]!=q["baseline_api_receipt"]
         and q["source"] not in {q["baseline_api_source"],q["source_parent"],API_MAIN_BASE},
         "Recurring API reuses its predecessor")
    start,end=_api_time(q["issued_at"]),_api_time(q["expires_at"])
    need(start<end<=start+timedelta(minutes=30), "Invalid recurring API window")
    if now is not None:
        need(start<=now<end, "Inactive recurring API authority")
    return q


def _recurring_api_candidate(q):
    directory = API_CUSTODY / q["receipt_sha256"]
    _protected(directory,directory=True)
    _protected(STAGE_KEY)
    for name in ("api-replacement.json","api-replacement.sig","api.oci.tar"):
        _protected(directory/name)
    before=_api_candidate_identity(directory)
    need(oci.sha256_path(directory/"api-replacement.json")==q["receipt_sha256"],
         "Recurring API signed receipt differs")
    signed=oci.verify_recurring_api_update(directory,STAGE_KEY,**_api_pins(q),
              source_parent=q["source_parent"],baseline_api_source=q["baseline_api_source"],
              baseline_api_receipt=q["baseline_api_receipt"])
    need(signed["image"]["image_manifest_digest"]==q["manifest"]
         and _api_candidate_identity(directory)==before,"Recurring API signed custody changed")
    return signed


def accepted_recurring_api(machine, accepted_web_receipts, *, _settling=None):
    """Read-only v2 audit; never install, infer acceptance from Docker, or wire execution.

    The caller must derive accepted_web_receipts from protected signed and
    independently settled Web history, not request values or live containers.
    """
    need(type(accepted_web_receipts) in (set,frozenset) and API_WEB_ANCHOR in accepted_web_receipts,
         "Accepted Web history not established")
    image,overrides=accepted_api(machine)  # Exact independent #442 acceptance is the immutable genesis.
    need(overrides and (STAGE_ROOT/API_ACCEPTED).exists(),"#442 API genesis not accepted")
    _,tip=_api_json(STAGE_ROOT/API_CONSUMED)
    need(api_authorization(tip,machine)["manifest"]==image,"API genesis differs")
    ledger=STAGE_ROOT/API_RECURRING_ROOT
    if not os.path.lexists(ledger):
        return tip,overrides
    _protected(ledger,directory=True)
    successors={}
    paths=[]
    skipped=False
    identity_keys=("source","manifest","receipt_sha256","run_id","artifact_id",
                   "wrapper_digest","request_id")
    seen = {k:{tip[k]} for k in identity_keys}
    for directory in ledger.iterdir():
        need(len(paths)<API_REC_MAX_GENERATIONS and re.fullmatch(r"[a-f0-9]{40}",directory.name)
             and directory.name!="0"*40,"Unexpected recurring API ledger entry")
        _protected(directory,directory=True)
        if directory.name == _settling:
            need(not skipped and {item.name for item in directory.iterdir()} == API_REC_FILES - {"accepted.json"},
                 "Unexpected pending API settlement")
            skipped=True
            continue
        need({item.name for item in directory.iterdir()}==API_REC_FILES,
             "Unsettled recurring API generation; do not replay")
        consumed_raw,q=_api_json(directory/"consumed.json")
        recurring_api_authorization(q,machine)
        observed_raw,observed=_api_json(directory/"observation.json")
        _,accepted=_api_json(directory/"accepted.json")
        _,override=_api_json(directory/"override.json")
        need(q["source"]==directory.name and q["baseline_api_receipt"] not in successors
             and q["baseline_web_receipt"] in accepted_web_receipts
             and all(q[k] not in seen[k] for k in identity_keys)
             and type(observed) is dict and set(observed)=={"request_id","containers","resources","web"}
             and observed["request_id"]==q["request_id"]
             and observed["web"]["receipt_sha256"]==q["baseline_web_receipt"]
             and type(observed["resources"]) is str and re.fullmatch(r"[a-f0-9]{64}",observed["resources"])
             and type(accepted) is dict and set(accepted)=={"kind","authorization",
                 "consumed_sha256","observation_sha256","independent_health_verified",
                 "thai_upload_verified","unchanged_sibling_count","production_execution_enabled",
                 "runtime_ids","resource_digest"}
             and accepted["kind"]=="rcat.pdfhub.stage.accepted-api.v2" and accepted["authorization"]==q
             and accepted["consumed_sha256"]==hashlib.sha256(consumed_raw).hexdigest()
             and accepted["observation_sha256"]==hashlib.sha256(observed_raw).hexdigest()
             and accepted["independent_health_verified"] is True and accepted["thai_upload_verified"] is True
             and accepted["unchanged_sibling_count"]==5 and accepted["production_execution_enabled"] is False
             and accepted["resource_digest"]==observed["resources"]
             and override=={"services":{name:{"image":q["manifest"]} for name in API_SERVICES}},
             "Recurring API ledger identity, replay, or independent result differs")
        verify_api_replaced(observed["containers"],accepted["runtime_ids"])
        _recurring_api_candidate(q)
        for k in identity_keys:
            seen[k].add(q[k])
        successors[q["baseline_api_receipt"]]=(q,directory/"override.json")
        paths.append(directory)
    while tip["receipt_sha256"] in successors:
        q,path=successors.pop(tip["receipt_sha256"])
        need(q["baseline_api_source"]==tip["source"] and q["baseline_api_image"]==tip["manifest"]
             and _api_time(q["issued_at"])>=_api_time(tip["issued_at"]),
             "Recurring API protected predecessor changed")
        overrides+=path,
        tip=q
    need(not successors and (_settling is None or skipped),"Disconnected recurring API history")
    return tip,overrides


def _thai_pdf_fixture():
    objects = (b"<< /Type /Catalog /Pages 2 0 R >>",
               b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
               b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 100 100] >>")
    data=bytearray(b"%PDF-1.4\n")
    offsets=[0]
    for n,body in enumerate(objects,1):
        offsets.append(len(data))
        data.extend(str(n).encode()+b" 0 obj\n"+body+b"\nendobj\n")
    xref=len(data)
    data.extend(b"xref\n0 4\n0000000000 65535 f \n")
    for offset in offsets[1:]:
        data.extend(f"{offset:010d} 00000 n \n".encode("ascii"))
    data.extend(b"trailer\n<< /Size 4 /Root 1 0 R >>\nstartxref\n"+
                str(xref).encode()+b"\n%%EOF\n")
    return bytes(data)


def _stage_request(method,path,api_key,*,body=None,content_type=None):
    need(path=="/api/v1/files" or re.fullmatch(
        r"/api/v1/files/[a-f0-9-]{36}(/download)?",path),"Unexpected Stage smoke route")
    headers={"X-API-Key":api_key}
    if content_type:
        headers["Content-Type"]=content_type
    connection=http.client.HTTPConnection("127.0.0.1",PORT,timeout=15)
    try:
        connection.request(method,path,body=body,headers=headers)
        response=connection.getresponse()
        data=response.read(65537)
        need(response.status==200 and len(data)<=65536,"Stage Thai file smoke refused")
        return data,response.getheader("Content-Disposition") or ""
    finally:
        connection.close()


def verify_thai_upload(api_key):
    """Real local Stage upload/download of an isolated, non-user PDF fixture."""
    name="รายงานทดสอบภาษาไทย.pdf"
    pdf=_thai_pdf_fixture()
    boundary="rcat-api-smoke-"+os.urandom(12).hex()
    body=(f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{name}\"\r\n"
          "Content-Type: application/pdf\r\n\r\n").encode("utf-8")+pdf+f"\r\n--{boundary}--\r\n".encode()
    data,_=_stage_request("POST","/api/v1/files",api_key,body=body,
                          content_type="multipart/form-data; boundary="+boundary)
    record=json.loads(data)
    identifier=record.get("id")
    need(type(identifier) is str and re.fullmatch(
        r"[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}",identifier)
         and record.get("original_name")==name and record.get("content_type")=="application/pdf"
         and record.get("sha256")==hashlib.sha256(pdf).hexdigest(),"Thai upload identity differs")
    path="/api/v1/files/"+identifier
    received,header=_stage_request("GET",path+"/download",api_key)
    need(received==pdf and name in unquote(header),"Thai download bytes or filename differs")
    # Only delete the just-created exact verified fixture, never other data.
    removed,_=_stage_request("DELETE",path,api_key)
    need(json.loads(removed).get("deleted")==[identifier],"Thai smoke fixture cleanup refused")


API_OBSERVATION = "api-update-observation.json"


def _api_idle(worker_id):
    # Read actual DB jobs and RQ lengths from the exact old worker; do not
    # invoke registry cleanup, drain queues, cancel jobs or expose secrets.
    code = """
import json
from sqlalchemy import select, func
from app.db import SessionLocal
from app.models import JobRecord
from app.queue import all_processing_queues
with SessionLocal() as db:
    active=db.scalar(select(func.count()).select_from(JobRecord).where(JobRecord.status.in_(("queued","running"))))
queues={q.name:q.count+q.connection.zcard(q.started_job_registry.key) for q in all_processing_queues()}
print(json.dumps({"queues":queues,"active":active}))
"""
    need(re.fullmatch(r"[a-f0-9]{64}",worker_id),"Invalid Stage worker identity")
    value=json.loads(_docker("exec",worker_id,"python","-c",code))
    need(type(value) is dict and set(value)=={"queues","active"},"Missing Stage idle observation")
    verify_idle(value["queues"],value["active"])


def _stage_resource_digest():
    # Container membership can change, but the isolated network and volume
    # identities/configuration must not. No data paths are traversed.
    records={}
    for key in VOLUME_KEYS:
        row=json.loads(_docker("volume","inspect",PROJECT+"_"+key))[0]
        records["volume:"+key]={k:row.get(k) for k in
            ("Name","CreatedAt","Driver","Labels","Mountpoint","Options","Scope")}
    for key in ("stage_data","stage_app","stage_edge"):
        row=json.loads(_docker("network","inspect",PROJECT+"_"+key))[0]
        records["network:"+key]={k:row.get(k) for k in
            ("Id","Name","Created","Driver","Internal","IPAM","Labels","Options","Scope")}
    return hashlib.sha256(json.dumps(records,sort_keys=True,separators=(",",":")).encode()).hexdigest()


def _api_stage_plan(machine, *, component_scope=False):
    prior,overrides,_=accepted_web(machine)
    need(component_scope or prior["receipt_sha256"]==API_WEB_ANCHOR,"API Web predecessor changed")
    base=STAGE_ROOT/"initial-compose.json"
    ipam=STAGE_ROOT/"stage-data-ipam.json"
    for path in (base,ipam):
        _protected(path)
    initial=compose_plan(WEB_REPAIR_APPS,WEB_REPAIR_VENDORS)
    need(json.loads(base.read_bytes())==initial and json.loads(ipam.read_bytes())==WEB_REPAIR_IPAM,
         "Protected Stage model differs")
    chain,_=_web_update_chain(True)
    plan=compose_plan(dict(WEB_REPAIR_APPS,web=prior["manifest"]),WEB_REPAIR_VENDORS)
    paths=(base,ipam,*chain,*overrides)
    prefix=("compose","--project-name",PROJECT,"--project-directory",str(STAGE_ROOT),"--env-file","/dev/null")
    for path in paths:
        prefix+=("-f",str(path))
    return prior,plan,prefix


def _api_image_import(directory,q,value):
    image=q["manifest"]
    source=q["source"]
    tag="rcat-pdf-hub/api:stage-"+source
    archive=directory/"api.oci.tar"
    need(oci.sha256_path(archive)==value["image"]["archive_sha256"],"API archive changed")
    tags=_docker("image","ls","--format","{{.Repository}}:{{.Tag}}").splitlines()
    if tag not in tags:
        with tempfile.TemporaryDirectory(prefix="pdfhub-api-load-",dir=STAGE_ROOT) as tmp:
            dest=Path(tmp)/"api.tar"
            need(_docker_archive(archive,dest,image,tag)==image,"API manifest differs")
            need(oci.sha256_path(archive)==value["image"]["archive_sha256"],"API archive changed")
            _docker("image","load","--input",str(dest),timeout=900)
    rows=json.loads(_docker("image","inspect",tag))
    need(len(rows)==1 and rows[0]["Id"]==image and rows[0]["Os"]=="linux"
         and rows[0]["Architecture"]=="amd64","Actual API Engine ID differs")
    labels=rows[0]["Config"]["Labels"]
    need(labels.get("org.opencontainers.image.revision")==source
         and labels.get("org.opencontainers.image.source")==oci.SOURCE_REPO,"Loaded API source differs")


def _api_context(machine):
    need(os.geteuid()==0 and sys.flags.isolated and sys.dont_write_bytecode,
         "Isolated root Stage API executor required")
    need(Path("/etc/machine-id").read_text("ascii").strip()==machine
         and re.fullmatch(r"[a-f0-9]{32}",machine),"Wrong Stage machine")
    _protected(STAGE_ROOT,directory=True)
    sock=Path("/var/run/docker.sock").stat()
    need(stat.S_ISSOCK(sock.st_mode) and sock.st_uid==0,"Local Docker socket required")



def _recurring_stage_plan(machine, q, *, settling=False):
    component = q["kind"] == API_COMPONENT_KIND
    prior, initial, prefix = (_api_stage_plan(machine, component_scope=True) if component else _api_stage_plan(machine))
    need(prior["receipt_sha256"] == q["baseline_web_receipt"], "Recurring Web predecessor differs")
    receipts = {prior["receipt_sha256"]}
    if component:
        verified, _, _, receipts = accepted_web(machine, _with_receipts=True)
        need(verified == prior, "Web history changed")
    tip, overrides = accepted_recurring_api(machine, receipts,
                                             _settling=q["source"] if settling else None)
    need(all(q["baseline_api_" + field] == tip[key] for field,key in
             (("source","source"),("image","manifest"),("receipt","receipt_sha256"))),
         "Recurring API accepted predecessor changed")
    for path in overrides:
        prefix += ("-f", str(path))
    old,_ = api_update_plan(initial, tip["manifest"])
    return prior, old, prefix


def replace_recurring_healthy_api(machine, authority, verify_current):
    """Root scheduler entry point; require independently reverified standing authority."""
    return _replace_healthy_api(machine, recurring=(authority, verify_current))


def settle_recurring_healthy_api(machine, source):
    """Independent one-use acceptance for the exact consumed release, never redeploy."""
    need(type(source) is str and re.fullmatch(r"[a-f0-9]{40}", source) and source != "0"*40,
         "Invalid settlement identity")
    return _settle_healthy_api(machine, source=source)


def replace_healthy_api(machine):
    return _replace_healthy_api(machine)


def _replace_healthy_api(machine, *, recurring=None):
    """Consume the exact approved API update once, through the existing Stage runner."""
    _api_context(machine)
    fd=os.open(STAGE_ROOT,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try:
        fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        root = STAGE_ROOT
        names = (API_CONSUMED, API_OBSERVATION, API_OVERRIDE)
        if recurring is None:
            for name in (*names, API_ACCEPTED):
                need(not os.path.lexists(root/name), "Existing API attempt; do not repeat")
            raw,q = _api_json(root/API_AUTHORITY)
            api_authorization(q,machine,now=datetime.now(timezone.utc))
            verify_candidate = _api_candidate
            stage_plan = lambda: _api_stage_plan(machine)
        else:
            q,verify_current = recurring
            # Snapshot canonical JSON so a mutable caller cannot change the envelope.
            q=json.loads(json.dumps(q,sort_keys=True,allow_nan=False))
            recurring_api_authorization(q,machine,now=datetime.now(timezone.utc))
            need(callable(verify_current) and verify_current(q) is True,
                 "Recurring independent source authorization missing")
            ledger=root/API_RECURRING_ROOT
            if os.path.lexists(ledger):
                _protected(ledger,directory=True)
            root=ledger/q["source"]
            need(not os.path.lexists(root), "Existing recurring API attempt; do not repeat")
            names=("consumed.json","observation.json","override.json")
            verify_candidate=lambda info: (API_CUSTODY/info["receipt_sha256"],_recurring_api_candidate(info))
            stage_plan=lambda: _recurring_stage_plan(machine,q)
        directory=API_CUSTODY/q["receipt_sha256"]
        identity=_api_candidate_identity(directory)
        verified,value=verify_candidate(q)
        need(verified==directory and _api_candidate_identity(directory)==identity,"API candidate changed during verification")
        prior,old,prefix=stage_plan()
        new,override=api_update_plan(old,q["manifest"])
        env=_stage_env(STAGE_ROOT/"stage.env")
        _require_containerd()
        _validate_loaded(old)
        _web_repair_networks(old)
        before=_web_repair_inventory(old)
        _observe_deployed(old)
        _wait_web()
        resources=_stage_resource_digest()
        _api_idle(before["worker"])
        def refresh():
            if recurring is None:
                need(_api_json(STAGE_ROOT/API_AUTHORITY)==(raw,q),"API authority changed")
                api_authorization(q,machine,now=datetime.now(timezone.utc))
            else:
                recurring_api_authorization(q,machine,now=datetime.now(timezone.utc))
                need(verify_current(q) is True,"Recurring authority or source changed")
            need(_api_candidate_identity(directory)==identity,"API candidate changed")
        refresh()
        if recurring is not None:
            if not os.path.lexists(ledger):
                ledger.mkdir(mode=0o700)
                os.fsync(fd)
            _protected(ledger,directory=True)
            root.mkdir(mode=0o700)
            lfd=os.open(ledger,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
            try:
                os.fsync(lfd)
            finally:
                os.close(lfd)
        _api_write(root/names[0],q)
        _api_write(root/names[1],dict(request_id=q["request_id"],containers=before,
                                                   resources=resources,web=prior))
        _api_image_import(directory,q,value)
        _validate_loaded(new)
        need(_web_repair_inventory(old)==before and _stage_resource_digest()==resources,"Stage inventory changed")
        _api_idle(before["worker"])
        refresh()
        # Gracefully stop only the former API ingress before rechecking job
        # state from the exact old worker. No work is cancelled or drained.
        _docker("stop","--time","30",before["api"],timeout=45)
        try:
            _api_idle(before["worker"])
            refresh()
        except (StageError, OSError, ValueError, subprocess.SubprocessError):
            _docker("start",before["api"],timeout=30)
            raise
        _api_write(root/names[2],override)
        target=prefix+("-f",str(root/names[2]))
        _docker(*target,"config","--quiet",env=env)
        # The unchanged Web root may respond while the newly created API is
        # still starting. Use the same bounded Compose health wait as initial
        # Stage deployment; retain the independent exact inventory checks.
        _docker(*target,"up","--detach","--no-deps","--no-build","--pull","never",
                "--wait","--wait-timeout","180",*API_SERVICES,timeout=210,env=env)
        _wait_web()
        after=_web_repair_inventory(new)
        verify_api_replaced(before,after)
        _observe_deployed(new)
        _web_repair_networks(new)
        need(_stage_resource_digest()==resources,"Stage network or volume identity changed")
        return {"status":"healthy","project":PROJECT,"component":"api","image":q["manifest"],
                "receipt_sha256":q["receipt_sha256"],"unchanged_sibling_count":5,
                "production_execution_enabled":False}
    finally:
        os.close(fd)


def settle_healthy_api(machine):
    return _settle_healthy_api(machine)


def _settle_healthy_api(machine, *, source=None):
    """Independent readback in a separate isolated invocation; no redeploy or retry."""
    _api_context(machine)
    fd=os.open(STAGE_ROOT,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try:
        fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        root = STAGE_ROOT if source is None else STAGE_ROOT/API_RECURRING_ROOT/source
        _protected(root,directory=True)
        names=(API_CONSUMED,API_OBSERVATION,API_OVERRIDE,API_ACCEPTED) if source is None else (
            "consumed.json","observation.json","override.json","accepted.json")
        need(not os.path.lexists(root/names[3]),"API acceptance already exists")
        consumed_raw,q=_api_json(root/names[0])
        if source is None:
            api_authorization(q,machine)  # spent authority is historical evidence
            prior,old,_=_api_stage_plan(machine)
            _api_candidate(q)
        else:
            recurring_api_authorization(q,machine)
            need(q["source"]==source,"Recurring consumed source changed")
            prior,old,_=_recurring_stage_plan(machine,q,settling=True)
            _recurring_api_candidate(q)
        new,override=api_update_plan(old,q["manifest"])
        _,actual=_api_json(root/names[2])
        observed_raw,observed=_api_json(root/names[1])
        need(actual==override and observed["request_id"]==q["request_id"] and observed["web"]==prior,
             "API transition observations differ")
        _require_containerd()
        _validate_loaded(new)
        _web_repair_networks(new)
        inventory=_web_repair_inventory(new)
        verify_api_replaced(observed["containers"],inventory)
        _observe_deployed(new)
        _wait_web()
        need(_stage_resource_digest()==observed["resources"],"Stage resources changed")
        if source is not None:
            # Before the only write-side smoke, leave a durable no-replay marker.
            # Keep it outside the immutable per-release evidence layout.
            _api_write(STAGE_ROOT/("api-recurring-settle-"+source),
                       {"consumed_sha256":hashlib.sha256(consumed_raw).hexdigest()})
        verify_thai_upload(_stage_env(STAGE_ROOT/"stage.env")["PDFHUB_STAGE_ADMIN_API_KEY"])
        need(_web_repair_inventory(new)==inventory and _stage_resource_digest()==observed["resources"],
             "API runtime changed during independent upload")
        _observe_deployed(new)
        result={"kind":"rcat.pdfhub.stage.accepted-api.v1","authorization":q,
                "independent_health_verified":True,"thai_upload_verified":True,
                "unchanged_sibling_count":5,"production_execution_enabled":False,
                "observation_sha256":hashlib.sha256(observed_raw).hexdigest(),
                "runtime_ids":inventory,"resource_digest":observed["resources"]}
        if source is not None:
            result.update(kind="rcat.pdfhub.stage.accepted-api.v2",
                          consumed_sha256=hashlib.sha256(consumed_raw).hexdigest())
        _api_write(root/names[3],result)
        return result
    finally:
        os.close(fd)


def _web_repair_inventory(plan, *, failed_web=False):
    ids = _docker("ps", "-aq", "--no-trunc", "--filter",
                  "label=com.docker.compose.project=" + PROJECT).splitlines()
    need(len(ids) == len(plan["services"]) and len(set(ids)) == len(ids)
         and all(re.fullmatch(r"[a-f0-9]{64}", x) for x in ids), "Stage inventory differs")
    rows = {}
    for row in json.loads(_docker("container", "inspect", *ids)):
        labels = row["Config"]["Labels"]
        name = labels.get("com.docker.compose.service")
        need(name in plan["services"] and name not in rows
             and labels.get("com.docker.compose.project") == PROJECT
             and row.get("Name") == "/" + PROJECT + "-" + name + "-1"
             and row["Image"] == plan["services"][name]["image"]
             and row["HostConfig"]["Privileged"] is False
             and row["HostConfig"]["NetworkMode"] != "host", "Stage container identity differs")
        state = row["State"]
        if name == "web":
            if failed_web:
                need(state["Status"] == "exited" and state["ExitCode"] == 1,
                     "Require observed failed Web baseline")
            else:
                need(state["Running"] is True and state["Status"] == "running",
                     "Require running Web baseline")
            need(all(m.get("Type") == "tmpfs" and m.get("Destination") == "/tmp"
                     for m in row.get("Mounts", []))
                 and row["HostConfig"]["ReadonlyRootfs"] is True
                 and row["Config"].get("User") == "nextjs"
                 and "ALL" in (row["HostConfig"].get("CapDrop") or []),
                 "Unexpected Web persistence, user or root filesystem")
        else:
            need(state["Running"] is True, "Healthy sibling not running")
            if name in ("api", "postgres", "valkey"):
                need(state["Health"]["Status"] == "healthy", "Healthy dependency differs")
        rows[name] = row["Id"]
    need(set(rows) == set(plan["services"]), "Incomplete Stage inventory")
    return rows


def _web_repair_networks(plan):
    for key, spec in plan["networks"].items():
        name = PROJECT + "_" + key
        row = json.loads(_docker("network", "inspect", name))[0]
        labels = row.get("Labels") or {}
        need(labels.get("com.docker.compose.project") == PROJECT
             and labels.get("com.docker.compose.network") == key
             and row["Driver"] == "bridge" and row["Scope"] == "local"
             and row["Internal"] == spec.get("internal", False), "Stage network differs")
        if key == "stage_data":
            need(any(x.get("Subnet") == "172.16.0.0/27" for x in row["IPAM"]["Config"]),
                 "Stage data IPAM differs")
    for key in VOLUME_KEYS:
        row = json.loads(_docker("volume", "inspect", PROJECT + "_" + key))[0]
        labels = row.get("Labels") or {}
        need(row["Driver"] == "local" and not row.get("Options")
             and labels.get("com.docker.compose.project") == PROJECT
             and labels.get("com.docker.compose.volume") == key
             and labels.get("rcat.target") == PROJECT, "Stage volume differs")


def _wait_web():
    # Caddy serves the ordinary Web root, not merely API health.
    for attempt in range(30):
        conn = http.client.HTTPConnection("127.0.0.1", PORT, timeout=5)
        try:
            conn.request("GET", "/")
            response = conn.getresponse()
            if response.status == 200 and "text/html" in (response.getheader("Content-Type") or ""):
                return
        except (OSError, http.client.HTTPException):
            # A starting Web container can briefly refuse the loopback request.
            # Retry only this read-only probe; the final attempt fails closed.
            if attempt == 29:
                raise StageError("Web root connection did not become ready") from None
        finally:
            conn.close()
        if attempt < 29:
            time.sleep(2)
    raise StageError("Web root did not become ready")


def replace_failed_web(directory, receipt_sha256, machine_id):
    """Explicit local root repair of only the admitted failed Stage Web container."""
    return _replace_web(directory, receipt_sha256, machine_id)


def replace_healthy_web(directory, receipt_sha256, machine_id, source, run_id, *, next_pilot=False, component_scope=False):
    """One exact separately authorized update of the accepted healthy Web baseline."""
    return _replace_web(directory, receipt_sha256, machine_id, source=source, run_id=run_id, next_pilot=next_pilot, component_scope=component_scope)


def accepted_web(machine_id, *, incoming=None, _with_receipts=False):
    """Replay immutable local settlements and signed Web receipts from the known anchor."""
    def load(path):
        _protected(path)
        need(0 < path.stat().st_size <= 16384, "Invalid Web history size")
        def unique(pairs):
            need(len(dict(pairs)) == len(pairs), "Duplicate Web history field")
            return dict(pairs)
        return json.loads(path.read_bytes(), object_pairs_hook=unique)

    tip = oci.web_anchor()
    seen = {k:{v} for k,v in tip.items()}
    requests = set()
    overrides = []
    override = STAGE_ROOT / "stage-web-next-update.json"
    while True:
        path = STAGE_ROOT / ("web-next-bounded-accepted-" + tip["source"])
        if not os.path.lexists(path):
            if incoming is not None:
                need(all(incoming[k] not in seen[k] for k in tip)
                     and incoming["request_id"] not in requests
                     and incoming["machine_id"]==machine_id and incoming["expected_web_image"]==tip["manifest"],
                     "Web transaction reuses prior identity")
            result = (tip, tuple(overrides), override)
            return (*result, frozenset(seen["receipt_sha256"])) if _with_receipts else result
        row = load(path)
        consumed = load(STAGE_ROOT / ("web-next-bounded-consumed-" + tip["source"]))
        q, auth = consumed["transaction"], consumed["authorization"]
        need(row == dict(kind="rcat.pdfhub.stage.accepted-web.v1",transaction=q,previous=tip,
                         independent_health_verified=True,unchanged_sibling_count=8,
                         production_execution_enabled=False)
             and row["independent_health_verified"] is True and row["production_execution_enabled"] is False
             and auth["expected_receipt_sha256"] == tip["receipt_sha256"]
             and auth["expected_web_image"] == q["expected_web_image"] == tip["manifest"]
             and auth["machine_id"] == q["machine_id"] == machine_id
             and auth["request_id"] == q["request_id"] and re.fullmatch(r"[a-f0-9]{32}",q["request_id"])
             and q["request_id"] not in requests, "Web acceptance transaction differs")
        after = {k:q[k] for k in tip}
        need(all(v not in seen[k] for k,v in after.items()) and re.fullmatch(r"[0-9a-f]{64}",after["receipt_sha256"])
             and re.fullmatch(r"[0-9a-f]{40}",after["source"]), "Web acceptance replay")
        custody = Path("/var/lib/rcat-pdfhub-stage-intake/pending-v1") / after["receipt_sha256"]
        _protected(custody, directory=True)
        for name in ("web-replacement.json","web-replacement.sig","web.oci.tar"):
            _protected(custody / name)
        need(oci.sha256_path(custody / "web-replacement.json") == after["receipt_sha256"],
             "Web predecessor receipt drift")
        signed = oci.verify_web_update(custody, STAGE_KEY, after["source"], after["run_id"],
                                       next_pilot=True, predecessor=tip)
        need(signed["image"]["image_manifest_digest"] == after["manifest"]
             and load(override) == {"services":{"web":{"image":after["manifest"]}}},
             "Web override or signed identity drift")
        requests.add(q["request_id"])
        for k,v in after.items():
            seen[k].add(v)
        overrides.append(override)
        tip = after
        override = STAGE_ROOT / ("stage-web-next-update-" + tip["source"] + ".json")


def _web_update_chain(next_pilot):
    """Verify prior overrides and signed custody, preserve existing files."""
    previous = STAGE_ROOT / "stage-web-replacement.json"
    _protected(previous)
    need(json.loads(previous.read_text()) == {"services": {"web": {"image": oci.WEB_UPDATE_BASELINE_IMAGE}}},
         "Accepted Web override differs")
    baseline_receipt = Path("/var/lib/rcat-pdfhub-stage-intake/pdfhub-web-92fc7f968cad-7at8tqq7/web-replacement.json")
    _protected(baseline_receipt)
    need(oci.sha256_path(baseline_receipt) == oci.WEB_UPDATE_BASELINE_RECEIPT,
         "Accepted Web receipt differs")
    update = STAGE_ROOT / "stage-web-update.json"
    if not next_pilot:
        return (previous,), update
    _protected(update)
    need(json.loads(update.read_text()) == {"services": {"web": {"image": oci.NEXT_WEB_BASE_IMAGE}}},
         "Accepted next-pilot Web override differs")
    custody = Path("/var/lib/rcat-pdfhub-stage-intake/pending-v1") / oci.NEXT_WEB_BASE_RECEIPT
    _protected(custody, directory=True)
    for name in ("web-replacement.json", "web-replacement.sig", "web.oci.tar"):
        _protected(custody / name)
    need(oci.sha256_path(custody / "web-replacement.json") == oci.NEXT_WEB_BASE_RECEIPT,
         "Accepted next-pilot Web receipt differs")
    prior = oci.verify_web_anchor(custody, STAGE_KEY)
    need(prior["image"]["image_manifest_digest"] == oci.NEXT_WEB_BASE_IMAGE,
         "Accepted next-pilot image differs")
    return (previous, update), STAGE_ROOT / "stage-web-next-update.json"


def _replace_web(directory, receipt_sha256, machine_id, *, source=None, run_id=None, next_pilot=False, component_scope=False):
    healthy_update = source is not None
    need(type(component_scope) is bool and (not component_scope or next_pilot), "Explicit component Web scope requires next pilot")
    need(healthy_update == (run_id is not None) and type(next_pilot) is bool
         and (not next_pilot or healthy_update), "Exact source, run and pilot required together")
    need(os.geteuid() == 0 and sys.flags.isolated and sys.dont_write_bytecode,
         "Explicit isolated local root action required")
    need(re.fullmatch(r"[a-f0-9]{32}", machine_id) is not None
         and Path("/etc/machine-id").read_text("ascii").strip() == machine_id,
         "Wrong approved Stage host")
    _protected(STAGE_ROOT, directory=True)
    _protected(STAGE_KEY)
    need(oci.sha256_path(STAGE_KEY) == STAGE_KEY_SHA256, "Existing signer differs")
    _protected(directory, directory=True)
    need(Path("/var/lib/rcat-pdfhub-stage-intake") in directory.parents,
         "Require existing private Stage custody")
    for name in ("web-replacement.json", "web-replacement.sig", "web.oci.tar"):
        _protected(directory / name)
    need(re.fullmatch(r"[a-f0-9]{64}", receipt_sha256) is not None
         and oci.sha256_path(directory / "web-replacement.json") == receipt_sha256,
         "Exact approved Web receipt differs")
    prior = accepted_web(machine_id) if next_pilot else None
    if healthy_update:
        record = oci.verify_web_update(directory, STAGE_KEY, source, run_id, next_pilot=next_pilot,
                                       predecessor=prior[0] if prior else None)
    else:
        record = oci.verify_web_replacement(directory, STAGE_KEY)
        source = oci.WEB_REPLACEMENT_SOURCE
    image = record["image"]["image_manifest_digest"]
    initial_plan = compose_plan(WEB_REPAIR_APPS, WEB_REPAIR_VENDORS)
    baseline_apps = dict(WEB_REPAIR_APPS)
    if healthy_update:
        baseline_apps["web"] = prior[0]["manifest"] if next_pilot else oci.WEB_UPDATE_BASELINE_IMAGE
    def accepted_api_state():
        if not component_scope:
            return accepted_api(machine_id)
        web_tip, _, _, receipts = accepted_web(machine_id, _with_receipts=True)
        need(web_tip == prior[0], "Component Web predecessor changed")
        api_tip, api_overrides = accepted_recurring_api(machine_id, receipts)
        return api_tip["manifest"], api_overrides
    api_image, api_chain = accepted_api_state()
    need(next_pilot or not api_chain, "Historical Web repair cannot replace an accepted API")
    baseline_apps["api"] = api_image
    old_plan = compose_plan(baseline_apps, WEB_REPAIR_VENDORS)
    plan = compose_plan({**baseline_apps, "web": image}, WEB_REPAIR_VENDORS)
    fd = os.open(STAGE_ROOT, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        base = STAGE_ROOT / "initial-compose.json"
        ipam = STAGE_ROOT / "stage-data-ipam.json"
        previous_override = STAGE_ROOT / "stage-web-replacement.json"
        override = previous_override
        chain = ()
        for path in (base, ipam):
            _protected(path)
        need(json.loads(base.read_text()) == initial_plan
             and json.loads(ipam.read_text()) == WEB_REPAIR_IPAM, "Protected Stage Compose model differs")
        if healthy_update:
            chain, override = _web_update_chain(next_pilot)
            if next_pilot:
                need(prior == accepted_web(machine_id), "Web predecessor changed")
                chain, override = chain + prior[1], prior[2]
                if prior[1]:
                    consumed = STAGE_ROOT / ("web-next-bounded-consumed-" + prior[0]["source"])
                    _protected(consumed)
                    q = json.loads(consumed.read_bytes())["transaction"]
                    need(accepted_web(machine_id,incoming=q)==prior, "Web predecessor changed")
                    need((q["source"],q["receipt_sha256"],q["machine_id"],q["manifest"],q["run_id"],
                          q["expected_web_image"]) == (source,receipt_sha256,machine_id,image,run_id,
                                                       prior[0]["manifest"]), "Web successor not reserved")
        need(not os.path.lexists(override), "Existing Web replacement requires reconciliation")
        need(accepted_api_state() == (api_image, api_chain), "Accepted API changed")
        chain += api_chain
        env = _stage_env(STAGE_ROOT / "stage.env")
        _require_containerd()
        _validate_loaded(old_plan)
        _web_repair_networks(old_plan)
        before = _web_repair_inventory(old_plan, failed_web=not healthy_update)
        if healthy_update:
            _observe_deployed(old_plan)
            _wait_web()
        need(oci.sha256_path(directory / "web-replacement.json") == receipt_sha256
             and oci.sha256_path(directory / "web.oci.tar") == record["image"]["archive_sha256"],
             "Signed Web evidence changed")
        tag = "rcat-pdf-hub/web:stage-" + source
        tags = _docker("image", "ls", "--format", "{{.Repository}}:{{.Tag}}").splitlines()
        if tag not in tags:
            with tempfile.TemporaryDirectory(prefix="pdfhub-web-load-", dir=STAGE_ROOT) as tmp:
                archive = Path(tmp) / "web.tar"
                need(_docker_archive(directory / "web.oci.tar", archive, image, tag) == image,
                     "Signed manifest differs")
                _docker("image", "load", "--input", str(archive), timeout=900)
        rows = json.loads(_docker("image", "inspect", tag))
        need(len(rows) == 1 and rows[0]["Id"] == image
             and rows[0]["Os"] == "linux" and rows[0]["Architecture"] == "amd64",
             "Actual Web Engine ID differs")
        labels = rows[0]["Config"]["Labels"]
        need(labels.get("org.opencontainers.image.revision") == source
             and labels.get("org.opencontainers.image.source") == oci.SOURCE_REPO,
             "Loaded Web source identity differs")
        _validate_loaded(plan)
        need(_web_repair_inventory(old_plan, failed_web=not healthy_update) == before, "Stage inventory changed")
        if healthy_update:
            _observe_deployed(old_plan)
            _wait_web()
        with override.open("x", encoding="utf-8") as stream:
            os.fchmod(stream.fileno(), 0o600)
            json.dump({"services": {"web": {"image": image}}}, stream, sort_keys=True)
            stream.flush()
            os.fsync(stream.fileno())
        os.fsync(fd)
        prefix = ("compose", "--project-name", PROJECT, "--project-directory", str(STAGE_ROOT),
                  "--env-file", "/dev/null", "-f", str(base), "-f", str(ipam))
        for prior_override in chain:
            prefix += ("-f", str(prior_override))
        prefix += ("-f", str(override))
        _docker(*prefix, "config", "--quiet", env=env)
        # Only the approved Web slot; never down, remove volumes, restart siblings, or pull.
        _docker(*prefix, "up", "--detach", "--no-deps", "--no-build", "--pull", "never", "web",
                env=env, timeout=210)
        _wait_web()
        after = _web_repair_inventory(plan)
        need(all(after[k] == before[k] for k in before if k != "web")
             and after["web"] != before["web"], "Sibling identity changed or Web not replaced")
        _observe_deployed(plan)
        _web_repair_networks(plan)
        return {"status": "healthy", "project": PROJECT, "component": "web",
                "web_image_id": image, "unchanged_sibling_count": 8,
                "receipt_sha256": receipt_sha256, "production_execution_enabled": False}
    finally:
        os.close(fd)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="mode", required=True)
    plan = sub.add_parser("plan", help="Read-only verify signed candidate and print standalone Compose JSON")
    plan.add_argument("candidate", type=Path)
    plan.add_argument("trusted_public_key", type=Path)
    for vendor in VENDOR_NAMES:
        plan.add_argument("--" + vendor + "-image-id", required=True)
    sub.add_parser("health", help="Read-only check proposed Stage loopback endpoint, not deployment identity")
    load = sub.add_parser("import-private", help="Import exact signed private Stage candidate only")
    load.add_argument("candidate", type=Path)
    load.add_argument("--receipt-sha256", required=True)
    load.add_argument("--machine-id", required=True)
    deploy = sub.add_parser("deploy-initial", help="Explicit local initial Stage deployment; no imports or upgrade")
    deploy.add_argument("candidate", type=Path)
    deploy.add_argument("--receipt-sha256", required=True)
    deploy.add_argument("--machine-id", required=True)
    for vendor in VENDOR_NAMES:
        deploy.add_argument("--" + vendor + "-image-id", required=True)
    repair = sub.add_parser("replace-failed-web", help="Replace only the exact failed Stage Web slot")
    repair.add_argument("candidate", type=Path)
    repair.add_argument("--receipt-sha256", required=True)
    repair.add_argument("--machine-id", required=True)
    update = sub.add_parser("replace-healthy-web", help="One exact authorized healthy Stage Web update")
    update.add_argument("candidate", type=Path)
    update.add_argument("--receipt-sha256", required=True)
    update.add_argument("--machine-id", required=True)
    update.add_argument("--source", required=True)
    update.add_argument("--run-id", type=int, required=True)
    update.add_argument("--next-pilot", action="store_true", help="Separately approved exact next Web baseline only")
    update.add_argument("--component-scope", action="store_true", help="Separately authorized component Web runtime only")
    for mode in ("replace-healthy-api","settle-healthy-api"):
        api = sub.add_parser(mode,help="Exact one-use approved API Stage continuation")
        api.add_argument("--machine-id",required=True)
    args = parser.parse_args()
    if args.mode == "plan":
        result = compose_plan(image_ids(args.candidate, args.trusted_public_key),
                              {vendor: getattr(args, vendor + "_image_id") for vendor in VENDOR_NAMES})
        print(json.dumps(result, indent=2))
        print("PDFHUB_STAGE_PLAN=PREPARATION_ONLY; HOST_ADMISSION=BLOCKED; DEPLOY=NOT_EXECUTED", file=sys.stderr)
    elif args.mode == "import-private":
        os.umask(0o077)
        need(os.geteuid() == 0 and sys.flags.isolated and sys.dont_write_bytecode,
             "Explicit isolated local root action required")
        need(re.fullmatch(r"[a-f0-9]{32}", args.machine_id) is not None
             and Path("/etc/machine-id").read_text("ascii").strip() == args.machine_id,
             "Wrong explicitly approved Stage host")
        print(json.dumps(_import_stage_images(args.candidate, args.receipt_sha256), sort_keys=True))
    elif args.mode in ("replace-healthy-api","settle-healthy-api"):
        os.umask(0o077)
        fn=replace_healthy_api if args.mode=="replace-healthy-api" else settle_healthy_api
        print(json.dumps(fn(args.machine_id),sort_keys=True))
    elif args.mode == "replace-healthy-web":
        os.umask(0o077)
        print(json.dumps(replace_healthy_web(args.candidate, args.receipt_sha256, args.machine_id,
                     args.source, args.run_id, next_pilot=args.next_pilot, component_scope=args.component_scope), sort_keys=True))
    elif args.mode == "replace-failed-web":
        os.umask(0o077)
        print(json.dumps(replace_failed_web(args.candidate, args.receipt_sha256, args.machine_id), sort_keys=True))
    elif args.mode == "deploy-initial":
        os.umask(0o077)
        print(json.dumps(deploy_initial(args.candidate, args.receipt_sha256, args.machine_id,
                     {name: getattr(args, name + "_image_id") for name in VENDOR_NAMES}), sort_keys=True))
    else:
        verify_health(read_health("/healthz"), read_health("/readyz"))
        print("PDFHUB_STAGE_HTTP_HEALTH=PASS; RUNTIME_IDENTITY_NOT_CLAIMED")


if __name__ == "__main__":
    try:
        main()
    except (StageError, oci.EvidenceError, OSError, ValueError, KeyError, TypeError, tarfile.TarError,
            http.client.HTTPException) as exc:
        print("PDFHUB_STAGE_RUNTIME_BLOCKED: " + (str(exc) if isinstance(exc, StageError) else type(exc).__name__), file=sys.stderr)
        raise SystemExit(1) from exc
