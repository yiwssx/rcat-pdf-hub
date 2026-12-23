import { expect, Page, test } from "@playwright/test";
import { createJiti } from "jiti";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { authConfigFixture, emptyLibraryPage, integrationStatusFixture, operatorIdentityFixture } from "./api-fixtures";

async function installWorkspaceMocks(page: Page) {
  await page.route("**/api/v1/auth/config", async (route) => {
    await route.fulfill({ json: authConfigFixture });
  });

  await page.route("**/api/v1/auth/me", async (route) => {
    await route.fulfill({
      json: operatorIdentityFixture({
        name: "ui-regression",
        display_name: "UI Regression",
        subject: "ui-regression",
      }),
    });
  });

  await page.route("**/api/v1/integrations/status", async (route) => {
    await route.fulfill({ json: integrationStatusFixture });
  });

  await page.route("**/api/v1/files?limit=200&offset=0", async (route) => {
    await route.fulfill({ json: [] });
  });

  await page.route("**/api/v1/files/library**", async (route) => {
    await route.fulfill({ json: emptyLibraryPage(route.request().url()) });
  });

  await page.route("**/api/v1/jobs?limit=50", async (route) => {
    await route.fulfill({ json: [] });
  });
}

type AccessibilityFinding = {
  severity: "critical" | "serious";
  rule: string;
  target: string;
  message: string;
};

async function automatedAccessibilityFindings(page: Page): Promise<AccessibilityFinding[]> {
  return page.evaluate(() => {
    const findings: AccessibilityFinding[] = [];
    const target = (element: Element) => {
      const id = element.getAttribute("id");
      const cls = element.getAttribute("class")?.trim().split(/\s+/).slice(0, 2).join(".");
      return `${element.tagName.toLowerCase()}${id ? `#${id}` : cls ? `.${cls}` : ""}`;
    };
    const named = (element: HTMLElement) => {
      const ariaLabel = element.getAttribute("aria-label")?.trim();
      const labelledBy = element.getAttribute("aria-labelledby");
      const labelledText = labelledBy
        ? labelledBy.split(/\s+/).map((id) => document.getElementById(id)?.textContent?.trim() || "").join(" ").trim()
        : "";
      const nativeLabels = "labels" in element
        ? Array.from((element as HTMLInputElement).labels || []).map((label) => label.textContent?.trim() || "").join(" ").trim()
        : "";
      return Boolean(ariaLabel || labelledText || nativeLabels || element.textContent?.trim() || element.getAttribute("title")?.trim());
    };

    if (!document.documentElement.lang.trim()) {
      findings.push({ severity: "serious", rule: "html-lang", target: "html", message: "Document language is missing." });
    }

    document.querySelectorAll("img").forEach((element) => {
      if (!element.hasAttribute("alt")) {
        findings.push({ severity: "critical", rule: "image-alt", target: target(element), message: "Image has no alt attribute." });
      }
    });

    document.querySelectorAll<HTMLElement>("button, a[href], [role='button'], input, select, textarea").forEach((element) => {
      if (element instanceof HTMLInputElement && element.type === "hidden") return;
      if (!named(element)) {
        findings.push({ severity: "critical", rule: "accessible-name", target: target(element), message: "Interactive control has no accessible name." });
      }
    });

    document.querySelectorAll<HTMLElement>("[aria-hidden='true']").forEach((element) => {
      if (element.matches("button, a[href], input, select, textarea, [tabindex]:not([tabindex='-1'])")) {
        findings.push({ severity: "critical", rule: "aria-hidden-focus", target: target(element), message: "Focusable content is hidden from assistive technology." });
      }
    });

    const ids = new Map<string, number>();
    document.querySelectorAll<HTMLElement>("[id]").forEach((element) => {
      const id = element.id;
      ids.set(id, (ids.get(id) || 0) + 1);
    });
    ids.forEach((count, id) => {
      if (count > 1) {
        findings.push({ severity: "serious", rule: "duplicate-id", target: `#${id}`, message: `ID appears ${count} times.` });
      }
    });

    document.querySelectorAll<HTMLElement>("[tabindex]").forEach((element) => {
      const value = Number(element.getAttribute("tabindex"));
      if (value > 0) {
        findings.push({ severity: "serious", rule: "positive-tabindex", target: target(element), message: "Positive tabindex overrides natural focus order." });
      }
    });

    return findings;
  });
}

