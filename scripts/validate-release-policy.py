#!/usr/bin/env python3
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CURRENT_RELEASE = "0.6.0"
# Reviewed security floor for October 2026 upstream RCE fixes. Keep the 16.4.x
# minor bounded until a separate security/compatibility review of 16.5.x.
NEXT_SECURITY_MIN = (16, 4, 1)
NEXT_SECURITY_MAX_EXCLUSIVE = (16, 5, 0)
# Reviewed Pillow 13 major line; requires Python >=3.11 and full OCR/PDF tests.
PILLOW_MIN = (13, 0, 0)
PILLOW_MAX_EXCLUSIVE = (14, 0, 0)


def read(path: str) -> str:
    return (ROOT / path).read_text(encoding="utf-8")


def pinned_requirement_version(requirements: str, package: str) -> tuple[int, int, int]:
    match = re.search(
        rf"^{re.escape(package)}==(\d+)\.(\d+)\.(\d+)\s*$",
        requirements,
        flags=re.M,
    )
    assert match, f"{package} must be pinned exactly as x.y.z"
    return tuple(int(part) for part in match.groups())


def semver_version(value: str, label: str) -> tuple[int, int, int]:
    match = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)", value)
    assert match, f"{label} must be exact x.y.z: {value}"
    return tuple(int(part) for part in match.groups())


# Zero-cost CI policy: all GitHub-hosted workflows must be explicitly reviewed.
# Dependabot automation is tightly scoped; normal PR validation remains read-only
# apart from CodeQL security-event publishing.
workflow_dir = ROOT / ".github" / "workflows"
workflow_files: list[str] = []
if workflow_dir.exists():
    workflow_files = sorted(
        p.relative_to(ROOT).as_posix()
        for p in workflow_dir.rglob("*")
        if p.suffix in {".yml", ".yaml"}
    )
assert workflow_files == [
    ".github/workflows/codeql.yml",
    ".github/workflows/dependabot-patch-automerge.yml",
    ".github/workflows/dependabot-python-security.yml",
    ".github/workflows/dependency-review.yml",
    ".github/workflows/isolated-dr.yml",
    ".github/workflows/lean-ci.yml",
    ".github/workflows/manual-signed-source-inputs.yml",
    ".github/workflows/t90-2-native-sandbox.yml",
], f"Only explicitly reviewed workflows are allowed: {workflow_files}"

# Explicitly reviewed source-only release. No OCI push, Docker build, Host
# execution or licensed institutional font distribution is authorized.
pdf_signer = read(".github/workflows/manual-signed-source-inputs.yml")
for marker in (
    "workflow_dispatch:", "github.ref == 'refs/heads/main'",
    "github.actor == 'yiwssx'", "persist-credentials: false",
    "id-token: write", "attestations: write", "artifact-metadata: write",
    "scripts/pdfhub-hda06-source-receipt.py --check",
    "scripts/pdfhub-hda06-source-receipt.py --write",
    "actions/attest@v4", "actions/upload-artifact@v4",
    "retention-days: 14",
):
    assert marker in pdf_signer, f"PDF Hub source signer lost guard: {marker}"
for forbidden in ("packages: write", "contents: write", "docker build",
                  "docker push", "docker login", "secrets.", "pull_request_target:"):
    assert forbidden not in pdf_signer, f"Unapproved signer capability: {forbidden}"
# Proposed bounded source-only push publication, default disabled. The
# separate private build/activation authorities are NOT changed.
assert not re.search(r"(?m)^  (?:pull_request|pull_request_target|schedule):", pdf_signer)
for marker in (
    "branches: [main]", "      - 'apps/web/app/**'",
    "      - 'apps/web/components/**'", "      - 'apps/web/lib/**'",
    "startsWith(vars.RCAT_PDFHUB_WEB_PILOT_BASE, 'reviewed-main:')",
    "startsWith(vars.RCAT_PDFHUB_WEB_PILOT_BASE, 'reviewed-product:')",
    "github.sha == vars.RCAT_PDFHUB_WEB_PILOT_EXACT_SOURCE",
    "PILOT_EXACT_SOURCE: ${{ vars.RCAT_PDFHUB_WEB_PILOT_EXACT_SOURCE }}",
    "github.event.before == vars.RCAT_PDFHUB_WEB_PILOT_BASE",
    "vars.RCAT_PDFHUB_WEB_PILOT_ENABLED == 'true'",
    "github.run_attempt == '1'", "github.actor_id == '48784420'",
    "github.triggering_actor == 'yiwssx'", "github.event.forced == false",
    "github.event.deleted == false", "scripts/pdfhub-web-publisher-guard.py",
):
    assert marker in pdf_signer, f"Bounded source publisher missing guard: {marker}"

check_receipt = subprocess.run(
    [sys.executable, "scripts/pdfhub-hda06-source-receipt.py", "--check"],
    cwd=ROOT, capture_output=True, text=True, timeout=30, check=False,
)
assert check_receipt.returncode == 0, (
    "Signed PDF Hub source receipt source-guard failed: " + check_receipt.stderr
)

# HDA-06 staging image candidates are private to a separate explicitly
# provisioned BuildKit endpoint; never push/load or change Production Compose.
stage_builder = read("scripts/pdfhub-stage-signed-candidate.sh")
for marker in (
    "APP_SHA=645de50a9205f5b54455ea78d8fef26e97640e9c",
    "PDFHUB_STAGE_DOCKER_CONTEXT", "PDFHUB_STAGE_BUILDER",
    "PDFHUB_STAGE_APPROVAL", "APPROVED_PRIVATE_STAGE_BUILD_ONLY",
    "docker context inspect default", "buildx inspect",
    "docker-container", "type=oci,dest=", "--provenance=mode=max",
    "git archive", "verify-office-font-bundle.py",
    "openssl dgst -sha256 -sign", "pdfhub-stage-oci.py verify",
):
    assert marker in stage_builder, f"PDF Hub staging provenance guard missing: {marker}"
for prohibited in ("docker compose ", "docker push ", "docker image load",
                   "--push", "--load", "up -d", "docker tag ",
                   "packages: write", "sudo "):
    assert prohibited not in stage_builder, f"Stage release script has forbidden Production capability: {prohibited}"
stage_verify = read("scripts/pdfhub-stage-oci.py")
for marker in (
    "SLSA_TYPE", "image_manifest_digest", "operator_public_key_sha256",
    "registry_published", "production_deployed",
    "openssl", "SHA-256 mismatch", "source revision label mismatch",
):
    assert marker in stage_verify, f"Private staging verifier missing: {marker}"
assert "test_pdfhub_stage_oci.py" in read(".github/workflows/lean-ci.yml")

