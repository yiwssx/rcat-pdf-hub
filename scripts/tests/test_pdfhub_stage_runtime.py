"""Offline synthetic Stage runtime preparation; no Docker daemon or host calls."""
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import shutil
import tarfile
import tempfile
import unittest
from unittest.mock import patch

from test_pdfhub_stage_oci import fixture, historical_custody, sign

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("stage_runtime", ROOT / "scripts/pdfhub-stage-runtime.py")
assert SPEC and SPEC.loader
runtime = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(runtime)


class StageRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.apps = {name: "sha256:" + char * 64 for name, char in zip(runtime.oci.COMPONENTS, "abc")}
        self.vendor = {name: "sha256:" + char * 64 for name, char in zip(runtime.VENDOR_NAMES, "def")}

    def test_standalone_model_is_stage_only_and_immutable(self):
        plan = runtime.compose_plan(self.apps, self.vendor)
        self.assertEqual(plan["name"], "rcat-pdfhub-stage")
        services = plan["services"]
        self.assertEqual({name for name, svc in services.items() if svc.get("ports")}, {"caddy"})
        self.assertEqual(services["caddy"]["ports"], ["127.0.0.1:18080:80"])
        self.assertEqual(set(plan["volumes"]), {"postgres_data", "valkey_data", "pdf_data"})
        self.assertTrue(all(v.get("external") is not True and "name" not in v for v in plan["volumes"].values()))
        self.assertTrue(plan["networks"]["stage_data"]["internal"])
        self.assertTrue(plan["networks"]["stage_app"]["internal"])
        self.assertEqual(set(services["caddy"]["networks"]), {"stage_app", "stage_edge"})
        self.assertTrue(all(s["pull_policy"] == "never" and "build" not in s for s in services.values()))
        self.assertTrue(all("container_name" not in s and "privileged" not in s for s in services.values()))
        self.assertTrue(all(s.get("network_mode") != "host" for s in services.values()))
        self.assertEqual(services["postgres"]["environment"]["POSTGRES_DB"], "pdfhub_stage")
        self.assertEqual(services["api"]["image"], self.apps["api"])
        self.assertEqual(services["web"]["image"], self.apps["web"])
        self.assertEqual(services["gotenberg"]["image"], self.apps["gotenberg"])
        api_env = services["api"]["environment"]
        self.assertEqual(api_env["PDFHUB_SESSION_COOKIE_NAME"], "pdfhub_stage_session")
        self.assertEqual(api_env["PDFHUB_STORAGE_BACKEND"], "local")
        for name in ("OIDC_ENABLED", "LDAP_ENABLED", "PAPERLESS_ENABLED", "WEB_CONSOLE_AUTO_LOGIN"):
            self.assertEqual(api_env["PDFHUB_" + name], "false")
        for worker, queue in zip(("worker-interactive", "worker", "worker-heavy"), runtime.QUEUE_NAMES):
            self.assertEqual(services[worker]["image"], self.apps["api"])
            self.assertEqual(services[worker]["command"][-1], queue)
            self.assertEqual(services[worker]["environment"], api_env)
            self.assertEqual(services[worker]["volumes"], ["pdf_data:/data"])
        self.assertNotIn("webhook", services)
        self.assertNotIn("/mnt/pdfhub-nas", json.dumps(plan))
        self.assertNotIn("/var/run/docker.sock", json.dumps(plan))
        self.assertNotIn("pdf.rcat.ac.th", json.dumps(plan))
        self.assertEqual(services["api"]["healthcheck"]["test"][-1], "http://localhost:8000/readyz")

    @unittest.skipUnless(shutil.which("docker"), "Docker Compose config parser unavailable")
    def test_compose_parser_accepts_stage_model_without_host_mutation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            config = root / "stage-compose.json"
            config.write_text(json.dumps(runtime.compose_plan(self.apps, self.vendor)))
            env = root / "stage.env"
            names = ("POSTGRES_PASSWORD", "LOCAL_ADMIN_PASSWORD_HASH", "WEBHOOK_MASTER_SECRET",
                     "API_KEY_PEPPER", "ADMIN_API_KEY", "DOWNLOAD_SIGNING_SECRET", "AUTH_TOKEN_SECRET")
            env.write_text("".join(f"PDFHUB_STAGE_{name}={'a' * 40}\n" for name in names))
            result = subprocess.run(
                ["docker", "compose", "--env-file", str(env), "-f", str(config),
                 "--project-name", runtime.PROJECT, "config", "--format", "json"],
                check=True, capture_output=True, text=True, timeout=30,
            )
            model = json.loads(result.stdout)
            self.assertEqual(model["name"], runtime.PROJECT)
            self.assertEqual(model["services"]["api"]["image"], self.apps["api"])
            self.assertEqual(model["services"]["caddy"]["ports"][0]["host_ip"], "127.0.0.1")
            self.assertEqual(str(model["services"]["caddy"]["ports"][0]["published"]), str(runtime.PORT))

    def test_private_docker_archive_has_only_signed_runnable_blobs_and_fixed_tag(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "source.oci.tar"
            dest = Path(tmp) / "image.tar"
            fixture(source, nested=True)
            observed = runtime.oci.inspect_archive(source)
            tag = "rcat-pdf-hub/api:stage-" + runtime.oci.SOURCE_SHA
            value = runtime._docker_archive(source, dest, observed["image_manifest_digest"], tag)
            with tarfile.open(dest) as tar:
                manifest = json.load(tar.extractfile("manifest.json"))
                self.assertEqual(manifest[0]["RepoTags"], [tag])
                self.assertEqual(value, observed["image_manifest_digest"])
                signed_name = "blobs/sha256/" + value[7:]
                signed = json.load(tar.extractfile(signed_name))
                self.assertEqual(manifest[0]["Config"], "blobs/sha256/" + signed["config"]["digest"][7:])
                index = json.load(tar.extractfile("index.json"))
                self.assertEqual(json.load(tar.extractfile("oci-layout")), {"imageLayoutVersion": "1.0.0"})
                self.assertEqual(len(index["manifests"]), 1)
                descriptor = index["manifests"][0]
                self.assertEqual(descriptor["digest"], value)
                self.assertEqual(descriptor["annotations"]["io.containerd.image.name"], "docker.io/" + tag)
                self.assertEqual(descriptor["annotations"]["org.opencontainers.image.ref.name"], tag)
                self.assertEqual(set(tar.getnames()),
                                 {"manifest.json", "index.json", "oci-layout", signed_name,
                                  manifest[0]["Config"], *manifest[0]["Layers"]})
                with tarfile.open(source) as original:
                    self.assertEqual(tar.extractfile(signed_name).read(), original.extractfile(signed_name).read())

    def test_private_docker_archive_preserves_repeated_layers_without_duplicate_members(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "source.oci.tar"
            dest = Path(tmp) / "image.tar"
            fixture(source, nested=True, repeated_layer=True)
            observed = runtime.oci.inspect_archive(source)
            digest = observed["image_manifest_digest"]
            tag = "rcat-pdf-hub/web:stage-" + runtime.oci.SOURCE_SHA
            self.assertEqual(runtime._docker_archive(source, dest, digest, tag), digest)
            signed_name = "blobs/sha256/" + digest[7:]
            with tarfile.open(dest) as tar, tarfile.open(source) as original:
                raw = original.extractfile(signed_name).read()
                self.assertEqual(tar.extractfile(signed_name).read(), raw)
                signed = json.loads(raw)
                expected = ["blobs/sha256/" + layer["digest"][7:] for layer in signed["layers"]]
                legacy = json.load(tar.extractfile("manifest.json"))[0]
                self.assertEqual(legacy["Layers"], expected)
                self.assertEqual(len(expected), 2)
                self.assertEqual(expected[0], expected[1])
                self.assertEqual(len(tar.getnames()), len(set(tar.getnames())))
                self.assertEqual(tar.extractfile(expected[0]).read(), original.extractfile(expected[0]).read())
                self.assertEqual(json.load(tar.extractfile("index.json"))["manifests"][0]["digest"], digest)

    def test_private_docker_archive_refuses_conflicting_repeated_layer_metadata(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "source.oci.tar"
            dest = Path(tmp) / "image.tar"
            fixture(source, conflicting_layer=True)
            with tarfile.open(source) as tar:
                digest = json.load(tar.extractfile("index.json"))["manifests"][0]["digest"]
            with self.assertRaisesRegex(runtime.StageError, "Conflicting runnable blob reference"):
                runtime._docker_archive(source, dest, digest,
                                        "rcat-pdf-hub/web:stage-" + runtime.oci.SOURCE_SHA)
            with self.assertRaisesRegex(runtime.oci.EvidenceError, "size"):
                runtime.oci.inspect_archive(source)

    def test_private_docker_archive_refuses_tampered_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "source.oci.tar"
            tampered = Path(tmp) / "tampered.oci.tar"
            dest = Path(tmp) / "image.tar"
            fixture(source, nested=True)
            observed = runtime.oci.inspect_archive(source)
            digest = observed["image_manifest_digest"]
            with tarfile.open(source, "r:") as original:
                manifest = json.load(original.extractfile("blobs/sha256/" + digest[7:]))
                config_name = "blobs/sha256/" + manifest["config"]["digest"][7:]
                with tarfile.open(tampered, "w") as output:
                    for member in original.getmembers():
                        if member.isfile():
                            raw = original.extractfile(member).read()
                            if member.name == config_name:
                                raw = bytes([raw[0] ^ 1]) + raw[1:]
                            output.addfile(member, io.BytesIO(raw))
                        else:
                            output.addfile(member)
            with self.assertRaises((runtime.oci.EvidenceError, runtime.StageError)):
                runtime._docker_archive(tampered, dest, digest,
                                        "rcat-pdf-hub/api:stage-" + runtime.oci.SOURCE_SHA)

    def test_containerd_store_is_required(self):
        with patch.object(runtime, "_docker", return_value=json.dumps(
                [["driver-type", "io.containerd.snapshotter.v1"]])):
            runtime._require_containerd()
        with patch.object(runtime, "_docker", return_value=json.dumps([["Backing Filesystem", "extfs"]])):
            with self.assertRaisesRegex(runtime.StageError, "containerd"):
                runtime._require_containerd()

    def test_web_only_inventory_refuses_running_baseline_and_foreign_mount(self):
        plan = runtime.compose_plan(runtime.WEB_REPAIR_APPS, runtime.WEB_REPAIR_VENDORS)
        rows = []
        for index, (name, svc) in enumerate(plan["services"].items(), 1):
            rows.append({
                "Id": f"{index:064x}", "Name": "/" + runtime.PROJECT + "-" + name + "-1",
                "Image": svc["image"],
                "Config": {"User": "nextjs" if name == "web" else "", "Labels": {
                    "com.docker.compose.project": runtime.PROJECT,
                    "com.docker.compose.service": name}},
                "HostConfig": {"Privileged": False, "NetworkMode": "bridge",
                               "ReadonlyRootfs": name == "web", "CapDrop": ["ALL"] if name == "web" else []},
                "Mounts": [{"Type": "tmpfs", "Destination": "/tmp"}] if name == "web" else [],
                "State": {"Status": "exited" if name == "web" else "running",
                          "ExitCode": 1 if name == "web" else 0,
                          "Running": name != "web", "Health": {"Status": "healthy"}}})
        ids = "\n".join(row["Id"] for row in rows)
        web = next(row for row in rows if row["Config"]["Labels"]["com.docker.compose.service"] == "web")
        def inventory():
            with patch.object(runtime, "_docker", side_effect=[ids, json.dumps(rows)]):
                return runtime._web_repair_inventory(plan, failed_web=True)
        self.assertEqual(set(inventory()), set(plan["services"]))
        web["Mounts"] = [{"Type": "bind", "Destination": "/app"}]
        with self.assertRaisesRegex(runtime.StageError, "persistence"):
            inventory()
        web["Mounts"] = []
        web["State"]["Status"] = "running"
        with self.assertRaisesRegex(runtime.StageError, "failed Web baseline"):
            inventory()

    def test_healthy_web_update_checks_running_nonroot_web_and_rejects_mount_drift(self):
        plan = runtime.compose_plan({**runtime.WEB_REPAIR_APPS, "web": runtime.oci.WEB_UPDATE_BASELINE_IMAGE},
                                    runtime.WEB_REPAIR_VENDORS)
        rows = []
        for index, (name, svc) in enumerate(plan["services"].items(), 1):
            rows.append({
                "Id": f"{index:064x}", "Name": "/" + runtime.PROJECT + "-" + name + "-1",
                "Image": svc["image"],
                "Config": {"User": "nextjs" if name == "web" else "", "Labels": {
                    "com.docker.compose.project": runtime.PROJECT,
                    "com.docker.compose.service": name}},
                "HostConfig": {"Privileged": False, "NetworkMode": "bridge",
                               "ReadonlyRootfs": name == "web", "CapDrop": ["ALL"] if name == "web" else []},
                "Mounts": [{"Type": "tmpfs", "Destination": "/tmp"}] if name == "web" else [],
                "State": {"Status": "running", "ExitCode": 0, "Running": True,
                          "Health": {"Status": "healthy"}}})
        ids = "\n".join(row["Id"] for row in rows)
        web = next(row for row in rows if row["Config"]["Labels"]["com.docker.compose.service"] == "web")
        def inventory():
            with patch.object(runtime, "_docker", side_effect=[ids, json.dumps(rows)]):
                return runtime._web_repair_inventory(plan)
        self.assertEqual(set(inventory()), set(plan["services"]))
        web["Mounts"] = [{"Type": "bind", "Destination": "/app"}]
        with self.assertRaisesRegex(runtime.StageError, "persistence"):
            inventory()
        web["Mounts"] = []
        web["State"]["Running"] = False
        with self.assertRaisesRegex(runtime.StageError, "running Web"):
            inventory()

    def test_web_repair_changes_only_web_image_in_canonical_plan(self):
        before = runtime.compose_plan(runtime.WEB_REPAIR_APPS, runtime.WEB_REPAIR_VENDORS)
        image = "sha256:" + "a" * 64
        after = runtime.compose_plan({**runtime.WEB_REPAIR_APPS, "web": image}, runtime.WEB_REPAIR_VENDORS)
        before["services"]["web"]["image"] = image
        self.assertEqual(before, after)
        self.assertEqual(runtime.WEB_REPAIR_IPAM["networks"]["stage_data"]["ipam"]["config"],
                         [{"subnet": "172.16.0.0/27"}])

    def test_web_readiness_retries_only_read_only_probe_and_fails_closed(self):
        with patch.object(runtime.http.client, "HTTPConnection") as conn, patch.object(runtime.time, "sleep"):
            conn.return_value.request.side_effect = OSError("not ready")
            with self.assertRaisesRegex(runtime.StageError, "Web root connection"):
                runtime._wait_web()
            self.assertEqual(conn.call_count, 30)
            self.assertEqual(conn.return_value.close.call_count, 30)

    def test_successor_uses_complete_accepted_chain_only(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(runtime,"STAGE_ROOT",Path(tmp)), \
             patch.object(runtime,"_protected"), patch.object(runtime.oci,"verify_web_update") as verify, \
             patch.object(runtime.oci,"sha256_path") as digest:
            root=Path(tmp)
            tip=runtime.oci.web_anchor()
            override=root/"stage-web-next-update.json"
            records={}
            digest.side_effect=lambda path:path.parent.name
            verify.side_effect=lambda directory,*a,**kw:records[directory.name]
            for i,c in enumerate("abc",1):
                parent=tip
                tip=dict(source=c*40,manifest="sha256:"+c*64,receipt_sha256=str(i)*64,run_id=i)
                q=dict(tip,expected_web_image=parent["manifest"],machine_id="1"*32,request_id=c*32)
                auth=dict(expected_receipt_sha256=parent["receipt_sha256"],expected_web_image=parent["manifest"],
                          machine_id=q["machine_id"],request_id=q["request_id"])
                consumed=root/("web-next-bounded-consumed-"+parent["source"])
                consumed.write_text(json.dumps(dict(transaction=q,authorization=auth)))
                records[tip["receipt_sha256"]]={"image":{"image_manifest_digest":tip["manifest"]}}
                override.write_text(json.dumps({"services":{"web":{"image":tip["manifest"]}}}))
                result=dict(kind="rcat.pdfhub.stage.accepted-web.v1",transaction=q,
                            previous=parent,independent_health_verified=True,unchanged_sibling_count=8,
                            production_execution_enabled=False)
                accepted=root/("web-next-bounded-accepted-"+parent["source"])
                self.assertEqual(runtime.accepted_web("1"*32)[0],parent)
                accepted.write_text(json.dumps(result))
                actual,paths,override=runtime.accepted_web("1"*32)
                self.assertEqual(actual,tip)
                self.assertEqual(len(paths),i)
            # An older request ID or receipt may not be recycled by a new source.
            incoming=dict(source="d"*40,manifest="sha256:"+"d"*64,receipt_sha256="4"*64,run_id=4,
                          request_id="e"*32,machine_id="1"*32,expected_web_image=tip["manifest"])
            self.assertEqual(runtime.accepted_web("1"*32,incoming=incoming)[0],tip)
            for reused in (dict(request_id="a"*32),dict(receipt_sha256="2"*64),dict(source="a"*40)):
                with self.assertRaises(runtime.StageError):
                    runtime.accepted_web("1"*32,incoming=incoming|reused)
            accepted.write_text(json.dumps(dict(result,independent_health_verified=False)))
            with self.assertRaises(runtime.StageError):
                runtime.accepted_web("1"*32)

    def test_next_pilot_keeps_old_overrides_and_checks_prior_signed_receipt(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            old, update = root/"stage-web-replacement.json", root/"stage-web-update.json"
            with historical_custody(root, runtime), patch.object(runtime, "_protected"):
                self.assertEqual(runtime._web_update_chain(False), ((old,),update))
                self.assertEqual(runtime._web_update_chain(True),
                                 ((old,update),root/"stage-web-next-update.json"))
                update.write_text("{}")
                with self.assertRaises(runtime.StageError):
                    runtime._web_update_chain(True)

    def test_anchor_is_evidence_only_and_cannot_be_rebound(self):
        oci = runtime.oci
        with tempfile.TemporaryDirectory() as tmp, historical_custody(Path(tmp), runtime) as (directory, key, private):
            receipt = directory/"web-replacement.json"
            raw = receipt.read_bytes()
            value = json.loads(raw)
            self.assertEqual(oci.verify_web_anchor(directory, key), value)
            for pilot in (False, True):
                for source in (oci.SOURCE_SHA, oci.WEB_REPLACEMENT_SOURCE, oci.NEXT_WEB_BASE_SOURCE):
                    with self.assertRaisesRegex(oci.EvidenceError, "Exact new"):
                        oci.verify_web_update(directory, key, source, 123, next_pilot=pilot)
                for run in (oci.SOURCE_SIGNING_RUN, oci.WEB_REPLACEMENT_RUN, oci.web_anchor()["run_id"]):
                    with self.assertRaisesRegex(oci.EvidenceError, "Exact new"):
                        oci.web_update_receipt(directory, key, "a"*40, run, next_pilot=pilot)
            for path in (receipt, receipt.with_suffix(".sig"), directory/"web.oci.tar"):
                original = path.read_bytes()
                path.write_bytes(original[:-1] + bytes([original[-1] ^ 1]))
                with self.subTest(path=path.name), self.assertRaises(oci.EvidenceError):
                    oci.verify_web_anchor(directory, key)
                path.write_bytes(original)
            signature = receipt.with_suffix(".sig")
            signature.write_bytes(signature.read_bytes() + b"trailing")
            with self.assertRaisesRegex(oci.EvidenceError, "signature verification FAIL"):
                oci.verify_web_anchor(directory, key)
            receipt.write_bytes(raw + b"\n")
            sign(receipt, private)
            with self.assertRaisesRegex(oci.EvidenceError, "receipt differs"):
                oci.verify_web_anchor(directory, key)
            # Even a valid signature and matching fixture digest cannot redefine the anchor.
            for field, replacement in (
                ("reviewed_source_sha", "a"*40), ("signed_source_inputs_run_id", 987),
                ("baseline_receipt_sha256", "b"*64), ("baseline_web_image_id", "sha256:"+"c"*64),
                ("image", dict(value["image"], image_manifest_digest="sha256:"+"d"*64)),
            ):
                receipt.write_text(json.dumps(value | {field: replacement}))
                sign(receipt, private)
                with self.subTest(field=field), patch.object(oci, "NEXT_WEB_BASE_RECEIPT", oci.sha256_path(receipt)), \
                     self.assertRaisesRegex(oci.EvidenceError, "Signed Web anchor"):
                    oci.verify_web_anchor(directory, key)
            fixture(directory/"web.oci.tar", source_sha="a"*40)
            manifest = oci._inspect_approved_archive(directory/"web.oci.tar", "a"*40,
                                                     approved_web_source="a"*40)["image_manifest_digest"]
            for pin in ("WEB_BASELINE_IMAGE", "WEB_UPDATE_BASELINE_IMAGE", "NEXT_WEB_BASE_IMAGE"):
                with patch.object(oci, pin, manifest), self.assertRaisesRegex(oci.EvidenceError, "cannot be replayed"):
                    oci.web_update_receipt(directory, key, "a"*40, 123, next_pilot=True)

    def test_web_candidate_build_script_syntax_and_scoped_inputs(self):
        script = ROOT / "scripts/pdfhub-stage-web-candidate.sh"
        subprocess.run(["bash", "-n", str(script)], check=True, capture_output=True)
        value = script.read_text()
        for required in ("--source-digest", "--signer-workflow", "web-receipt", "web-verify",
                         "docker --context", "type=oci,dest=", "apps/web", "5368709120"):
            self.assertIn(required, value)
        # The private-engine path rechecks after startup. The separate
        # exact-dependency branch rechecks at the Web projection boundary.
        self.assertEqual(sum(line.strip()=="check_next_publication" for line in value.splitlines()), 7)
        self.assertIn("    start_private_engine\n    check_next_publication", value)
        checks = [i for i,line in enumerate(value.splitlines()) if line.strip()=="check_next_publication"]
        lines=value.splitlines()
        reserve=next(i for i,line in enumerate(lines) if "--reserve-next-build" in line)
        build=next(i for i,line in enumerate(lines) if 'buildx build --builder' in line)
        sign=next(i for i,line in enumerate(lines) if 'openssl dgst -sha256 -sign' in line)
        branches = [i for i,line in enumerate(lines)
                    if line.strip() == 'if [[ -v PDFHUB_STAGE_DEPENDENCY_PUBLICATION_TREE ]]; then'
                    and i+1 < len(lines)
                    and lines[i+1].strip() == ('[[ "$mode" == next && "$standing" == 1 ]]'
                                             ' || die "Protected dependency publication only"')]
        self.assertEqual(len(branches), 1)
        exact = branches[0]
        fallback=next(i for i,line in enumerate(lines) if 'elif [[ "$mode" == next && -n "${PDFHUB_STAGE_EXACT_SOURCE:-}" ]]' in line)
        self.assertLess(checks[0],exact)
        self.assertLess(exact,checks[1])
        self.assertLess(checks[1],fallback)
        self.assertLess(fallback,checks[2])
        self.assertLess(checks[2],reserve)
        start=next(i for i,line in enumerate(lines) if line.strip()=="start_private_engine")
        self.assertLess(reserve,start)
        self.assertLess(start,checks[3])
        self.assertLess(checks[3],build)
        self.assertLess(build,checks[4])
        self.assertLess(checks[4],sign)
        binding=next(i for i,line in enumerate(lines) if '"web-next-admission.json").open("xb")' in line)
        binding_sign=next(i for i,line in enumerate(lines) if 'openssl dgst -sha256 -sign "$priv" -out "$candidate/.web-next-admission.sig"' in line)
        self.assertLess(sign,checks[5])
        self.assertLess(checks[5],binding)
        self.assertLess(binding,checks[6])
        self.assertLess(checks[6],binding_sign)
        self.assertIn("pdfhub-web-discover.py", value)
        self.assertIn("PDFHUB_STAGE_PILOT_BRIDGE", value)
        self.assertIn("--discover-next", value)
        self.assertIn("WAITING_ELIGIBLE_PUBLICATION", value)
        self.assertNotIn("--load", value)
        self.assertNotIn("--push", value)
        self.assertNotIn("ops/gotenberg/fonts", value)

    def test_fresh_target_refuses_existing_project(self):
        with patch.object(runtime, "_docker", return_value=runtime.PROJECT + "-api-1"):
            with self.assertRaisesRegex(runtime.StageError, "already exist"):
                runtime._fresh_target()

    def test_loaded_images_must_be_exact_local_ids(self):
        model = runtime.compose_plan(self.apps, self.vendor)
        with patch.object(runtime, "_docker", return_value=json.dumps([{"Id": "sha256:" + "f"*64,
                        "Os": "linux", "Architecture": "amd64"}])):
            with self.assertRaisesRegex(runtime.StageError, "not available"):
                runtime._validate_loaded(model)

    def test_only_dedicated_secrets_accepted_as_literal(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(runtime, "_protected"):
            file = Path(tmp) / "stage.env"
            values = {key: "a"*32 for key in runtime.SECRET_KEYS}
            values["PDFHUB_STAGE_LOCAL_ADMIN_PASSWORD_HASH"] = "$argon2id$literal"
            file.write_text("".join(key + "=" + value + "\n" for key, value in values.items()))
            self.assertEqual(runtime._stage_env(file), values)
            file.write_text(file.read_text() + "COMPOSE_PROJECT_NAME=production\n")
            with self.assertRaises(runtime.StageError):
                runtime._stage_env(file)

    def test_bad_image_reference_or_missing_component_refused(self):
        for bad in ("latest", "postgres:18.6-bookworm", "sha256:" + "a" * 12):
            with self.assertRaisesRegex(runtime.StageError, "immutable"):
                runtime.compose_plan({**self.apps, "api": bad}, self.vendor)
        with self.assertRaisesRegex(runtime.StageError, "exactly"):
            runtime.compose_plan({"api": self.apps["api"]}, self.vendor)
        with self.assertRaisesRegex(runtime.StageError, "Stage-approved"):
            runtime.compose_plan(self.apps, {"postgres": self.vendor["postgres"]})
        with self.assertRaisesRegex(runtime.StageError, "substitute"):
            runtime.compose_plan({**self.apps, "web": self.apps["api"]}, self.vendor)

    def test_health_requires_both_endpoints_and_all_dependencies(self):
        health = {"status": "ok", "services": {"database": True, "redis": True}}
        ready = {"status": "ready", "services": {"database": True, "redis": True,
                                               "storage": True, "gotenberg": True}}
        runtime.verify_health(health, ready)
        for payload in ({"status": "ok"}, {"status": "ready", "services": {}},
                        {**ready, "services": {**ready["services"], "gotenberg": False}}):
            with self.assertRaises(runtime.StageError):
                runtime.verify_health(health, payload)

    def test_idle_guard_rejects_foreign_queues_or_unfinished_jobs(self):
        queues = dict.fromkeys(runtime.QUEUE_NAMES, 0)
        runtime.verify_idle(queues, 0)
        for bad_queues, pending in (({"pdf": 0}, 0), ({**queues, runtime.QUEUE_NAMES[0]: 1}, 0),
                                    (queues, 1), (queues, False)):
            with self.assertRaises(runtime.StageError):
                runtime.verify_idle(bad_queues, pending)

    def test_recovery_preconditions_bind_existing_stage_and_evidence(self):
        plan = runtime.compose_plan(self.apps, self.vendor)
        args = {
            "observed_project": runtime.PROJECT,
            "observed_image_ids": {n: s["image"] for n, s in plan["services"].items()},
            "observed_volume_names": {f"{runtime.PROJECT}_{k}" for k in runtime.VOLUME_KEYS},
            "queues": dict.fromkeys(runtime.QUEUE_NAMES, 0),
            "active_jobs": 0,
            "verified_backup_digest": "sha256:" + "7" * 64,
            "verified_restore_receipt_digest": "sha256:" + "8" * 64,
        }
        runtime.verify_recovery_preconditions(plan, **args)
        for prior in ({"name": runtime.PROJECT, "services": {}},
                      {**plan, "services": {k: v for k, v in plan["services"].items() if k != "worker"}},
                      {**plan, "services": {**plan["services"], "worker": {**plan["services"]["worker"],
                                                                        "image": self.apps["web"]}}},
                      {**plan, "networks": {**plan["networks"], "stage_data": {}}}):
            with self.assertRaises(runtime.StageError):
                runtime.verify_recovery_preconditions(prior, **{
                    **args, "observed_image_ids": {k: v["image"] for k, v in prior["services"].items()},
                })
        for changes in ({"observed_project": "pdf-hub"}, {"observed_volume_names": {"pdf-hub_pdf_data"}},
                        {"observed_image_ids": {}}, {"active_jobs": 1},
                        {"verified_backup_digest": ""}, {"verified_restore_receipt_digest": ""}):
            with self.assertRaises(runtime.StageError):
                runtime.verify_recovery_preconditions(plan, **{**args, **changes})

    def test_real_synthetic_signature_and_manifest_digest_admission(self):
        # A disposable test key and synthetic image bytes only; never real private inputs.
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stderr(io.StringIO()):
            root = Path(tmp)
            priv = root / "test.pem"
            pub = root / "test.pub"
            subprocess.run(["openssl", "genpkey", "-algorithm", "RSA", "-pkeyopt", "rsa_keygen_bits:2048",
                            "-out", str(priv)], check=True, capture_output=True)
            subprocess.run(["openssl", "pkey", "-in", str(priv), "-pubout", "-out", str(pub)],
                           check=True, capture_output=True)
            expected = {}
            for component in runtime.oci.COMPONENTS:
                archive = root / f"{component}.oci.tar"
                fixture(archive, nested=True)
                info = runtime.oci.inspect_archive(archive)
                (root / f"{component}.metadata.json").write_text(json.dumps(info), encoding="utf-8")
                expected[component] = info["image_manifest_digest"]
            receipt = runtime.oci.create_receipt(root, runtime.oci.SOURCE_SHA, pub)
            sig = root / "candidate.sig"
            subprocess.run(["openssl", "dgst", "-sha256", "-sign", str(priv), "-out", str(sig), str(receipt)],
                           check=True, capture_output=True)
            self.assertEqual(runtime.image_ids(root, pub), expected)
            payload = json.loads(receipt.read_text())
            payload["staging_only"] = False
            receipt.write_text(json.dumps(payload), encoding="utf-8")
            subprocess.run(["openssl", "dgst", "-sha256", "-sign", str(priv), "-out", str(sig), str(receipt)],
                           check=True, capture_output=True)
            with self.assertRaisesRegex(runtime.StageError, "private Stage"):
                runtime.image_ids(root, pub)
            # The verifier saw a signed non-Stage receipt. An unsigned replacement
            # after verification must not turn it into an accepted Stage receipt.
            original_verify = runtime.oci.verify_candidate
            def replace_after_verify(*args):
                verified = original_verify(*args)
                payload["staging_only"] = True
                receipt.write_text(json.dumps(payload), encoding="utf-8")
                return verified
            with patch.object(runtime.oci, "verify_candidate", side_effect=replace_after_verify):
                with self.assertRaisesRegex(runtime.StageError, "private Stage"):
                    runtime.image_ids(root, pub)
            receipt.write_text("tamper", encoding="utf-8")
            with self.assertRaisesRegex(runtime.oci.EvidenceError, "signature"):
                runtime.image_ids(root, pub)


if __name__ == "__main__":
    unittest.main()