test.beforeEach(async ({ page }) => {
  await installWorkspaceMocks(page);
});

test("UI-B2 scoped shadcn sizes resolve under the built cascade", async ({ page }) => {
  // Use the deployed stylesheet URLs and a static React tree, without app hydration.
  const load = createJiti(__filename, { jsx: true, alias: { "@": process.cwd() } });
  const { foundationSample } = load("../design-lab/foundation.tsx") as typeof import("../design-lab/foundation");
  await page.goto("/admin/login");
  const links = await page.locator('link[rel="stylesheet"]').evaluateAll(nodes => nodes.map(n => n.outerHTML).join(""));
  await page.setContent(`<!doctype html><html lang="th"><head>${links}</head><body>${foundationSample()}</body></html>`);
  await page.evaluate(() => document.fonts.ready);
  const sizes = await page.locator("main :is(button,input,a)").evaluateAll(elements => elements.map(element => {
    const style = getComputedStyle(element);
    return [style.fontSize, style.fontWeight, style.height];
  }));
  expect(sizes).toEqual([
    ["16px", "400", "48px"], ["16px", "600", "44px"], ["16px", "600", "48px"],
    ["16px", "600", "48px"], ["16px", "600", "52px"], ["16px", "600", "44px"],
  ]);
});

test("shows the RCAT PDF Hub emblem as the shared brand icon", async ({ page }) => {
  await page.goto("/");

  const emblem = page.locator(".v3BrandMark img");
  await expect(emblem).toBeVisible();
  await expect(page.locator(".v3BrandMark").first()).toHaveCSS("border-radius", "12px");
  await expect(emblem).toHaveAttribute("src", "/assets/rcat-pdf-hub-logo.webp");
  const loaded = await emblem.evaluate((element) => {
    const image = element as HTMLImageElement;
    return image.complete && image.naturalWidth > 0;
  });
  expect(loaded).toBe(true);
  await expect(page.locator('link[rel="icon"][href="/assets/rcat-pdf-hub-logo.webp"]')).toHaveCount(1);
});

test("keeps V3 readable and free of horizontal overflow on desktop", async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  await page.goto("/");

  await expect(page.locator("#workspace")).toBeVisible();

  const metrics = await page.evaluate(() => ({
    bodyFontSize: Number.parseFloat(getComputedStyle(document.body).fontSize),
    scrollWidth: document.documentElement.scrollWidth,
    clientWidth: document.documentElement.clientWidth,
  }));

  expect(metrics.bodyFontSize).toBeGreaterThanOrEqual(17);
  expect(metrics.scrollWidth).toBeLessThanOrEqual(metrics.clientWidth);
});

test("keeps V3 usable on a narrow mobile viewport", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");

  await expect(page.locator("#workspace")).toBeVisible();
  await expect(page.getByRole("button", { name: /ลดขนาด PDF/ })).toBeVisible();

  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
  expect(overflow).toBeLessThanOrEqual(1);
});

test("provides visible keyboard focus and honors reduced motion", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/");

  const jobsButton = page.getByRole("button", { name: /งานล่าสุด/ });
  await jobsButton.focus();

  const focusStyle = await jobsButton.evaluate((element) => {
    const style = getComputedStyle(element);
    return { outlineStyle: style.outlineStyle, outlineWidth: style.outlineWidth };
  });
  expect(focusStyle.outlineStyle).not.toBe("none");
  expect(Number.parseFloat(focusStyle.outlineWidth)).toBeGreaterThan(0);

  await jobsButton.click();
  await expect(page.locator(".v3JobDrawer")).toBeVisible();
  await expect(page.locator(".v3JobDrawer")).toHaveCSS("animation-name", "none");
});