# Deliberate opt-in: isolated DR is never an ordinary PR, push, release
# bypass or publicly hosted job. It may not run before a private rootless
# runner has been provisioned, and must not publish raw backup/log data.
dr_workflow = read(".github/workflows/isolated-dr.yml")
for required in (
    "schedule:", "workflow_dispatch:", "vars.RCAT_DR_RUNNER_READY",
    "github.ref == 'refs/heads/main'",
    "runs-on: [self-hosted, linux, x64, rcat-dr-isolated]",
    "contents: read", "checks: read", "persist-credentials: false",
    "scripts/ci-dr-runner.sh", "actions/upload-artifact@v6",
    "if-no-files-found: warn",
):
    assert required in dr_workflow, f"DR runner workflow missing isolation guard: {required}"
assert not re.search(r"(?m)^  (?:pull_request|pull_request_target|push):", dr_workflow), (
    "Private DR must never run on public PRs or pushes"
)
for forbidden in ("contents: write", "issues: write", "deployments: write"):
    assert forbidden not in dr_workflow, f"DR runner cannot use {forbidden}"
dr_policy = read("scripts/dr-runner-policy.py")
for required in (
    "/mnt/rcat-dr-backups", "/etc/rcat-pdf-hub/dr-isolated-runner.enabled",
    "os.ST_RDONLY", "RUNNER_ENVIRONMENT", "self-hosted", "rootless",
    "sha256", "private_logs_uploaded", "restored_production",
):
    assert required in dr_policy, f"Private DR policy missing {required}"
dr_gate = read("scripts/ci-dr-runner.sh")
for required in (
    "scripts/dr-runner-policy.py select", "scripts/dr-drill.sh",
    "scripts/dr-runner-policy.py report", "DOCKER_HOST",
    "env -i", "timeout 75m", "GITHUB_TOKEN",
):
    assert required in dr_gate, f"Private DR execution missing {required}"
assert "test_dr_runner_policy.py" in read(".github/workflows/lean-ci.yml")
# The guarded host cutover is a deliberate operator action, never a PR step.
cutover = read("scripts/production-cutover.sh")
for expected in (
    "RCAT_DEPLOY_CONFIRM", "RCAT_DEPLOY_SHA", "DR_RUN_ID",
    "scripts/verify-release-dr-evidence.py",
    "scripts/release1-host-preflight.py",
    "scripts/verify-backup.sh", "scripts/verify-ci-evidence.sh",
    "make validate-supply-chain-source", "make validate-supply-chain-images",
    "curl -fsS",
    'dc --profile security up -d --no-deps clamav',
    'from app.malware import ping_clamav',
    'CLAMAV NOT READY',
):
    assert expected in cutover, f"Guarded production cutover missing required gate: {expected}"
for forbidden in ("docker compose down", "docker volume rm", "PDFHUB_RELEASE_SKIP_DR=true"):
    assert forbidden not in cutover, f"Unsafe production cutover bypass: {forbidden}"
assert "test_verify_release_dr_evidence.py" in read(".github/workflows/lean-ci.yml")
# Standard production deploy must have verified CI, live backup, RCAT
# security settings, exact-SHA authorization and readiness. Automated DR is
# optional and must retain its full proof path when explicitly requested.
# ClamAV must have definition-update egress and data network API access.
assert "networks: [data, egress]" in read("docker-compose.prod.yml")
assert "PDFHUB_RELEASE_REQUIRE_DR" in cutover
assert "standard mode" in cutover
assert "strict mode" in cutover
one_command_release = read("scripts/one-command-release.py")
for expected in (
    "scripts/verify-ci-evidence.sh", "scripts/release1-host-preflight.py",
    "scripts/backup.sh", "scripts/verify-backup.sh",
    "gh", "scripts/production-cutover.sh",
    "RCAT_DEPLOY_CONFIRM", "RCAT_DEPLOY_SHA",
):
    assert expected in one_command_release, f"One-command release missing gate: {expected}"
for forbidden in ("shell=True", "make validate-free", "PDFHUB_RELEASE_SKIP_DR",
                  "docker compose down", "docker volume rm"):
    assert forbidden not in one_command_release, (
        f"One-command release contains prohibited release shortcut: {forbidden}"
    )
assert "test_one_command_release.py" in read(".github/workflows/lean-ci.yml")
# RCAT's host-customized reverse proxy must not force unsafe Git resets or
# bypass tracked-file integrity. Preserve site bytes outside tracked sources.
site_migrator = read("scripts/migrate-site-caddy.py")
for gate in (
    "git", "index", "canonical", "os.replace", "PDFHUB_CADDYFILE_PATH",
    ".local-config", "only one unstaged", "site.read_bytes() != original",
):
    assert gate in site_migrator, f"Host-specific Caddy preservation gate missing: {gate}"
assert 'scripts/migrate-site-caddy.py' in one_command_release
assert "test_migrate_site_caddy.py" in read(".github/workflows/lean-ci.yml")
assert "${PDFHUB_CADDYFILE_PATH:-./ops/caddy/Caddyfile}" in read("docker-compose.yml")
assert "/.local-config/" in read(".gitignore")




native_sandbox_workflow = read(".github/workflows/t90-2-native-sandbox.yml")
for required in (
    "pull_request:", "permissions:", "contents: read",
    "docker build --build-arg PDFHUB_NATIVE_ONLY=1 -t pdfhub-t90-2-native-qa",
    "--cap-drop=ALL",
    "--security-opt=no-new-privileges",
    "--read-only",
    "python -m app.services.t90_2_native_docker_selftest",
):
    assert required in native_sandbox_workflow, (
        f"T90-2 Native Sandbox workflow missing security requirement: {required}"
    )
assert "pull_request_target:" not in native_sandbox_workflow
assert "--security-opt seccomp=unconfined" not in native_sandbox_workflow
assert "--security-opt apparmor=unconfined" not in native_sandbox_workflow
assert "--privileged" not in native_sandbox_workflow


codeql_workflow = read(".github/workflows/codeql.yml")
for required in ("pull_request:", "contents: read", "security-events: write", "github/codeql-action/init@v4", "github/codeql-action/analyze@v4"):
    assert required in codeql_workflow, f"CodeQL workflow missing guard: {required}"
assert "pull_request_target:" not in codeql_workflow

dependency_review_workflow = read(".github/workflows/dependency-review.yml")
for required in ("pull_request:", "contents: read", "actions/dependency-review-action@v4", "fail-on-severity: high"):
    assert required in dependency_review_workflow, f"Dependency Review workflow missing guard: {required}"
assert "contents: write" not in dependency_review_workflow
assert "pull_request_target:" not in dependency_review_workflow

