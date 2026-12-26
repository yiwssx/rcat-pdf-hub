#!/usr/bin/env python3
"""Read-only discovery of one eligible PDF Hub source publication.

No Docker, signing key, scheduler, authorization or artifact download. The caller
supplies an independently approved bridge/window and trusted reviewed checkout.
The existing owner GH CLI is used; no new token or permission is requested.
"""
from datetime import datetime, timedelta, timezone
import importlib.util
import json
import os
import stat
from pathlib import Path
import re
import subprocess
import sys

REPO = "yiwssx/rcat-pdf-hub"
REPOSITORY_ID = 1343419944
OWNER_ID = 48784420
BASELINE = "62cd0c424d3448e8d448e3c4a3a0a6ba0bf54c56"
SHA = re.compile(r"[0-9a-f]{40}")
DIGEST = re.compile(r"sha256:[0-9a-f]{64}")
PUBLISHER = 419776920
LEAN = 411221516
CODEQL = 374310751
ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("guard", Path(__file__).with_name("pdfhub-web-publisher-guard.py"))
guard = importlib.util.module_from_spec(spec)
spec.loader.exec_module(guard)


def need(ok):
    if not ok:
        raise ValueError("PDFHUB_WEB_DISCOVERY=REFUSED")


def positive(v):
    return type(v) is int and v > 0


def exact(pattern, v):
    return type(v) is str and pattern.fullmatch(v) is not None


def owner(v):
    return type(v) is dict and v.get("id") == OWNER_ID and v.get("login") == "yiwssx"


def repository(v):
    return type(v) is dict and v.get("id") == REPOSITORY_ID and v.get("full_name") == REPO


def rows(obj, key):
    v = obj.get(key)
    need(type(v) is list and type(obj.get("total_count")) is int
         and obj["total_count"] == len(v) <= 100 and all(type(x) is dict for x in v))
    return v


