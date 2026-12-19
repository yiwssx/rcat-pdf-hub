#!/usr/bin/env python3
"""HDA-08 Web projection check; does not grant release authority.

Publisher and builder callers must keep independent enrollment, provenance,
CI, installed-receipt and reservation gates. The CLI is an offline check.
"""
import argparse
import os
import re
import subprocess

BASELINE = "62cd0c424d3448e8d448e3c4a3a0a6ba0bf54c56"
BASELINE_WEB = "8525e1578f6910323f5e7c706856c2d57dadf4b0"
REVIEW_BASE = "d906dc83a6b2f6d0899abfd0d07fef98160d39ed"
REVIEW_BASE_WEB = "4b25df2066462e84668bbe828dd357e213f9195c"
REVIEW_SOURCE = "89230099ebb44bcc46b8cda9ae91539936d408cf"
REVIEW_SOURCE_WEB = "6d6db3e16445881f1d37db1767fc75102d04c900"
# First failed, owner-reviewed Web product push and its accepted bridge.
RECOVERY_BASE = "d3e4a0e0568cc37f90e560bf88921e7e1a28090d"
RECOVERY_ORIGINAL_BRIDGE = "4bd683c8c45af8646101e1e4e35a24169f677c8c"
RECOVERY_TOOLING = frozenset((
    b".github/workflows/manual-signed-source-inputs.yml",
    b"scripts/pdfhub-stage-web-candidate.sh",
    b"scripts/pdfhub-web-exact-projection.py",
    b"scripts/pdfhub-web-publisher-guard.py",
    b"scripts/tests/test_pdfhub_web_exact_projection.py",
))
REVIEW_REMOTE = "https://github.com/yiwssx/rcat-pdf-hub.git"
REVIEW_REF = "refs/pull/430/head"
DIFF = (
    b"M\0apps/web/app/app-v3.css\0"
    b"M\0apps/web/app/components/v3-ui.tsx\0"
    b"M\0apps/web/tests/e2e/pdf-hub.smoke.spec.ts\0"
    b"M\0apps/web/tests/e2e/pdf-hub.ui-regression.spec.ts\0"
)
TOOLING = frozenset((
    b".github/workflows/manual-signed-source-inputs.yml",
    b".github/workflows/lean-ci.yml",
    b"scripts/validate-release-policy.py",
    b"scripts/pdfhub-stage-web-candidate.sh",
    b"scripts/pdfhub-web-discover.py",
    b"scripts/pdfhub-web-publisher-guard.py",
    b"scripts/pdfhub-web-exact-projection.py",
    b"scripts/tests/test_pdfhub_web_exact_projection.py",
    b"scripts/tests/test_pdfhub_web_publisher_guard.py",
    b"scripts/tests/test_pdfhub_web_discover.py",
))


CI_RECOVERY_BASE = "b0b07fb55cb1e09c16e7b18b1610e4cb455af87c"
CI_RECOVERY_BASE_TREE = "f8d647910036415e980b36e2a3be6f16409debe5"
CI_RECOVERY_TOOLING = frozenset((
    b"scripts/pdfhub-web-exact-projection.py",
    b"scripts/pdfhub-web-publisher-guard.py",
    b"scripts/ci-scope.py",
    b"scripts/tests/test_ci_scope.py",
    b"scripts/tests/test_pdfhub_web_publisher_guard.py",
))


DEPENDENCY_BASE = "7f346784c3f99c7e9de70799f9d7c70f2f03ff5f"
DEPENDENCY_BASE_TREE = "ae10c6f07c9c788a12353004a0eab54baf49ddb1"
DEPENDENCY_WEB = "2ab8f3e90d1719fa399ef8a8135ce2b80c0c358f"
DEPENDENCY_DELTA = b"M\0apps/web/package-lock.json\0M\0apps/web/package.json\0"


API_RECOVERY_BASE = "25d801937354983e0b7ee3f6cd0172bcba1ed418"
API_RECOVERY_BASE_TREE = "c9c31573daebd3613970830fbf1cdf12a9c20681"
API_RECOVERY_TOOLING = frozenset((
    b"scripts/pdfhub-web-publisher-guard.py",
    b"scripts/pdfhub-web-exact-projection.py",
    b"scripts/tests/test_pdfhub_web_publisher_guard.py",
))


