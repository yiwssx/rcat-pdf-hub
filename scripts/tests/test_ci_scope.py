"""Fast routing regressions for Lean CI, no Docker or network required."""
from __future__ import annotations

import importlib.util
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("ci_scope", ROOT / "scripts/ci-scope.py")
assert spec and spec.loader
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


class ScopeTests(unittest.TestCase):
    def test_docs_are_not_full_stack(self):
        self.assertEqual(mod.classify(["README.md", "docs/guide.md"]), {
            "backend": False, "frontend": False, "ops": False, "gotenberg": False,
            "database": False, "t90_stack": False, "web_regression": False, "m05_model": False
        })

    def test_backend_only(self):
        r = mod.classify(["apps/api/app/main.py"])
        self.assertTrue(r["backend"])
        self.assertFalse(r["frontend"])
        self.assertFalse(r["ops"])

    def test_frontend_only(self):
        r = mod.classify(["apps/web/app/page.tsx"])
        self.assertTrue(r["frontend"])
        self.assertFalse(r["backend"])
        self.assertFalse(r["ops"])

    def test_operations_and_DR(self):
        r = mod.classify(["scripts/dr-drill.sh", "docker-compose.drill.yml"])
        self.assertTrue(r["ops"])
        self.assertFalse(r["backend"])
        self.assertFalse(r["frontend"])

    def test_web_publication_proof_runs_lean_web_smoke_without_full_stack(self):
        for path in ("scripts/pdfhub-web-exact-projection.py", "scripts/pdfhub-web-publisher-guard.py"):
            with self.subTest(path=path):
                selected = mod.classify([path])
                self.assertEqual({lane for lane, run in selected.items() if run}, {"frontend", "ops"})

    def test_api_publication_repair_runs_backend_and_ops(self):
        selected = mod.classify(["scripts/pdfhub-api-publisher-guard.py"])
        self.assertEqual({lane for lane, run in selected.items() if run}, {"backend", "ops"})

    def test_converter_change_requires_gotenberg(self):
        r = mod.classify(["ops/gotenberg/Dockerfile"])
        self.assertTrue(r["gotenberg"])
        self.assertTrue(r["ops"])

    def test_converter_harness_changes_require_pinned_image(self):
        for path in ("scripts/test-t90-2-thai-gotenberg.sh",
                     "scripts/test-t90-2-publisher-gotenberg.sh"):
            with self.subTest(path=path):
                scope = mod.classify([path])
                self.assertTrue(scope["gotenberg"])
                self.assertTrue(scope["ops"])
                self.assertFalse(scope["database"])
                self.assertFalse(scope["t90_stack"])

    def test_unknown_fails_closed(self):
        r = mod.classify(["new-component/custom.ext"])
        self.assertTrue(r["backend"])
        self.assertTrue(r["frontend"])
        self.assertTrue(r["ops"])

    def test_database_migration_only_triggers_postgres(self):
        r = mod.classify(["apps/api/alembic/versions/0007_new.py"])
        self.assertTrue(r["backend"])
        self.assertTrue(r["database"])
        self.assertFalse(r["t90_stack"])
        self.assertFalse(r["frontend"])

    def test_queue_and_storage_trigger_real_stack(self):
        for file in ("apps/api/app/worker_tasks.py", "apps/api/app/storage.py"):
            with self.subTest(path=file):
                r = mod.classify([file])
                self.assertTrue(r["backend"])
                self.assertTrue(r["t90_stack"])
                self.assertFalse(r["database"])

    def test_python_dependencies_trigger_both_real_integrations(self):
        for file in ("apps/api/requirements.lock", "apps/api/Dockerfile"):
            with self.subTest(path=file):
                r = mod.classify([file])
                self.assertTrue(r["backend"])
                self.assertTrue(r["database"])
                self.assertTrue(r["t90_stack"])
                self.assertFalse(r["frontend"])

    def test_integration_harness_change_exercises_real_services(self):
        r = mod.classify(["scripts/ci-risk-integration.sh"])
        self.assertTrue(r["ops"])
        self.assertTrue(r["backend"])
        self.assertTrue(r["database"])
        self.assertTrue(r["t90_stack"])
        self.assertFalse(r["frontend"])

    def test_web_auth_and_components_trigger_regression(self):
        for file in ("apps/web/app/web-auth/session/route.ts", "apps/web/components/Toolbar.tsx"):
            with self.subTest(path=file):
                r = mod.classify([file])
                self.assertTrue(r["frontend"])
                self.assertTrue(r["web_regression"])
                self.assertFalse(r["backend"])

    def test_web_dependency_only_uses_smoke(self):
        r = mod.classify(["apps/web/package-lock.json"])
        self.assertTrue(r["frontend"])
        self.assertFalse(r["web_regression"])

    def test_m05_only_runs_on_model_proof_script(self):
        selected = mod.classify(["ops/translation/verify-real-model-mac.sh"])
        self.assertTrue(selected["m05_model"])
        self.assertTrue(selected["ops"])
        self.assertFalse(selected["gotenberg"])
        self.assertFalse(mod.classify(["ops/translation/README.md"])["m05_model"])
        self.assertFalse(mod.classify(["scripts/ci-risk-integration.sh"])["m05_model"])

    def test_force_all(self):
        self.assertTrue(all(mod.classify([], force_all=True).values()))

    def test_mixed(self):
        r = mod.classify(["apps/api/app/main.py", "apps/web/app/page.tsx", "README.md"])
        self.assertTrue(r["backend"])
        self.assertTrue(r["frontend"])
        self.assertFalse(r["ops"])


if __name__ == "__main__":
    unittest.main()
