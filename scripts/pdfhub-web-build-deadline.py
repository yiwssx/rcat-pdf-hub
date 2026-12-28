"""Read-only, exact PDF Web private-builder deadline enrollment."""
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import time as clock

FILE = Path("/etc/cron.d/.rcat-pdfhub-web-build-window.json")
API_FILE = Path("/etc/cron.d/.rcat-pdfhub-api-build-window.json")
RECURRING_API_APPROVAL = "APPROVED_RECURRING_API_STAGE_BUILD_ONLY"
API_TREE = "3bf09bf79e7ff306c676b7ab02ff63e61faa0cc7"
API_BASE_IMAGE = "sha256:8d6a94d0f0572588dc47439647e284bd061172503b455b7b1629c2705630c77f"
API_WEB_RECEIPT = "32f8973d86e43ecf29743d6eb912faa35a8e4809702e7df0f87d88bc82bcfba1"
SYSCTL = Path("/usr/sbin/sysctl")
TIMEOUT = Path("/usr/bin/timeout")
TIMEOUT_TARGETS = {TIMEOUT, Path("/usr/lib/cargo/bin/coreutils/timeout")}
RECOVERY = {
    "kind": "rcat.pdfhub.web.private-build-recovery.v1",
    "attempt_sha256": "00aaf982bc6d56c5557c51ffd75277736a306554726eda0a0afaa9d7c68d8fcf",
    "prior_window_sha256": "b342bbc2f89e445e0f1590c2de2f48054d8cb9d0525eb401645e00e89d1d83e1",
    "prior_log_sha256": "4d928e2b94c3f8da0746f8cf5938e70350ce8cf64da1d7e780f6ea54a0f16b1f",
    "prior_finished": "2026-12-20T03:02:55.286414Z",
    "prior_engine": "rcat-pdfhub-web-next-engine.KsSyoe.service",
}
RECOVERY_BASELINE = "62cd0c424d3448e8d448e3c4a3a0a6ba0bf54c56"
RECOVERY_BRIDGE = "ce124deb9e0ba0dc2ca62cf41a431833e12d46a5"
RECOVERY_SOURCE = "30977cd42df1b235896fe23f644e2fbb59553ea5"
RECOVERY_PINS = (RECOVERY_SOURCE, 50474482469, 17304283291,
                 "sha256:8d0ba707763bb049a938161c1a1414fcb735574984d69fa9df7aa575c3c44262")
RECOVERY_TREE = "13f40c97e57b123d60fb715b9882c104daac5461"


def need(ok):
    if not ok:
        raise ValueError("PDF private build deadline refused")


