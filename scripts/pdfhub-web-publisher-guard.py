#!/usr/bin/env python3
"""Bounded source-only Web publication guard; never builds or deploys."""
import importlib.util
import json
import os
import re
import subprocess
import time
from urllib.error import HTTPError
from datetime import datetime, timedelta, timezone
from pathlib import Path

SHA = re.compile(r"[0-9a-f]{40}")
PATH = b"apps/web/app/globals.css"
TOKEN = re.compile(rb"  --radius-lg: ([0-9]{1,2})px;\n")


def _projection():
    spec = importlib.util.spec_from_file_location(
        "pdfhub_exact_projection", Path(__file__).with_name("pdfhub-web-exact-projection.py"))
    projection = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(projection)
    return projection


def exact_projection(source, base, approved_source, git, *, transition_tree=""):
    # The fixed module has no authority by itself; this is called only after
    # the publisher or private discovery has validated its own enrollment.
    need(type(approved_source) is str and SHA.fullmatch(approved_source) and source == approved_source)
    projection = _projection()
    need(base != projection.REVIEW_BASE)
    projection.check(source, base, expected_source=approved_source,
                     expected_bridge=base, read_git=git, fetch_review=True, transition_tree=transition_tree)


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
    need(len(changes) == 1 and old.count(b"--radius-lg:") == 1)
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
API_RECOVERY_PR = 435
API_RECOVERY_BASE = "25d801937354983e0b7ee3f6cd0172bcba1ed418"
API_WAIT_BUDGET_SECONDS = 180
WEB_SMOKE = "Build and smoke-test changed frontend once"
RECOVERY_BASE = "d3e4a0e0568cc37f90e560bf88921e7e1a28090d"
OID = re.compile(r"[0-9a-f]{40}")


def _rate_delay(exc, now):
    if exc.code not in (403, 429):
        return None
    headers = exc.headers or {}
    after = headers.get("Retry-After", "")
    reset = headers.get("X-RateLimit-Reset", "")
    exhausted = headers.get("X-RateLimit-Remaining") == "0"
    if not (exc.code == 429 or exhausted or after or "rate limit" in str(exc.reason).lower()):
        return None
    if after and not re.fullmatch(r"[0-9]{1,10}", after):
        return float("inf")  # Unknown retry header: refuse rather than guess.
    if exhausted and not re.fullmatch(r"[0-9]{1,12}", reset):
        return float("inf")
    return max(int(after) + 1 if after else 0,
               int(reset) - now + 1 if exhausted else 0,
               1 if after or exhausted else 60)


def api_reader(*, sleep=time.sleep, wall=time.time, monotonic=time.monotonic,
               open_request=None, read_token=None):
    """Read exact metadata with an optional step-scoped API credential."""
    if read_token is not None:
        need(type(read_token) is str and bool(read_token) and not any(c.isspace() for c in read_token))
    from urllib.request import HTTPRedirectHandler, Request, build_opener

    class NoRedirect(HTTPRedirectHandler):
        def redirect_request(self, *args, **kwargs):
            return None

    if open_request is None:
        open_request = build_opener(NoRedirect()).open
    wait_left = API_WAIT_BUDGET_SECONDS

    def api(path):
        nonlocal wait_left
        # Repository-pinned GET only; Web continues to use public metadata.
        # API uses the existing Actions token, scoped to this verification step.
        need(type(path) is str and path.startswith("/") and not path.startswith("//")
             and ".." not in path and "\\" not in path and "#" not in path and "%" not in path)
        headers = {"Accept": "application/vnd.github+json",
                   "X-GitHub-Api-Version": "2022-11-28",
                   "User-Agent": "rcat-hda08-exact-publication"}
        if read_token is not None:
            headers["Authorization"] = "Bearer " + read_token
        request = Request("https://api.github.com/repos/" + REPOSITORY + path,
                          headers=headers, method="GET")
        for attempt in range(2):
            try:
                with open_request(request, timeout=12) as reply:
                    data = reply.read(2097153)
                need(0 < len(data) <= 2097152)
                return json.loads(data)
            except HTTPError as exc:
                delay = _rate_delay(exc, wall())
                if delay is None:
                    raise
                if attempt or delay > wait_left:
                    raise RuntimeError("PDF GitHub API rate limit exceeds the bounded same-run retry") from exc
                print(f"PDF GitHub API rate limit: waiting {delay:.0f}s once before verification", flush=True)
                before = monotonic()
                sleep(delay)
                wait_left -= max(delay, monotonic() - before)
        raise AssertionError("PDF GitHub API retry exhausted without a result")

    return api


