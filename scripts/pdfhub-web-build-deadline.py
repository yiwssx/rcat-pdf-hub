"""Read-only, exact PDF Web private-builder deadline enrollment."""
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys

FILE = Path("/etc/rcat-stage-exec/pdf-web-build-window.json")


def need(ok):
    if not ok:
        raise ValueError("PDF private build deadline refused")


def time(value):
    need(isinstance(value, str) and re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", value))
    return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def unique(pairs):
    need(len(dict(pairs)) == len(pairs))
    return dict(pairs)


def protected():
    for parent in FILE.parents:
        s = parent.lstat()
        need(stat.S_ISDIR(s.st_mode) and s.st_uid == 0 and not s.st_mode & 0o022)
    def identity(s):
        return s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns
    with os.fdopen(os.open(FILE, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as f:
        s = os.fstat(f.fileno())
        need(stat.S_ISREG(s.st_mode) and s.st_uid == s.st_gid == 0 and s.st_nlink == 1
             and stat.S_IMODE(s.st_mode) == 0o644 and 0 < s.st_size <= 8192)
        raw = f.read(8193)
        need(len(raw) == s.st_size and identity(s) == identity(os.fstat(f.fileno())) == identity(FILE.lstat()))
    return raw


def remaining(raw, env, pins, now):
    q = json.loads(raw, object_pairs_hook=unique)
    need(type(q) is dict and set(q) == {"kind","repository_id","source","run_id","artifact_id",
        "wrapper_digest","standing_digest","tree","issued_at","expires_at"})
    need(q["kind"] == "rcat.pdfhub.web.private-build-window.v1" and q["repository_id"] == 1343419944)
    need(isinstance(q["source"], str) and re.fullmatch(r"[a-f0-9]{40}", q["source"])
         and q["source"] != "0"*40
         and type(q["run_id"]) is int and q["run_id"] > 0
         and type(q["artifact_id"]) is int and q["artifact_id"] > 0)
    for key, pattern in (("wrapper_digest", r"sha256:[a-f0-9]{64}"), ("standing_digest", r"sha256:[a-f0-9]{64}"),
                         ("tree", r"[a-f0-9]{40}")):
        need(isinstance(q[key], str) and re.fullmatch(pattern, q[key]) and set(q[key].split(":")[-1]) != {"0"})
    need(q["standing_digest"] == env["PDFHUB_STAGE_STANDING_DIGEST"]
         and q["tree"] == env["PDFHUB_STAGE_DEPENDENCY_PUBLICATION_TREE"])
    start, end = time(q["issued_at"]), time(q["expires_at"])
    need(time(env["PDFHUB_STAGE_PILOT_ISSUED_AT"]) <= start <= now < end <= start + timedelta(hours=2)
         and end <= time(env["PDFHUB_STAGE_PILOT_EXPIRES_AT"]))
    digest = hashlib.sha256(raw).hexdigest()
    if pins:
        need(len(pins) == 5 and pins == [q["source"], str(q["run_id"]), str(q["artifact_id"]), q["wrapper_digest"], digest])
    seconds = int((end - now).total_seconds())
    need(seconds > 30)
    return seconds, digest


if __name__ == "__main__":
    try:
        print(*remaining(protected(), os.environ, sys.argv[1:], datetime.now(timezone.utc)))
    except (KeyError, ValueError, TypeError, OSError):
        raise SystemExit("PDFHUB_PRIVATE_BUILD_WINDOW=REFUSED") from None
