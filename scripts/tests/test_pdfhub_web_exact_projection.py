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