def discover(api, git, base, issued, expires, clock, *, ensure_source=None, exact_source="", baseline=BASELINE, api_bridge=None, product_bridge=None, release_scope=None):
    start, end = guard.utc(issued), guard.utc(expires)
    component = release_scope == guard.COMPONENT_SCOPE
    need(release_scope in (None, guard.PRODUCT_SCOPE, guard.COMPONENT_SCOPE))
    api_transition=(api_bridge is not None and baseline==guard.API_THAI_BASE
                    and base==(product_bridge if release_scope else api_bridge) and not exact_source)
    if release_scope:
        need(product_bridge is not None and not exact_source
             and (baseline==base or api_transition or (component and base==product_bridge))
             and not os.environ.get("PDFHUB_STAGE_DEPENDENCY_PUBLICATION_TREE"))
    need(exact(SHA, baseline) and (baseline==BASELINE or (baseline==base and not exact_source) or api_transition or (component and base==product_bridge)))
    need(exact(SHA, base) and base != BASELINE and start <= clock() < end <= start + timedelta(days=30))
    need(exact_source == "" or exact(SHA, exact_source))
    need(owner(api("user")))
    prefix = "repos/" + REPO
    need(repository(api(prefix)))
    def head():
        v = api(prefix + "/git/ref/heads/main")
        need(v.get("ref") == "refs/heads/main" and v.get("object", {}).get("type") == "commit")
        sha = v["object"].get("sha")
        need(exact(SHA, sha))
        return sha
    source = head()
    if source == base:
        return None
    need(not exact_source or source == exact_source)
    # One direct reviewed-main child; no inferred bridge or source.
    if ensure_source is not None:
        row=api(prefix+"/git/commits/"+source)
        need(row.get("sha")==source and type(row.get("parents")) is list
             and (component and len(row["parents"])==1 or [p.get("sha") for p in row["parents"]]==[base]))
        ensure_source(source)
        need(head()==source and clock()<end)
    parents = git("rev-list", "--parents", "-n", "1", source).split()
    need(len(parents)==2 and parents[0]==source.encode() and (component or parents[1]==base.encode()))
    git("merge-base", "--is-ancestor", BASELINE, base)
    dependency_tree = os.environ.get("PDFHUB_STAGE_DEPENDENCY_PUBLICATION_TREE", "")
    if dependency_tree:
        need(exact_source == source and baseline == BASELINE)
        guard._projection().check_dependency_publication(source, base, dependency_tree, git)
    elif exact_source:
        transition = os.environ.get("PDFHUB_STAGE_TRANSITION_TREE")
        if transition:
            need(baseline == BASELINE)
            guard.exact_projection(source, base, exact_source, git, transition_tree=transition)
        else:
            guard.exact_projection(source, base, exact_source, git)
    elif component:
        scope = guard.component_scope_module()
        tree = lambda sha: git("rev-parse",sha+"^{tree}").strip().decode("ascii")
        parent = parents[1].decode("ascii")
        # A separately eligible API-only latest edge does not trigger a Web build.
        try:
            scope.component_lineage_edge(tree(parent),tree(source),lambda t:scope.local_entries(git,t),"web",latest=True,exact_revision=product_bridge!=guard.EXACT_448_PRE_TOOLING)
        except ValueError:
            scope.component_lineage_edge(tree(parent),tree(source),lambda t:scope.local_entries(git,t),"api",latest=True,exact_revision=product_bridge!=guard.EXACT_448_PRE_TOOLING)
            return None
        guard.reviewed_main(base,parent,source,start,clock(),git,
                            lambda path:api(prefix+path),component=True)
    elif release_scope == guard.PRODUCT_SCOPE:
        guard.verify_web_product_delta(base, source, git)
        guard.verify_reviewed_child(source, source, start, clock(), git, lambda path: api(prefix + path))
    else:
        # Do not let a chosen publisher bridge hide an unrelated runtime change.
        need(base==baseline or api_transition)
        if api_transition:
            guard.verify_thai_api_bridge(baseline,base,git)
        path = guard.PATH
        need(git("diff", "--no-renames", "--name-status", "-z", base, source) == b"M\0" + path + b"\0")
        for sha in (base, source):
            need(re.fullmatch(rb"100644 blob [0-9a-f]{40}\t"+re.escape(path)+rb"\n",
                              git("ls-tree", sha, "--", path.decode())))
        guard.validate_delta(git("show", base+":"+path.decode()), git("show", source+":"+path.decode()))

    def run(workflow, names, *, publish=False):
        found = rows(api(prefix + f"/actions/workflows/{workflow}/runs?head_sha={source}&branch=main&event=push&per_page=100"), "workflow_runs")
        if not found:
            return None
        need(len(found) == 1)
        row = found[0]
        need(positive(row.get("id")) and row.get("workflow_id") == workflow
             and row.get("head_sha") == source and row.get("head_branch") == "main"
             and row.get("event") == "push" and row.get("run_attempt") == 1
             and repository(row.get("repository")) and repository(row.get("head_repository"))
             and owner(row.get("actor")) and owner(row.get("triggering_actor"))
             and start <= guard.utc(row.get("created_at")) < end)
        if row.get("status") != "completed":
            return None
        need(row.get("conclusion") == "success")
        jobs = rows(api(prefix + f"/actions/runs/{row['id']}/jobs?filter=latest&per_page=100"), "jobs")
        for name in names:
            matches = [j for j in jobs if j.get("name") == name]
            need(len(matches) == 1)
            job = matches[0]
            need(positive(job.get("id")) and job.get("run_id") == row["id"]
                 and job.get("head_sha") == source and job.get("status") == "completed"
                 and job.get("conclusion") == "success")
            required_steps = ("Verify one separately enrolled Web source publication",
                "Attest exact source archive bytes", "Attest exact source build-input receipt bytes",
                "Keep independently verifiable source candidate") if publish else (
                ("Build and smoke-test changed frontend once",) if workflow == LEAN else ("Analyze",))
            for step in required_steps:
                need(sum(s.get("name") == step and s.get("conclusion") == "success"
                         for s in job.get("steps", [])) == 1)
        return row["id"]

    def reconcile():
        pub = run(PUBLISHER, ("Sign reviewed PDF Hub Git source and build-input receipt",), publish=True)
        lean = run(LEAN, ("ci/required",))
        codeql = run(CODEQL, ("CodeQL (javascript-typescript)", "CodeQL (python)"))
        if None in (pub, lean, codeql):
            return None
        artifacts = rows(api(prefix + f"/actions/runs/{pub}/artifacts?per_page=100"), "artifacts")
        matches = [x for x in artifacts if x.get("name") == "pdfhub-source-inputs-" + source]
        need(len(matches) == 1)
        a = matches[0]
        wr = a.get("workflow_run", {})
        need(positive(a.get("id")) and exact(DIGEST, a.get("digest"))
             and a.get("expired") is False and positive(a.get("size_in_bytes")) and a["size_in_bytes"] <= 64*1024*1024
             and wr.get("id") == pub and wr.get("head_sha") == source and wr.get("head_branch") == "main"
             and wr.get("repository_id") == REPOSITORY_ID and wr.get("head_repository_id") == REPOSITORY_ID)
        return dict(source=source, run_id=pub, artifact_id=a["id"], wrapper_digest=a["digest"],
                    lean_run_id=lean, codeql_run_id=codeql, execution_authorized=False)
    result = reconcile()
    need(head() == source and clock() < end)
    if result is not None:
        need(reconcile() == result and head() == source and clock() < end)
    return result