def _radius_edge(previous, child, git):
    rows = git("diff-tree", "--no-commit-id", "--raw", "-r", "-z",
               "--no-renames", "--no-abbrev", previous, child, "--").split(b"\0")
    need(len(rows) == 3 and rows[1:] == [PATH, b""])
    pair = re.fullmatch(rb":100644 100644 ([0-9a-f]{40}) ([0-9a-f]{40}) M", rows[0])
    need(pair is not None and pair[1] != pair[2])
    validate_delta(*(git("cat-file", "blob", oid.decode()) for oid in pair.groups()))


# #442 is an independently approved API-only source transition, not a Web
# build. The previous Web image/source stays the accepted runtime anchor.
API_THAI_BASE = "30977cd42df1b235896fe23f644e2fbb59553ea5"
API_THAI_TREE = "5f873b4eeb3ea51cf144971fadb3777e14233f3d"
API_THAI_WEB = "779851db5a200a5effd25fa6c3b88dd50c9742e2"
API_THAI_FILES = {b"apps/api/app/storage.py", b"apps/api/tests/test_upload_filenames.py",
                  b"scripts/pdfhub-web-publisher-guard.py",
                  b"scripts/tests/test_pdfhub_api_web_bridge.py"}


def verify_thai_api_bridge(previous, child, git):
    # Allow exactly this already reviewed API tree and unchanged Web context,
    # never an arbitrary non-Web release or a substituted project.
    need(previous==API_THAI_BASE and OID.fullmatch(child)
         and git("rev-list","--parents","-n","1",child).split()==[child.encode(),previous.encode()]
         and git("rev-parse","--verify",child+":apps/api").strip()==API_THAI_TREE.encode()
         and all(git("rev-parse","--verify",sha+":apps/web").strip()==API_THAI_WEB.encode()
                 for sha in (previous,child)))
    rows=git("diff","--no-renames","--name-only","-z",previous,child).split(b"\0")
    need(rows[-1:]==[b""] and len(rows)==len(API_THAI_FILES)+1 and set(rows[:-1])==API_THAI_FILES)


