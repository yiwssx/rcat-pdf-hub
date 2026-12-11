#!/usr/bin/env python3
"""Bounded source-only Web publication guard; never builds or deploys."""
import importlib.util
import json
import os
import re
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

SHA = re.compile(r"[0-9a-f]{40}")
PATH = b"apps/web/app/globals.css"
TOKEN = re.compile(rb"  --radius-lg: ([0-9]{1,2})px;\n")


def exact_projection(source, base, approved_source, git):
    # The fixed module has no authority by itself; this is called only after
    # the publisher or private discovery has validated its own enrollment.
    need(type(approved_source) is str and SHA.fullmatch(approved_source) and source == approved_source)
    spec = importlib.util.spec_from_file_location(
        "pdfhub_exact_projection", Path(__file__).with_name("pdfhub-web-exact-projection.py"))
    projection = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(projection)
    need(base != projection.REVIEW_BASE)
    projection.check(source, base, expected_source=approved_source,
                     expected_bridge=base, read_git=git, fetch_review=True)


def need(ok):
    if not ok:
        raise ValueError("PDF Hub bounded source publication refused")


def utc(value):
    need(type(value) is str and re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", value))
    return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def validate_delta(old, new):
    # Narrow proposed pilot: one existing radius token, not arbitrary CSS.
    need(0 < len(old) <= 65536 and 0 < len(new) <= 65536)
    a, b = old.splitlines(keepends=True), new.splitlines(keepends=True)
    need(len(a) == len(b))
    changes = [(x, y) for x, y in zip(a, b) if x != y]
    need(len(changes) == 1 and sum(TOKEN.fullmatch(x) is not None for x in a) == 1)
    before, after = (TOKEN.fullmatch(x) for x in changes[0])
    need(before is not None and after is not None and 12 <= int(after[1]) <= 24)


REPOSITORY = "yiwssx/rcat-pdf-hub"
REPOSITORY_ID = 1343419944
OWNER_ID = 48784420
REVIEWED_PR = 430
RECOVERY_PR = 432
CI_RECOVERY_PR = 433
CI_RECOVERY_BASE = "b0b07fb55cb1e09c16e7b18b1610e4cb455af87c"
DEPENDENCY_BASE = "7f346784c3f99c7e9de70799f9d7c70f2f03ff5f"
WEB_SMOKE = "Build and smoke-test changed frontend once"
RECOVERY_BASE = "d3e4a0e0568cc37f90e560bf88921e7e1a28090d"
OID = re.compile(r"[0-9a-f]{40}")


def api_get(path):
    # Public pinned repository metadata only; no new token or permissions.
    from urllib.request import HTTPRedirectHandler, Request, build_opener

    class NoRedirect(HTTPRedirectHandler):
        def redirect_request(self, *args, **kwargs):
            return None

    opener = build_opener(NoRedirect())
    with opener.open(Request("https://api.github.com/repos/" + REPOSITORY + path,
                             headers={"Accept": "application/vnd.github+json",
                                      "X-GitHub-Api-Version": "2022-11-28",
                                      "User-Agent": "rcat-hda08-exact-publication"}),
                     timeout=12) as reply:
        data = reply.read(2097153)
    need(0 < len(data) <= 2097152)
    return json.loads(data)


def reviewed_merge(env, source, start, now, git, api, *, number=REVIEWED_PR):
    approved_head = env.get("PILOT_PR_HEAD", "")
    approved_tree = env.get("PILOT_PR_TREE", "")
    need(OID.fullmatch(approved_head) and OID.fullmatch(approved_tree)
         and all(x != "0" * 40 for x in (approved_head, approved_tree))
         and not env.get("PILOT_EXACT_SOURCE", "") and api is not None)
    pr = api("/pulls/" + str(number))
    need(pr.get("number") == number and pr.get("state") == "closed"
         and pr.get("merged") is True and pr.get("draft") is False
         and pr.get("merge_commit_sha") == source
         and (pr.get("merged_by") or {}).get("id") == OWNER_ID
         and start <= utc(pr.get("merged_at")) <= now)
    head, base = pr.get("head") or {}, pr.get("base") or {}
    need(head.get("sha") == approved_head and base.get("ref") == "main"
         and all((ref.get("repo") or {}).get("id") == REPOSITORY_ID
                 and (ref.get("repo") or {}).get("full_name") == REPOSITORY
                 and (ref.get("repo") or {}).get("private") is False
                 for ref in (head, base)))
    reviewed = api("/git/commits/" + approved_head)
    need(reviewed.get("sha") == approved_head
         and (reviewed.get("tree") or {}).get("sha") == approved_tree)
    need(git("rev-parse", source + "^{tree}").strip() == approved_tree.encode())
    need(api("/git/ref/heads/main")["object"]["sha"] == source)


def required_workflow_ci(source, api, workflow, required_jobs, *, require_web_smoke=False):
    data = api("/actions/workflows/" + str(workflow) + "/runs?head_sha=" + source
               + "&branch=main&event=push&per_page=5")
    rows = data["workflow_runs"]
    need(type(rows) is list and data["total_count"] == len(rows) <= 1)
    if not rows:
        return False
    r = rows[0]
    need(r["head_sha"] == source and r["head_branch"] == "main" and r["event"] == "push"
         and r["workflow_id"] == workflow and type(r["id"]) is int and r["id"] > 0
         and r["run_attempt"] == 1
         and all(r[k]["id"] == REPOSITORY_ID for k in ("repository", "head_repository")))
    if r["status"] != "completed":
        return False
    need(r["conclusion"] == "success")
    response = api("/actions/runs/" + str(r["id"]) + "/jobs?filter=latest&per_page=30")
    jobs = response["jobs"]
    need(type(jobs) is list and response["total_count"] == len(jobs) <= 30)
    for name in required_jobs:
        matches = [job for job in jobs if job["name"] == name]
        need(len(matches) == 1)
        job = matches[0]
        need(job["run_id"] == r["id"] and job["head_sha"] == source
             and job["status"] == "completed" and job["conclusion"] == "success")
        if require_web_smoke and name == "ci/required":
            steps = [s for s in job.get("steps", []) if s.get("name") == WEB_SMOKE]
            need(len(steps) == 1 and steps[0].get("status") == "completed"
                 and steps[0].get("conclusion") == "success")
    return True


def required_push_ci(source, api, *, require_web_smoke=False):
    return all(required_workflow_ci(source, api, workflow, jobs,
                                    require_web_smoke=require_web_smoke) for workflow, jobs in (
        (411221516, {"ci/required"}),
        (374310751, {"CodeQL (python)", "CodeQL (javascript-typescript)"}),
    ))


def validate(env, event, git, now, api=None):
    base, source = env.get("PILOT_BASE", ""), env.get("GITHUB_SHA", "")
    start, end = utc(env.get("PILOT_ISSUED_AT")), utc(env.get("PILOT_EXPIRES_AT"))
    need(start <= now < end <= start + timedelta(days=30))
    need(SHA.fullmatch(base) and SHA.fullmatch(source) and source != base)
    need(env.get("GITHUB_EVENT_NAME") == "push" and env.get("GITHUB_REF") == "refs/heads/main"
         and env.get("GITHUB_ACTOR_ID") == "48784420" and env.get("GITHUB_ACTOR") == "yiwssx"
         and env.get("GITHUB_TRIGGERING_ACTOR") == "yiwssx" and env.get("GITHUB_RUN_ATTEMPT") == "1")
    need(event.get("before") == base and event.get("after") == source
         and event.get("ref") == "refs/heads/main" and event.get("forced") is False
         and event.get("deleted") is False and event.get("repository", {}).get("id") == 1343419944
         and event.get("sender", {}).get("id") == 48784420)
    need(git("rev-parse", "HEAD").strip() == source.encode("ascii"))
    need(git("rev-list", "--parents", "-n", "1", source).split() ==
         [source.encode("ascii"), base.encode("ascii")])
    approved_source = env.get("PILOT_EXACT_SOURCE", "")
    if any(env.get(k, "") for k in ("PILOT_PR_HEAD", "PILOT_PR_TREE")):
        reviewed = {RECOVERY_BASE: RECOVERY_PR, CI_RECOVERY_BASE: CI_RECOVERY_PR,
                    DEPENDENCY_BASE: CI_RECOVERY_PR}
        reviewed_merge(env, source, start, now, git, api,
                       number=reviewed.get(base, REVIEWED_PR))
        exact_projection(source, base, source, git)
        return "merged-pr"
    if approved_source:
        need(base not in (RECOVERY_BASE, CI_RECOVERY_BASE, DEPENDENCY_BASE))  # Recovery always needs the reviewed PR.
        exact_projection(source, base, approved_source, git)
        return "exact-source"
    need(git("diff", "--no-renames", "--name-status", "-z", base, source) ==
         b"M\0" + PATH + b"\0")
    for sha in (base, source):
        tree = git("ls-tree", sha, "--", PATH.decode("ascii"))
        need(re.fullmatch(rb"100644 blob [0-9a-f]{40}\t"+re.escape(PATH)+rb"\n", tree))
    validate_delta(git("show", base+":"+PATH.decode("ascii")),
                   git("show", source+":"+PATH.decode("ascii")))
    return "legacy-radius"


def main():
    raw = Path(os.environ["GITHUB_EVENT_PATH"]).read_bytes()
    need(0 < len(raw) <= 1024*1024)
    event = json.loads(raw)
    def git(*args):
        result = subprocess.run(["git", "--no-replace-objects", *args],
                                stdout=subprocess.PIPE, check=True, timeout=20)
        need(len(result.stdout) <= 1024*1024)
        return result.stdout
    mode = validate(os.environ, event, git, datetime.now(timezone.utc), api_get)
    if mode == "merged-pr":
        import time
        deadline = time.monotonic() + 480
        while not required_push_ci(os.environ["GITHUB_SHA"], api_get,
                                   require_web_smoke=(os.environ.get("PILOT_BASE") in (CI_RECOVERY_BASE, DEPENDENCY_BASE))):
            need(time.monotonic() < deadline)
            time.sleep(30)
        validate(os.environ, event, git, datetime.now(timezone.utc), api_get)
    print("PDFHUB_BOUNDED_SOURCE_PUBLICATION=PASS")


if __name__ == "__main__":
    main()