lean_ci_workflow = read(".github/workflows/lean-ci.yml")
for required in (
    "pull_request:", "push:", "name: ci/required",
    'python-version: "3.12"', "scripts/ci-scope.py",
    "scripts/check-python-lock.py", "scripts/backend-coverage.py",
    "npm run typecheck", "npm run build", "pdf-hub.smoke.spec.ts",
    "make validate-compose",
):
    assert required in lean_ci_workflow, f"Lean CI missing required guard: {required}"
for forbidden in ("pull_request_target:", "contents: write", "pull-requests: write"):
    assert forbidden not in lean_ci_workflow, f"Lean CI must remain read-only: {forbidden}"
for required in (
    "ci-risk-integration.sh", "CI_INTEGRATION_DATABASE",
    "CI_INTEGRATION_T90_STACK", "web_regression",
    "pdf-hub.ui-regression.spec.ts",
):
    assert required in lean_ci_workflow, f"Lean CI missing risk-based gate: {required}"
risk_scope = read("scripts/ci-scope.py")
for required in ("DATABASE_PATHS", "T90_STACK_PATHS", "WEB_REGRESSION_PATHS", "t90_stack"):
    assert required in risk_scope, f"CI routing missing risk guard: {required}"
risk_script = read("scripts/ci-risk-integration.sh")
for required in (
    'GITHUB_ACTIONS:-', 'RUNNER_ENVIRONMENT:-', 'github-hosted',
    'postgres:18.6-bookworm', 'valkey/valkey:8.1.9-alpine3.24',
    'chrislusf/seaweedfs:4.44', '--network host',
    'tests/test_t90_postgres_migration_ci.py', 'tests/t90_stack_probe.py',
    'trap cleanup EXIT',
):
    assert required in risk_script, f"Isolated integration gate missing safety guard: {required}"

assert not (ROOT / ".github/workflows/core-api-ci.yml").exists()
assert not (ROOT / ".github/workflows/web-ci.yml").exists()

backend_coverage = read("scripts/backend-coverage.py")
assert 'pytest.main(["-q", "-p", "no:cacheprovider"])' in backend_coverage
assert "backend coverage gate: PASS" in backend_coverage
coverage_baseline = json.loads(read("quality/backend-coverage-baseline.json"))
assert float(coverage_baseline["minimum_percent"]) > 0
assert float(coverage_baseline["measured_percent"]) >= float(coverage_baseline["minimum_percent"])

dependency_workflow = read(".github/workflows/dependabot-patch-automerge.yml")
for required in (
    "pull_request:",
    "paths:\n      - 'apps/web/package.json'\n      - 'apps/web/package-lock.json'",
    "github.event.pull_request.user.login == 'dependabot[bot]'",
    'git show "${HEAD_SHA}:apps/web/package-lock.json" > apps/web/package-lock.json',
    "contents: read",
    "pull-requests: write",
    "checks: read",
    "Wait for required branch checks",
    "timeout 900s gh pr checks",
    "--required --watch --fail-fast --interval 15",
    "check-direct-dependency.py",
    "validate-direct-dependency.sh",
    "merge_method=squash",
):
    assert required in dependency_workflow, f"Dependabot npm workflow missing guard: {required}"
assert "pull_request_target:" not in dependency_workflow, "Dependabot npm workflow must not use pull_request_target"
assert "pull_request_review:" not in dependency_workflow, "Solo maintainer workflow must not depend on independent review events"
assert dependency_workflow.index("Wait for required branch checks") < dependency_workflow.index("Squash-merge unchanged validated patch"), "Required checks must finish before merge"

python_security_workflow = read(".github/workflows/dependabot-python-security.yml")
for required in (
    "pull_request:",
    "paths:\n      - 'apps/api/requirements.txt'\n      - 'apps/api/requirements.lock'",
    "github.event.pull_request.user.login == 'dependabot[bot]'",
    "contents: read",
    "check-python-security-dependency.py",
    "apps/api/requirements.lock",
    "lock-artifact:",
    "bash scripts/compile-python-lock.sh",
):
    assert required in python_security_workflow, f"Dependabot Python security workflow missing guard: {required}"
assert not any(
    "make validate-free" in line
    for line in python_security_workflow.splitlines()
    if not line.lstrip().startswith("#")
), "Python security workflow must reuse Lean CI instead of full repeat"
assert "  validate:" not in python_security_workflow, "Deprecated Dependabot full validation job must not return"
assert "pull_request_target:" not in python_security_workflow, "Python security workflow must not use pull_request_target"
assert "contents: write" not in python_security_workflow, "Python security workflow must stay read-only"
assert "pull-requests: write" not in python_security_workflow, "Python security workflow must not gain PR write permission"
assert "merge_method" not in python_security_workflow, "Python security workflow must never auto-merge"
# Generate a reviewable artifact for bot manifest-only changes without executing PR code,
# elevating the token, or treating artifact generation as permission to merge.
for required in ("lock-artifact:", "Check out exact trusted main base",
                 "persist-credentials: false",
                 "check-python-security-dependency.py",
                 "bash scripts/compile-python-lock.sh",
                 "python3 scripts/check-python-lock.py",
                 "actions/upload-artifact@v6",
                 "if-no-files-found: error"):
    assert required in python_security_workflow, f"Python lock artifact missing guard: {required}"
assert python_security_workflow.index("Validate immutable Dependabot head") < python_security_workflow.index("Resolve and hash-lock only verified requirements"), "Untrusted dependency state must be validated before lock compilation"
assert python_security_workflow.index("Resolve and hash-lock only verified requirements") < python_security_workflow.index("Upload review-only full hashed Python lockfile"), "Lock artifact must be resolved before upload"

# Version-update automation remains direct npm patch-only. Nonstandard/security PRs use canonical Lean CI plus targeted review.
dependabot = read(".github/dependabot.yml")
assert len(re.findall(r"^\s*-\s+package-ecosystem:", dependabot, flags=re.M)) == 1
assert re.search(r"^\s*-\s+package-ecosystem:\s*npm\s*$", dependabot, flags=re.M)
assert re.search(r"^\s+directory:\s*/apps/web\s*$", dependabot, flags=re.M)
assert re.search(r"^\s+-\s+dependency-type:\s*direct\s*$", dependabot, flags=re.M)
assert re.search(r"^\s+open-pull-requests-limit:\s*1\s*$", dependabot, flags=re.M)
assert re.search(r"^\s+interval:\s*daily\s*$", dependabot, flags=re.M)
assert "version-update:semver-minor" in dependabot
assert "version-update:semver-major" in dependabot
for forbidden in ("package-ecosystem: pip", "package-ecosystem: docker", "package-ecosystem: github-actions"):
    assert forbidden not in dependabot, forbidden