def require(condition, label):
    if not condition:
        raise ValueError(label)


def git(*args):
    return subprocess.run(["git", "--no-replace-objects", *args], check=True,
                          stdout=subprocess.PIPE, timeout=20).stdout


def fetch_review_history():
    """Fetch one public PR object graph only, without checkout or ref updates."""
    env = {**os.environ, "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": "/dev/null",
           "GIT_TERMINAL_PROMPT": "0"}
    subprocess.run(
        ["/usr/bin/git", "--no-replace-objects", "-c", "protocol.allow=never",
         "-c", "protocol.https.allow=always", "-c", "http.followRedirects=false",
         "fetch", "--no-tags", "--no-recurse-submodules", "--no-write-fetch-head",
         "--no-auto-maintenance", "--no-prune", "--refmap=", REVIEW_REMOTE, REVIEW_REF],
        stdin=subprocess.DEVNULL, check=True, timeout=90, env=env)


def ensure_review_history(read_git, fetch_history=fetch_review_history):
    """The moving PR ref transports bytes; only the fixed object is trusted."""
    try:
        kind = read_git("cat-file", "-t", REVIEW_SOURCE).strip()
    except subprocess.CalledProcessError:
        fetch_history()
        kind = read_git("cat-file", "-t", REVIEW_SOURCE).strip()
    require(kind == b"commit", "review source is not a commit")


RETAINED = "f50f70c041549ef54541b41375cf3e5408ad3f4c"
TOOLING_436 = "66a21e0ba14f2b008a6e9dfd37f94b9ff5347df1"
DEPS_437 = "026e44babb6cf0d0daf2c5ecc8d49589f46cc7cd"
TOOLING_438 = "3a6710f2547c1a265c2e149fb8b7e29009080dde"
WEB_437 = "779851db5a200a5effd25fa6c3b88dd50c9742e2"


def dependency_prefix(bridge, read_git):
    """Exact historical input, never a release or a grant to sign #437."""
    for child, parent, tree in (
        (TOOLING_436, RETAINED, "f27ed57b3c81543b1cd1c8f507928a6b87fb644f"),
        (DEPS_437, TOOLING_436, "8bbbf76b6c92c0616cf8e75b8cfe7b35f1388a91"),
    ):
        require(read_git("rev-list", "--parents", "-n", "1", child).split()
                == [child.encode(), parent.encode()]
                and read_git("rev-parse", child+"^{tree}").strip() == tree.encode(),
                "unreviewed dependency ancestry")
    # Includes complete lockfile integrity, resolved URLs, modes and both endpoints.
    require(read_git("diff", "--raw", "--no-abbrev", "-z", "--no-renames",
                     TOOLING_436, DEPS_437, "--") == (
        b":100644 100644 e40196c025b83f7e6a3ad3efb9740e75d2229c51 "
        b"6802a0d93f4e24cd454ac6481a76ab118be9e571 M\0apps/web/package-lock.json\0"
        b":100644 100644 1333a053876d1d9936bfa7b4076beef3c7f62f1a "
        b"925740de4f6f89cdc16002908f8310402c538b37 M\0apps/web/package.json\0"),
        "dependency blobs differ")
    if read_git("rev-list", "--parents", "-n", "1", bridge).split() == [bridge.encode(), TOOLING_438.encode()]:
        # The approved bridge tree is independently pinned by private enrollment.
        # Only the evidence correction may follow the exact #438 squash.
        require(read_git("rev-parse", TOOLING_438+"^{tree}").strip()
                == b"333fff930648b506d3316ef5b9181db0999076b4"
                and read_git("rev-parse", "--verify", bridge+":apps/web").strip() == WEB_437.encode()
                and read_git("diff", "--no-renames", "--name-status", "-z", TOOLING_438, bridge, "--")
                == (b"M\0scripts/pdfhub-stage-oci.py\0"
                    b"M\0scripts/pdfhub-stage-runtime.py\0"
                    b"M\0scripts/pdfhub-web-exact-projection.py\0"
                    b"M\0scripts/pdfhub-web-publisher-guard.py\0"
                    b"M\0scripts/tests/test_pdfhub_stage_oci.py\0"
                    b"M\0scripts/tests/test_pdfhub_stage_runtime.py\0"
                    b"M\0scripts/tests/test_pdfhub_web_exact_projection.py\0"),
                "unexpected historical evidence bridge")
        bridge = TOOLING_438
    require(read_git("rev-list", "--parents", "-n", "1", bridge).split()
            == [bridge.encode(), DEPS_437.encode()]
            and read_git("diff", "--no-renames", "--name-status", "-z", DEPS_437, bridge, "--")
            == (b"M\0scripts/pdfhub-web-exact-projection.py\0"
                b"M\0scripts/pdfhub-web-publisher-guard.py\0"
                b"M\0scripts/tests/test_pdfhub_web_exact_projection.py\0")
            and read_git("rev-parse", "--verify", TOOLING_436+":apps/web").strip() == DEPENDENCY_WEB.encode()
            and all(read_git("rev-parse", "--verify", sha+":apps/web").strip() == WEB_437.encode()
                    for sha in (DEPS_437, bridge)), "unexpected dependency bridge")
    return WEB_437


