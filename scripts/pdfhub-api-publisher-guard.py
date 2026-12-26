#!/usr/bin/env python3
"""Source-only admission for a reviewed PDF API processing release."""
import importlib.util
import json
import os
import re
from pathlib import Path
import subprocess
import time
from datetime import datetime, timezone, timedelta

from pdf_api_recurring_scope import OID, verify_processing_git_trees
from pdf_component_scope import component_lineage_edge, EXACT_448

_spec = importlib.util.spec_from_file_location(
    "pdfhub_web_publisher_guard", Path(__file__).with_name("pdfhub-web-publisher-guard.py"))
_web = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_web)

API_CI_STEP = "Run backend regression and contract checks once"

# The owner-reviewed #450 product release failed at GitHub metadata retrieval
# before archiving. Only its direct, separately reviewed tooling repair is
# eligible here. The failed push is never retried or treated as deployed.
FAILED_SOURCE = "6f9f82f546865e6536f207b0f306e08b0c6216ee"
FAILED_PARENT = "2624c6fc8f92557711170b35c993cf0c3f66dbc1"
FAILED_RUN = 51519351328
SIGNED_WORKFLOW = 419776920
REPAIR_OLD = {
    ".github/workflows/manual-signed-source-inputs.yml": "591f432fc4c2ddb6da0f8c88a3e3a4f0a2f75f76",
    "scripts/pdfhub-web-publisher-guard.py": "149f5c8a74681786847095b440542f9a0b84400d",
    "scripts/pdfhub-api-publisher-guard.py": "7e011e782e39f450f39df126771f671bbea8852a",
    "scripts/tests/test_pdfhub_api_publisher_guard.py": "05f112f91c41a3ce10868316e8d94b4919bc872e",
    "scripts/ci-scope.py": "dce89af4a5a4bbe0009398ce4317d980cf68f0c9",
    "scripts/tests/test_ci_scope.py": "63305a5c6a89e8093e367da81d4fc28f46a8c67e",
}


def verify_publication_repair(child, git, api):
    _web.need(git("rev-list", "--parents", "-n", "1", FAILED_SOURCE).split()
              == [FAILED_SOURCE.encode(), FAILED_PARENT.encode()])
    _web.need(git("rev-list", "--parents", "-n", "1", child).split()
              == [child.encode(), FAILED_SOURCE.encode()])
    rows = git("diff-tree", "--no-commit-id", "--raw", "-r", "-z",
               "--no-renames", "--no-abbrev", FAILED_SOURCE, child, "--").split(b"\0")
    _web.need(rows[-1:] == [b""] and len(rows) == len(REPAIR_OLD)*2+1)
    edits = {}
    for meta,path in zip(rows[0:-1:2], rows[1::2]):
        pair = re.fullmatch(rb":100644 100644 ([0-9a-f]{40}) ([0-9a-f]{40}) M", meta)
        name = path.decode("ascii")
        _web.need(pair is not None and name in REPAIR_OLD and name not in edits
                  and pair[1].decode() == REPAIR_OLD[name] and pair[1] != pair[2])
        edits[name] = pair[2]
    _web.need(edits.keys() == REPAIR_OLD.keys())
    path = "/actions/runs/" + str(FAILED_RUN)
    run = api(path)
    _web.need(run["id"] == FAILED_RUN and run["workflow_id"] == SIGNED_WORKFLOW
              and run["head_sha"] == FAILED_SOURCE and run["head_branch"] == "main"
              and run["event"] == "push" and run["run_attempt"] == 1
              and run["status"] == "completed" and run["conclusion"] == "failure"
              and all(run[k]["id"] == _web.REPOSITORY_ID for k in ("repository","head_repository")))
    artifacts = api(path + "/artifacts?per_page=20")
    _web.need(artifacts["total_count"] == 0 and artifacts["artifacts"] == [])
    _web.need(required_ci(FAILED_SOURCE, api))



def git_entries(git, oid):
    result = {}
    for item in git("ls-tree", "-z", oid).split(b"\0"):
        if not item:
            continue
        meta, raw_path = item.split(b"\t", 1)
        mode, kind, blob = meta.decode("ascii").split()
        path = raw_path.decode("utf-8")
        if path in result or path in ("", ".", "..") or "/" in path or not OID.fullmatch(blob):
            raise ValueError("Invalid PDF release tree entry")
        result[path] = ((mode, kind), blob)
    return result