package = json.loads(read("apps/web/package.json"))
lock = json.loads(read("apps/web/package-lock.json"))
assert lock.get("lockfileVersion") == 3, "Frontend npm lockfile must use lockfileVersion 3"
lock_root = lock.get("packages", {}).get("")
assert isinstance(lock_root, dict), "Frontend npm lockfile is missing its root package entry"
for key in ("name", "version"):
    assert lock_root.get(key) == package.get(key), f"Frontend lockfile root {key} must match package.json"
for section in ("dependencies", "devDependencies"):
    assert lock_root.get(section, {}) == package.get(section, {}), (
        f"Frontend lockfile root {section} must match package.json"
    )
assert package["version"] == CURRENT_RELEASE
for section in ("dependencies", "devDependencies"):
    for name, version in package.get(section, {}).items():
        assert re.fullmatch(r"\d+\.\d+\.\d+", version), f"{name} must be exact x.y.z: {version}"
next_version = semver_version(package["dependencies"].get("next", ""), "Next.js")
assert NEXT_SECURITY_MIN <= next_version < NEXT_SECURITY_MAX_EXCLUSIVE, (
    "Next.js must stay on the reviewed secure 16.4.x line "
    f">={'.'.join(map(str, NEXT_SECURITY_MIN))}; found {'.'.join(map(str, next_version))}"
)
assert "@playwright/test" in package.get("devDependencies", {}), "Playwright smoke coverage is required"
assert package.get("scripts", {}).get("test:e2e") == "playwright test tests/e2e/pdf-hub.smoke.spec.ts tests/e2e/pdf-hub.ui-regression.spec.ts"
assert package.get("scripts", {}).get("test:e2e:stack") == "playwright test tests/e2e/pdf-hub.stack.spec.ts"
playwright_config = read("apps/web/playwright.config.ts")
for marker in (
    'process.env.PDFHUB_E2E_SERVER_MODE === "production"',
    'cp -R public .next/standalone/public',
    'cp -R .next/static .next/standalone/.next/static',
    'HOSTNAME=127.0.0.1 PORT=${port} node .next/standalone/server.js',
    'npm run dev -- --hostname 127.0.0.1 --port',
):
    assert marker in playwright_config, f"Playwright server-mode guard missing: {marker}"
assert 'output: "standalone"' in read("apps/web/next.config.ts"), "Web validation expects the standalone Next.js output artifact"
assert 'CMD ["node", "server.js"]' in read("apps/web/Dockerfile"), "Production Web image must run the standalone server artifact"
validate_free = read("scripts/validate-free.sh")
validate_dependency = read("scripts/validate-direct-dependency.sh")
assert "PDFHUB_E2E_SERVER_MODE=production" in validate_free, "Full local validation must use the production-built Next.js server for mocked E2E"
assert "PDFHUB_E2E_SERVER_MODE=production" in validate_dependency, "Dependency validation must use the production-built Next.js server for mocked E2E"
for required in (
    "apps/web/playwright.config.ts",
    "apps/web/tests/e2e/pdf-hub.smoke.spec.ts",
    "apps/web/tests/e2e/pdf-hub.ui-regression.spec.ts",
    "apps/web/tests/e2e/pdf-hub.stack.spec.ts",
    "apps/web/app/web-auth/session/route.ts",
    "apps/api/app/routers/internal.py",
):
    assert (ROOT / required).exists(), f"Missing browser/session component: {required}"

# The mocked browser gate must validate cookie-session propagation across protected calls.
smoke = read("apps/web/tests/e2e/pdf-hub.smoke.spec.ts")
assert "requireSession" in smoke
assert "/web-auth/session" in smoke
assert 'getByLabel("Service API Key")' in smoke and "toHaveCount(0)" in smoke
for protected_flow in ("integrations/status", "files?limit=200&offset=0", "files/library", "jobs?limit=50", "/preview", "/pdf/compress", "/download"):
    assert protected_flow in smoke, f"Mocked browser smoke is missing protected flow: {protected_flow}"

ui_regression = read("apps/web/tests/e2e/pdf-hub.ui-regression.spec.ts")
for marker in (
    "automatedAccessibilityFindings",
    '"critical" | "serious"',
    "accessible-name",
    "image-alt",
    "aria-hidden-focus",
    "duplicate-id",
    "positive-tabindex",
    "has no critical or serious automated accessibility findings",
):
    assert marker in ui_regression, f"Accessibility browser gate missing marker: {marker}"

performance_baseline = json.loads(read("quality/browser-performance-baseline.json"))
assert performance_baseline.get("ready") is True, "Browser performance baseline must be enforced"
for route in ("/", "/files"):
    route_baseline = performance_baseline["routes"][route]
    assert route_baseline.get("measured") and route_baseline.get("maximum"), f"Missing browser performance baseline for {route}"
    for metric in ("domNodes", "resources", "scriptResources", "encodedBytes", "domContentLoadedMs"):
        assert route_baseline["maximum"][metric] >= route_baseline["measured"][metric]
for marker in (
    "keeps browser performance within the measured Phase 6 baseline",
    "PERF_BASELINE_CANDIDATE",
    "browser-performance-baseline.json",
):
    assert marker in ui_regression, f"Browser performance gate missing marker: {marker}"

# Runtime/container baselines are intentionally frozen and changed only by explicit developer review.
requirements = read("apps/api/requirements.txt")
python_lock = read("apps/api/requirements.lock")
assert "--hash=sha256:" in python_lock, "Python dependency lock must include SHA-256 hashes"
for raw in requirements.splitlines():
    line = raw.strip()
    if not line or line.startswith("#"):
        continue
    assert "==" in line, f"Direct Python dependency must be exactly pinned: {line}"
    requirement, version = line.split("==", 1)
    name = requirement.split("[", 1)[0]
    pattern = rf"(?mi)^{re.escape(name)}=={re.escape(version)}(?:\s+\\)?$"
    assert re.search(pattern, python_lock), f"Python lock is missing direct pin {line}"
pillow_version = pinned_requirement_version(requirements, "Pillow")
assert PILLOW_MIN <= pillow_version < PILLOW_MAX_EXCLUSIVE, (
    f"Pillow must remain on the reviewed secure 13.x line >= {'.'.join(map(str, PILLOW_MIN))}; "
    f"found {'.'.join(map(str, pillow_version))}"
)
api_dockerfile = read("apps/api/Dockerfile")
web_dockerfile = read("apps/web/Dockerfile")
assert api_dockerfile.startswith("FROM python:3.12.14-slim-bookworm\n")
assert "COPY requirements.txt requirements.lock ./" in api_dockerfile
assert "pip install --no-cache-dir --require-hashes -r requirements.lock" in api_dockerfile
assert web_dockerfile.count("FROM node:24.19.0-alpine3.24") == 3
assert "COPY package.json package-lock.json ./" in web_dockerfile
assert "RUN npm ci --no-audit --no-fund" in web_dockerfile
assert "/usr/local/lib/node_modules/npm" in web_dockerfile and "/usr/local/bin/npm" in web_dockerfile, "Web runtime must strip npm build tooling from the final image"