def reserve_build(output, bridge, source, run, artifact, wrapper, *, baseline=BASELINE,
                  api_bridge=None, product_bridge=None, release_scope=None):
    """Record the single next-pilot attempt before any private OCI build.

    This is replay evidence, NOT approval. A partial attempt is retained;
    neither a later source nor renewed environment variables allow a retry.
    """
    need(exact(SHA,baseline) and (baseline==BASELINE or baseline==bridge or
         (release_scope==guard.COMPONENT_SCOPE and bridge==product_bridge) or
         (api_bridge is not None and baseline==guard.API_THAI_BASE and bridge==(product_bridge if release_scope else api_bridge))))
    need(exact(SHA, bridge) and exact(SHA, source) and source not in (BASELINE,bridge)
         and positive(run) and positive(artifact) and exact(DIGEST,wrapper))
    root=Path(output)
    need(root.is_absolute() and root.resolve(strict=True)==root)
    fd=os.open(root,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try:
        info=os.fstat(fd)
        need(info.st_uid==os.getuid() and stat.S_IMODE(info.st_mode)==0o700)
        record=dict(kind="rcat.pdfhub.web.next-build.attempt.v1",baseline=baseline,
                    bridge=bridge,source=source,run_id=run,artifact_id=artifact,
                    wrapper_digest=wrapper,deployment_authorized=False)
        raw=json.dumps(record,sort_keys=True,separators=(",",":")).encode("ascii")
        name="web-next-build-"+baseline+".attempt.json"
        with os.fdopen(os.open(name,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,
                              0o600,dir_fd=fd),"wb") as out:
            out.write(raw);out.flush();os.fsync(out.fileno())
        os.fsync(fd)
    finally:
        os.close(fd)


def standing_window(env, now):
    # Only the existing root-owned private-builder cron enrollment can opt in.
    # Never source it as shell code. Removing/commenting the grant revokes it.
    path = Path("/etc/cron.d/rcat-pdfhub-web-build")
    for parent in path.parents:
        st = parent.lstat()
        need(stat.S_ISDIR(st.st_mode) and st.st_uid == 0 and not st.st_mode & 0o022)
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as f:
        st = os.fstat(f.fileno())
        need(stat.S_ISREG(st.st_mode) and st.st_nlink == 1 and st.st_uid == 0
             and not st.st_mode & 0o022 and 0 < st.st_size <= 16384)
        raw = f.read(16385)
        need(len(raw) == st.st_size and path.lstat().st_ino == st.st_ino)
    check_window(raw, env, now)


def check_window(raw, env, now):
    lines = raw.decode("ascii").splitlines()
    for key in ("STANDING_DIGEST","TRANSITION_TREE","PILOT_ISSUED_AT","PILOT_EXPIRES_AT",
                "PILOT_BRIDGE","APPROVAL","NEXT_APPROVAL","OUTPUT_ROOT","SIGN_KEY","VERIFY_KEY"):
        name = "PDFHUB_STAGE_" + key
        need([line for line in lines if line.startswith(name+"=")] == [name+"="+env[name]])
    scope = "PDFHUB_STAGE_RELEASE_SCOPE"
    product = ("PDFHUB_STAGE_PRODUCT_BRIDGE", "PDFHUB_STAGE_PRODUCT_BRIDGE_TREE")
    configured = {name: [line for line in lines if line.startswith(name + "=")] for name in (scope, *product)}
    if any(name in env or configured[name] for name in configured):
        need(env.get(scope) in (guard.PRODUCT_SCOPE, guard.COMPONENT_SCOPE)
             and configured[scope] == [scope + "=" + env[scope]]
             and "PDFHUB_STAGE_API_BRIDGE" in env)
        for name in product:
            need(exact(SHA, env.get(name)) and env[name] != "0"*40
                 and configured[name] == [name + "=" + env[name]])
    special = "PDFHUB_STAGE_DEPENDENCY_PUBLICATION_TREE"
    entries = [line for line in lines if line.startswith(special + "=")]
    if special in env or entries:
        need(exact(SHA, env.get(special)) and env[special] != "0"*40
             and entries == [special + "=" + env[special]])
    api_name="PDFHUB_STAGE_API_BRIDGE"
    api_entries=[line for line in lines if line.startswith(api_name+"=")]
    if api_name in env or api_entries:
        need(exact(SHA,env.get(api_name)) and env[api_name]!="0"*40
             and api_entries==[api_name+"="+env[api_name]])
    need(exact(DIGEST,env["PDFHUB_STAGE_STANDING_DIGEST"])
         and exact(SHA,env["PDFHUB_STAGE_TRANSITION_TREE"])
         and exact(SHA,env["PDFHUB_STAGE_PILOT_BRIDGE"]))
    start,end = (guard.utc(env["PDFHUB_STAGE_PILOT_"+k]) for k in ("ISSUED_AT","EXPIRES_AT"))
    need(start <= now < end <= start + timedelta(days=30))


def main():
    standing = "PDFHUB_STAGE_STANDING_DIGEST" in os.environ
    api_bridge=os.environ.get("PDFHUB_STAGE_API_BRIDGE")
    release_scope=os.environ.get("PDFHUB_STAGE_RELEASE_SCOPE")
    product_bridge=os.environ.get("PDFHUB_STAGE_PRODUCT_BRIDGE")
    need(release_scope is None or (standing and release_scope in (guard.PRODUCT_SCOPE, guard.COMPONENT_SCOPE) and api_bridge
         and "PDFHUB_STAGE_EXACT_SOURCE" not in os.environ
         and "PDFHUB_STAGE_DEPENDENCY_PUBLICATION_TREE" not in os.environ))
    need(standing or ("PDFHUB_STAGE_DEPENDENCY_PUBLICATION_TREE" not in os.environ and api_bridge is None))
    if standing:
        standing_window(os.environ, datetime.now(timezone.utc))
    if sys.argv[1:] == ["--check-standing"]:
        need(standing)
        return
    def predecessor(bridge):
        if standing and release_scope is None and bridge == os.environ["PDFHUB_STAGE_PILOT_BRIDGE"]:
            return BASELINE
        if os.environ.get("PDFHUB_STAGE_EXACT_SOURCE"):
            need(not standing)
            return BASELINE
        # Never use an arbitrary bridge to select a fresh attempt name.
        result=subprocess.run([sys.executable,"-I","-B",str(ROOT/"scripts/pdfhub-stage-oci.py"),
            "web-published-predecessor",os.environ["PDFHUB_STAGE_OUTPUT_ROOT"],
            os.environ["PDFHUB_STAGE_VERIFY_KEY"],bridge],check=True,stdout=subprocess.PIPE,timeout=300)
        if release_scope==guard.COMPONENT_SCOPE and bridge==product_bridge:
            accepted=result.stdout.strip().decode("ascii")
            need(exact(SHA,accepted))
            return accepted
        if api_bridge and bridge==(product_bridge if release_scope else api_bridge):
            need(result.stdout.strip()==guard.API_THAI_BASE.encode())
            return guard.API_THAI_BASE
        need(result.stdout.strip()==bridge.encode() and bridge!=BASELINE)
        return bridge
    if len(sys.argv)==8 and sys.argv[1]=="--reserve-next-build":
        output,bridge,source,run,artifact,wrapper=sys.argv[2:]
        reserve_build(output,bridge,source,int(run),int(artifact),wrapper,baseline=predecessor(bridge),api_bridge=api_bridge,
                      product_bridge=product_bridge,release_scope=release_scope)
        print("PDFHUB_WEB_BUILD_ATTEMPT=RESERVED")
        return
    need(len(sys.argv) == 4)
    def api(endpoint):
        raw = subprocess.run(["gh","api",endpoint], cwd=ROOT, check=True,
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=30).stdout
        need(0 < len(raw) <= 2*1024*1024)
        return json.loads(raw)
    def git(*args):
        raw = subprocess.run(["git","--no-replace-objects",*args], cwd=ROOT, check=True,
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=20).stdout
        need(len(raw) <= 65536)
        return raw
    def ensure_source(source):
        # Existing non-root reviewed checkout only. Receive the exact public
        # object without changing HEAD, branch refs, index, files or credentials.
        need(os.geteuid()!=0 and exact(SHA,source))
        try:
            git("cat-file","-e",source+"^{commit}")
            return
        except subprocess.CalledProcessError:
            pass
        env={"PATH":"/usr/bin:/bin","LANG":"C","HOME":"/nonexistent",
             "GIT_CONFIG_NOSYSTEM":"1","GIT_CONFIG_GLOBAL":"/dev/null",
             "GIT_TERMINAL_PROMPT":"0","GIT_NO_REPLACE_OBJECTS":"1"}
        subprocess.run(["/usr/bin/git","--no-replace-objects",
            "-c","core.hooksPath=/dev/null","-c","credential.helper=",
            "-c","protocol.allow=never","-c","protocol.https.allow=always",
            "-c","http.followRedirects=false","fetch","--no-tags",
            "--no-recurse-submodules","--no-write-fetch-head","--no-auto-maintenance",
            "--no-prune","--refmap=","https://github.com/yiwssx/rcat-pdf-hub.git",source],
            cwd=ROOT,env=env,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,check=True,timeout=120)
        git("cat-file","-e",source+"^{commit}")
    prior = predecessor(sys.argv[1])
    selected = os.environ.get("PDFHUB_STAGE_EXACT_SOURCE", "")
    if standing:
        need(sys.argv[2:] == [os.environ["PDFHUB_STAGE_PILOT_ISSUED_AT"], os.environ["PDFHUB_STAGE_PILOT_EXPIRES_AT"]])
        if prior == BASELINE and not selected and release_scope != guard.COMPONENT_SCOPE:
            selected = api("repos/"+REPO+"/git/ref/heads/main")["object"]["sha"]
            need(exact(SHA,selected))
    result = discover(api,git,*sys.argv[1:],lambda: datetime.now(timezone.utc),
                      ensure_source=ensure_source,baseline=prior, exact_source=selected,api_bridge=api_bridge,
                      product_bridge=product_bridge,release_scope=release_scope)
    if standing:
        standing_window(os.environ, datetime.now(timezone.utc))
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, ValueError, TypeError, KeyError, AttributeError, subprocess.SubprocessError):
        print("PDFHUB_WEB_DISCOVERY=REFUSED",file=sys.stderr)
        raise SystemExit(1)
