"""Read-only, exact PDF Web private-builder deadline enrollment."""
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import sys
import time as clock

FILE = Path("/etc/cron.d/.rcat-pdfhub-web-build-window.json")
SYSCTL = Path("/usr/sbin/sysctl")
TIMEOUT = Path("/usr/bin/timeout")
TIMEOUT_TARGETS = {TIMEOUT, Path("/usr/lib/cargo/bin/coreutils/timeout")}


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


def private_engine_path(path):
    need(isinstance(path, str) and all(Path(p).is_absolute() for p in path.split(os.pathsep)))
    projected = path + os.pathsep + str(SYSCTL.parent)
    need(SYSCTL.resolve(strict=True) == SYSCTL)
    for parent in SYSCTL.parents:
        info = parent.lstat()
        need(stat.S_ISDIR(info.st_mode) and info.st_uid == 0 and not info.st_mode & 0o022)
    info = SYSCTL.lstat()
    need(stat.S_ISREG(info.st_mode) and info.st_uid == 0
         and not info.st_mode & 0o022 and bool(info.st_mode & 0o111))
    need(shutil.which("sysctl", path=projected) == str(SYSCTL))
    return projected


def trusted_timeout_path():
    target = TIMEOUT.resolve(strict=True)
    need(target in TIMEOUT_TARGETS)
    alias = TIMEOUT.lstat()
    need(alias.st_uid == 0 and (target == TIMEOUT or stat.S_ISLNK(alias.st_mode)))
    for parent in set(TIMEOUT.parents) | set(target.parents):
        info = parent.lstat()
        need(stat.S_ISDIR(info.st_mode) and info.st_uid == 0 and not info.st_mode & 0o022)
    info = target.lstat()
    need(stat.S_ISREG(info.st_mode) and info.st_uid == 0
         and not info.st_mode & 0o022 and bool(info.st_mode & 0o111))
    need(TIMEOUT.resolve(strict=True) == target)
    return str(target)


def verify_parent(executable, argv, script, elapsed, seconds, seal, env, *, target, grouped):
    need(executable == target and grouped)
    need(len(argv) == 7 and argv[:3] == ["/usr/bin/timeout", "--signal=TERM", "--kill-after=10s"]
         and argv[4:] == ["/bin/bash", script, "--discover-next-private-engine"])
    need(re.fullmatch(r"[1-9][0-9]{0,3}s", argv[3]) is not None and env.get("PDFHUB_BUILD_WINDOW_SEAL") == seal)
    need(0 <= elapsed < 7200 and int(argv[3][:-1]) + 10 <= seconds + elapsed)


def verify_timeout_parent(pid, script, env):
    need(re.fullmatch(r"[1-9][0-9]{0,9}", pid) is not None)
    need(script == str(Path(__file__).resolve().with_name("pdfhub-stage-web-candidate.sh")))
    proc = Path("/proc") / pid
    with (proc/"cmdline").open("rb") as f:
        raw = f.read(4097)
    need(0 < len(raw) <= 4096 and raw.endswith(b"\0"))
    argv = os.fsdecode(raw[:-1]).split("\0")
    ticks = int((proc/"stat").read_text().rsplit(")", 1)[1].split()[19])
    elapsed = clock.clock_gettime(clock.CLOCK_BOOTTIME) - ticks/os.sysconf("SC_CLK_TCK")
    seconds, seal = remaining(protected(), env, [], datetime.now(timezone.utc))
    grouped = os.getpgid(int(pid)) == int(pid) == os.getpgrp()
    verify_parent(os.readlink(proc/"exe"), argv, script, elapsed, seconds, seal, env,
                  target=trusted_timeout_path(), grouped=grouped)


if __name__ == "__main__":
    if sys.argv[1:] == ["--engine-path"]:
        try:
            print(private_engine_path(os.environ.get("PATH")))
        except (RuntimeError, ValueError, TypeError, OSError):
            raise SystemExit("PDFHUB_PRIVATE_ENGINE_PATH=REFUSED") from None
        sys.exit(0)
    if sys.argv[1:2] == ["--verify-timeout-parent"]:
        try:
            need(len(sys.argv) == 4)
            verify_timeout_parent(*sys.argv[2:], os.environ)
        except (IndexError, KeyError, RuntimeError, ValueError, TypeError, OSError):
            raise SystemExit("PDFHUB_PRIVATE_BUILD_SUPERVISOR=REFUSED") from None
        sys.exit(0)
    try:
        print(*remaining(protected(), os.environ, sys.argv[1:], datetime.now(timezone.utc)))
    except (KeyError, ValueError, TypeError, OSError):
        raise SystemExit("PDFHUB_PRIVATE_BUILD_WINDOW=REFUSED") from None