compose = read("docker-compose.yml")
prod_compose = read("docker-compose.prod.yml")
assert "PDFHUB_SESSION_COOKIE_SECURE: ${PDFHUB_SESSION_COOKIE_SECURE:-true}" in prod_compose
assert "PDFHUB_WEB_CONSOLE_AUTO_LOGIN: ${PDFHUB_WEB_CONSOLE_AUTO_LOGIN:-false}" in prod_compose
for marker in (
    "x-app-hardening: &app-hardening",
    "no-new-privileges:true",
    "cap_drop:",
    "- ALL",
    "read_only: true",
    "pids_limit:",
    "mem_limit:",
    "cpus:",
    "/tmp:size=",
    "networks: [edge, app]",
    "networks: [app, data, management, egress]",
    "networks: [data, management, egress]",
    "internal: true",
    "ports: !override",
    "PDFHUB_PUBLIC_BIND_HOST:?set PDFHUB_PUBLIC_BIND_HOST",
):
    assert marker in prod_compose, f"Production hardening override missing: {marker}"
for service in ("api:", "worker-interactive:", "worker:", "worker-heavy:", "cleanup:", "webhook:", "web:"):
    assert service in prod_compose, f"Production hardening missing application service: {service}"
assert "max-size: ${PDFHUB_LOG_MAX_SIZE:-10m}" in prod_compose
assert 'max-file: "${PDFHUB_LOG_MAX_FILES:-5}"' in prod_compose
assert "PDFHUB_SESSION_COOKIE_SECURE: ${PDFHUB_SESSION_COOKIE_SECURE:-false}" in compose
assert "PDFHUB_WEB_CONSOLE_AUTO_LOGIN: ${PDFHUB_WEB_CONSOLE_AUTO_LOGIN:-true}" in compose
assert "PDFHUB_FROM_PDF_TOOLS_ENABLED: ${PDFHUB_FROM_PDF_TOOLS_ENABLED:-false}" in compose, ("F09 release flag must be explicitly mapped with default OFF")
assert "PDFHUB_PDF_FILLER_TOOLS_ENABLED: ${PDFHUB_PDF_FILLER_TOOLS_ENABLED:-false}" in compose, ("M33 must be default OFF and visible to all job workers")
assert "PDFHUB_RCAT_INSTITUTIONAL_ONLY: ${PDFHUB_RCAT_INSTITUTIONAL_ONLY:-false}" in compose, (
    "Institutional-only flag must reach API/worker Compose environment"
)
assert "PDFHUB_RCAT_ADMIN_EMAILS: ${PDFHUB_RCAT_ADMIN_EMAILS:-}" in compose, (
    "Google OIDC admin allowlist must reach API/worker Compose environment"
)

expected_images = {
    "postgres:18.6-bookworm",
    "valkey/valkey:8.1.9-alpine3.24",
    "caddy:2.11.4-alpine",
    "chrislusf/seaweedfs:4.44",
    "clamav/clamav:1.5.4",
    "prom/prometheus:v3.13.2",
    "prom/alertmanager:v0.34.1",
    "grafana/tempo:3.1.0",
    "otel/opentelemetry-collector-contrib:0.159.0",
    "grafana/grafana:13.2.3",
    "ghcr.io/paperless-ngx/paperless-ngx:3.0.5",
}
for image in expected_images:
    assert f"image: {image}" in compose, f"Missing frozen image baseline: {image}"

# The Gotenberg engine itself, not the API container, must have Thai fonts.
gotenberg_dockerfile = read("ops/gotenberg/Dockerfile")
assert re.search(r"^FROM gotenberg/gotenberg:8\.34\.0$", gotenberg_dockerfile, flags=re.MULTILINE), "Gotenberg upstream version must remain frozen"
assert "fonts-thai-tlwg" in gotenberg_dockerfile, "Thai fallback font package missing"
assert "COPY fonts/ /usr/local/share/fonts/rcat/" in gotenberg_dockerfile, "Site fonts build input missing"
assert "RUN fc-cache -f" in gotenberg_dockerfile, "Gotenberg font cache not built"
assert "USER gotenberg" in gotenberg_dockerfile, "Gotenberg must run unprivileged"
assert "build: ./ops/gotenberg" in compose, "Gotenberg must build with Thai font support"
assert "image: rcat-pdf-hub/gotenberg:8.34.0-thai1" in compose, "Custom Gotenberg image must be pinned"
assert Path("scripts/check-office-fonts.sh").exists(), "Office font doctor missing"
for floating in ("image: valkey/valkey:8-alpine", "image: caddy:2-alpine", "image: clamav/clamav:stable", ":latest"):
    assert floating not in compose, f"Floating image tag is forbidden: {floating}"
assert 'command: ["python", "-m", "app.webhook_runner"]' in compose
for marker in (
    "PDFHUB_RQ_INTERACTIVE_QUEUE: ${PDFHUB_RQ_INTERACTIVE_QUEUE:-pdf-interactive}",
    "PDFHUB_RQ_QUEUE: ${PDFHUB_RQ_QUEUE:-pdf}",
    "PDFHUB_RQ_HEAVY_QUEUE: ${PDFHUB_RQ_HEAVY_QUEUE:-pdf-heavy}",
    "PDFHUB_RQ_INTERACTIVE_JOB_TIMEOUT_SECONDS: ${PDFHUB_RQ_INTERACTIVE_JOB_TIMEOUT_SECONDS:-600}",
    "PDFHUB_RQ_JOB_TIMEOUT_SECONDS: ${PDFHUB_RQ_JOB_TIMEOUT_SECONDS:-1800}",
    "PDFHUB_RQ_HEAVY_JOB_TIMEOUT_SECONDS: ${PDFHUB_RQ_HEAVY_JOB_TIMEOUT_SECONDS:-3600}",
    '$PDFHUB_RQ_INTERACTIVE_QUEUE',
    '$PDFHUB_RQ_QUEUE',
    '$PDFHUB_RQ_HEAVY_QUEUE',
):
    assert marker in compose, f"Queue routing Compose baseline missing: {marker}"
assert "PDFHUB_DOWNLOAD_SIGNING_SECRET" in compose

# Optional management UIs/collectors must not bind to every host interface by default.
management_bind = "${PDFHUB_MANAGEMENT_BIND_HOST:-127.0.0.1}"
for mapping in (
    f'{management_bind}:${{PDFHUB_PROMETHEUS_PORT:-9090}}:9090',
    f'{management_bind}:${{PDFHUB_ALERTMANAGER_PORT:-9093}}:9093',
    f'{management_bind}:${{PDFHUB_TEMPO_PORT:-3200}}:3200',
    f'{management_bind}:${{PDFHUB_GRAFANA_PORT:-3001}}:3000',
    f'{management_bind}:${{PDFHUB_OTEL_GRPC_PORT:-4317}}:4317',
    f'{management_bind}:${{PDFHUB_OTEL_HTTP_PORT:-4318}}:4318',
    f'{management_bind}:${{PAPERLESS_HTTP_PORT:-8001}}:8000',
):
    assert mapping in compose, f"Management port is not loopback-bound by default: {mapping}"
