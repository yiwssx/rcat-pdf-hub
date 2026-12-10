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
                     expected_bridge=base, read_git=git)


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


def validate(env, event, git, now):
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
    if approved_source:
        exact_projection(source, base, approved_source, git)
        return
    need(git("diff", "--no-renames", "--name-status", "-z", base, source) ==
         b"M\0" + PATH + b"\0")
    for sha in (base, source):
        tree = git("ls-tree", sha, "--", PATH.decode("ascii"))
        need(re.fullmatch(rb"100644 blob [0-9a-f]{40}\t"+re.escape(PATH)+rb"\n", tree))
    validate_delta(git("show", base+":"+PATH.decode("ascii")),
                   git("show", source+":"+PATH.decode("ascii")))


def main():
    raw = Path(os.environ["GITHUB_EVENT_PATH"]).read_bytes()
    need(0 < len(raw) <= 1024*1024)
    event = json.loads(raw)
    def git(*args):
        result = subprocess.run(["git", "--no-replace-objects", *args],
                                stdout=subprocess.PIPE, check=True, timeout=20)
        need(len(result.stdout) <= 1024*1024)
        return result.stdout
    validate(os.environ, event, git, datetime.now(timezone.utc))
    print("PDFHUB_BOUNDED_SOURCE_PUBLICATION=PASS")


if __name__ == "__main__":
    main()
