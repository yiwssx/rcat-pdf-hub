"""Pure recurring PDF API scope gate; not enrolled or invoked by native Control."""
import re

PRODUCT_TESTS = {
    "apps/api/app/page_ranges.py": frozenset({
        "apps/api/tests/test_t90_1_page_selection.py",
        "apps/api/tests/test_t90_4_m14_m15_page_selection.py",
    }),
    "apps/api/app/services/pdf_page_geometry.py": frozenset({
        "apps/api/tests/test_t90_4_m14_m15_page_selection.py",
    }),
    "apps/api/app/services/pdf_page_selection.py": frozenset({
        "apps/api/tests/test_t90_1_page_selection.py",
        "apps/api/tests/test_t90_4_m14_m15_page_selection.py",
    }),
    "apps/api/app/services/pdf_grayscale.py": frozenset({
        "apps/api/tests/test_t90_1_m30_grayscale_pdf.py",
    }),
}
OID = re.compile(r"[a-f0-9]{40}")
# First genuine candidate: PDF-Hub #429 on the independently accepted #442
# product tree. Do not treat the multipurpose pdf_tools module as a general
# processing allowlist entry. The caller still proves current main, reviewed
# merge, predecessor and signed publication separately.
NUMBERING_DELTA = {
    "apps/api/app/services/pdf_tools.py": (
        "6c3be2ed40366539f933405c2515723a7a0100cc", "69916f7c20470d91748d8edd66496cb11ae48feb"),
    "apps/api/tests/test_pdf_tools.py": (
        "e0a3267399beca938c0d0b51ee4e3ab392de14f5", "f410102d96df07a59e0f762d11f82334e855e706"),
}
ELIGIBLE_PATHS = frozenset(PRODUCT_TESTS) | frozenset(NUMBERING_DELTA) | frozenset().union(*PRODUCT_TESTS.values())


def verify_processing_git_trees(parent_tree, source_tree, entries):
    """Compare changed branches using the existing verified Git tree reader.

    The reader verifies each requested tree and returns direct path entries
    as ``(mode, type), object_id``. Equal subtrees are already fully bound by
    their immutable tree identities; reject unrelated changed branches before
    recursing. No caller-supplied changed-file list is trusted.
    """
    if not all(type(x) is str and OID.fullmatch(x) and x != "0"*40 for x in (parent_tree,source_tree)):
        raise ValueError("Invalid API tree identity")
    before, after = {}, {}

    def compare(left, right, prefix=""):
        if left == right:
            return
        a,b=entries(left),entries(right)
        if a.keys() != b.keys():
            raise ValueError("API release adds or removes a path")
        for part, old in a.items():
            new=b[part]
            if old==new:
                continue
            path=prefix+part
            if old[0]==new[0]==("040000","tree") and any(p.startswith(path+"/") for p in ELIGIBLE_PATHS):
                compare(old[1],new[1],path+"/")
            elif path in ELIGIBLE_PATHS:
                before[path]=(*old[0],old[1]); after[path]=(*new[0],new[1])
            else:
                raise ValueError("API release changes an unrelated path")

    compare(parent_tree,source_tree)
    return verify_processing_tree_delta(before,after)


def verify_processing_tree_delta(before, after):
    """Require complete trees measured independently at exact parent/source OIDs.

    Each map has canonical path -> (mode, type, blob OID), including non-blob
    entries. JSON compare path reports alone do not establish modes/types.
    """
    if type(before) is not dict or type(after) is not dict:
        raise ValueError("Complete API parent/source trees required")
    changed = {name for name in before.keys() | after.keys() if before.get(name)!=after.get(name)}
    if changed == NUMBERING_DELTA.keys() and all(
            before.get(name) == ("100644", "blob", pair[0])
            and after.get(name) == ("100644", "blob", pair[1])
            for name,pair in NUMBERING_DELTA.items()):
        return frozenset(changed)
    product = changed & PRODUCT_TESTS.keys()
    if (not product or not changed <= product | set().union(*(PRODUCT_TESTS[n] for n in product))
            or any(not all(type(v) is tuple and len(v)==3 and v[:2]==("100644","blob")
                           and type(v[2]) is str and OID.fullmatch(v[2]) and v[2]!="0"*40
                           for v in (before.get(n),after.get(n))) for n in changed)):
        raise ValueError("Recurring PDF API delta outside reviewed processing modules")
    return frozenset(changed)