def validate(env, event, git, api, now):
    start = _web.utc(env.get("API_PUBLISHER_ISSUED_AT"))
    end = _web.utc(env.get("API_PUBLISHER_EXPIRES_AT"))
    source = env.get("GITHUB_SHA", "")
    anchor = env.get("API_PUBLISHER_BASE", "")
    component = anchor.startswith("reviewed-component:")
    if component:
        anchor = anchor.split(":", 1)[1]
    parent = event.get("before", "")
    _web.need(start <= now < end <= start + timedelta(days=30)
              and all(type(x) is str and OID.fullmatch(x) and x != "0"*40 for x in (source,parent,anchor))
              and source not in (parent,anchor))
    _web.need(env.get("GITHUB_EVENT_NAME") == "push" and env.get("GITHUB_REF") == "refs/heads/main"
              and env.get("GITHUB_ACTOR") == env.get("GITHUB_TRIGGERING_ACTOR") == "yiwssx"
              and env.get("GITHUB_ACTOR_ID") == "48784420" and env.get("GITHUB_RUN_ATTEMPT") == "1"
              and event.get("before") == parent and event.get("after") == source
              and event.get("ref") == "refs/heads/main" and event.get("forced") is False
              and event.get("deleted") is False and event.get("repository", {}).get("id") == 1343419944
              and event.get("sender", {}).get("id") == 48784420)
    _web.need(git("rev-parse", "HEAD").strip() == source.encode()
              and git("rev-list", "--parents", "-n", "1", source).split() == [source.encode(), parent.encode()])
    tree = lambda sha: git("rev-parse", sha + "^{tree}").strip().decode("ascii")
    rows=git("rev-list","--reverse","--parents","--max-count=17",anchor+".."+source).splitlines()
    _web.need(0<len(rows)<=16 and rows[-1].split()==[source.encode(),parent.encode()])
    previous=anchor
    for row in rows:
        edge=row.split()
        _web.need(len(edge)==2 and edge[1]==previous.encode())
        child=edge[0].decode("ascii")
        _web.need(OID.fullmatch(child) and child != "0"*40)
        exact = False
        if component:
            edge_scope = component_lineage_edge(
                tree(previous),tree(child),lambda t:git_entries(git,t),"api",latest=child==source,exact_revision=anchor!=_web.EXACT_448_PRE_TOOLING)
            exact = edge_scope == EXACT_448
        elif previous == FAILED_SOURCE:
            verify_publication_repair(child, git, api)
        else:
            verify_processing_git_trees(tree(previous),tree(child),lambda t:git_entries(git,t))
        if exact:
            _web.verify_exact_448_anchor(anchor,git)
            _web.need(child != source)
            _web.verify_reviewed_child(child,source,start,now,git,api,expected_number=448)
            _web.need(_web.required_push_ci(child,api,require_web_smoke=True))
        else:
            _web.verify_reviewed_child(child,source,start,now,git,api)
        previous=child
    return source, tree(source)


def required_ci(source, api):
    return (_web.required_workflow_ci(source, api, 411221516, {"ci/required"},
                                      required_named_step=API_CI_STEP)
            and _web.required_workflow_ci(source, api, 374310751,
                                          {"CodeQL (python)", "CodeQL (javascript-typescript)"}))


def main():
    raw = Path(os.environ["GITHUB_EVENT_PATH"]).read_bytes()
    _web.need(0 < len(raw) <= 1048576)
    event = json.loads(raw)

    def git(*args):
        result = subprocess.run(["git", "--no-replace-objects", *args], capture_output=True,
                                check=True, timeout=20)
        _web.need(len(result.stdout) <= 1048576)
        return result.stdout

    token = os.environ.get("PDFHUB_PUBLISHER_READ_TOKEN", "")
    _web.need(bool(token) and not any(c.isspace() for c in token))
    api = _web.api_reader(read_token=token)
    now = lambda: datetime.now(timezone.utc)
    source, tree = validate(os.environ, event, git, api, now())
    deadline = time.monotonic() + 480
    while not required_ci(source, api):
        _web.need(time.monotonic() < deadline)
        time.sleep(30)
    _web.need(validate(os.environ, event, git, api, now()) == (source, tree))
    print("PDFHUB_REVIEWED_API_SOURCE_PUBLICATION=PASS")


if __name__ == "__main__":
    main()