test("keeps recent-job drawer keyboard focus inside and restores it on Escape", async ({ page }) => {
  await page.goto("/");

  const trigger = page.getByRole("button", { name: "งานล่าสุด", exact: true });
  await trigger.focus();
  await page.keyboard.press("Enter");

  const drawer = page.getByRole("dialog", { name: "งานล่าสุด" });
  const close = drawer.getByRole("button", { name: "ปิดรายการงานล่าสุด" });
  await expect(close).toBeFocused();

  // The native modal prevents even programmatic focus behind its backdrop.
  await page.evaluate(() => document.querySelector<HTMLButtonElement>(".v4TopButton.v3JobsButton")?.focus());
  await expect(close).toBeFocused();

  await page.keyboard.press("Escape");
  await expect(drawer).toBeHidden();
  await expect(trigger).toBeFocused();
});

test("keeps the paged file-library controls usable on mobile", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/files");

  await expect(page.getByRole("heading", { name: "ไฟล์ทั้งหมด" })).toBeVisible();
  await expect(page.getByLabel("ค้นหาชื่อไฟล์")).toBeVisible();
  await expect(page.getByLabel("ประเภทไฟล์")).toBeVisible();

  const layout = await page.evaluate(() => ({
    overflow: document.documentElement.scrollWidth - document.documentElement.clientWidth,
    offenders: Array.from(document.querySelectorAll<HTMLElement>("body *"))
      .map((element) => {
        const rect = element.getBoundingClientRect();
        return {
          tag: element.tagName,
          className: element.className,
          left: Math.round(rect.left),
          right: Math.round(rect.right),
          width: Math.round(rect.width),
        };
      })
      .filter((item) => item.right > window.innerWidth + 1 || item.left < -1)
      .slice(0, 12),
  }));
  expect(layout.overflow, JSON.stringify(layout.offenders)).toBeLessThanOrEqual(1);
});

test("has no critical or serious automated accessibility findings", async ({ page }) => {
  for (const path of ["/", "/files"]) {
    await page.goto(path);
    await page.waitForLoadState("networkidle");
    const findings = await automatedAccessibilityFindings(page);
    expect(
      findings.filter((finding) => finding.severity === "critical" || finding.severity === "serious"),
      `${path}: ${JSON.stringify(findings, null, 2)}`,
    ).toEqual([]);
  }
});

type BrowserPerformanceMetrics = {
  domNodes: number;
  resources: number;
  scriptResources: number;
  encodedBytes: number;
  domContentLoadedMs: number;
};

type BrowserPerformanceBaseline = {
  ready: boolean;
  routes: Record<string, {
    measured?: BrowserPerformanceMetrics;
    maximum?: BrowserPerformanceMetrics;
  }>;
};

test("keeps browser performance within the measured Phase 6 baseline", async ({ page }) => {
  const baseline = JSON.parse(
    readFileSync(resolve(process.cwd(), "../../quality/browser-performance-v4-baseline.json"), "utf8"),
  ) as BrowserPerformanceBaseline;
  // Keep the historical V3 resource ceilings as a second safety gate.
  // The V4 semantic-icon/sidebar DOM has its own measured node budget.
  const legacyBaseline = JSON.parse(
    readFileSync(resolve(process.cwd(), "../../quality/browser-performance-baseline.json"), "utf8"),
  ) as BrowserPerformanceBaseline;
  const measured: Record<string, BrowserPerformanceMetrics> = {};

  for (const path of ["/", "/files"]) {
    await page.goto(path);
    await page.waitForLoadState("networkidle");
    measured[path] = await page.evaluate(() => {
      const resources = performance.getEntriesByType("resource") as PerformanceResourceTiming[];
      const navigation = performance.getEntriesByType("navigation")[0] as PerformanceNavigationTiming | undefined;
      return {
        domNodes: document.querySelectorAll("*").length,
        resources: resources.length,
        scriptResources: resources.filter((entry) => entry.initiatorType === "script").length,
        encodedBytes: Math.round(resources.reduce((total, entry) => total + (entry.encodedBodySize || 0), 0)),
        domContentLoadedMs: Math.round(navigation?.domContentLoadedEventEnd || 0),
      };
    });
  }

  console.log("PERF_BASELINE_CANDIDATE " + JSON.stringify(measured));

  if (!baseline.ready) return;
  for (const [path, metrics] of Object.entries(measured)) {
    const maximum = baseline.routes[path]?.maximum;
    const legacyMaximum = legacyBaseline.routes[path]?.maximum;
    expect(legacyMaximum, `Missing historical V3 network budget for ${path}`).toBeTruthy();
    for (const key of ["resources", "scriptResources", "encodedBytes"] as const) {
      expect(metrics[key], `V4 must not regress V3 network budget: ${path} ${key}`).toBeLessThanOrEqual(legacyMaximum![key]);
    }
    expect(maximum, `Missing performance baseline for ${path}`).toBeTruthy();
    for (const key of ["domNodes", "resources", "scriptResources", "encodedBytes", "domContentLoadedMs"] as const) {
      expect(
        metrics[key],
        `${path} ${key}: measured ${metrics[key]}, max ${maximum![key]}`,
      ).toBeLessThanOrEqual(maximum![key]);
    }
  }
});

