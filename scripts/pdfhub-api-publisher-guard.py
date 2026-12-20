#!/usr/bin/env python3
"""Source-only admission for a reviewed PDF API processing release."""
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import time
from datetime import datetime, timezone, timedelta

from pdf_api_recurring_scope import OID, verify_processing_git_trees

_spec = importlib.util.spec_from_file_location(
    "pdfhub_web_publisher_guard", Path(__file__).with_name("pdfhub-web-publisher-guard.py"))
_web = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_web)

API_CI_STEP = "Run backend regression and contract checks once"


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
        verify_processing_git_trees(tree(previous),tree(child),lambda t:git_entries(git,t))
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

    api = _web.api_reader()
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