env_example = read(".env.example")
assert "PDFHUB_PUBLIC_BIND_HOST=127.0.0.1" in env_example
assert "PDFHUB_MANAGEMENT_BIND_HOST=127.0.0.1" in env_example
for marker in (
    "PDFHUB_RQ_INTERACTIVE_QUEUE=pdf-interactive",
    "PDFHUB_RQ_QUEUE=pdf",
    "PDFHUB_RQ_HEAVY_QUEUE=pdf-heavy",
    "PDFHUB_RQ_INTERACTIVE_JOB_TIMEOUT_SECONDS=600",
    "PDFHUB_RQ_JOB_TIMEOUT_SECONDS=1800",
    "PDFHUB_RQ_HEAVY_JOB_TIMEOUT_SECONDS=3600",
):
    assert marker in env_example, f"Queue routing environment baseline missing: {marker}"

# The internal session-minting endpoint must stay off Caddy's public API matcher.
caddy = read("ops/caddy/Caddyfile")
assert "@api path /api/*" in caddy
assert "/internal/*" not in caddy, "Internal Web Console session endpoint must not be reverse-proxied publicly"

# Phase 5 observability has local alert rules and the Prometheus container actually loads them.
prometheus = read("ops/prometheus/prometheus.yml")
alerts = read("ops/prometheus/alerts.yml")
assert "/etc/prometheus/alerts.yml" in prometheus
assert "./ops/prometheus/alerts.yml:/etc/prometheus/alerts.yml:ro" in compose
assert 'targets: ["alertmanager:9093"]' in prometheus
assert "./ops/alertmanager/alertmanager.yml:/etc/alertmanager/alertmanager.yml:ro" in compose
assert "./ops/tempo/tempo.yml:/etc/tempo/tempo.yml:ro" in compose
assert "./ops/grafana/provisioning:/etc/grafana/provisioning:ro" in compose
assert "./ops/grafana/dashboards:/var/lib/grafana/dashboards:ro" in compose
assert "PDFHUB_GRAFANA_ADMIN_PASSWORD=replace-with-a-long-random-dashboard-password" in env_example
for alert in ("PdfHubApiDown", "PdfHubHighServerErrorRate", "PdfHubP95LatencyHigh", "PdfHubQueueBacklog", "PdfHubRepeatedJobFailures"):
    assert f"alert: {alert}" in alerts, f"Missing Phase 5 Prometheus alert: {alert}"

# Frontend human authentication must be session based; service API keys stay M2M-only.
web_app = read("apps/web/app/components/pdf-hub-app.tsx")
web_api = read("apps/web/lib/api.ts")
assert 'aria-label="Service API Key"' not in web_app
assert 'placeholder="Service API Key' not in web_app
assert "apiKeyDraft" not in web_app
assert "connectApiKey" not in web_app
# The V4 root provider owns the same session check across client-side routes.
# Preserve the existing fail-closed check: a 401 alone may show the login form.
auth_provider = read("apps/web/app/components/pdf-hub-auth-provider.tsx")
web_layout = read("apps/web/app/layout.tsx")
assert "getMe(SESSION_AUTH)" in auth_provider
assert "usePdfHubAuth()" in web_app
assert "<PdfHubAuthProvider>" in web_layout
assert 'error.status === 401' in auth_provider
assert 'phase: "unauthenticated"' in auth_provider
assert 'request("/web-auth/session"' in web_api
assert "identity?.is_admin" in web_app
assert not (ROOT / "apps/web/app/components/pdf-hub-console.tsx").exists(), "Superseded console implementation must stay removed"

# Historical source / release evidence must remain locally verifiable.
# Mutable workstream progress belongs only in GitHub Issues; do not query
# mutable remote state from CI. The release/approval evidence remains scoped.
phase6 = read("PHASE6.md")
phase7 = read("PHASE7.md")
for marker in (
    "https://github.com/yiwssx/rcat-pdf-hub/blob/ae8860a80fc315aca85a907d40471ae25b1b8385/docs/workstreams/phase6-production-hardening-tracker.md",
    "Phase 6 target release: `0.6.0`",
    "6H.1 — Targeted architecture cleanup, COMPLETE, PR #108",
    "6H.2 — Documentation / operational runbook reconciliation, COMPLETE, PR #109",
    "6H.3 — Release baseline and `v0.6.0` release, COMPLETE, PR #110 and #125",
    "73f1eee26ffaf594740a5af222cb885f2b8f82db",
):
    assert marker in phase6, f"Phase 6 release evidence missing: {marker}"
for marker in (
    "https://github.com/yiwssx/rcat-pdf-hub/blob/ae8860a80fc315aca85a907d40471ae25b1b8385/docs/workstreams/phase7-experience-workflow-tracker.md",
    "P7H.1 COMPLETE",
    "eb51a7bd61fe741d734c59b309a2000feb004218",
    "P7H.2 DEVELOPMENT/HANDOFF COMPLETE",
    "46f36cfc44692ee2821948ecebb7bc9c9757c172",
    "Production release remains a distinct, unexecuted operational decision",
    "No Phase 7 production deployment, migration, tag or release is authorized by this closure.",
):
    assert marker in phase7, f"Phase 7 release evidence missing: {marker}"
assert (ROOT / "docs/adr/0005-task-first-journey.md").exists(), "Missing Phase 7 ADR"
agent_rules = read("AGENTS.md")
assert "GitHub Issues are the single mutable workstream tracker." in agent_rules
assert "Do not create or maintain Markdown work trackers" in agent_rules

# Release metadata must agree while retaining prior completed baselines.
assert f'version="{CURRENT_RELEASE}"' in read("apps/api/app/main.py")
assert f"{CURRENT_RELEASE} — Phase 6 production hardening & scale" in read("README.md")
assert "completed Phase 4 feature baseline" in read("PHASE4.md")
phase5 = read("PHASE5.md")
for section in ("Phase 5A", "Phase 5B", "Phase 5C"):
    assert section in phase5, f"Missing {section} completion documentation"
phase6 = read("PHASE6.md")
for marker in (
    "Phase 6 — Production Hardening & Scale",
    "Phase 6 production release completed (v0.6.0)",
    "backend statement-line coverage floor of **61.36%**",
):
    assert marker in phase6, f"Missing Phase 6 release documentation marker: {marker}"