def _reviewed_anchor(anchor, git, *, api=None, current=None, now=None):
    # A renewed window may start at a settled radius successor. It cannot
    # hide another dependency update or a merge between #437 and that tip.
    projection = _projection()
    need(OID.fullmatch(anchor) and anchor != "0"*40)
    history = git("rev-list", "--reverse", "--parents",
                  projection.DEPS_437+".."+anchor).splitlines()
    previous = projection.DEPS_437
    for line in history:
        edge = line.split()
        need(len(edge) == 2 and edge[1] == previous.encode())
        child = edge[0].decode("ascii")
        need(OID.fullmatch(child))
        if previous == projection.DEPS_437 or (
                previous == projection.TOOLING_438 and
                git("rev-parse", "--verify", child+":apps/web").strip() == projection.WEB_437.encode()):
            projection.dependency_prefix(child, git)
        elif (previous == projection.DEPENDENCY_PUBLICATION_BASE and
              git("rev-parse", "--verify", child+":apps/web").strip() == projection.WEB_437.encode()):
            # This historical #440 edge is provenance, not permission to
            # republish. Its owner merge may predate the live authority window.
            need(api is not None and OID.fullmatch(current or "") and now is not None)
            review = api("/pulls/440")
            pins = dict(PILOT_PR_HEAD=(review.get("head") or {}).get("sha", ""),
                        PILOT_PR_TREE=git("rev-parse", child+"^{tree}").strip().decode("ascii"))
            reviewed_merge(pins, child, datetime(1970, 1, 1, tzinfo=timezone.utc),
                           now, git, lambda path: review if path == "/pulls/440" else api(path),
                           number=440, current=current)
            projection.check_dependency_publication(child, previous, pins["PILOT_PR_TREE"], git)
        elif previous == API_THAI_BASE and git("rev-parse","--verify",child+":apps/api").strip()==API_THAI_TREE.encode():
            need(api is not None and OID.fullmatch(current or "") and now is not None)
            review=api("/pulls/442")
            pins=dict(PILOT_PR_HEAD=(review.get("head") or {}).get("sha",""),
                      PILOT_PR_TREE=git("rev-parse",child+"^{tree}").strip().decode("ascii"))
            reviewed_merge(pins,child,datetime(1970,1,1,tzinfo=timezone.utc),now,git,
                           lambda path: review if path=="/pulls/442" else api(path),
                           number=442,current=current)
            verify_thai_api_bridge(previous,child,git)
        else:
            _radius_edge(previous, child, git)
        previous = child
    need(history and previous == anchor)



COMPONENT_SCOPE = "reviewed-component-v2"
COMPONENT_ENROLLMENT_PREFIX = "reviewed-component:"
PRODUCT_SCOPE = "reviewed-product-v1"
PRODUCT_ENROLLMENT_PREFIX = "reviewed-product:"
_PATH_PART = rb"(?!\.)[A-Za-z0-9_.@\[\]()-]+"
_PRODUCT_PATH = re.compile(rb"apps/web/(?:app|components|lib)/(?:"
                           + _PATH_PART + rb"/)*" + _PATH_PART
                           + rb"\.(?:ts|tsx|js|jsx|css)")
_EXCLUDED_PRODUCT_NAME = re.compile(rb"(?:middleware|proxy|route)\..+")
_ZERO = b"0" * 40


def verify_web_product_delta(previous, child, git):
    """Admit only non-executable, ordinary Web product paths; never tooling or API."""
    raw = git("diff-tree", "--no-commit-id", "--raw", "-r", "-z",
              "--no-renames", "--no-abbrev", previous, child, "--")
    rows = raw.split(b"\0")
    need(rows[-1:] == [b""] and 3 <= len(rows) <= 401 and len(rows) % 2 == 1)
    seen = set()
    for meta, path in zip(rows[0:-1:2], rows[1::2]):
        need(path not in seen and _PRODUCT_PATH.fullmatch(path)
             and not path.startswith(b"apps/web/app/api/")
             and not _EXCLUDED_PRODUCT_NAME.fullmatch(path.rsplit(b"/", 1)[-1]))
        seen.add(path)
        m = re.fullmatch(rb":(100644|000000) (100644|000000) ([0-9a-f]{40}) ([0-9a-f]{40}) ([ADM])", meta)
        need(m is not None)
        old_mode, new_mode, old, new, op = m.groups()
        need(old != new and
             ((op == b"M" and old_mode == new_mode == b"100644" and _ZERO not in (old, new)) or
              (op == b"A" and old_mode == b"000000" and new_mode == b"100644" and old == _ZERO) or
              (op == b"D" and old_mode == b"100644" and new_mode == b"000000" and new == _ZERO)))


def verify_reviewed_child(child, current, start, now, git, api, *, expected_number=None):
    matches = api("/commits/" + child + "/pulls?per_page=100")
    need(type(matches) is list and len(matches) == 1)
    number = matches[0]["number"]
    need(type(number) is int and number > 0 and (expected_number is None or number == expected_number))
    pins = dict(PILOT_PR_HEAD=matches[0]["head"]["sha"],
                PILOT_PR_TREE=git("rev-parse", child+"^{tree}").strip().decode("ascii"))
    reviewed_merge(pins, child, start, now, git, api, number=number, current=current)