# Genuine reviewed #437 Web delta carried by an exact publication-contract edge.
DEPENDENCY_PUBLICATION_BASE = "ce124deb9e0ba0dc2ca62cf41a431833e12d46a5"
DEPENDENCY_PUBLICATION_BASE_TREE = "7275253e91b195ea50dbe11d0cbea26f2d6f0fa0"
DEPENDENCY_PUBLICATION_TOOLING = frozenset((
    b"scripts/pdfhub-web-exact-projection.py",
    b"scripts/pdfhub-web-publisher-guard.py",
    b"scripts/pdfhub-web-discover.py",
    b"scripts/pdfhub-stage-web-candidate.sh",
    b"scripts/tests/test_pdfhub_web_exact_projection.py",
    b"scripts/tests/test_pdfhub_stage_runtime.py",
    b"scripts/tests/test_pdfhub_web_publisher_guard.py",
))


def check_dependency_publication(source, bridge, approved_tree, read_git=git):
    require(bridge == DEPENDENCY_PUBLICATION_BASE and
            isinstance(source, str) and re.fullmatch("[a-f0-9]{40}", source)
            and source not in (bridge, "0"*40) and isinstance(approved_tree, str)
            and re.fullmatch("[a-f0-9]{40}", approved_tree) and approved_tree != "0"*40,
            "exact dependency publication pins required")
    require(read_git("rev-list", "--parents", "-n", "1", source).split() ==
            [source.encode(), bridge.encode()]
            and read_git("rev-parse", bridge+"^{tree}").strip() ==
            DEPENDENCY_PUBLICATION_BASE_TREE.encode()
            and read_git("rev-parse", source+"^{tree}").strip() == approved_tree.encode(),
            "exact dependency publication tree/parent differs")
    require(dependency_prefix(bridge, read_git) == WEB_437
            and read_git("rev-parse", "--verify", source+":apps/web").strip() == WEB_437.encode(),
            "reviewed #437 Web projection changed")
    diff = read_git("diff", "--no-renames", "--name-status", "-z", bridge, source, "--")
    fields = diff[:-1].split(b"\0")
    require(diff.endswith(b"\0") and len(fields) == 2*len(DEPENDENCY_PUBLICATION_TOOLING)
            and fields[::2] == [b"M"]*len(DEPENDENCY_PUBLICATION_TOOLING)
            and set(fields[1::2]) == DEPENDENCY_PUBLICATION_TOOLING,
            "unexpected dependency publication tooling edge")
    return WEB_437


