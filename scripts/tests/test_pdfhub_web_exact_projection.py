import importlib.util
from pathlib import Path
import subprocess
import unittest

FILE = Path(__file__).resolve().parents[1] / "pdfhub-web-exact-projection.py"
SPEC = importlib.util.spec_from_file_location("exact_projection", FILE)
m = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(m)
CANDIDATE, BRIDGE = "1" * 40, "2" * 40


class ContractTests(unittest.TestCase):
    def fixture(self, overrides=None):
        rows = {
            ("merge-base", "--is-ancestor", m.BASELINE, m.REVIEW_BASE): b"",
            ("rev-list", "--count", m.BASELINE + ".." + m.REVIEW_BASE): b"40\n",
            ("rev-list", "--parents", "-n", "1", m.REVIEW_SOURCE):
                f"{m.REVIEW_SOURCE} {m.REVIEW_BASE}\n".encode(),
            ("rev-list", "--parents", "-n", "1", CANDIDATE):
                f"{CANDIDATE} {BRIDGE}\n".encode(),
            ("merge-base", "--is-ancestor", m.REVIEW_BASE, BRIDGE): b"",
            ("diff", "--no-renames", "--name-status", "-z", m.REVIEW_BASE, m.REVIEW_SOURCE, "--"): m.DIFF,
            ("diff", "--no-renames", "--name-status", "-z", m.REVIEW_BASE, BRIDGE, "--"):
                b"M\0scripts/pdfhub-web-publisher-guard.py\0",
            ("diff", "--no-renames", "--name-status", "-z", BRIDGE, CANDIDATE, "--"): m.DIFF,
        }
        rows.update({("rev-parse", "--verify", name + ":apps/web"): (tree+"\n").encode()
                     for name, tree in ((m.BASELINE, m.BASELINE_WEB), (m.REVIEW_BASE, m.REVIEW_BASE_WEB),
                                        (m.REVIEW_SOURCE, m.REVIEW_SOURCE_WEB), (BRIDGE, m.REVIEW_BASE_WEB),
                                        (CANDIDATE, m.REVIEW_SOURCE_WEB))})
        rows.update(overrides or {})
        def call(*args):
            value = rows[args]
            if isinstance(value, Exception):
                raise value
            return value
        return call

    def check(self, fixture=None, **kwargs):
        return m.check(CANDIDATE, BRIDGE, read_git=fixture or self.fixture(),
                       **({"expected_source": CANDIDATE, "expected_bridge": BRIDGE} | kwargs))

    def test_projected_web_only(self):
        self.assertEqual(self.check(), m.REVIEW_SOURCE_WEB)

    def test_wrong_external_pin(self):
        with self.assertRaisesRegex(ValueError, "external"):
            self.check(expected_source=m.REVIEW_SOURCE)

    def test_wrong_installed_web_tree(self):
        with self.assertRaisesRegex(ValueError, "historical projection"):
            self.check(self.fixture({("rev-parse", "--verify", m.BASELINE+":apps/web"): b"0"*40}))

    def test_historical_ancestry_unproven(self):
        with self.assertRaises(subprocess.CalledProcessError):
            self.check(self.fixture({("merge-base", "--is-ancestor", m.BASELINE, m.REVIEW_BASE):
                                     subprocess.CalledProcessError(1, ["git"])}))

    def test_intermediate_api_delta_refused(self):
        with self.assertRaisesRegex(ValueError, "intermediate"):
            self.check(self.fixture({("diff", "--no-renames", "--name-status", "-z", m.REVIEW_BASE, BRIDGE, "--"):
                                     b"M\0apps/api/app/services/pdf_tools.py\0"}))

    def test_candidate_mixed_delta_refused_even_with_correct_web_tree(self):
        with self.assertRaisesRegex(ValueError, "exactly"):
            self.check(self.fixture({("diff", "--no-renames", "--name-status", "-z", BRIDGE, CANDIDATE, "--"):
                                     m.DIFF + b"M\0apps/api/app/services/pdf_tools.py\0"}))

    def test_wrong_web_tree_refused_even_with_exact_path_list(self):
        with self.assertRaisesRegex(ValueError, "exactly"):
            self.check(self.fixture({("rev-parse", "--verify", CANDIDATE+":apps/web"): b"0"*40}))

    def test_merge_commit_is_not_expected_direct_child(self):
        with self.assertRaisesRegex(ValueError, "single direct child"):
            self.check(self.fixture({("rev-list", "--parents", "-n", "1", CANDIDATE):
                                     f"{CANDIDATE} {BRIDGE} {m.REVIEW_BASE}\n".encode()}))