def component_scope_module():
    spec = importlib.util.spec_from_file_location("pdf_component_scope", Path(__file__).with_name("pdf_component_scope.py"))
    scope = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(scope)
    return scope


EXACT_448_PRE_TOOLING = "a76be8455e295911f43d0fe5007db7540123a3d7"
EXACT_448_TOOLING_PATHS = frozenset({
    b"scripts/pdf_component_scope.py",
    b"scripts/pdfhub-web-publisher-guard.py",
    b"scripts/pdfhub-api-publisher-guard.py",
    b"scripts/pdfhub-web-discover.py",
    b"scripts/tests/test_pdf_component_scope.py",
    b"scripts/tests/test_pdfhub_web_publisher_guard.py",
    b"scripts/tests/test_pdfhub_api_publisher_guard.py",
    b"scripts/tests/test_pdfhub_web_discover.py",
})


def verify_exact_448_anchor(anchor, git):
    """Already-enrolled anchor must be a direct, tooling-only successor.
    The enrollment/Control independently binds its actual full tree.
    """
    need(OID.fullmatch(anchor) and anchor != EXACT_448_PRE_TOOLING)
    need(git("rev-list", "--parents", "-n", "1", anchor).split() ==
         [anchor.encode(), EXACT_448_PRE_TOOLING.encode()])
    rows = git("diff-tree", "--no-commit-id", "--raw", "-r", "-z",
               "--no-renames", "--no-abbrev", EXACT_448_PRE_TOOLING, anchor, "--").split(b"\0")
    need(rows[-1:] == [b""] and len(rows) == 2*len(EXACT_448_TOOLING_PATHS)+1)
    need(set(rows[1::2]) == EXACT_448_TOOLING_PATHS)
    for meta in rows[0:-1:2]:
        need(re.fullmatch(rb":100644 100644 [a-f0-9]{40} [a-f0-9]{40} M", meta) is not None)


def reviewed_main(anchor, base, source, start, now, git, api, *, product=False, component=False):
    """Explicit opt-in only. Check every edge since the approved main anchor."""
    need(all(OID.fullmatch(v) and v != "0"*40 for v in (anchor, base, source)))
    history = git("rev-list", "--reverse", "--parents", anchor+".."+source).splitlines()
    previous = anchor
    for line in history:
        edge = line.split()
        need(len(edge) == 2 and edge[1] == previous.encode())
        child = edge[0].decode("ascii")
        need(OID.fullmatch(child) and child != previous)
        if component:
            tree = lambda sha: git("rev-parse", sha+"^{tree}").strip().decode("ascii")
            scope = component_scope_module()
            edge_scope = scope.component_lineage_edge(
                tree(previous), tree(child), lambda t:scope.local_entries(git,t), "web", latest=child==source, exact_revision=anchor!=EXACT_448_PRE_TOOLING)
            exact = edge_scope == scope.EXACT_448
        else:
            (verify_web_product_delta if product else _radius_edge)(previous, child, git)
            exact = False
        if exact:
            verify_exact_448_anchor(anchor, git)
            verify_reviewed_child(child, source, start, now, git, api, expected_number=448)
            if child != source:
                need(required_push_ci(child, api, require_web_smoke=True))
        else:
            verify_reviewed_child(child, source, start, now, git, api)
        previous = child
    need(history and history[-1].split() == [source.encode(), base.encode()])
    return len(history)


def reviewed_merge(env, source, start, now, git, api, *, number=REVIEWED_PR, current=None):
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
    need(api("/git/ref/heads/main")["object"]["sha"] == (current or source))