def check(candidate, bridge, *, expected_source, expected_bridge, read_git=git,
          fetch_review=False, transition_tree=""):
    """Compare externally pinned full SHA pair with exact historical projections.

    'expected_*' are caller inputs for offline comparison, not trusted
    authorization. A future caller must authenticate them independently and
    require matching live main push/CI/attestation and installed receipt.
    """
    for sha in (candidate, bridge, expected_source, expected_bridge):
        require(isinstance(sha, str) and re.fullmatch(r"[0-9a-f]{40}", sha),
                "full immutable object IDs required")
    require((candidate, bridge) == (expected_source, expected_bridge) and candidate != bridge,
            "candidate does not match external comparison pins")

    def tree(sha):
        return read_git("rev-parse", "--verify", sha + ":apps/web").strip()

    def parent(child, expected):
        require(read_git("rev-list", "--parents", "-n", "1", child).split()
                == [child.encode("ascii"), expected.encode("ascii")],
                "source is not a single direct child of the pinned bridge")

    def delta(base, source):
        return read_git("diff", "--no-renames", "--name-status", "-z", base, source, "--")

    if transition_tree:
        # Private builder approval supplies the independently reviewed squash
        # tree. It cannot come from the candidate archive or the publisher.
        retained = RETAINED
        require(re.fullmatch("[a-f0-9]{40}", transition_tree) and transition_tree != "0"*40
                and read_git("rev-parse", bridge+"^{tree}").strip() == transition_tree.encode(),
                "unapproved tooling tree")
        parent(candidate, bridge)
        previous = check(retained, API_RECOVERY_BASE, expected_source=retained,
                         expected_bridge=API_RECOVERY_BASE, read_git=read_git, fetch_review=fetch_review)
        parents = read_git("rev-list", "--parents", "-n", "1", bridge).split()
        if parents != [bridge.encode(), retained.encode()]:
            require(previous == DEPENDENCY_WEB, "retained Web projection differs")
            previous = dependency_prefix(bridge, read_git)
        path = "apps/web/app/globals.css"
        require(tree(bridge) == previous.encode() and
                delta(bridge, candidate) == b"M\0"+path.encode()+b"\0", "mixed Web transition")
        for sha in (bridge, candidate):
            require(re.fullmatch(rb"100644 blob [0-9a-f]{40}\tapps/web/app/globals\.css\n",
                                 read_git("ls-tree", sha, "--", path)), "nonregular CSS")
        old, new = (read_git("show", sha+":"+path) for sha in (bridge, candidate))
        require(0 < len(old) <= 65536 and 0 < len(new) <= 65536, "invalid CSS size")
        a, b = old.splitlines(True), new.splitlines(True)
        changes = [(x, y) for x, y in zip(a, b) if x != y]
        require(len(a) == len(b) and len(changes) == 1 and old.count(b"--radius-lg:") == 1,
                "mixed Web CSS")
        left, right = (re.fullmatch(rb"  --radius-lg: ([0-9]{1,2})px;\n", v) for v in changes[0])
        require(left and right and 12 <= int(right[1]) <= 24, "invalid radius")
        return tree(candidate).decode("ascii")

    if bridge == API_RECOVERY_BASE:
        require(read_git("rev-parse", bridge + "^{tree}").strip()
                == API_RECOVERY_BASE_TREE.encode("ascii"), "verified #433 tree differs")
        expected_web = check(bridge, DEPENDENCY_BASE, expected_source=API_RECOVERY_BASE,
                             expected_bridge=DEPENDENCY_BASE, read_git=read_git,
                             fetch_review=fetch_review)
        parent(candidate, bridge)
        raw = delta(bridge, candidate)
        parts = raw.rstrip(b"\0").split(b"\0")
        require(raw.endswith(b"\0") and len(parts) == 2 * len(API_RECOVERY_TOOLING)
                and all(status == b"M" for status in parts[::2])
                and set(parts[1::2]) == API_RECOVERY_TOOLING,
                "API recovery contains changes outside fixed signing verification tooling")
        require(tree(bridge) == tree(candidate) == expected_web.encode("ascii"),
                "API recovery changed Web product tree")
        return expected_web

    if bridge in (CI_RECOVERY_BASE, DEPENDENCY_BASE):
        # Independently re-prove the signed #432 Web tree first. Only the
        # separately reviewable, exact already-merged #434 dependency state
        # may be carried forward; never infer permission from descendant status.
        require(read_git("rev-parse", CI_RECOVERY_BASE + "^{tree}").strip()
                == CI_RECOVERY_BASE_TREE.encode("ascii"), "earlier recovery tree differs")
        check(CI_RECOVERY_BASE, RECOVERY_BASE, expected_source=CI_RECOVERY_BASE,
              expected_bridge=RECOVERY_BASE, read_git=read_git, fetch_review=fetch_review)
        expected_web = REVIEW_SOURCE_WEB
        if bridge == DEPENDENCY_BASE:
            parent(bridge, CI_RECOVERY_BASE)
            require(read_git("rev-parse", bridge + "^{tree}").strip()
                    == DEPENDENCY_BASE_TREE.encode("ascii")
                    and delta(CI_RECOVERY_BASE, bridge) == DEPENDENCY_DELTA,
                    "exact PDF dependency merge differs")
            expected_web = DEPENDENCY_WEB
        parent(candidate, bridge)
        raw = delta(bridge, candidate)
        parts = raw.rstrip(b"\0").split(b"\0")
        require(raw.endswith(b"\0") and len(parts) == 2 * len(CI_RECOVERY_TOOLING)
                and all(status == b"M" for status in parts[::2])
                and set(parts[1::2]) == CI_RECOVERY_TOOLING,
                "CI recovery contains changes outside fixed verification tooling")
        require(tree(bridge) == tree(candidate) == expected_web.encode("ascii"),
                "CI recovery changed Web product tree")
        return expected_web

    if bridge == RECOVERY_BASE:
        # Re-prove the already reviewed product, not just the equality of its
        # current Web tree. The new push may repair only fixed signing tooling.
        check(bridge, RECOVERY_ORIGINAL_BRIDGE, expected_source=RECOVERY_BASE,
              expected_bridge=RECOVERY_ORIGINAL_BRIDGE, read_git=read_git,
              fetch_review=fetch_review)
        parent(candidate, bridge)
        raw = delta(bridge, candidate)
        parts = raw.rstrip(b"\0").split(b"\0")
        require(raw.endswith(b"\0") and len(parts) == 2 * len(RECOVERY_TOOLING)
                and all(status == b"M" for status in parts[::2])
                and set(parts[1::2]) == RECOVERY_TOOLING,
                "recovery contains changes outside fixed PDF signing tooling")
        require(tree(bridge) == tree(candidate) == REVIEW_SOURCE_WEB.encode("ascii"),
                "recovery changed Web product tree")
        return REVIEW_SOURCE_WEB

    read_git("merge-base", "--is-ancestor", BASELINE, REVIEW_BASE)
    require(read_git("rev-list", "--count", BASELINE + ".." + REVIEW_BASE).strip() == b"40",
            "historical lineage differs")
    if fetch_review:
        ensure_review_history(read_git)
    parent(REVIEW_SOURCE, REVIEW_BASE)
    require(tree(BASELINE) == BASELINE_WEB.encode("ascii")
            and tree(REVIEW_BASE) == REVIEW_BASE_WEB.encode("ascii")
            and tree(REVIEW_SOURCE) == REVIEW_SOURCE_WEB.encode("ascii")
            and delta(REVIEW_BASE, REVIEW_SOURCE) == DIFF,
            "reviewed historical projection differs")

    read_git("merge-base", "--is-ancestor", REVIEW_BASE, bridge)
    raw = delta(REVIEW_BASE, bridge)
    if raw:
        fields = raw.rstrip(b"\0").split(b"\0")
        require(raw.endswith(b"\0") and len(fields) % 2 == 0
                and len(set(fields[1::2])) * 2 == len(fields)
                and all(s in (b"M", b"A") for s in fields[::2])
                and set(fields[1::2]) <= TOOLING,
                "intermediate changes outside reviewed Web tooling")
    parent(candidate, bridge)
    require(tree(bridge) == REVIEW_BASE_WEB.encode("ascii")
            and tree(candidate) == REVIEW_SOURCE_WEB.encode("ascii")
            and delta(bridge, candidate) == DIFF,
            "candidate does not have exactly the reviewed Web delta")
    return REVIEW_SOURCE_WEB


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidate")
    parser.add_argument("bridge")
    parser.add_argument("--expected-source", required=True)
    parser.add_argument("--expected-bridge", required=True)
    parser.add_argument("--fetch-reviewed-history", action="store_true")
    args = parser.parse_args()
    try:
        web = check(args.candidate, args.bridge,
                    expected_source=args.expected_source, expected_bridge=args.expected_bridge,
                    fetch_review=args.fetch_reviewed_history,
                    transition_tree=os.environ.get("PDFHUB_STAGE_TRANSITION_TREE", ""))
    except (ValueError, subprocess.SubprocessError) as exc:
        parser.exit(1, f"PDFHUB_WEB_EXACT_PROJECTION=REFUSED: {exc}\n")
    print(f"PDFHUB_WEB_EXACT_PROJECTION=PASS WEB_TREE={web} AUTHORITY=NONE")


if __name__ == "__main__":
    main()