test("P7H.1 Admin Overview, Jobs, Storage, Access and Integrations fit mobile and pass accessibility audit", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.route("**/api/v1/auth/me", (route) => route.fulfill({ json: operatorIdentityFixture({
    name: "user:admin-p7h1", display_name: "Admin H1", subject: "admin-h1",
    roles: ["admin"], scopes: ["*"], is_admin: true,
  }) }));
  await page.route("**/api/v1/admin/status", (route) => route.fulfill({ json: {
    database_ok: true, redis_ok: true, workers: 2, queue_depth: 1,
    storage_backend: "local", storage_write_ok: true, gotenberg_ok: true,
    data_dir: "/data", disk: { total: 1024 * 1024 * 1024, used: 3000, free: 1024 * 1024 * 512 },
    pdfhub_bytes: 2048, files: 1,
    jobs: { queued: 1, running: 0, completed: 2, failed: 0, cancelled: 0 },
    retention_hours: 24, cleanup_temporary_hours: 6, clamav_enabled: true, paperless_enabled: false,
    tools: { qpdf: true, gs: true, ocrmypdf: true, tesseract: true, pdftoppm: true },
    auth: { local_admin: true, oidc: true, ldap: false, web_console_auto_login: false },
    principal: "user:admin-p7h1",
  } }));
  await page.route("**/api/v1/admin/jobs/triage?**", (route) => route.fulfill({ json: {
    items: [], limit: 25, offset: 0, has_more: false,
  } }));
  await page.route("**/api/v1/admin/storage/health", (route) => route.fulfill({ json: {
    dry_run: true, backend: "local", database_records: 1, storage_objects: 1,
    issue_count: 0, healthy: true, category_counts: {},
  } }));

  const baselines: Record<string, { domNodes: number; resources: number; bytes: number }> = {};
  for (const area of ["overview", "jobs", "storage", "access", "integrations"]) {
    await page.goto(`/admin?section=${area}`);
    await page.waitForLoadState("networkidle");
    await expect(page.getByRole("navigation", { name: "เมนูผู้ดูแลระบบ" })).toBeVisible();
    const layout = await page.evaluate(() => {
      const resources = performance.getEntriesByType("resource") as PerformanceResourceTiming[];
      return {
        overflow: document.documentElement.scrollWidth - document.documentElement.clientWidth,
        domNodes: document.querySelectorAll("*").length,
        resources: resources.length,
        bytes: Math.round(resources.reduce((sum, item) => sum + (item.encodedBodySize || 0), 0)),
      };
    });
    expect(layout.overflow, `/admin?section=${area}: mobile horizontal overflow`).toBeLessThanOrEqual(1);
    const findings = await automatedAccessibilityFindings(page);
    expect(findings, `/admin?section=${area} accessibility: ${JSON.stringify(findings)}`).toEqual([]);
    baselines[area] = { domNodes: layout.domNodes, resources: layout.resources, bytes: layout.bytes };
    if (area === "storage") {
      const button = page.getByRole("button", { name: "ตรวจสอบความสอดคล้อง" });
      await button.focus();
      await expect(button).toBeFocused();
      await page.keyboard.press("Enter");
      await expect(page.getByRole("region", { name: "ตรวจสอบความสอดคล้องของ Storage" })).toContainText("ไม่พบรายการผิดปกติ");
    }
  }
  console.log("P7H1_ADMIN_MOBILE_PERF_CANDIDATE " + JSON.stringify(baselines));
});