class MissingReviewHistoryTests(unittest.TestCase):
    def test_fixed_object_already_present_does_not_fetch(self):
        def read(*args):
            self.assertEqual(args, ("cat-file", "-t", m.REVIEW_SOURCE))
            return b"commit\n"
        def fail():
            self.fail("unexpected fetch")
        m.ensure_review_history(read, fail)

    def test_deleted_branch_recovers_only_fixed_object(self):
        present = False
        def read(*args):
            self.assertEqual(args, ("cat-file", "-t", m.REVIEW_SOURCE))
            if not present:
                raise subprocess.CalledProcessError(128, args)
            return b"commit\n"
        def fetch():
            nonlocal present
            present = True
        m.ensure_review_history(read, fetch)
        self.assertTrue(present)

    def test_still_missing_after_fetch_refuses(self):
        def read(*args):
            raise subprocess.CalledProcessError(128, args)
        with self.assertRaises(subprocess.CalledProcessError):
            m.ensure_review_history(read, lambda: None)

    def test_wrong_object_type_refuses_without_fetch(self):
        with self.assertRaises(ValueError):
            m.ensure_review_history(lambda *args: b"tag\n", lambda: self.fail("unexpected fetch"))



class RecoveryTests(unittest.TestCase):
    def test_recovery_is_tooling_only_and_does_not_change_reviewed_web(self):
        from unittest.mock import patch
        recovery = m.RECOVERY_BASE
        old_bridge = m.RECOVERY_ORIGINAL_BRIDGE
        changed = b"".join(b"M\0"+file+b"\0" for file in sorted(m.RECOVERY_TOOLING))
        rows = {
            ("rev-list", "--parents", "-n", "1", CANDIDATE):
                f"{CANDIDATE} {recovery}\n".encode(),
            ("diff", "--no-renames", "--name-status", "-z", recovery, CANDIDATE, "--"): changed,
            ("rev-parse", "--verify", recovery+":apps/web"): m.REVIEW_SOURCE_WEB.encode(),
            ("rev-parse", "--verify", CANDIDATE+":apps/web"): m.REVIEW_SOURCE_WEB.encode(),
        }
        original = m.check
        def route(candidate, bridge, **kwargs):
            if (candidate, bridge) == (recovery, old_bridge):
                self.assertEqual(kwargs["expected_source"], recovery)
                self.assertEqual(kwargs["expected_bridge"], old_bridge)
                return m.REVIEW_SOURCE_WEB
            return original(candidate, bridge, **kwargs)
        def run(fixture):
            with patch.object(m, "check", side_effect=route) as call:
                result = original(CANDIDATE, recovery, expected_source=CANDIDATE,
                                  expected_bridge=recovery, read_git=lambda *args: fixture[args])
                call.assert_called_once()
                return result
        self.assertEqual(run(rows), m.REVIEW_SOURCE_WEB)
        for key, value in (
            (("diff", "--no-renames", "--name-status", "-z", recovery, CANDIDATE, "--"),
             changed+b"M\0apps/web/app/globals.css\0"),
            (("rev-parse", "--verify", CANDIDATE+":apps/web"), b"0"*40),
            (("rev-list", "--parents", "-n", "1", CANDIDATE), b"3"*40),
        ):
            with self.subTest(key=key), self.assertRaises(ValueError):
                run({**rows,key:value})