assert f"## {CURRENT_RELEASE}" in read("CHANGELOG.md")

# Phase 6 queue routing must remain centralized and fully classified.
queue_module = read("apps/api/app/queue.py")
for marker in (
    "INTERACTIVE_OPERATIONS",
    "PDF_OPERATIONS",
    "HEAVY_OPERATIONS",
    "queue_class_for_operation",
    "queue_timeout_for_operation",
    "enqueue_processing_job",
    "Unsupported PDF operation for queue routing",
):
    assert marker in queue_module, f"Queue routing module missing: {marker}"
assert (ROOT / "apps/api/tests/test_queue_routing.py").exists(), "Missing queue routing regression tests"
assert (ROOT / "docs/adr/0002-job-queue-classes.md").exists(), "Missing queue routing ADR"
assert (ROOT / "docs/adr/0003-dedicated-worker-pools.md").exists(), "Missing dedicated worker-pool ADR"
pdf_router = read("apps/api/app/routers/pdf.py")
jobs_router = read("apps/api/app/routers/jobs.py")
assert "enqueue_processing_job(operation, job.id)" in pdf_router
assert "enqueue_processing_job(job.operation, job.id)" in jobs_router
assert "pdf_queue.enqueue(" not in pdf_router
assert "pdf_queue.enqueue(" not in jobs_router
for service, queue_var in (
    ("worker-interactive", "PDFHUB_RQ_INTERACTIVE_QUEUE"),
    ("worker", "PDFHUB_RQ_QUEUE"),
    ("worker-heavy", "PDFHUB_RQ_HEAVY_QUEUE"),
):
    assert f"  {service}:" in compose, f"Missing dedicated worker service: {service}"
    assert f"${queue_var}" in compose, f"{service} queue variable missing from Compose"
nas_compose = read("docker-compose.nas.yml")
for service in ("worker-interactive:", "worker:", "worker-heavy:"):
    assert service in nas_compose, f"NAS override missing worker pool: {service}"

# Phase 4 feature components remain part of the production foundation.
for required in (
    "apps/api/app/downloads.py",
    "apps/api/app/webhook_runner.py",
    "apps/api/alembic/versions/0003_phase4_webhook_deliveries.py",
    "apps/api/tests/test_downloads.py",
    "apps/api/tests/test_image_conversion.py",
    "apps/api/tests/test_webhook_delivery.py",
):
    assert (ROOT / required).exists(), f"Missing Phase 4 component: {required}"

# Phase 5 operations must be executable repository components, not documentation-only promises.
phase5_ops = (
    "scripts/backup.sh",
    "scripts/verify-backup.sh",
    "scripts/restore.sh",
    "scripts/dr-drill.sh",
    "scripts/load-smoke.py",
    "scripts/release-readiness.sh",
    "scripts/install-backup-user.sh",
    "scripts/uninstall-backup-user.sh",
    "scripts/local-ci-doctor.sh",
)
for required in phase5_ops:
    assert (ROOT / required).exists(), f"Missing Phase 5 operations component: {required}"

backup = read("scripts/backup.sh")
restore = read("scripts/restore.sh")
install_backup = read("scripts/install-backup-user.sh")
verify_backup = read("scripts/verify-backup.sh")
for operator_script in (backup, restore, install_backup):
    assert "default|nas|prod|prod-nas" in operator_script, "Operator Compose modes must include production variants"
assert "docker-compose.prod.yml" in backup
assert "docker-compose.prod.yml" in restore
assert "pg_dump" in backup and "SHA256SUMS" in backup and "PDFHUB_STORAGE_BACKEND" in backup
assert 'PGPASSWORD="$POSTGRES_PASSWORD" exec pg_dump' in backup, "Backup must authenticate pg_dump non-interactively"
assert '[[ "${RETENTION_DAYS}" =~ ^[0-9]+$ && "${RETENTION_DAYS}" -gt 0 && "${BACKUP_DIR}" == "${BACKUP_ROOT}/"* ]]' in backup, "Backup retention guard must use non-expanding [[ ]] pattern matching"
assert "PDFHUB_RESTORE_CONFIRM" in restore and "pg_restore" in restore and "FLUSHDB" in restore
assert 'PGPASSWORD="$POSTGRES_PASSWORD" exec pg_restore' in restore, "Restore must authenticate pg_restore non-interactively"
for service in ("worker-interactive", "worker", "worker-heavy"):
    assert service in restore, f"Restore lifecycle missing worker pool: {service}"
assert "sha256sum -c SHA256SUMS" in verify_backup and "PGDMP" in verify_backup

# Zero-cost validation must cover code, browser behavior, operations and the real Compose stack.
for required in (
    "scripts/check-direct-dependency.py",
    "scripts/check-python-security-dependency.py",
    "scripts/check-python-lock.py",
    "scripts/check-production-network.py",
    "scripts/check-worker-pools.py",
    "scripts/compile-python-lock.sh",
    "scripts/supply-chain.sh",
    "scripts/validate-container-hardening.sh",
    "scripts/validate-free.sh",
    "scripts/validate-direct-dependency.sh",
    "scripts/local-ci-cycle.sh",
    "scripts/local-ci-prs.sh",
    "scripts/local-ci-dependabot.sh",
    "scripts/install-local-ci-user.sh",
    "scripts/uninstall-local-ci-user.sh",
):
    assert (ROOT / required).exists(), f"Missing zero-cost validation component: {required}"
validate_free = read("scripts/validate-free.sh")
assert "python3 scripts/validate-release-policy.py" in validate_free
assert "operations()" in validate_free
assert "npm run test:e2e:stack" in validate_free
assert 'docker compose -p "${project}" -f docker-compose.yml -f docker-compose.prod.yml' in validate_free
assert "PDFHUB_SESSION_COOKIE_SECURE=false" in validate_free
assert "PDFHUB_WEB_CONSOLE_AUTO_LOGIN=true" in validate_free
assert "validate-container-hardening.sh" in validate_free
assert "check-production-network.py" in validate_free
assert "check-worker-pools.py" in validate_free
assert "PDFHUB_PUBLIC_BIND_HOST=127.0.0.1" in validate_free
assert "docker-compose.prod.yml" in validate_free
assert "npm ci --no-audit --no-fund" in validate_free
assert "check-python-security-dependency.py" in validate_free
assert "check-python-lock.py" in validate_free
assert "python3 scripts/check-host-python.py" in validate_free, "Local validation must check the supported host Python floor"
assert "python -m pip check" in validate_free, "API-image validation must test the locked dependency graph"
assert "python -W error -c" in validate_free, "API-image validation must fail on dependency import warnings"
assert "python scripts/validate-api-contract.py" in validate_free
assert "python -m compileall -q app tests alembic" in validate_free
assert "PDFHUB_DATABASE_URL=sqlite+pysqlite:" in validate_free
assert "python3 -m venv" not in validate_free, "Application packages must not be installed in the host Python"
assert "--require-hashes -r requirements.lock" in api_dockerfile, "Production image must install only hash-pinned packages"
assert 'cd "${ROOT}"' in validate_free, "Backend validation must return to the exact repository root"
for marker in (
    'coverage_image="rcat-pdf-hub-api-coverage:local"',
    'docker build -t "${coverage_image}" apps/api',
    'PDFHUB_COVERAGE_ARTIFACT=/coverage/backend-coverage.json',
    '-v "${ROOT}:/repo:ro"',
    'python scripts/backend-coverage.py',
):
    assert marker in validate_free, f"Local backend coverage must use the canonical API image: {marker}"