test("Office upload DNS failure stays on intake with a visible explanation, then retries safely", async ({ page }) => {
  let uploadAttempts = 0;
  await page.route("**/api/v1/files", async (route) => {
    if (route.request().method() !== "POST") return route.continue();
    uploadAttempts += 1;
    if (uploadAttempts === 1) {
      return route.fulfill({
        status: 503,
        json: { detail: "[Errno -3] Temporary failure in name resolution" },
      });
    }
    return route.fulfill({ json: {
      id: "uploaded-office-1",
      original_name: "document.docx",
      content_type: "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
      size: 12,
      sha256: "a".repeat(64),
      source_system: "ui-regression",
      created_at: "2026-10-19T00:00:00Z",
      expires_at: null,
    } });
  });

  await page.goto("/tools/office-to-pdf");
  const officeFile = {
    name: "document.docx",
    mimeType: "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    buffer: Buffer.from("sample-upload"),
  };

  await page.locator("#files").setInputFiles(officeFile);
  await expect(page.locator(".v3UploadError")).toContainText("DNS");
  await expect(page.getByRole("button", { name: /ตั้งค่าและดำเนินการ/ })).toBeDisabled();

  await page.locator("#files").setInputFiles(officeFile);
  await expect(page.locator(".v3UploadError")).toHaveCount(0);
  await expect(page.getByRole("button", { name: /ตั้งค่าและดำเนินการ/ })).toBeEnabled();
  await expect(page.getByRole("region", { name: "ตรวจรายการไฟล์ก่อนดำเนินการ" })).toContainText("document.docx");
  await page.getByRole("button", { name: /ตั้งค่าและดำเนินการ/ }).click();
  await expect(page.locator("#workspace-target")).toContainText("document.docx");
  expect(uploadAttempts).toBe(2);
});

test("dashboard waits for an upload before accepting another drop", async ({ page }) => {
  let uploadAttempts = 0;
  let releaseFirstUpload!: () => void;
  const firstUploadHeld = new Promise<void>((resolve) => { releaseFirstUpload = resolve; });
  await page.route("**/api/v1/files", async (route) => {
    if (route.request().method() !== "POST") return route.continue();
    uploadAttempts += 1;
    if (uploadAttempts === 1) await firstUploadHeld;
    return route.fulfill({ status: 503, json: { detail: "Synthetic upload retry fixture" } });
  });

  await page.goto("/");
  const input = page.locator("#files");
  const dropzone = page.locator(".v4Dashboard .v4Dropzone");
  const dragFile = async (type: "dragover" | "drop") => {
    return dropzone.evaluate((element, eventType) => {
      const dataTransfer = new DataTransfer();
      dataTransfer.items.add(new File(["fixture"], "second.pdf", { type: "application/pdf" }));
      const event = new DragEvent(eventType, { bubbles: true, cancelable: true, dataTransfer });
      element.dispatchEvent(event);
      return event.defaultPrevented;
    }, type);
  };

  try {
    await input.setInputFiles({ name: "first.pdf", mimeType: "application/pdf", buffer: Buffer.from("fixture") });
    await expect.poll(() => uploadAttempts).toBe(1);
    await expect(input).toBeDisabled();
    expect(await dragFile("dragover")).toBe(true);
    const wasHighlighted = await dropzone.evaluate((element) => element.classList.contains("isDragging"));
    expect(await dragFile("drop")).toBe(true);
    expect(wasHighlighted).toBe(false);
    await expect(dropzone).not.toHaveClass(/isDragging/);
  } finally {
    releaseFirstUpload();
  }

  await expect(input).toBeEnabled();
  expect(uploadAttempts).toBe(1);
  expect(await dragFile("dragover")).toBe(true);
  await expect(dropzone).toHaveClass(/isDragging/);
  expect(await dragFile("drop")).toBe(true);
  await expect.poll(() => uploadAttempts).toBe(2);
  await expect(dropzone).not.toHaveClass(/isDragging/);
});