def required_workflow_ci(source, api, workflow, required_jobs, *, require_web_smoke=False, required_named_step=None):
    need(not (require_web_smoke and required_named_step))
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
        if (require_web_smoke or required_named_step) and name == "ci/required":
            steps = [s for s in job.get("steps", []) if s.get("name") == (required_named_step or WEB_SMOKE)]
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
    product = base.startswith(PRODUCT_ENROLLMENT_PREFIX)
    component = base.startswith(COMPONENT_ENROLLMENT_PREFIX)
    recurring = component or product or base.startswith("reviewed-main:")
    if recurring:
        anchor, base = base.split(":", 1)[1], event["before"]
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
    if recurring:
        need(not any(env.get(k) for k in ('PILOT_EXACT_SOURCE', 'PILOT_PR_HEAD', 'PILOT_PR_TREE')))
        if not product and not component:
            _reviewed_anchor(anchor, git, api=api, current=source, now=now)
        # Product mode has a separately enrolled full source anchor. It
        # never derives or advances that anchor from incoming event fields.
        reviewed_main(anchor, base, source, start, now, git, api, product=product, component=component)
        return COMPONENT_SCOPE if component else PRODUCT_SCOPE if product else "legacy-radius"
    projection = None
    if base == "ce124deb9e0ba0dc2ca62cf41a431833e12d46a5" and env.get("PILOT_PR_TREE"):
        projection = _projection()
        associated = api("/commits/" + source + "/pulls")
        need(isinstance(associated, list))
        approved_head = env.get("PILOT_PR_HEAD", "")
        matches = [p for p in associated if isinstance(p, dict) and
                   (p.get("head") or {}).get("sha") == approved_head]
        need(len(matches) == 1 and type(matches[0].get("number")) is int and matches[0]["number"] > 0)
        reviewed_merge(env, source, start, now, git, api, number=matches[0]["number"])
        projection.check_dependency_publication(source, base, env["PILOT_PR_TREE"], git)
        return "merged-pr"
    approved_source = env.get("PILOT_EXACT_SOURCE", "")
    if any(env.get(k, "") for k in ("PILOT_PR_HEAD", "PILOT_PR_TREE")):
        reviewed = {RECOVERY_BASE: RECOVERY_PR, CI_RECOVERY_BASE: CI_RECOVERY_PR,
                    DEPENDENCY_BASE: CI_RECOVERY_PR, API_RECOVERY_BASE: API_RECOVERY_PR}
        reviewed_merge(env, source, start, now, git, api,
                       number=reviewed.get(base, REVIEWED_PR))
        exact_projection(source, base, source, git)
        return "merged-pr"
    if approved_source:
        need(base not in (RECOVERY_BASE, CI_RECOVERY_BASE, DEPENDENCY_BASE, API_RECOVERY_BASE))  # Recovery always needs the reviewed PR.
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
    api_get = api_reader()
    mode = validate(os.environ, event, git, datetime.now(timezone.utc), api_get)
    if mode in ("merged-pr", "legacy-radius", PRODUCT_SCOPE, COMPONENT_SCOPE):
        deadline = time.monotonic() + 480
        while not required_push_ci(os.environ["GITHUB_SHA"], api_get,
                                   require_web_smoke=(mode in ("legacy-radius", PRODUCT_SCOPE, COMPONENT_SCOPE) or os.environ.get("PILOT_BASE") in (CI_RECOVERY_BASE, DEPENDENCY_BASE, API_RECOVERY_BASE, "ce124deb9e0ba0dc2ca62cf41a431833e12d46a5"))):
            need(time.monotonic() < deadline)
            time.sleep(30)
        validate(os.environ, event, git, datetime.now(timezone.utc), api_get)
    finished = datetime.now(timezone.utc)
    need(utc(os.environ.get("PILOT_ISSUED_AT")) <= finished
         < utc(os.environ.get("PILOT_EXPIRES_AT")))
    print("PDFHUB_BOUNDED_SOURCE_PUBLICATION=PASS")


if __name__ == "__main__":
    main()
