"""Component-scoped PDF Hub source admission (explicit v2 enrollment only).

Path eligibility is not a security review. Exact owner review, signed source,
CI, pinned build recipe and isolated Stage custody remain mandatory.
"""
import re

OID = re.compile(r"[0-9a-f]{40}")
PART = re.compile(r"(?!\.)[A-Za-z0-9_@.\[\]()-]+")
SENSITIVE = re.compile(
    r"auth|security|permission|role|rbac|token|session|login|admin|payment|billing|quota|audit|"
    r"storage|migration|database|schema|config|secret|worker|queue|webhook|internal|"
    r"middleware|proxy|route|credential|identity|csrf|cors|access|policy|entitlement|download",
    re.I,
)
CODE = {".ts", ".tsx", ".js", ".jsx", ".css"}
ASSETS = {".svg", ".png", ".jpg", ".jpeg", ".webp", ".avif", ".ico",
          ".woff", ".woff2", ".ttf", ".otf"}


def category(path, lane):
    """Return runtime/test, or refuse paths outside the reviewed component."""
    parts = path.split("/")
    if not all(PART.fullmatch(p) for p in parts):
        raise ValueError("Invalid component path")
    if SENSITIVE.search("/".join(parts[2:])) or (lane == "web" and "api" in parts[2:-1]):
        raise ValueError("Sensitive component requires separate review")
    suffix = "." + parts[-1].rsplit(".", 1)[-1]
    if lane == "api" and path.startswith("apps/api/"):
        if (path == "apps/api/app/page_ranges.py" or
                path.startswith("apps/api/app/services/") and suffix == ".py"):
            return "runtime"
        if path.startswith("apps/api/tests/") and parts[-1].startswith("test_") and suffix == ".py":
            return "test"
    elif lane == "web" and path.startswith("apps/web/"):
        if path.startswith(("apps/web/app/", "apps/web/components/", "apps/web/lib/")) and suffix in CODE:
            return "runtime"
        if path.startswith(("apps/web/app/", "apps/web/fonts/", "apps/web/public/")) and suffix in ASSETS:
            return "runtime"
        if path.startswith("apps/web/tests/e2e/") and path.endswith((".spec.ts", ".spec.tsx")):
            return "test"
    raise ValueError("Path outside reviewed PDF component")


def verify_component_git_trees(parent, source, entries, lane):
    """Walk exact Git trees, classifying each changed regular-file leaf."""
    if lane not in {"api", "web"} or not all(
            type(x) is str and OID.fullmatch(x) and x != "0"*40 for x in (parent, source)):
        raise ValueError("Invalid component identity")
    changed = {}
    def walk(a, b, prefix=""):
        if a == b:
            return
        left = entries(a) if a else {}
        right = entries(b) if b else {}
        for part in sorted(left.keys() | right.keys()):
            if not PART.fullmatch(part):
                if left.get(part) == right.get(part):
                    continue
                raise ValueError("Invalid changed component path")
            old, new = left.get(part), right.get(part)
            if old == new:
                continue
            path = prefix + part
            if all(v is None or v[0] == ("040000", "tree") for v in (old, new)):
                if not (path == "apps" or path == "apps/" + lane or path.startswith("apps/" + lane + "/")):
                    raise ValueError("Unrelated changed tree")
                count = len(changed)
                walk(old[1] if old else None, new[1] if new else None, path + "/")
                if count == len(changed):
                    raise ValueError("Changed empty tree")
                continue
            if not all(v is None or v[0] == ("100644", "blob") and
                       type(v[1]) is str and OID.fullmatch(v[1]) and v[1] != "0"*40
                       for v in (old, new)):
                raise ValueError("Unexpected Git mode/type")
            if len(changed) >= 200:
                raise ValueError("PDF scope delta exceeds bound")
            changed[path] = category(path, lane)
    walk(parent, source)
    if "runtime" not in changed.values():
        raise ValueError("No ordinary component runtime delta")
    return frozenset(changed)

def local_entries(git, oid):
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


def component_lineage_edge(parent, source, entries, lane, *, latest):
    """The most recent edge must be an ordinary target-lane change.

    Earlier other-lane edges must independently pass that lane's exact-tree
    gate, which excludes any target-lane changes. Mixed edges remain refused.
    """
    try:
        return verify_component_git_trees(parent, source, entries, lane)
    except ValueError:
        if latest:
            raise
        other = "web" if lane == "api" else "api"
        return verify_component_git_trees(parent, source, entries, other)