def time(value):
    need(isinstance(value, str) and re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", value))
    return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def unique(pairs):
    need(len(dict(pairs)) == len(pairs))
    return dict(pairs)


def protected_path(path):
    for parent in path.parents:
        s = parent.lstat()
        need(stat.S_ISDIR(s.st_mode) and s.st_uid == 0 and not s.st_mode & 0o022)
    def identity(s):
        return s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as f:
        s = os.fstat(f.fileno())
        need(stat.S_ISREG(s.st_mode) and s.st_uid == s.st_gid == 0 and s.st_nlink == 1
             and stat.S_IMODE(s.st_mode) == 0o644 and 0 < s.st_size <= 8192)
        raw = f.read(8193)
        need(len(raw) == s.st_size and identity(s) == identity(os.fstat(f.fileno())) == identity(path.lstat()))
    return raw


def protected():
    return protected_path(FILE)


def remaining(raw, env, pins, now):
    q = json.loads(raw, object_pairs_hook=unique)
    need(type(q) is dict and set(q) - {"recovery"} == {"kind","repository_id","source","run_id","artifact_id",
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
    if "recovery" in q:
        need(q["recovery"] == RECOVERY and start > time("2026-12-20T03:02:55Z")
             and tuple(q[k] for k in ("source", "run_id", "artifact_id", "wrapper_digest")) == RECOVERY_PINS
             and q["tree"] == RECOVERY_TREE and env.get("PDFHUB_STAGE_PILOT_BRIDGE") == RECOVERY_BRIDGE)
    digest = hashlib.sha256(raw).hexdigest()
    if pins:
        need(len(pins) == 5 and pins == [q["source"], str(q["run_id"]), str(q["artifact_id"]), q["wrapper_digest"], digest])
    seconds = int((end - now).total_seconds())
    need(seconds > 30)
    return seconds, digest


def api_remaining(raw, env, pins, now):
    q=json.loads(raw,object_pairs_hook=unique)
    need(type(q) is dict and set(q)=={"kind","repository_id","source","tree","run_id",
           "artifact_id","wrapper_digest","baseline_api_image","baseline_web_receipt","issued_at","expires_at"}
         and q["kind"]=="rcat.pdfhub.api.private-build-window.v1" and q["repository_id"]==1343419944)
    need(q["tree"]==API_TREE and q["baseline_api_image"]==API_BASE_IMAGE
         and q["baseline_web_receipt"]==API_WEB_RECEIPT
         and env.get("PDFHUB_STAGE_API_APPROVAL")=="APPROVED_EXACT_API_STAGE_BUILD_ONLY"
         and type(q["source"]) is str and re.fullmatch(r"[a-f0-9]{40}",q["source"])
         and q["source"]!="0"*40
         and type(q["run_id"]) is int and q["run_id"]>0
         and type(q["artifact_id"]) is int and q["artifact_id"]>0
         and type(q["wrapper_digest"]) is str and re.fullmatch(r"sha256:[a-f0-9]{64}",q["wrapper_digest"]))
    start,end=time(q["issued_at"]),time(q["expires_at"])
    need(start<=now<end<=start+timedelta(hours=2))
    digest=hashlib.sha256(raw).hexdigest()
    need(pins==[q["source"],str(q["run_id"]),str(q["artifact_id"]),q["wrapper_digest"],digest]
         or pins==[q["source"],str(q["run_id"]),str(q["artifact_id"]),q["wrapper_digest"]])
    seconds=int((end-now).total_seconds())
    need(seconds>30)
    return seconds,digest


def api_window(raw, env, pins, now):
    authority = env.get("PDFHUB_STAGE_API_APPROVAL")
    q = json.loads(raw, object_pairs_hook=unique)
    if authority != RECURRING_API_APPROVAL:
        seconds, seal = api_remaining(raw, env, pins, now)
        return seconds, seal, q
    need(type(q) is dict and set(q) == {
        "kind", "repository_id", "source", "tree", "run_id", "artifact_id", "wrapper_digest",
        "source_parent", "baseline_api_source", "baseline_api_receipt", "baseline_api_image",
        "baseline_web_receipt", "standing_digest", "standing_issued_at", "standing_expires_at",
        "issued_at", "expires_at",
    })
    need(q["kind"] == "rcat.pdfhub.api.private-build-window.v2" and q["repository_id"] == 1343419944
         and q["standing_digest"] == env.get("PDFHUB_STAGE_STANDING_DIGEST")
         and q["source"] not in {q["source_parent"], q["baseline_api_source"]}
         and all(type(q[k]) is int and q[k] > 0 for k in ("run_id", "artifact_id")))
    groups = ((r"[a-f0-9]{40}", ("source", "tree", "source_parent", "baseline_api_source")),
              (r"[a-f0-9]{64}", ("baseline_api_receipt", "baseline_web_receipt")),
              (r"sha256:[a-f0-9]{64}", ("wrapper_digest", "standing_digest", "baseline_api_image")))
    for pattern, keys in groups:
        need(all(type(q[k]) is str and re.fullmatch(pattern, q[k])
                 and set(q[k].split(":")[-1]) != {"0"} for k in keys))
    standing_start, standing_end, start, end = map(time, (q["standing_issued_at"], q["standing_expires_at"],
                                                           q["issued_at"], q["expires_at"]))
    need(standing_start <= start <= now < end <= standing_end <= standing_start + timedelta(days=30)
         and end <= start + timedelta(hours=2))
    seal = hashlib.sha256(raw).hexdigest()
    expected = [q["source"], str(q["run_id"]), str(q["artifact_id"]), q["wrapper_digest"]]
    need(pins in (expected, expected + [seal]))
    seconds = int((end - now).total_seconds())
    need(seconds > 30)
    return seconds, seal, q


def private_record(root, name):
    with os.fdopen(os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=root), "rb") as f:
        st = os.fstat(f.fileno())
        identity = lambda s: (s.st_dev, s.st_ino, s.st_size, s.st_ctime_ns, s.st_mtime_ns)
        need(stat.S_ISREG(st.st_mode) and st.st_uid == os.getuid() and st.st_nlink == 1
             and stat.S_IMODE(st.st_mode) == 0o600 and 0 < st.st_size <= 8192)
        data = f.read(8193)
        need(len(data) == st.st_size and identity(st) == identity(os.fstat(f.fileno()))
             == identity(os.stat(name, dir_fd=root, follow_symlinks=False)))
        return data


def recovery_engine_clear(base, env):
    # Reconfirm the exact failed transient engine has no running process or
    # residue, and no new private engine has appeared in the same user scope.
    old = base/"web-next-engine.KsSyoe"
    need(all(not os.path.lexists(old/x) for x in ("rootlesskit", "docker.sock", "docker.pid")))
    def systemctl(*args):
        proc = subprocess.run(["/usr/bin/systemctl", "--user", *args], env=env, check=True,
                              capture_output=True, text=True, timeout=8)
        need(len(proc.stdout) <= 8192)
        return proc.stdout.strip()
    active = systemctl("list-units", "--type=service", "--state=active,activating,deactivating",
                        "--no-legend", "--no-pager", "rcat-pdfhub-web-next-engine.*.service")
    need(not active)
    info = dict(x.split("=",1) for x in systemctl("show", RECOVERY["prior_engine"], "-p", "LoadState",
                "-p", "ActiveState", "-p", "MainPID", "-p", "Result", "-p", "ExecMainStatus").splitlines())
    need(info.get("MainPID") == "0" and
         ((info.get("LoadState"),info.get("ActiveState")) == ("not-found","inactive")
          or (info.get("LoadState"),info.get("ActiveState"),info.get("Result"),info.get("ExecMainStatus"))
          == ("loaded","failed","exit-code","127")))


def recovery_action(action, raw, env, args, now):
    _, seal = remaining(raw, env, [], now)
    need(env.get("PDFHUB_BUILD_WINDOW_SEAL") == seal and args)
    q = json.loads(raw, object_pairs_hook=unique)
    if "recovery" not in q:
        return "ORDINARY"
    need(action in ("check", "reserve", "verify") and args[0] == RECOVERY_BASELINE)
    if action != "check":
        need(args[1:5] == [RECOVERY_PINS[0], str(RECOVERY_PINS[1]), str(RECOVERY_PINS[2]), RECOVERY_PINS[3]])
    need(len(args) == {"check":1, "reserve":5, "verify":6}[action])
    output = Path(env["PDFHUB_STAGE_OUTPUT_ROOT"])
    base = Path(env["HOME"])/"rcat-pdfhub-stage"
    need(output == base/"output" and output.is_absolute() and output.resolve(strict=True)==output)
    fd=os.open(output, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        info=os.fstat(fd)
        need(info.st_uid==os.getuid() and stat.S_IMODE(info.st_mode)==0o700)
        original = "web-next-build-"+RECOVERY_BASELINE+".attempt.json"
        marker = "web-next-build-"+RECOVERY_BASELINE+".recovery-attempt.json"
        raw_original = private_record(fd, original)
        need(hashlib.sha256(raw_original).hexdigest() == RECOVERY["attempt_sha256"])
        expected = dict(kind="rcat.pdfhub.web.next-build.attempt.v1", baseline=RECOVERY_BASELINE,
                        bridge=RECOVERY_BRIDGE, source=RECOVERY_PINS[0], run_id=RECOVERY_PINS[1],
                        artifact_id=RECOVERY_PINS[2], wrapper_digest=RECOVERY_PINS[3], deployment_authorized=False)
        need(json.loads(raw_original, object_pairs_hook=unique) == expected)
        names = set(os.listdir(fd))
        candidates = {x for x in names if x.startswith("pdfhub-stage-web-"+RECOVERY_SOURCE[:12]+"-")}
        if action == "verify":
            candidate = args[5]
            need(re.fullmatch(r"pdfhub-stage-web-"+RECOVERY_SOURCE[:12]+r"-[A-Za-z0-9]{6}", candidate)
                 and candidates == {candidate}
                 and stat.S_ISDIR(os.stat(candidate, dir_fd=fd, follow_symlinks=False).st_mode))
        else:
            need(not candidates and marker not in names)
        recovery_engine_clear(base, env)
        record = (json.dumps(dict(kind="rcat.pdfhub.web.private-build-recovery-attempt.v1",
                                  original_attempt_sha256=RECOVERY["attempt_sha256"],
                                  window_sha256=seal, source=RECOVERY_SOURCE),
                             sort_keys=True, separators=(",",":")).encode("ascii"))
        if action == "reserve":
            with os.fdopen(os.open(marker, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                                  0o600, dir_fd=fd), "wb") as out:
                out.write(record); out.flush(); os.fsync(out.fileno())
            os.fsync(fd)
        if action != "check":
            need(private_record(fd, marker) == record and private_record(fd, original) == raw_original)
        return "RECOVERY"
    finally:
        os.close(fd)



# Independent owner-enrolled, one-use recovery for exact Web #448 only.
# Retain the original reservation; no production or other revision authority.
EXACT448_FILE = Path("/etc/cron.d/.rcat-pdfhub-web-exact448-recovery.json")
EXACT448_BASELINE = "30977cd42df1b235896fe23f644e2fbb59553ea5"
EXACT448_BRIDGE = "0d74d672248087e1d5a83e15348d98f0877a967c"
EXACT448_SOURCE = "b453d3c4a90f489e06c8e6365ad31e270238e5ef"
EXACT448_TREE = "26c6150920f86bd3754535f96d71d9da4a7036f7"
EXACT448_BRIDGE_TREE = "1cb7f9a9373870e6310642e0f00983bd1d1e128c"
EXACT448_STANDING = "sha256:938b30332872718c464523228a92c453c48a0525c319da698d57e7cad322135e"
EXACT448_PINS = (EXACT448_SOURCE, 52052312657, 17952104280,
                 "sha256:e9615157dd8707bdb1336829ff30a15f407fdb7c4d37968e9921834690f200f4")
EXACT448_ENGINE = "rcat-pdfhub-web-next-engine.oNvnJp.service"

def exact448_window(raw, env, pins, now):
    q = json.loads(raw, object_pairs_hook=unique)
    need(type(q) is dict and set(q) == {"kind","repository_id","baseline","bridge","source","tree",
         "run_id","artifact_id","wrapper_digest","standing_digest","attempt_sha256",
         "prior_engine","issued_at","expires_at"})
    need(q["kind"] == "rcat.pdfhub.web.exact448-recovery.v1" and q["repository_id"] == 1343419944
         and q["baseline"] == EXACT448_BASELINE and q["bridge"] == EXACT448_BRIDGE
         and q["tree"] == EXACT448_TREE and q["standing_digest"] == EXACT448_STANDING
         and tuple(q[k] for k in ("source","run_id","artifact_id","wrapper_digest")) == EXACT448_PINS
         and type(q["run_id"]) is int and type(q["artifact_id"]) is int
         and q["prior_engine"] == EXACT448_ENGINE
         and isinstance(q["attempt_sha256"],str) and re.fullmatch(r"[a-f0-9]{64}",q["attempt_sha256"])
         and q["attempt_sha256"] != "0"*64)
    need(env.get("PDFHUB_STAGE_RELEASE_SCOPE") == "reviewed-component-v2"
         and env.get("PDFHUB_STAGE_PRODUCT_BRIDGE") == EXACT448_BRIDGE
         and env.get("PDFHUB_STAGE_PRODUCT_BRIDGE_TREE") == EXACT448_BRIDGE_TREE
         and env.get("PDFHUB_STAGE_STANDING_DIGEST") == EXACT448_STANDING
         and "PDFHUB_STAGE_DEPENDENCY_PUBLICATION_TREE" not in env
         and "PDFHUB_STAGE_EXACT_SOURCE" not in env)
    start,end = time(q["issued_at"]),time(q["expires_at"])
    need(time(env["PDFHUB_STAGE_PILOT_ISSUED_AT"]) <= start
         and time("2026-12-27T22:43:01Z") < start <= now < end <= start+timedelta(hours=2)
         and end <= time(env["PDFHUB_STAGE_PILOT_EXPIRES_AT"])
         and time(env["PDFHUB_STAGE_PILOT_EXPIRES_AT"]) == time("2027-01-18T01:00:32Z"))
    seal=hashlib.sha256(raw).hexdigest()
    expected=[EXACT448_SOURCE,str(EXACT448_PINS[1]),str(EXACT448_PINS[2]),EXACT448_PINS[3]]
    need(not pins or pins == expected+[seal])
    seconds=int((end-now).total_seconds())
    need(seconds > 30)
    return seconds,seal,q

def exact448_engine_clear(base, env):
    old=base/"web-next-engine.oNvnJp"
    info=old.lstat()
    need(stat.S_ISDIR(info.st_mode) and info.st_uid == os.getuid()
         and stat.S_IMODE(info.st_mode)==0o700 and old.resolve(strict=True)==old)
    need(all(not os.path.lexists(old/x) for x in ("docker.sock","docker.pid")))
    def systemctl(*args):
        p=subprocess.run(["/usr/bin/systemctl","--user",*args],env=env,check=True,
                         capture_output=True,text=True,timeout=8)
        need(len(p.stdout)<=8192)
        return p.stdout.strip()
    need(not systemctl("list-units","--type=service","--state=active,activating,deactivating",
                       "--no-legend","--no-pager","rcat-pdfhub-web-next-engine.*.service"))
    state=dict(x.split("=",1) for x in systemctl("show",EXACT448_ENGINE,"-p","LoadState",
               "-p","ActiveState","-p","MainPID","-p","ControlPID").splitlines())
    need(state.get("MainPID")=="0" and state.get("ControlPID")=="0"
         and state.get("ActiveState") in ("inactive","failed")
         and state.get("LoadState") in ("loaded","not-found"))

def exact448_action(action, raw, env, args, now):
    _,seal,q=exact448_window(raw,env,[],now)
    need(env.get("PDFHUB_BUILD_WINDOW_SEAL")==seal and action in ("check","reserve","verify")
         and len(args)=={"check":1,"reserve":5,"verify":6}[action] and args[0]==EXACT448_BASELINE)
    if action!="check":
        need(args[1:5]==[EXACT448_SOURCE,str(EXACT448_PINS[1]),str(EXACT448_PINS[2]),EXACT448_PINS[3]])
    output=Path(env["PDFHUB_STAGE_OUTPUT_ROOT"])
    base=Path(env["HOME"])/"rcat-pdfhub-stage"
    need(output==base/"output" and output.is_absolute() and output.resolve(strict=True)==output)
    fd=os.open(output,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try:
        st=os.fstat(fd)
        need(st.st_uid==os.getuid() and stat.S_IMODE(st.st_mode)==0o700)
        original="web-next-build-"+EXACT448_BASELINE+".attempt.json"
        marker="web-next-build-"+EXACT448_BASELINE+".exact448-recovery-attempt.json"
        prior=private_record(fd,original)
        need(hashlib.sha256(prior).hexdigest()==q["attempt_sha256"])
        expected=dict(kind="rcat.pdfhub.web.next-build.attempt.v1",baseline=EXACT448_BASELINE,
                      bridge=EXACT448_BRIDGE,source=EXACT448_SOURCE,run_id=EXACT448_PINS[1],
                      artifact_id=EXACT448_PINS[2],wrapper_digest=EXACT448_PINS[3],deployment_authorized=False)
        need(json.loads(prior,object_pairs_hook=unique)==expected)
        names=set(os.listdir(fd))
        candidates={x for x in names if x.startswith("pdfhub-stage-web-"+EXACT448_SOURCE[:12]+"-")}
        if action=="verify":
            name=args[5]
            need(re.fullmatch(r"pdfhub-stage-web-"+EXACT448_SOURCE[:12]+r"-[A-Za-z0-9]{6}",name)
                 and candidates=={name})
            st=os.stat(name,dir_fd=fd,follow_symlinks=False)
            need(stat.S_ISDIR(st.st_mode) and st.st_uid==os.getuid() and stat.S_IMODE(st.st_mode)==0o700)
        else:
            need(not candidates and marker not in names)
        exact448_engine_clear(base,env)
        record=json.dumps(dict(kind="rcat.pdfhub.web.exact448-recovery-attempt.v1",
            original_attempt_sha256=q["attempt_sha256"],window_sha256=seal,source=EXACT448_SOURCE,
            deployment_authorized=False),sort_keys=True,separators=(",",":")).encode("ascii")
        if action=="reserve":
            with os.fdopen(os.open(marker,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600,dir_fd=fd),"wb") as f:
                f.write(record);f.flush();os.fsync(f.fileno())
            os.fsync(fd)
        if action!="check":
            need(private_record(fd,marker)==record and private_record(fd,original)==prior)
        return "EXACT448_RECOVERY"
    finally:
        os.close(fd)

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


def verify_parent(executable, argv, script, elapsed, seconds, seal, env, *, target, grouped, api_args=None):
    need(executable == target and grouped)
    need(argv[:3] == ["/usr/bin/timeout", "--signal=TERM", "--kill-after=10s"]
         and argv[4:] == ["/bin/bash", script, *(api_args or ["--discover-next-private-engine"])])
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
    api_args=None
    if os.path.lexists(EXACT448_FILE) and env.get("PDFHUB_STAGE_PRODUCT_BRIDGE") == EXACT448_BRIDGE and argv[6:] == ["--discover-next-private-engine"]:
        seconds, seal, _ = exact448_window(protected_path(EXACT448_FILE), env, [], datetime.now(timezone.utc))
    elif env.get("PDFHUB_STAGE_API_APPROVAL") in ("APPROVED_EXACT_API_STAGE_BUILD_ONLY", RECURRING_API_APPROVAL):
        envelope = protected_path(API_FILE)
        q=json.loads(envelope,object_pairs_hook=unique)
        pins=[q["source"],str(q["run_id"]),str(q["artifact_id"]),q["wrapper_digest"]]
        seconds,seal,_=api_window(envelope,env,pins,datetime.now(timezone.utc))
        api_args=["--api-private-engine",*pins[:3],pins[3][7:]]
    else:
        seconds, seal = remaining(protected(), env, [], datetime.now(timezone.utc))
    grouped = os.getpgid(int(pid)) == int(pid) == os.getpgrp()
    verify_parent(os.readlink(proc/"exe"), argv, script, elapsed, seconds, seal, env,
                  target=trusted_timeout_path(), grouped=grouped, api_args=api_args)


if __name__ == "__main__":
    if sys.argv[1:2] in (["--exact448-window"], ["--exact448-check"], ["--exact448-reserve"], ["--exact448-verify"]):
        try:
            raw=protected_path(EXACT448_FILE)
            if sys.argv[1]=="--exact448-window":
                seconds,seal,_=exact448_window(raw,os.environ,sys.argv[2:],datetime.now(timezone.utc))
                print(seconds,seal)
            else:
                print(exact448_action(sys.argv[1][11:],raw,os.environ,sys.argv[2:],datetime.now(timezone.utc)))
        except (IndexError,KeyError,RuntimeError,ValueError,TypeError,OSError,subprocess.SubprocessError):
            raise SystemExit("PDFHUB_EXACT448_RECOVERY=REFUSED") from None
        sys.exit(0)
    if sys.argv[1:2] in (["--recovery-check"], ["--recovery-reserve"], ["--recovery-verify"]):
        try:
            print(recovery_action(sys.argv[1][11:], protected(), os.environ, sys.argv[2:], datetime.now(timezone.utc)))
        except (IndexError, KeyError, RuntimeError, ValueError, TypeError, OSError, subprocess.SubprocessError):
            raise SystemExit("PDFHUB_PRIVATE_BUILD_RECOVERY=REFUSED") from None
        sys.exit(0)
    if sys.argv[1:2] in (["--api-window"], ["--api-window-metadata"]):
        try:
            args = sys.argv[2:]
            seconds, seal, record = api_window(protected_path(API_FILE), os.environ, args, datetime.now(timezone.utc))
            if sys.argv[1] == "--api-window-metadata":
                need(len(args) == 5 and record["kind"] == "rcat.pdfhub.api.private-build-window.v2")
                print(*(record[k] for k in ("tree", "source_parent", "baseline_api_source",
                                           "baseline_api_receipt", "baseline_api_image", "baseline_web_receipt",
                                           "standing_issued_at", "standing_expires_at")))
            else:
                print(seconds, seal)
        except (KeyError,ValueError,TypeError,OSError):
            raise SystemExit("PDFHUB_API_PRIVATE_BUILD_WINDOW=REFUSED") from None
        sys.exit(0)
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