class TransitionTests(unittest.TestCase):
    def test_separately_reviewed_dependency_prefix(self):
        # Real immutable Git evidence, no synthetic commit, release or network.
        original = "66a21e0ba14f2b008a6e9dfd37f94b9ff5347df1"
        dependency = "026e44babb6cf0d0daf2c5ecc8d49589f46cc7cd"
        tooling = (b"M\0scripts/pdfhub-web-exact-projection.py\0"
                   b"M\0scripts/pdfhub-web-publisher-guard.py\0"
                   b"M\0scripts/tests/test_pdfhub_web_exact_projection.py\0")
        def verify(*, extra=b"", drift=None, publisher=False, pin=None, correction=False):
            base = m.TOOLING_438 if correction else dependency
            changed = tooling
            if correction:
                changed = (b"M\0scripts/pdfhub-stage-oci.py\0M\0scripts/pdfhub-stage-runtime.py\0"
                           + tooling.replace(b"M\0scripts/tests/", b"M\0scripts/tests/test_pdfhub_stage_oci.py\0"
                                             b"M\0scripts/tests/test_pdfhub_stage_runtime.py\0M\0scripts/tests/"))
            history_edges = (base+" "+dependency+"\n" if correction else "") + BRIDGE+" "+base
            def read(*args):
                if args[0] == "rev-list" and args[-1] == BRIDGE:
                    return (BRIDGE+" "+base).encode()
                if args[0] == "diff" and args[-2] == BRIDGE:
                    return changed + extra
                if args[0] == "rev-parse" and args[-1] == BRIDGE+":apps/web":
                    return m.git("rev-parse", dependency+":apps/web")
                value = m.git(*args)
                if args[0] == drift:
                    return value.replace(b"6802a0d", b"a"*7) if drift == "diff" else b"0"*40
                return value
            guard_spec = importlib.util.spec_from_file_location(
                "guard", FILE.with_name("pdfhub-web-publisher-guard.py"))
            guard = importlib.util.module_from_spec(guard_spec)
            guard_spec.loader.exec_module(guard)
            from datetime import datetime, timezone
            from unittest.mock import patch
            tree = "a"*40
            path = "apps/web/app/globals.css"
            edges = {
                ("rev-list", "--reverse", "--parents", dependency+".."+BRIDGE): history_edges,
                ("rev-list", "--parents", "-n", "1", CANDIDATE): CANDIDATE+" "+BRIDGE,
                ("rev-parse", "HEAD"): CANDIDATE,
                ("rev-parse", BRIDGE+"^{tree}"): tree,
                ("rev-parse", "--verify", CANDIDATE+":apps/web"): "9"*40,
                ("diff", "--no-renames", "--name-status", "-z", BRIDGE, CANDIDATE, "--"):
                    "M\0"+path+"\0",
            }
            for sha, radius in ((BRIDGE, 16), (CANDIDATE, 18)):
                edges["ls-tree", sha, "--", path] = "100644 blob "+"b"*40+"\t"+path+"\n"
                edges["show", sha+":"+path] = f"  --radius-lg: {radius}px;\n"
            def git(*args):
                return edges[args].encode() if args in edges else read(*args)
            if publisher:
                env = dict(PILOT_BASE="reviewed-main:"+BRIDGE, GITHUB_SHA=CANDIDATE,
                           PILOT_ISSUED_AT="2026-12-15T00:00:00Z", PILOT_EXPIRES_AT="2026-12-16T00:00:00Z",
                           GITHUB_EVENT_NAME="push", GITHUB_REF="refs/heads/main", GITHUB_ACTOR_ID="48784420",
                           GITHUB_ACTOR="yiwssx", GITHUB_TRIGGERING_ACTOR="yiwssx", GITHUB_RUN_ATTEMPT="1")
                event = dict(before=BRIDGE, after=CANDIDATE, ref="refs/heads/main", forced=False,
                             deleted=False, repository={"id":1343419944}, sender={"id":48784420})
                with patch.object(guard, "reviewed_main") as review:
                    mode = guard.validate(env, event, git, datetime(2026,12,15,tzinfo=timezone.utc))
                    review.assert_called_once()
                    return mode
            # The separate retained history tests cover objects from the historical PR ref.
            check = m.check
            with patch.object(m, "check", return_value=m.DEPENDENCY_WEB) as history:
                result = check(CANDIDATE, BRIDGE, expected_source=CANDIDATE, expected_bridge=BRIDGE,
                               read_git=git, transition_tree=pin or tree)
                self.assertEqual(history.call_args.args, (m.RETAINED, m.API_RECOVERY_BASE))
                return result
        for publisher in (False, True):
            self.assertEqual(verify(correction=True, publisher=publisher), "legacy-radius" if publisher else "9"*40)
            with self.assertRaises(ValueError):
                verify(correction=True, publisher=publisher, extra=b"M\0scripts/other.py\0")
        self.assertEqual(verify(), "9"*40)
        self.assertEqual(verify(publisher=True), "legacy-radius")
        with self.assertRaises(ValueError):
            verify(pin="7"*40)
        for bad in (dict(extra=b"M\0apps/web/app/globals.css\0"),
                    dict(drift="diff"), dict(drift="rev-parse"), dict(drift="rev-list")):
            for publication in (True, False):
                with self.subTest(bad=bad, publication=publication), self.assertRaises(ValueError):
                    verify(**bad, publisher=publication)
        for bad in (original, dependency):
            with self.assertRaises(ValueError):
                m.dependency_prefix(bad, m.git)

    def test_transition_requires_exact_tooling_tree_and_regular_radius_child(self):
        from unittest.mock import patch
        retained = "f50f70c041549ef54541b41375cf3e5408ad3f4c"
        tree = "4"*40
        def verify(pin=tree, before=retained, change=b"  --radius-lg: 18px;\n"):
            def read(*args):
                if args[0] == "rev-list":
                    return (args[-1]+" "+(before if args[-1]==BRIDGE else BRIDGE)).encode()
                if args[0] == "rev-parse":
                    return (tree if args[-1].endswith("^{tree}") else m.DEPENDENCY_WEB).encode()
                if args[0] == "diff":
                    return b"M\0apps/web/app/globals.css\0"
                if args[0] == "ls-tree":
                    return b"100644 blob "+b"a"*40+b"\tapps/web/app/globals.css\n"
                if args[0] == "show":
                    return change if args[1].startswith(CANDIDATE) else b"  --radius-lg: 16px;\n"
                raise AssertionError(args)
            original = m.check
            with patch.object(m, "check", return_value=m.DEPENDENCY_WEB) as history:
                original(CANDIDATE, BRIDGE, expected_source=CANDIDATE, expected_bridge=BRIDGE,
                         read_git=read, transition_tree=pin)
                self.assertEqual(history.call_args.args, (retained, m.API_RECOVERY_BASE))
        verify()
        for bad in (dict(pin="5"*40), dict(change=b"x"*65537), dict(before="6"*40), dict(change=b"  --radius-lg: 30px;\n")):
            with self.assertRaises(ValueError):
                verify(**bad)


    def test_exact_dependency_publication_requires_approved_tree_and_unchanged_web(self):
        from unittest.mock import patch
        base, source, tree = m.DEPENDENCY_PUBLICATION_BASE, "a" * 40, "b" * 40
        paths = sorted(m.DEPENDENCY_PUBLICATION_TOOLING)
        prefix = b"".join(b"M\0" + p + b"\0" for p in paths)
        fixture = {
            ("rev-list", "--parents", "-n", "1", source): f"{source} {base}\n".encode(),
            ("rev-parse", base + "^{tree}"): m.DEPENDENCY_PUBLICATION_BASE_TREE.encode(),
            ("rev-parse", source + "^{tree}"): tree.encode(),
            ("rev-parse", "--verify", source + ":apps/web"): m.WEB_437.encode(),
            ("diff", "--no-renames", "--name-status", "-z", base, source, "--"): prefix,
        }
        with patch.object(m, "dependency_prefix", return_value=m.WEB_437):
            self.assertEqual(m.check_dependency_publication(source, base, tree, lambda *a: fixture[a]), m.WEB_437)
            for key, bad in (
                (("rev-list", "--parents", "-n", "1", source), f"{source} {base} {tree}".encode()),
                (("rev-parse", source + "^{tree}"), b"c"*40),
                (("rev-parse", "--verify", source + ":apps/web"), b"c"*40),
                (("diff", "--no-renames", "--name-status", "-z", base, source, "--"), prefix + b"M\0apps/api/app.py\0"),
            ):
                with self.subTest(key=key), self.assertRaises(ValueError):
                    m.check_dependency_publication(source, base, tree,
                        lambda *a: bad if a == key else fixture[a])


if __name__ == "__main__":
    unittest.main()