for marker in (
    "-e PDFHUB_API_KEY_PEPPER=ci-test-pepper-change-me",
    "-e PDFHUB_ADMIN_API_KEY=pdfh_ci_admin_key_change_me",
    "-e PDFHUB_WEBHOOK_MASTER_SECRET=ci-webhook-master-secret-change-me",
    "-e PDFHUB_DOWNLOAD_SIGNING_SECRET=ci-download-signing-secret-change-me-at-least-32",
    "api python -m pytest -q -p no:cacheprovider",
):
    assert marker in validate_free, f"Runtime pytest must use isolated deterministic test environment: {marker}"
for marker in (
    "pick_validation_http_port()",
    'sock.bind(("127.0.0.1", 0))',
    'PDFHUB_HTTP_PORT="${PDFHUB_VALIDATION_HTTP_PORT:-$(pick_validation_http_port)}"',
    "runtime validation HTTP port:",
):
    assert marker in validate_free, f"Runtime validation must allocate an isolated host port: {marker}"
assert "export PDFHUB_HTTP_PORT=18080" not in validate_free, "Runtime validation must not hardcode port 18080"
assert 'project="pdfhub-validation-${BASHPID}"' in validate_free, "Runtime validation must use a valid unique Compose project name"
assert 'project="pdfhub-validation-$"' not in validate_free, "Broken literal-dollar Compose project name is forbidden"
assert "Pillow==" not in validate_free, "Dependency policy must not be duplicated in validate-free.sh"

makefile = read("Makefile")
assert "lock-python:" in makefile and "scripts/compile-python-lock.sh" in makefile
for target in ("up-prod:", "up-prod-nas:", "down-prod:", "prod-config:", "scale-workers:", "scale-prod-workers:"):
    assert target in makefile, f"Missing production/worker Compose target: {target}"
for marker in ("worker-interactive=$${INTERACTIVE_WORKERS:-2}", "worker=$${PDF_WORKERS:-2}", "worker-heavy=$${HEAVY_WORKERS:-1}"):
    assert marker in makefile, f"Worker scaling policy missing: {marker}"
for target in ("validate-supply-chain-source:", "validate-supply-chain-images:", "validate-supply-chain:"):
    assert target in makefile, f"Missing supply-chain Make target: {target}"

supply_chain = read("scripts/supply-chain.sh")
for marker in (
    "aquasec/trivy:0.75.0",
    "--format cyclonedx",
    "--severity CRITICAL",
    "--ignore-unfixed",
    "--exit-code 1",
    "source.cdx.json",
    "${label}-image.cdx.json",
    "scan_one_image",
):
    assert marker in supply_chain, f"Supply-chain gate missing policy marker: {marker}"
assert "artifacts/" in read(".gitignore"), "Generated supply-chain artifacts must stay untracked"
assert (ROOT / "docs/security/supply-chain-policy.md").exists(), "Missing supply-chain policy documentation"

worker_pool_check = read("scripts/check-worker-pools.py")
for marker in (
    "worker-interactive",
    "worker-heavy",
    "PDFHUB_RQ_INTERACTIVE_QUEUE",
    "PDFHUB_RQ_QUEUE",
    "PDFHUB_RQ_HEAVY_QUEUE",
    "worker pool policy: PASS",
):
    assert marker in worker_pool_check, f"Worker-pool validator missing: {marker}"

network_check = read("scripts/check-production-network.py")
for marker in (
    '"edge"',
    '"app"',
    '"data"',
    '"management"',
    '"egress"',
    "must not publish host ports",
    "production network policy: PASS",
):
    assert marker in network_check, f"Production network validator missing: {marker}"

hardening_check = read("scripts/validate-container-hardening.sh")
for marker in (
    "ReadonlyRootfs",
    "PidsLimit",
    "HostConfig.Memory",
    "HostConfig.NanoCpus",
    "HostConfig.CapDrop",
    "HostConfig.SecurityOpt",
    "container hardening: PASS",
):
    assert marker in hardening_check, f"Container hardening validator missing: {marker}"

release_readiness = read("scripts/release-readiness.sh")
assert "make validate-supply-chain-source" in release_readiness
assert "make validate-supply-chain-images" in release_readiness

validate_direct = read("scripts/validate-direct-dependency.sh")
assert 'python3 scripts/check-direct-dependency.py "${BASE_REF}" HEAD' in validate_direct
assert "npm run test:e2e" in validate_direct, "Direct npm patches must pass browser smoke"
assert "npm ci --no-audit --no-fund" in validate_direct, "Direct npm patches must install from the committed lockfile"

local_ci_prs = read("scripts/local-ci-prs.sh")
local_ci_dependabot = read("scripts/local-ci-dependabot.sh")
local_ci_cycle = read("scripts/local-ci-cycle.sh")
local_ci_install = read("scripts/install-local-ci-user.sh")
assert "local-ci/validate-free" in local_ci_prs
assert "base is stale" in local_ci_prs
assert "local-ci/dependency" in local_ci_dependabot
assert "validate-direct-dependency.sh" in local_ci_dependabot
assert "gh auth status" in local_ci_cycle
assert "continuing PR routing" in local_ci_cycle
assert "skipping local dependency auto-merge while current main is failing" in local_ci_cycle
assert "gh auth status" in local_ci_install

# User-facing defaults must not recommend known paid cloud services.
for path in ("README.md", "PHASE3.md", "PHASE4.md", "PHASE5.md", "CHANGELOG.md", "VALIDATION.md", ".env.example", "docker-compose.yml", "docker-compose.prod.yml"):
    text = read(path)
    for term in ("AWS S3", "Grafana Cloud", "Entra ID", "Google Workspace OIDC"):
        assert term not in text, f"Paid-cloud reference {term!r} remains in {path}"

storage = read("apps/api/app/storage.py")
assert "_require_self_hosted_s3_endpoint" in storage
assert "explicit self-hosted PDFHUB_S3_ENDPOINT_URL" in storage

print("release policy: PASS")
