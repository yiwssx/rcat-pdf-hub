#!/usr/bin/env python3
"""Validate the exact owner-dispatched API source inputs for the existing Stage builder.

The caller still verifies both GitHub attestations and compares the source
archive byte-for-byte with git archive. This module does not authorize or
execute production, deployment, publication, or a build.
"""
import hashlib
import json
from pathlib import Path
import re
import sys

REPO = "yiwssx/rcat-pdf-hub"
REPO_ID = 1343419944
OWNER_ID = 48784420
WORKFLOW = ".github/workflows/manual-signed-source-inputs.yml"


def need(ok, reason):
    if not ok:
        raise ValueError(reason)


def verify_publication(run, artifact, *, source, run_id, artifact_id, wrapper_digest, repository_id=REPO_ID):
    need(type(source) is str and re.fullmatch(r"[a-f0-9]{40}", source)
         and type(run_id) is int and run_id > 0 and type(artifact_id) is int and artifact_id > 0
         and type(wrapper_digest) is str and re.fullmatch(r"sha256:[a-f0-9]{64}", wrapper_digest),
         "Invalid API source publication pins")
    def repo_identity(row):
        return (row.get("id") == repository_id and row.get("full_name") == REPO)
    need(run.get("id") == run_id and run.get("head_sha") == source
         and run.get("head_branch") == "main" and run.get("event") == "workflow_dispatch"
         and run.get("run_attempt") == 1 and run.get("status") == "completed"
         and run.get("conclusion") == "success" and run.get("path") == WORKFLOW
         and (run.get("actor") or {}).get("id") == OWNER_ID
         and (run.get("triggering_actor") or {}).get("id") == OWNER_ID
         and repo_identity(run.get("repository") or {}) and repo_identity(run.get("head_repository") or {}),
         "Exact owner-signed API source run differs")
    w = artifact.get("workflow_run") or {}
    size = artifact.get("size_in_bytes")
    need(artifact.get("id") == artifact_id and artifact.get("expired") is False
         and artifact.get("name") == "pdfhub-source-inputs-" + source
         and artifact.get("digest") == wrapper_digest and type(size) is int and 0 < size <= 64*1024*1024
         and w.get("id") == run_id and w.get("head_sha") == source and w.get("head_branch") == "main"
         and w.get("repository_id") == repository_id,
         "Exact API source artifact differs")


def verify_api_inputs(receipt, root, source):
    need(receipt.get("schema_version") == 1
         and receipt.get("kind") == "rcat.pdf-hub.git-source-build-input-receipt"
         and receipt.get("source_repository") == REPO
         and receipt.get("source_commit") == source, "API source receipt differs")
    rows = [x for x in receipt["components"] if x["name"] == "api"]
    need(len(rows) == 1, "Missing or ambiguous API build-input receipt")
    row = rows[0]
    need(row["build_context"] == "apps/api"
         and row["dependency_or_font_manifest"] == "apps/api/requirements.lock"
         and row["published_oci_digest"] is None and row["built_image_attested"] is False,
         "Signed API build-input scope differs")
    for name, key in (("Dockerfile", "dockerfile_sha256"), ("requirements.lock", "dependency_or_font_manifest_sha256")):
        path = root / "apps/api" / name
        need(path.is_file() and not path.is_symlink()
             and hashlib.sha256(path.read_bytes()).hexdigest() == row[key],
             "Signed API build input differs")


def main(args):
    if len(args) == 7 and args[0] == "publication":
        run, artifact = (json.loads(Path(path).read_bytes()) for path in args[1:3])
        verify_publication(run, artifact, source=args[3], run_id=int(args[4]),
                           artifact_id=int(args[5]), wrapper_digest=args[6])
    elif len(args) == 4 and args[0] == "inputs":
        verify_api_inputs(json.loads(Path(args[1]).read_bytes()), Path(args[2]), args[3])
    else:
        raise ValueError("Invalid API source verification invocation")


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise SystemExit("PDFHUB_API_SOURCE_REFUSED: " + str(exc)) from exc
