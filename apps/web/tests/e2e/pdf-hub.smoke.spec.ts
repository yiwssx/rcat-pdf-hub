import { expect, Page, Route, test } from "@playwright/test";
import { validatePdfPageRange } from "../../app/components/pdf-page-range";
import { isEligibleToolFile, validateToolInputs } from "../../app/components/tool-input-rules";
import { authConfigFixture, integrationStatusFixture, operatorIdentityFixture } from "./api-fixtures";

const pngPixel = Buffer.from(
  "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=",
  "base64",
);

const initialFile = {
  id: "file-pdf-1",
  original_name: "example.pdf",
  content_type: "application/pdf",
  size: 4096,
  sha256: "a".repeat(64),
  source_system: "smoke-test",
  created_at: "2026-08-31T08:00:00Z",
  expires_at: null,
};

async function installApiMocks(page: Page) {
  let sessionReady = false;

  async function requireSession(route: Route) {
    if (sessionReady && !route.request().headers()["x-api-key"]) return true;
    await route.fulfill({ status: 401, contentType: "application/json", body: JSON.stringify({ detail: "Authentication required" }) });
    return false;
  }

  await page.route("**/api/v1/auth/config", async (route) => {
    await route.fulfill({ json: authConfigFixture });
  });

  await page.route("**/web-auth/session", async (route) => {
    sessionReady = true;
    await route.fulfill({ status: 204 });
  });

  await page.route("**/api/v1/auth/me", async (route) => {
    const referer = route.request().headers()["referer"] || "";
    if (/\/admin\/?(?:[?#]|$)/.test(referer)) {
      sessionReady = true;
      await route.fulfill({
        json: {
          name: "user:admin@example.org",
          display_name: "RCAT Administrator",
          subject: "oidc-admin-1",
          scopes: ["*"],
          groups: ["pdfhub-admins"],
          roles: ["admin"],
          auth_source: "oidc",
          is_admin: true,
        },
      });
      return;
    }
    if (!(await requireSession(route))) return;
    await route.fulfill({
      json: operatorIdentityFixture({
        name: "web-console:smoke-test",
        subject: "smoke-test",
      }),
    });
  });

  await page.route("**/api/v1/admin/jobs/triage?**", async (route) => {
    await route.fulfill({ json: { items: [], limit: 25, offset: 0, has_more: false } });
  });

  await page.route("**/api/v1/admin/status", async (route) => {
    await route.fulfill({
      json: {
        database_ok: true,
        redis_ok: true,
        workers: 3,
        queue_depth: 0,
        storage_backend: "local",
        storage_write_ok: true,
        gotenberg_ok: true,
        data_dir: "/data",
        disk: { total: 107374182400, used: 21474836480, free: 85899345920 },
        pdfhub_bytes: 4096,
        files: 1,
        jobs: { queued: 0, running: 0, completed: 1, failed: 0, cancelled: 0 },
        retention_hours: 24,
        cleanup_temporary_hours: 6,
        clamav_enabled: true,
        paperless_enabled: false,
        tools: { qpdf: true, gs: true, ocrmypdf: true, tesseract: true, pdftoppm: true },
        auth: { local_admin: true, oidc: true, ldap: false, web_console_auto_login: false },
        principal: "user:admin@example.org",
      },
    });
  });

  await page.route("**/api/v1/integrations/status", async (route) => {
    if (!(await requireSession(route))) return;
    await route.fulfill({ json: integrationStatusFixture });
  });

  await page.route("**/api/v1/files?limit=200&offset=0", async (route) => {
    if (!(await requireSession(route))) return;
    await route.fulfill({ json: [initialFile] });
  });

  await page.route("**/api/v1/files/library**", async (route) => {
    if (!(await requireSession(route))) return;
    const url = new URL(route.request().url());
    const q = (url.searchParams.get("q") || "").toLowerCase();
    const kind = url.searchParams.get("kind") || "all";
    const offset = Number(url.searchParams.get("offset") || "0");
    let items = [initialFile];
    if (q) items = items.filter((file) => file.original_name.toLowerCase().includes(q));
    if (kind === "image") items = [];
    await route.fulfill({
      json: {
        items,
        total: items.length,
        limit: Number(url.searchParams.get("limit") || "50"),
        offset,
        has_more: false,
      },
    });
  });

  await page.route("**/api/v1/jobs?limit=50**", async (route) => {
    if (!(await requireSession(route))) return;
    await route.fulfill({ json: [] });
  });


  await page.route("**/api/v1/files/file-pdf-1/pages", async (route) => {
    if (!(await requireSession(route))) return;
    await route.fulfill({ json: { file_id: initialFile.id, pages: 3 } });
  });

  await page.route("**/api/v1/files/file-pdf-1/preview**", async (route) => {
    if (!(await requireSession(route))) return;
    await route.fulfill({ status: 200, contentType: "image/png", body: pngPixel });
  });

  await page.route("**/api/v1/pdf/compress", async (route) => {
    if (!(await requireSession(route))) return;
    await route.fulfill({
      json: {
        id: "job-compress-1",
        operation: "compress",
        status: "completed",
        progress: 100,
        input_file_ids: [initialFile.id],
        output_file_id: "file-output-1",
        params: {},
        error: null,
        requested_by: "web-console:smoke-test",
      },
    });
  });

  await page.route("**/api/v1/pdf/watermark", async (route) => {
    if (!(await requireSession(route))) return;
    await route.fulfill({
      json: {
        id: "job-watermark-1",
        operation: "watermark",
        status: "queued",
        progress: 0,
        input_file_ids: [initialFile.id],
        output_file_id: null,
        params: {},
        error: null,
        requested_by: "web-console:smoke-test",
      },
    });
  });

  await page.route("**/api/v1/files/file-output-1/download", async (route) => {
    if (!(await requireSession(route))) return;
    await route.fulfill({ status: 200, contentType: "application/pdf", body: "%PDF-1.4\n%%EOF\n" });
  });

  await page.route("**/api/v1/files/file-pdf-1/download", async (route) => {
    if (!(await requireSession(route))) return;
    await route.fulfill({ status: 200, contentType: "application/pdf", body: "%PDF-1.4\n%%EOF\n" });
  });

  await page.route("**/api/v1/jobs/terminal", async (route) => {
    if (!(await requireSession(route))) return;
    await route.fulfill({ json: { deleted: 1 } });
  });

  await page.route("**/api/v1/files", async (route) => {
    if (route.request().method() !== "POST") {
      await route.fallback();
      return;
    }
    if (!(await requireSession(route))) return;
    await route.fulfill({
      json: {
        id: "file-image-1",
        original_name: "scan.png",
        content_type: "image/png",
        size: 3,
        sha256: "b".repeat(64),
        source_system: "web-console:smoke-test",
        created_at: "2026-08-31T08:05:00Z",
        expires_at: null,
      },
    });
  });
}

test.beforeEach(async ({ page }) => {
  await installApiMocks(page);
});

test("V4 never flashes login while identity is pending, and menu routes retain the session", async ({ page }) => {
  let releaseIdentity: (() => void) | undefined;
  const pendingIdentity = new Promise<void>(resolve => { releaseIdentity = resolve; });
  let identityChecks = 0;
  await page.route("**/api/v1/auth/me", async route => {
    identityChecks += 1;
    await pendingIdentity;
    await route.fulfill({ json: operatorIdentityFixture() });
  });

  await page.goto("/");
  await expect(page.getByText("กำลังตรวจสอบการเข้าสู่ระบบ")).toBeVisible();
  await expect(page.locator(".v4AuthCard")).toHaveCount(0);
  releaseIdentity?.();
  await expect(page.getByRole("heading", { name: "งานเอกสาร ง่ายขึ้นในที่เดียว" })).toBeVisible();

  // Client navigation must keep the document alive and avoid a second auth bootstrap.
  await page.evaluate(() => { (window as Window & { __pdfHubNavigationProbe?: string }).__pdfHubNavigationProbe = "retained"; });
  const nav = page.getByRole("navigation", { name: "เมนูหลัก" });
  await nav.getByRole("link", { name: "ไฟล์ของฉัน" }).click();
  await expect(page.getByRole("heading", { name: "ไฟล์ทั้งหมด" })).toBeVisible();
  await expect(page.locator(".v4AuthCard")).toHaveCount(0);
  await nav.getByRole("link", { name: "งานประมวลผล" }).click();
  await expect(page.getByRole("heading", { name: "งานของฉัน" })).toBeVisible();
  await nav.getByRole("link", { name: "เครื่องมือ" }).click();
  await expect(page.getByRole("heading", { name: "ค้นหาเครื่องมือ PDF" })).toBeVisible();
  expect(await page.evaluate(() => (window as Window & { __pdfHubNavigationProbe?: string }).__pdfHubNavigationProbe)).toBe("retained");
  expect(identityChecks).toBe(1);
});

test("V4 institutional login explains Google access and keeps readable action text", async ({ page }) => {
  await page.route("**/api/v1/auth/config", route => route.fulfill({ json: {
    ...authConfigFixture,
    oidc: { enabled: true, issuer: "https://accounts.google.com", login_url: "/api/v1/auth/oidc/login" },
    web_console: { auto_login: false },
    institutional: { rcat_only: true, email_domain: "rcat.ac.th" },
  } }));
  await page.route("**/api/v1/auth/me", route => route.fulfill({ status: 401, json: { detail: "Authentication required" } }));
  await page.route("**/web-auth/session", route => route.fulfill({ status: 403 }));
  await page.goto("/tools");

  await expect(page.getByRole("heading", { name: "ยินดีต้อนรับ" })).toBeVisible();
  await expect(page.getByText("@rcat.ac.th")).toBeVisible();
  const button = page.getByRole("button", { name: "เข้าสู่ระบบด้วย Google" });
  await expect(button).toBeVisible();
  const fontSize = await button.evaluate(element => parseFloat(getComputedStyle(element).fontSize));
  expect(fontSize).toBeGreaterThanOrEqual(16);
  const request = page.waitForRequest(req => req.url().includes("/api/v1/auth/oidc/login"));
  await button.click();
  expect(new URL((await request).url()).searchParams.get("return_to")).toBe("/tools");
});

test("V4 authentication errors show retry instead of a misleading sign-in prompt", async ({ page }) => {
  await page.route("**/api/v1/auth/config", route => route.fulfill({ status: 503, json: { detail: "Unavailable" } }));
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "ไม่สามารถเชื่อมต่อระบบบัญชีได้" })).toBeVisible();
  await expect(page.getByRole("button", { name: "ลองเชื่อมต่ออีกครั้ง" })).toBeVisible();
  await expect(page.locator(".v4AuthCard").getByRole("button", { name: "เข้าสู่ระบบด้วย Google" })).toHaveCount(0);
});

test("opens a Web Console session without exposing API-key login", async ({ page }) => {
  await page.goto("/");

  await expect(page.getByLabel("Service API Key")).toHaveCount(0);
  await expect(page.getByLabel("เมนูบัญชี").getByText("Web Console")).toBeVisible();
  await expect(page.locator("#workspace")).toBeVisible();
  await expect(page.locator(".v4PageIntro")).toContainText("งานเอกสาร ง่ายขึ้นในที่เดียว");
  await expect(page.locator(".welcomeHero")).toHaveCount(0);
  await expect(page.locator(".authCard")).toHaveCount(0);
});

test("V4 navigates from tool explorer into a focused tool workspace without long-page sections", async ({ page }) => {
  await page.goto("/");

  await expect(page.getByText("example.pdf", { exact: true })).toBeVisible();
  await page.goto("/tools");
  await page.getByRole("link", { name: /ลายน้ำ/ }).first().click();
  await expect(page).toHaveURL(/\/tools\/watermark$/);
  await expect(page.locator("#workspace-target")).toHaveCount(0);
  await page.getByRole("radio", { name: "example.pdf" }).check();
  await page.getByRole("button", { name: /ตั้งค่าและดำเนินการ/ }).click();

  await expect(page.locator("#workspace-target")).toBeVisible();
  await expect(page.locator(".v3ToolPanel")).toBeVisible();
  await expect(page.locator(".v3ToolPanel")).toContainText("ลายน้ำ PDF");
  await expect(page.locator(".jobsSection")).toHaveCount(0);
  await expect(page.locator(".advancedSection")).toHaveCount(0);

  await page.getByRole("button", { name: "กลับไปเลือกเครื่องมือ" }).click();
  await expect(page).toHaveURL(/\/$/);
  await expect(page.locator(".v3ToolPanel")).toHaveCount(0);
  await expect(page.getByRole("heading", { name: "งานเอกสาร ง่ายขึ้นในที่เดียว" })).toBeVisible();
});

test("tool workspace owns settings and submits the configured watermark payload", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: /example\.pdf/ }).first().click();
  await page.getByRole("button", { name: /ลายน้ำ/ }).click();

  await page.getByLabel("ข้อความ").fill("เอกสารทดสอบ");
  await page.getByLabel("ความโปร่งใส").fill("0.25");

  const requestPromise = page.waitForRequest("**/api/v1/pdf/watermark");
  await page.getByRole("button", { name: "ใส่ลายน้ำ" }).click();
  const request = await requestPromise;

  expect(request.postDataJSON()).toMatchObject({
    file_id: initialFile.id,
    text: "เอกสารทดสอบ",
    opacity: 0.25,
    rotation: 45,
    position: "center",
    margin: 36,
  });
  await expect(page).toHaveURL(/\/jobs\/job-watermark-1$/);
  await expect(page.getByRole("heading", { name: "สถานะงาน PDF" })).toBeVisible();
});

test("propagates the session through preview, job detail, drawer, download and upload", async ({ page }) => {
  const completed = {
    id: "job-compress-1", operation: "compress", status: "completed", progress: 100,
    input_file_ids: [initialFile.id], output_file_id: "file-output-1",
    params: {}, error: null, requested_by: "web-console:smoke-test",
  };
  await page.route("**/api/v1/jobs?limit=50", (route) => route.fulfill({ json: [completed] }));
  await page.route("**/api/v1/jobs/job-compress-1", (route) => route.fulfill({ json: completed }));
  await page.goto("/");

  await expect(page.locator("#workspace")).toBeVisible();
  await page.getByRole("button", { name: /example\.pdf/ }).first().click();
  await expect(page.locator("#workspace-target")).toBeVisible();

  await page.getByRole("button", { name: "ดูตัวอย่าง PDF" }).click();
  await expect(page.getByRole("img", { name: "Preview page 1" })).toBeVisible();

  await page.getByRole("button", { name: /ลดขนาด PDF/ }).click();
  await page.getByRole("button", { name: "บีบอัด PDF" }).click();
  await expect(page).toHaveURL(/\/jobs\/job-compress-1$/);
  await expect(page.getByRole("heading", { name: "สถานะงาน PDF" })).toBeVisible();
  await page.getByRole("button", { name: /งานล่าสุด/ }).click();
  await expect(page.locator(".v3JobDrawer")).toBeVisible();
  await expect(page.locator(".jobInfo").getByText("compress", { exact: true })).toBeVisible();
  await expect(page.locator(".v3JobDrawer .v3JobBadge.completed")).toContainText("100%");

  const downloadPromise = page.waitForEvent("download");
  await page.getByRole("button", { name: "ดาวน์โหลด", exact: true }).click();
  const download = await downloadPromise;
  expect(download.suggestedFilename()).toContain("pdfhub-file-output-1");

  await page.locator(".v3JobDrawer").getByRole("button", { name: "ปิดรายการงานล่าสุด" }).click();
  await page.goto("/");
  await page.locator("#files").setInputFiles({ name: "scan.png", mimeType: "image/png", buffer: Buffer.from([1, 2, 3]) });
  await expect(page.locator("#workspace-target")).toBeVisible();
  await expect(page.locator("#workspace-target strong")).toHaveText("scan.png");
});

test("files is a dedicated route instead of a section in the home page", async ({ page }) => {
  await page.goto("/files");
  await expect(page.getByRole("heading", { name: "ไฟล์ทั้งหมด" })).toBeVisible();
  await expect(page.getByText("example.pdf", { exact: true })).toBeVisible();
  await expect(page.locator(".v3FileLibrary")).toBeVisible();
});

test("files route sends search and filters to the paged server API", async ({ page }) => {
  await page.goto("/files");
  await expect(page.getByText("example.pdf", { exact: true })).toBeVisible();

  const searchRequest = page.waitForRequest((request) => {
    const url = new URL(request.url());
    return url.pathname === "/api/v1/files/library" && url.searchParams.get("q") === "missing";
  });
  await page.getByLabel("ค้นหาชื่อไฟล์").fill("missing");
  await searchRequest;
  await expect(page.getByText("example.pdf", { exact: true })).toHaveCount(0);

  const filterRequest = page.waitForRequest((request) => {
    const url = new URL(request.url());
    return url.pathname === "/api/v1/files/library" && url.searchParams.get("kind") === "pdf";
  });
  await page.getByLabel("ค้นหาชื่อไฟล์").fill("");
  await page.getByLabel("ประเภทไฟล์").selectOption("pdf");
  await filterRequest;
  await expect(page.getByText("example.pdf", { exact: true })).toBeVisible();
});


test("page organizer uses thumbnails instead of the old form wall", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: /example\.pdf/ }).first().click();
  await page.getByRole("button", { name: /จัดหน้า PDF/ }).click();
  await expect(page.locator(".v3PageOrganizer")).toBeVisible();
  await expect(page.locator(".v3PageThumb")).toHaveCount(3);
  await page.getByRole("button", { name: "หมุนหน้า 1" }).click();
  await expect(page.getByRole("button", { name: "บันทึกการจัดหน้า 3 หน้า" })).toBeVisible();
});

test("admin login is a dedicated route and never requests a Service API Key", async ({ page }) => {
  await page.goto("/admin/login");
  await expect(page.getByLabel("Service API Key")).toHaveCount(0);
  await expect(page.getByRole("heading", { name: "ผู้ดูแล RCAT PDF Hub" })).toBeVisible();
  await expect(page.getByText(/Local Admin ยังไม่ได้เปิดใช้/)).toBeVisible();
});


test("admin console exposes effective identity role groups and scopes", async ({ page }) => {
  await page.goto("/admin");

  const access = page.locator(".v3EffectiveAccess");
  await expect(access).toBeVisible();
  await expect(access).toContainText("RCAT Administrator");
  await expect(access).toContainText("oidc");
  await expect(access).toContainText("pdfhub-admins");
  await expect(access).toContainText("admin");
  await expect(access.locator("code")).toHaveText("*");
  await expect(access.locator('input[type="password"]')).toHaveCount(0);
  await expect(access.locator('input[name*="key" i]')).toHaveCount(0);
});


test("completed jobs expose file context and can clear terminal history", async ({ page }) => {
  page.on("dialog", (dialog) => void dialog.accept());
  await page.route("**/api/v1/jobs?limit=50", (route) => route.fulfill({ json: [{
    id: "job-compress-history-1", operation: "compress", status: "completed", progress: 100,
    input_file_ids: [initialFile.id], output_file_id: "file-output-1",
    params: {}, error: null, requested_by: "web-console:smoke-test",
  }] }));
  await page.goto("/");
  await page.getByRole("button", { name: /งานล่าสุด/ }).click();
  const drawer = page.locator(".v3JobDrawer");
  await expect(drawer).toContainText("example.pdf");
  await expect(drawer.getByRole("button", { name: "ล้างประวัติ" })).toBeVisible();
  await drawer.getByRole("button", { name: "ล้างประวัติ" }).click();
  await expect(drawer).toContainText("ยังไม่มีงานประมวลผล");
});

test("files route provides direct download action", async ({ page }) => {
  await page.goto("/files");
  const row = page.locator(".v3LibraryRow").filter({ hasText: "example.pdf" });
  const downloadPromise = page.waitForEvent("download");
  await row.getByRole("button", { name: "ดาวน์โหลด" }).click();
  const download = await downloadPromise;
  expect(download.suggestedFilename()).toContain("example.pdf");
});

test("P7A.1 deep links keep tool intent across navigation, reload, and reject unknown slugs", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: /ลดขนาด PDF/ }).first().click();
  await expect(page).toHaveURL(/\/tools\/compress$/);
  await expect(page.getByRole("heading", { name: "ลดขนาด PDF" })).toBeVisible();
  await expect(page.locator("#workspace-target")).toHaveCount(0);

  await page.reload();
  await expect(page.getByRole("heading", { name: "ลดขนาด PDF" })).toBeVisible();
  await expect(page.locator("#workspace-target")).toHaveCount(0);

  await page.goBack();
  await expect(page.getByRole("heading", { name: "งานเอกสาร ง่ายขึ้นในที่เดียว" })).toBeVisible();
  await page.goForward();
  await expect(page.getByRole("heading", { name: "ลดขนาด PDF" })).toBeVisible();

  await page.getByRole("radio", { name: "example.pdf" }).check();
  await page.getByRole("button", { name: /ตั้งค่าและดำเนินการ/ }).click();
  await expect(page.locator("#workspace-target")).toContainText("example.pdf");
  await expect(page.locator(".v3ToolPanel")).toContainText("ลดขนาด PDF");

  await page.goto("/tools/unknown-tool");
  await expect(page.getByText("404")).toBeVisible();
});

test("P7A.1 file-selected deep links respect the authorized library", async ({ page }) => {
  await page.goto("/tools/compress?file=file-pdf-1");
  await expect(page.locator("#workspace-target")).toContainText("example.pdf");
  await page.reload();
  await expect(page.locator("#workspace-target")).toContainText("example.pdf");

  await page.goto("/tools/compress?file=unowned-file-id");
  await expect(page.locator("#workspace-target")).toHaveCount(0);
  await expect(page.getByRole("heading", { name: "เลือกจากคลังไฟล์" })).toBeVisible();
  await expect(page.getByText("ไฟล์บางรายการไม่อยู่ในคลังไฟล์ที่คุณเข้าถึงได้")).toBeVisible();
});

test("P7B.2 routed merge requires reviewed second input rather than picking a library PDF", async ({ page }) => {
  const otherPdf = { ...initialFile, id: "file-pdf-2", original_name: "unrelated.pdf" };
  await page.route("**/api/v1/files?limit=200&offset=0", (route) => route.fulfill({ json: [initialFile, otherPdf] }));
  await page.goto("/tools/merge-pdf?file=file-pdf-1");

  await expect(page.locator(".v3ToolPanel")).toHaveCount(0);
  await expect(page.getByRole("checkbox", { name: "example.pdf" })).toBeChecked();
  await expect(page.getByRole("checkbox", { name: "unrelated.pdf" })).not.toBeChecked();
  await expect(page.getByRole("button", { name: /ตั้งค่าและดำเนินการ/ })).toBeDisabled();
});

const mergeFiles = ["รายงาน", "สรุปผล", "ภาคผนวก"].map((prefix, index) => ({
  ...initialFile,
  id: `file-pdf-${index + 1}`,
  original_name: `${prefix}_การประชุมครั้งที่_๑๒_ฝ่ายจัดซื้อและบำรุงรักษา_RCAT-AnnualReport2026-FinalRevision03.pdf`,
}));

async function selectMergeFiles(page: Page, scale = 1) {
  await page.route("**/api/v1/files?limit=200&offset=0", route => route.fulfill({ json: mergeFiles }));
  await page.goto("/tools/merge-pdf");
  const next = page.getByRole("button", { name: /ตั้งค่าและดำเนินการ/ });
  await expect(next).toBeDisabled();
  await page.evaluate(value => { document.documentElement.style.fontSize = `${value * 100}%`; }, scale);
  await page.getByRole("searchbox").focus();
  for (const [index, file] of mergeFiles.entries()) {
    const option = page.getByRole("checkbox", { name: file.original_name });
    await page.keyboard.press("Tab");
    await expect(option).toBeFocused();
    await page.keyboard.press("Space");
    await expect(option).toBeChecked();
    expect(await option.evaluate(el => {
      const rect = el.getBoundingClientRect();
      return [rect.top + 1, rect.bottom - 1].every(y =>
        document.elementFromPoint(rect.left + rect.width / 2, y) === el);
    }), `checkbox ${index + 1} must be visible above the ready CTA`).toBe(true);
    if (index === 0) await expect(next).toBeDisabled();
  }
  await expect(next).toBeEnabled();
  await page.evaluate(() => document.fonts.ready);
  return next;
}

async function checkMergeLayout(page: Page, width: number, scale: number) {
  const next = page.locator(".v3IntakeNextAction");
  const rows = page.locator(".v3IntakeReview .v3RecentFile");
  await expect(rows).toHaveCount(3);
  const context = `${width}px at ${scale * 100}%`;
  const issues = await rows.evaluateAll(items => {
    const errors: string[] = [];
    for (const item of items) {
      const row = item.getBoundingClientRect();
      const actions = Array.from(item.querySelectorAll("button"), b => b.getBoundingClientRect());
      if (actions.length !== 3 || actions.some(b => Math.abs(b.top - actions[0].top) > 1)) errors.push("split actions");
      if (actions.some((b, i) => b.width < 44 || b.height < 44 || b.left < row.left || b.right > row.right ||
          b.top < row.top || b.bottom > row.bottom || (i > 0 && b.left < actions[i - 1].right))) errors.push("action bounds");
    }
    const root = document.documentElement;
    if (root.scrollWidth > root.clientWidth) errors.push("document overflow");
    for (const el of document.querySelectorAll<HTMLElement>("#workspace .v3RecentFile strong, .v3IntakeNextAction")) {
      if (!el.clientWidth || el.scrollWidth > el.clientWidth + 1 || el.scrollHeight > el.clientHeight + 1) errors.push("clipped " + el.tagName);
    }
    return errors;
  });
  expect(issues, context).toEqual([]);
  await expect(page.locator("#workspace")).toHaveCSS("font-size", `${17 * scale}px`);
  await expect(page.locator("#workspace h1")).toHaveCSS("font-size", `${(width <= 480 ? 24 : 32) * scale}px`);
  await expect(next).toHaveCSS("font-size", `${16 * scale}px`);
  await expect(page.locator(".v3RecentFile small").first()).toHaveCSS("font-size", `${14 * scale}px`);
  await expect(rows.first().locator("strong")).toHaveCSS("letter-spacing", "normal");
  const search = page.getByRole("searchbox");
  await expect(search).toHaveCSS("height", `${48 * scale}px`);
  await expect(search).toHaveCSS("font-size", `${16 * scale}px`);
  await expect(search).toHaveCSS("font-weight", "400");
  await expect(search).toHaveCSS("line-height", `${27.2 * scale}px`);
  await expect(next).toHaveCSS("font-weight", "600");
  await expect(rows.first().locator("button svg").first()).toHaveCSS("width", `${20 * scale}px`);
  await next.focus();
  for (let step = 0; step < 7; step++) {
    await page.keyboard.press("Tab");
    const reachable = await page.evaluate(() => {
      const active = document.activeElement;
      if (!active?.matches(".v3IntakeReview button[data-action]:focus-visible")) return false;
      const rect = active.getBoundingClientRect();
      return [rect.top + 4, rect.bottom - 4].every(y =>
        document.elementFromPoint(rect.left + rect.width / 2, y)?.closest("button") === active);
    });
    expect(reachable, `${context}, Tab ${step + 1}`).toBe(true);
  }
}

async function mockMergeResult(page: Page, fileIds: string[]) {
  const job = {
    id: "job-merge-review", operation: "merge", status: "queued", progress: 0,
    input_file_ids: fileIds, output_file_id: null, params: {}, error: null, requested_by: "web-console:smoke-test",
  };
  await page.route("**/api/v1/pdf/merge", route => route.fulfill({ json: job }));
  await page.route("**/api/v1/jobs/job-merge-review", route => route.fulfill({
    json: { ...job, status: "completed", progress: 100, output_file_id: "file-output-1" },
  }));
  await page.route("**/api/v1/files/file-output-1", route => route.fulfill({
    json: { ...initialFile, id: "file-output-1", original_name: "merged.pdf" },
  }));
}

const mergeViewports = [
  [1366, 768], [320, 844], [390, 844], [768, 1024], [1024, 844], [1440, 900], [1649, 925],
];
for (const [width, height] of mergeViewports) {
  for (const scale of [1, 2]) {
    test(`UI-C1 Merge PDF layout, keyboard order and mock download at ${width}px / ${scale * 100}%`, async ({ page }) => {
      await page.setViewportSize({ width, height });
      const fileIds = ["file-pdf-2", "file-pdf-1"];
      await mockMergeResult(page, fileIds);
      const next = await selectMergeFiles(page, scale);
      await expect(next).toBeInViewport({ ratio: 1 });
      await checkMergeLayout(page, width, scale);
      const [first, second, third] = mergeFiles.map(file => file.original_name);
      const button = (name: string) => page.getByRole("button", { name, exact: true });
      const names = page.locator(".v3IntakeReview strong");
      await expect(names).toHaveText([first, second, third]);
      await expect(button(`เลื่อน ${first} ขึ้น`)).toBeDisabled();
      await expect(button(`เลื่อน ${third} ลง`)).toBeDisabled();
      await next.focus();
      await page.keyboard.press("Tab");
      await expect(button(`เลื่อน ${first} ลง`)).toBeFocused();
      await page.keyboard.press("Space");
      await expect(names).toHaveText([second, first, third]);
      await expect(button(`เลื่อน ${first} ลง`)).toBeFocused();
      await button(`เลื่อน ${first} ขึ้น`).press("Enter");
      await expect(button(`เลื่อน ${first} ลง`)).toBeFocused();
      await button(`เลื่อน ${second} ขึ้น`).press("Enter");
      await expect(button(`เลื่อน ${second} ลง`)).toBeFocused();
      await button(`นำ ${third} ออก`).press("Space");
      await expect(button(`นำ ${first} ออก`)).toBeFocused();
      await expect(page.getByRole("checkbox", { name: third })).not.toBeChecked();
      await expect(names).toHaveText([second, first]);
      await next.press("Enter");
      await expect(page.locator(".mergeIntake")).toHaveCount(0);
      const request = page.waitForRequest("**/api/v1/pdf/merge");
      await page.getByRole("button", { name: /รวม PDF 2 ไฟล์/ }).click();
      const post = await request;
      expect(post.method()).toBe("POST");
      expect(post.postDataJSON()).toEqual({ file_ids: fileIds });
      await page.getByRole("link", { name: /ดูผลลัพธ์และดาวน์โหลด/ }).click();
      const download = page.waitForEvent("download");
      await button("ดาวน์โหลดผลลัพธ์").click();
      expect((await download).suggestedFilename()).toBe("merged.pdf");
    });
  }
}

test("UI-C1 only Merge intake requests the two local Looped subsets", async ({ page }) => {
  const fonts: string[] = [];
  page.on("request", request => {
    if (request.resourceType() === "font") fonts.push(request.url());
  });
  for (const path of ["/", "/files", "/jobs", "/admin", "/admin/login", "/tools/compress", "/tools/images-to-pdf"]) {
    await page.goto(path);
    await page.locator("main").first().waitFor();
    await page.evaluate(() => document.fonts.ready);
    await expect(page.locator(".mergeIntake, [data-rcat-ui]")).toHaveCount(0);
    expect(fonts, path).toEqual([]);
  }
  await selectMergeFiles(page);
  expect(fonts).toHaveLength(2);
  for (const font of fonts) expect(new URL(font).origin).toBe(new URL(page.url()).origin);
  expect(await page.evaluate(() => Array.from(document.fonts)
    .filter(font => font.family.includes("RCAT Looped") && font.status === "loaded").length)).toBe(2);
});

test("UI-C1 blocked fonts leave a usable mobile fallback", async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 844 });
  await page.route("**/*.woff2", route => route.abort());
  const next = await selectMergeFiles(page);
  expect(await page.evaluate(() => Array.from(document.fonts)
    .filter(font => font.family.includes("RCAT Looped") && font.status === "error").length)).toBe(2);
  expect(await page.locator(".v3RecentFile strong").evaluateAll(elements =>
    elements.every(el => el.scrollWidth <= el.clientWidth + 1 && el.scrollHeight <= el.clientHeight + 1))).toBe(true);
  await page.getByRole("button", { name: `นำ ${mergeFiles[1].original_name} ออก` }).click();
  await next.click();
  await expect(page.locator(".v3MergeList")).toContainText(mergeFiles[2].original_name);
});

test("P7A.2 validates kind and count, reviews exact ordered merge inputs", async ({ page }) => {
  const secondPdf = { ...initialFile, id: "file-pdf-2", original_name: "second.pdf" };
  const image = { ...initialFile, id: "file-image-1", original_name: "scan.png", content_type: "image/png" };
  await page.route("**/api/v1/files?limit=200&offset=0", (route) => route.fulfill({ json: [initialFile, secondPdf, image] }));
  await page.route("**/api/v1/pdf/merge", (route) => route.fulfill({
    json: {
      id: "job-merge-1", operation: "merge", status: "queued", progress: 0,
      input_file_ids: ["file-pdf-2", "file-pdf-1"], output_file_id: null,
      params: {}, error: null, requested_by: "web-console:smoke-test",
    },
  }));

  await page.goto("/tools/merge-pdf");
  await expect(page.getByRole("heading", { name: "รวม PDF" })).toBeVisible();
  await expect(page.getByRole("checkbox", { name: "scan.png" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: /ตั้งค่าและดำเนินการ/ })).toBeDisabled();

  await page.getByRole("checkbox", { name: "example.pdf" }).check();
  await expect(page.getByRole("button", { name: /ตั้งค่าและดำเนินการ/ })).toBeDisabled();
  await page.getByRole("checkbox", { name: "second.pdf" }).check();
  await page.getByRole("button", { name: "เลื่อน second.pdf ขึ้น" }).click();
  await page.getByRole("button", { name: /ตั้งค่าและดำเนินการ/ }).click();

  await expect(page.locator(".v3MergeList")).toContainText("second.pdf");
  await expect(page.locator(".v3MergeList")).toContainText("example.pdf");
  await expect(page.locator(".v3MergeList")).not.toContainText("scan.png");

  const request = page.waitForRequest("**/api/v1/pdf/merge");
  await page.getByRole("button", { name: /รวม PDF 2 ไฟล์/ }).click();
  expect((await request).postDataJSON()).toEqual({ file_ids: ["file-pdf-2", "file-pdf-1"] });
});

test("P7A.2 single-file intake requires explicit choice and rejects other file types", async ({ page }) => {
  const image = { ...initialFile, id: "file-image-2", original_name: "photo.png", content_type: "image/png" };
  await page.route("**/api/v1/files?limit=200&offset=0", (route) => route.fulfill({ json: [image, initialFile] }));
  await page.goto("/tools/compress");

  await expect(page.locator("#workspace-target")).toHaveCount(0);
  await expect(page.getByRole("radio", { name: "photo.png" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: /ตั้งค่าและดำเนินการ/ })).toBeDisabled();
  await page.getByRole("radio", { name: "example.pdf" }).check();
  await page.getByRole("button", { name: /ตั้งค่าและดำเนินการ/ }).click();
  await expect(page.locator("#workspace-target")).toContainText("example.pdf");
});

test("P7A.2 image-to-PDF payload retains reviewed image sequence", async ({ page }) => {
  const first = { ...initialFile, id: "img-1", original_name: "first.png", content_type: "image/png" };
  const second = { ...initialFile, id: "img-2", original_name: "second.png", content_type: "image/png" };
  await page.route("**/api/v1/files?limit=200&offset=0", (route) => route.fulfill({ json: [first, second] }));
  await page.route("**/api/v1/pdf/images-to-pdf", (route) => route.fulfill({
    json: {
      id: "job-img-1", operation: "images-to-pdf", status: "queued", progress: 0,
      input_file_ids: ["img-2", "img-1"], output_file_id: null, params: {},
      error: null, requested_by: "web-console:smoke-test",
    },
  }));

  await page.goto("/tools/images-to-pdf");
  await page.getByRole("checkbox", { name: "first.png" }).check();
  await page.getByRole("checkbox", { name: "second.png" }).check();
  await page.getByRole("button", { name: "เลื่อน second.png ขึ้น" }).click();
  await page.getByRole("button", { name: /ตั้งค่าและดำเนินการ/ }).click();

  const request = page.waitForRequest("**/api/v1/pdf/images-to-pdf");
  await page.getByRole("button", { name: "สร้าง PDF จากภาพ" }).click();
  expect((await request).postDataJSON()).toMatchObject({ file_ids: ["img-2", "img-1"] });
});

test("P7B.1 journey shows explicit intake and configure steps with back navigation", async ({ page }) => {
  await page.goto("/tools/compress");
  const nav = page.getByRole("navigation", { name: "ขั้นตอนการทำงาน" });
  await expect(nav.locator('[aria-current="step"]')).toContainText("เลือกไฟล์");
  await page.getByRole("radio", { name: "example.pdf" }).check();
  await page.getByRole("button", { name: /ตั้งค่าและดำเนินการ/ }).click();
  await expect(nav.locator('[aria-current="step"]')).toContainText("ตั้งค่า");
  await page.locator(".v3DocumentBar .v3BackLink").click();
  await expect(nav.locator('[aria-current="step"]')).toContainText("เลือกไฟล์");

  await page.goto("/tools/archive");
  await expect(page.getByRole("navigation", { name: "ขั้นตอนการทำงาน" })).toContainText("จัดเก็บ");
});

test("P7B.1 synchronous double click creates exactly one backend processing job", async ({ page }) => {
  let requestCount = 0;
  await page.route("**/api/v1/pdf/compress", async (route) => {
    requestCount += 1;
    await new Promise((resolve) => setTimeout(resolve, 180));
    await route.fulfill({
      json: {
        id: "job-compress-guarded", operation: "compress", status: "completed", progress: 100,
        input_file_ids: ["file-pdf-1"], output_file_id: "file-output-1",
        params: {}, error: null, requested_by: "web-console:smoke-test",
      },
    });
  });

  await page.goto("/tools/compress?file=file-pdf-1");
  const button = page.getByRole("button", { name: "บีบอัด PDF" });
  await expect(button).toBeEnabled();
  await button.evaluate((node) => {
    (node as HTMLButtonElement).click();
    (node as HTMLButtonElement).click();
  });
  await expect(page).toHaveURL(/\/jobs\/job-compress-guarded$/);
  expect(requestCount).toBe(1);
  await expect(page.getByRole("heading", { name: "สถานะงาน PDF" })).toBeVisible();
});

test("P7B.2 stamp configuration reuses the reviewed second PDF without reselecting", async ({ page }) => {
  const stamp = { ...initialFile, id: "file-stamp-pdf", original_name: "stamp.pdf" };
  await page.route("**/api/v1/files?limit=200&offset=0", (route) => route.fulfill({ json: [initialFile, stamp] }));
  await page.goto("/tools/pdf-stamp");
  await page.getByRole("checkbox", { name: "example.pdf" }).check();
  await page.getByRole("checkbox", { name: "stamp.pdf" }).check();
  await page.getByRole("button", { name: /ตั้งค่าและดำเนินการ/ }).click();

  await expect(page.getByRole("combobox", { name: "ไฟล์ตราประทับ" })).toHaveValue("file-stamp-pdf");
  await expect(page.getByRole("region", { name: "ไฟล์ที่จะประมวลผล" })).toContainText("stamp.pdf");
  await expect(page.getByRole("button", { name: "ประทับ PDF" })).toBeEnabled();
});

test("P7B.2 archival intake agrees with PDF-only processing requirement", async ({ page }) => {
  const image = { ...initialFile, id: "image-for-archive", original_name: "photo.png", content_type: "image/png" };
  await page.route("**/api/v1/files?limit=200&offset=0", (route) => route.fulfill({ json: [image, initialFile] }));
  await page.goto("/tools/archive");
  await expect(page.getByRole("radio", { name: "photo.png" })).toHaveCount(0);
  await expect(page.getByRole("radio", { name: "example.pdf" })).toBeVisible();
  await expect(page.locator('input[type="file"]')).toHaveAttribute("accept", /application\/pdf/);
});

test("P7C.1 job link survives refresh and renders backend-authoritative state transitions", async ({ page }) => {
  let reads = 0;
  await page.route("**/api/v1/jobs/job-status-1", async (route) => {
    reads += 1;
    const status = reads === 1 ? "queued" : reads === 2 ? "running" : "completed";
    await route.fulfill({ json: {
      id: "job-status-1", operation: "compress", status,
      progress: status === "queued" ? 0 : status === "running" ? 55 : 100,
      input_file_ids: ["file-pdf-1"], output_file_id: status === "completed" ? "file-output-1" : null,
      params: {}, error: null, requested_by: "web-console:smoke-test",
    }});
  });
  await page.goto("/jobs/job-status-1");
  const main = page.getByRole("main", { name: "รายละเอียดงานประมวลผล" });
  await expect(main).toContainText("รอประมวลผล");
  await expect(main).toContainText("กำลังประมวลผล", { timeout: 10000 });
  await expect(main.locator(".v3JobBadge.completed")).toBeVisible({ timeout: 10000 });
  await expect(main.getByRole("progressbar", { name: "ความคืบหน้างาน" })).toHaveCount(0);
  await page.reload();
  await expect(main.locator(".v3JobBadge.completed")).toBeVisible();
});

test("P7C.1 owned job endpoint denies unknown and foreign jobs without disclosing data", async ({ page }) => {
  await page.route("**/api/v1/jobs/job-private-1", async (route) => route.fulfill({ status: 403, json: { detail: "Job belongs to another service" } }));
  await page.goto("/jobs/job-private-1");
  await expect(page.locator(".v3JobDetailCard [role='alert']")).toContainText("ไม่มีสิทธิ์");
  await expect(page.locator(".v3JobDetailCard")).not.toContainText("belongs to another service");
  await page.route("**/api/v1/jobs/job-missing-1", async (route) => route.fulfill({ status: 404, json: { detail: "Job not found" } }));
  await page.goto("/jobs/job-missing-1");
  await expect(page.locator(".v3JobDetailCard [role='alert']")).toContainText("ไม่พบงาน");
});

test("P7C.1 failed jobs allow scoped retry into new durable URL", async ({ page }) => {
  await page.route("**/api/v1/jobs/job-failed-1", async (route) => route.fulfill({ json: {
    id: "job-failed-1", operation: "compress", status: "failed", progress: 100,
    input_file_ids: ["file-pdf-1"], output_file_id: null, params: {},
    error: "worker internal trace", requested_by: "web-console:smoke-test",
  }}));
  await page.route("**/api/v1/jobs/job-failed-1/retry", async (route) => route.fulfill({ status: 202, json: {
    id: "job-retry-2", operation: "compress", status: "queued", progress: 0,
    input_file_ids: ["file-pdf-1"], output_file_id: null, params: {},
    error: null, requested_by: "web-console:smoke-test",
  }}));
  await page.goto("/jobs/job-failed-1");
  await expect(page.locator(".v3JobDetailCard [role='alert']")).toContainText("งานนี้ไม่สำเร็จ");
  await expect(page.getByRole("main")).not.toContainText("worker internal trace");
  page.once("dialog", (dialog) => void dialog.accept());
  await page.getByRole("button", { name: "ลองประมวลผลใหม่" }).click();
  await expect(page).toHaveURL(/\/jobs\/job-retry-2$/);
});

test("P7C.1 transient job fetch error offers manual retry", async ({ page }) => {
  let attempts = 0;
  await page.route("**/api/v1/jobs/job-outage-1", async (route) => {
    attempts += 1;
    if (attempts === 1) { await route.abort("failed"); return; }
    await route.fulfill({ json: {
      id: "job-outage-1", operation: "compress", status: "cancelled", progress: 100,
      input_file_ids: ["file-pdf-1"], output_file_id: null, params: {},
      error: null, requested_by: "web-console:smoke-test",
    }});
  });
  await page.goto("/jobs/job-outage-1");
  await expect(page.locator(".v3JobDetailCard [role='alert']")).toContainText("เชื่อมต่อสถานะงานไม่ได้");
  await page.getByRole("button", { name: "รีเฟรชสถานะ" }).click();
  await expect(page.getByRole("main")).toContainText("ยกเลิกงานแล้ว");
});

test("P7C.2 completed owned output opens durable result and downloads original file name", async ({ page }) => {
  const output = { ...initialFile, id: "file-output-1", original_name: "processed.pdf", size: 7216 };
  await page.route("**/api/v1/jobs/job-result-1", (route) => route.fulfill({ json: {
    id: "job-result-1", operation: "compress", status: "completed", progress: 100,
    input_file_ids: ["file-pdf-1"], output_file_id: "file-output-1",
    params: {}, error: null, requested_by: "web-console:smoke-test",
  } }));
  await page.route("**/api/v1/files/file-output-1", (route) => route.fulfill({ json: output }));
  await page.goto("/jobs/job-result-1");
  await page.getByRole("link", { name: /ดูผลลัพธ์และดาวน์โหลด/ }).click();
  await expect(page).toHaveURL(/\/jobs\/job-result-1\/result$/);
  await expect(page.getByText("processed.pdf")).toBeVisible();
  const downloadPromise = page.waitForEvent("download");
  await page.getByRole("button", { name: "ดาวน์โหลดผลลัพธ์" }).click();
  expect((await downloadPromise).suggestedFilename()).toBe("processed.pdf");
  await page.reload();
  await expect(page.getByRole("button", { name: "ดาวน์โหลดผลลัพธ์" })).toBeEnabled();
});

test("T90 multi-output result downloads owner-scoped image parts and keeps original ZIP", async ({ page }) => {
  const jobId = "job-t90-raster-1";
  const owner = "web-console:smoke-test";
  const bundle = { ...initialFile, id: "file-output-1", original_name: "pages.zip",
    content_type: "application/zip", size: 1300 };
  const part = { file_id: "t90-page-1", role: "part", ordinal: 1,
    file_name: "page-0001.png", content_type: "image/png", size: 700,
    sha256: "b".repeat(64), source_system: owner, expires_at: null };
  const expired = { ...part, file_id: "t90-page-2", ordinal: 2,
    file_name: "page-0002.png", expires_at: "2020-01-01T00:00:00Z" };
  await page.route(`**/api/v1/jobs/${jobId}`, (route) => route.fulfill({ json: {
    id: jobId, operation: "pdf-to-images", status: "completed", progress: 100,
    input_file_ids: ["file-pdf-1"], output_file_id: bundle.id,
    params: {}, error: null, requested_by: owner,
  } }));
  await page.route(`**/api/v1/jobs/${jobId}/artifacts`, (route) => route.fulfill({ json: {
    schema_version: "1.0.0", job_id: jobId, status: "completed",
    requested_by: owner, generated_at: "2026-10-23T00:00:00Z",
    primary_file_id: bundle.id,
    artifacts: [{ file_id: bundle.id, role: "bundle", ordinal: null,
      file_name: bundle.original_name, content_type: bundle.content_type,
      size: bundle.size, sha256: "a".repeat(64), source_system: owner, expires_at: null },
      part, expired],
  } }));
  await page.route("**/api/v1/files/file-output-1", (route) => route.fulfill({ json: bundle }));
  await page.route("**/api/v1/files/file-output-1/download", (route) => route.fulfill({
    status: 200, contentType: "application/zip", body: Buffer.from("PKmockZIP"),
  }));
  await page.route("**/api/v1/files/t90-page-1/download", (route) => route.fulfill({
    status: 200, contentType: "image/png", body: pngPixel,
  }));
  await page.goto(`/jobs/${jobId}/result`);
  await expect(page.getByRole("region", { name: "ดาวน์โหลดไฟล์ย่อย" })).toBeVisible();
  await expect(page.getByText("page-0001.png")).toBeVisible();
  await expect(page.getByRole("button", { name: "ดาวน์โหลดภาพหน้า 2" })).toBeDisabled();
  const pageFile = page.waitForEvent("download");
  await page.getByRole("button", { name: "ดาวน์โหลดภาพหน้า 1" }).click();
  expect((await pageFile).suggestedFilename()).toBe("page-0001.png");
  const zipFile = page.waitForEvent("download");
  await page.getByRole("button", { name: "ดาวน์โหลดผลลัพธ์" }).click();
  expect((await zipFile).suggestedFilename()).toBe("pages.zip");
});

test("T90 legacy completed result still downloads when manifest API is unavailable", async ({ page }) => {
  const jobId = "job-t90-legacy-1";
  await page.route(`**/api/v1/jobs/${jobId}`, (route) => route.fulfill({ json: {
    id: jobId, operation: "compress", status: "completed", progress: 100,
    input_file_ids: ["file-pdf-1"], output_file_id: "file-output-1",
    params: {}, error: null, requested_by: "web-console:smoke-test",
  } }));
  await page.route(`**/api/v1/jobs/${jobId}/artifacts`, (route) => route.fulfill({
    status: 404, json: { detail: "Route not found" },
  }));
  await page.route("**/api/v1/files/file-output-1", (route) => route.fulfill({
    json: { ...initialFile, id: "file-output-1", original_name: "legacy.pdf" },
  }));
  await page.goto(`/jobs/${jobId}/result`);
  await expect(page.getByRole("region", { name: "ดาวน์โหลดไฟล์ย่อย" })).toHaveCount(0);
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "ดาวน์โหลดผลลัพธ์" }).click();
  expect((await download).suggestedFilename()).toBe("legacy.pdf");
});

test("P7C.2 unfinished jobs never expose output metadata or download", async ({ page }) => {
  let fileReads = 0;
  await page.route("**/api/v1/jobs/job-queued-2", (route) => route.fulfill({ json: {
    id: "job-queued-2", operation: "compress", status: "queued", progress: 0,
    input_file_ids: ["file-pdf-1"], output_file_id: "file-output-1",
    params: {}, error: null, requested_by: "web-console:smoke-test",
  } }));
  await page.route("**/api/v1/files/file-output-1", (route) => { fileReads += 1; return route.fulfill({ json: initialFile }); });
  await page.goto("/jobs/job-queued-2/result");
  await expect(page.getByText(/งานนี้ยังไม่เสร็จ/)).toBeVisible();
  await expect(page.getByRole("button", { name: "ดาวน์โหลดผลลัพธ์" })).toHaveCount(0);
  expect(fileReads).toBe(0);
});

test("P7C.2 expired output hides download and identifies retention state", async ({ page }) => {
  await page.route("**/api/v1/jobs/job-expired-2", (route) => route.fulfill({ json: {
    id: "job-expired-2", operation: "compress", status: "completed", progress: 100,
    input_file_ids: ["file-pdf-1"], output_file_id: "file-output-1",
    params: {}, error: null, requested_by: "web-console:smoke-test",
  } }));
  await page.route("**/api/v1/files/file-output-1", (route) => route.fulfill({ json: {
    ...initialFile, id: "file-output-1", expires_at: "2020-01-01T00:00:00Z",
  } }));
  await page.goto("/jobs/job-expired-2/result");
  await expect(page.getByText(/ไฟล์ผลลัพธ์หมดอายุแล้ว/)).toBeVisible();
  await expect(page.getByRole("button", { name: "ดาวน์โหลดผลลัพธ์" })).toHaveCount(0);
});

test("P7C.2 denied job or missing output never leaks backend details", async ({ page }) => {
  await page.route("**/api/v1/jobs/job-denied-2", (route) => route.fulfill({ status: 403, json: { detail: "secret principal owner" } }));
  await page.goto("/jobs/job-denied-2/result");
  await expect(page.locator(".v3JobDetailCard [role='alert']")).toContainText("ไม่มีสิทธิ์");
  await expect(page.getByRole("main")).not.toContainText("secret principal owner");

  await page.route("**/api/v1/jobs/job-no-file-2", (route) => route.fulfill({ json: {
    id: "job-no-file-2", operation: "compress", status: "completed", progress: 100,
    input_file_ids: ["file-pdf-1"], output_file_id: "file-output-1",
    params: {}, error: null, requested_by: "web-console:smoke-test",
  } }));
  await page.route("**/api/v1/files/file-output-1", (route) => route.fulfill({ status: 404, json: { detail: "internal storage path" } }));
  await page.goto("/jobs/job-no-file-2/result");
  await expect(page.locator(".v3JobDetailCard [role='alert']")).toContainText("ไม่พบงานหรือไฟล์");
  await expect(page.getByRole("main")).not.toContainText("internal storage path");
});

test("P7C.2 expired-on-download responds to backend 410 without false success", async ({ page }) => {
  await page.route("**/api/v1/jobs/job-download-410", (route) => route.fulfill({ json: {
    id: "job-download-410", operation: "compress", status: "completed", progress: 100,
    input_file_ids: ["file-pdf-1"], output_file_id: "file-output-1",
    params: {}, error: null, requested_by: "web-console:smoke-test",
  } }));
  await page.route("**/api/v1/files/file-output-1", (route) => route.fulfill({ json: {
    ...initialFile, id: "file-output-1", original_name: "processed.pdf", expires_at: null,
  } }));
  await page.route("**/api/v1/files/file-output-1/download", (route) => route.fulfill({ status: 410, json: { detail: "storage not found" } }));
  await page.goto("/jobs/job-download-410/result");
  await page.getByRole("button", { name: "ดาวน์โหลดผลลัพธ์" }).click();
  await expect(page.locator(".v3JobDetailCard [role='alert']")).toContainText("หมดอายุหรือไม่พร้อมใช้งาน");
  await expect(page.getByRole("main")).not.toContainText("storage not found");
});

test("P7C.3 compatible PDF output chains to a new tool with no reupload", async ({ page }) => {
  const output = { ...initialFile, id: "file-chain-output", original_name: "processed.pdf", size: 7100 };
  let uploads = 0;
  await page.route("**/api/v1/jobs/job-chain-3", (route) => route.fulfill({ json: {
    id: "job-chain-3", operation: "watermark", status: "completed", progress: 100,
    input_file_ids: [initialFile.id], output_file_id: output.id,
    params: {}, error: null, requested_by: "web-console:smoke-test",
  }}));
  await page.route("**/api/v1/files/file-chain-output", (route) => route.fulfill({ json: output }));
  await page.route("**/api/v1/files?limit=200&offset=0", (route) => route.fulfill({ json: [initialFile, output] }));
  await page.route("**/api/v1/files", (route) => {
    if (route.request().method() === "POST") uploads += 1;
    return route.fallback();
  });
  await page.route("**/api/v1/pdf/compress", (route) => route.fulfill({ json: {
    id: "job-chain-3-new", operation: "compress", status: "queued", progress: 0,
    input_file_ids: [output.id], output_file_id: null, params: {},
    error: null, requested_by: "web-console:smoke-test",
  }}));

  await page.goto("/jobs/job-chain-3/result");
  const next = page.getByRole("region", { name: "ทำงานต่อด้วยเครื่องมืออื่น" });
  await expect(next).toBeVisible();
  await next.getByRole("link", { name: /ลดขนาด PDF/ }).click();
  await expect(page).toHaveURL(/\/tools\/compress\?file=file-chain-output$/);
  await expect(page.locator("#workspace-target")).toContainText("processed.pdf");
  const request = page.waitForRequest("**/api/v1/pdf/compress");
  await page.getByRole("button", { name: "บีบอัด PDF" }).click();
  expect((await request).postDataJSON()).toEqual({ file_id: output.id });
  expect(uploads).toBe(0);
});

test("P7C.3 image output offers only compatible follow-on workflows", async ({ page }) => {
  const output = { ...initialFile, id: "file-image-result", original_name: "scan.png", content_type: "image/png" };
  await page.route("**/api/v1/jobs/job-image-chain", (route) => route.fulfill({ json: {
    id: "job-image-chain", operation: "pdf-to-images", status: "completed", progress: 100,
    input_file_ids: [initialFile.id], output_file_id: output.id,
    params: {}, error: null, requested_by: "web-console:smoke-test",
  }}));
  await page.route("**/api/v1/files/file-image-result", (route) => route.fulfill({ json: output }));
  await page.goto("/jobs/job-image-chain/result");
  const next = page.getByRole("region", { name: "ทำงานต่อด้วยเครื่องมืออื่น" });
  await expect(next.getByRole("link", { name: /รูปภาพ → PDF/ })).toBeVisible();
  await expect(next.getByRole("link", { name: /ลดขนาด PDF/ })).toHaveCount(0);
  await expect(next.getByRole("link", { name: /สแกน \/ OCR/ })).toHaveCount(0);
});

test("P7C.3 expired outputs never receive a chaining link", async ({ page }) => {
  await page.route("**/api/v1/jobs/job-expired-chain", (route) => route.fulfill({ json: {
    id: "job-expired-chain", operation: "compress", status: "completed", progress: 100,
    input_file_ids: [initialFile.id], output_file_id: "file-chain-expired",
    params: {}, error: null, requested_by: "web-console:smoke-test",
  }}));
  await page.route("**/api/v1/files/file-chain-expired", (route) => route.fulfill({ json: {
    ...initialFile, id: "file-chain-expired", expires_at: "2020-01-01T00:00:00Z",
  }}));
  await page.goto("/jobs/job-expired-chain/result");
  await expect(page.getByText(/ไฟล์ผลลัพธ์หมดอายุแล้ว/)).toBeVisible();
  await expect(page.getByRole("region", { name: "ทำงานต่อด้วยเครื่องมืออื่น" })).toHaveCount(0);
});

test("P7D.1 My Jobs uses server-filtered owned history with status and pagination", async ({ page }) => {
  const allJobs = Array.from({ length: 22 }, (_, index) => ({
    id: `job-my-${String(index + 1).padStart(2, "0")}`,
    operation: "compress", status: index % 2 === 0 ? "completed" : "failed",
    progress: 100, input_file_ids: [initialFile.id],
    output_file_id: index % 2 === 0 ? "file-output-1" : null,
    params: {}, error: null, requested_by: "web-console:smoke-test",
  }));
  const queries: URL[] = [];
  await page.route("**/api/v1/jobs?limit=21&mine=true**", async (route) => {
    const url = new URL(route.request().url());
    queries.push(url);
    const status = url.searchParams.get("status");
    const filtered = allJobs.filter((job) => !status || job.status === status);
    const offset = Number(url.searchParams.get("offset") || 0);
    await route.fulfill({ json: filtered.slice(offset, offset + 21) });
  });

  await page.goto("/jobs");
  await expect(page.getByRole("heading", { name: "งานของฉัน" })).toBeVisible();
  await expect(page.locator(".v3JobsHistoryRow")).toHaveCount(20);
  await expect(page.getByRole("navigation", { name: "หน้าประวัติงาน" }).getByRole("button", { name: "ถัดไป →" })).toBeEnabled();
  await page.getByRole("navigation", { name: "หน้าประวัติงาน" }).getByRole("button", { name: "ถัดไป →" }).click();
  await expect(page.locator(".v3JobsHistoryRow")).toHaveCount(2);
  await expect(page.getByText("หน้า 2")).toBeVisible();
  await page.getByLabel("กรองสถานะงาน").selectOption("failed");
  await expect(page.locator(".v3JobsHistoryRow")).toHaveCount(11);
  expect(queries.every((url) => url.searchParams.get("mine") === "true")).toBe(true);
  expect(queries.some((url) => url.searchParams.get("status") === "failed")).toBe(true);
  await page.getByRole("link", { name: "ดูรายละเอียด →" }).first().click();
  await expect(page).toHaveURL(/\/jobs\/job-my-/);
});

test("P7D.1 My Jobs also requests mine=true for wildcard Admin identity", async ({ page }) => {
  await page.route("**/api/v1/auth/me", (route) => route.fulfill({ json: operatorIdentityFixture({
    name: "user:admin", display_name: "Administrator",
    roles: ["admin"], scopes: ["*"], is_admin: true,
  }) }));
  const requests: string[] = [];
  await page.route("**/api/v1/jobs?**", async (route) => {
    requests.push(route.request().url());
    await route.fulfill({ json: [] });
  });
  await page.goto("/jobs");
  await expect(page.getByRole("heading", { name: "งานของฉัน" })).toBeVisible();
  await expect(page.getByText("ไม่พบงานในสถานะนี้")).toBeVisible();
  expect(requests.length).toBeGreaterThan(0);
  expect(requests.every((url) => new URL(url).searchParams.get("mine") === "true")).toBe(true);
});

test("P7D.2 library opens a durable owner-checked file route, reloads and chooses a compatible tool", async ({ page }) => {
  await page.route("**/api/v1/files/file-pdf-1", (route) => route.fulfill({ json: initialFile }));
  await page.goto("/files");
  await page.locator(".v3LibraryRow .v3FileOpen").filter({ hasText: "example.pdf" }).click();
  await expect(page).toHaveURL(/\/files\/file-pdf-1$/);
  await expect(page.getByRole("main", { name: "รายละเอียดไฟล์ของฉัน" })).toContainText("example.pdf");
  await page.reload();
  await expect(page.getByRole("region", { name: "เครื่องมือสำหรับไฟล์นี้" })).toBeVisible();
  await page.getByRole("region", { name: "เครื่องมือสำหรับไฟล์นี้" }).getByRole("link", { name: /ลดขนาด PDF/ }).click();
  await expect(page).toHaveURL(/\/tools\/compress\?file=file-pdf-1$/);
  await expect(page.locator("#workspace-target")).toContainText("example.pdf");
});

test("P7D.2 deep link recovers an owned file beyond the bounded workspace list", async ({ page }) => {
  const file = { ...initialFile, id: "file-deep-recovery", original_name: "deep-link.pdf" };
  await page.route("**/api/v1/files?limit=200&offset=0", (route) => route.fulfill({ json: [] }));
  await page.route("**/api/v1/files/file-deep-recovery", (route) => route.fulfill({ json: file }));
  await page.goto("/tools/compress?file=file-deep-recovery");
  await expect(page.locator("#workspace-target")).toContainText("deep-link.pdf");
  await expect(page.getByRole("button", { name: "บีบอัด PDF" })).toBeEnabled();
  await page.reload();
  await expect(page.locator("#workspace-target")).toContainText("deep-link.pdf");
});

test("P7D.2 missing, denied and expired files never offer a tool action", async ({ page }) => {
  await page.route("**/api/v1/files/file-denied-detail", (route) => route.fulfill({
    status: 403, json: { detail: "private storage path" },
  }));
  await page.goto("/files/file-denied-detail");
  await expect(page.getByRole("main", { name: "รายละเอียดไฟล์ของฉัน" }).getByRole("alert")).toContainText("ไม่มีสิทธิ์");
  await expect(page.getByRole("main")).not.toContainText("private storage path");
  await expect(page.getByRole("region", { name: "เครื่องมือสำหรับไฟล์นี้" })).toHaveCount(0);

  await page.route("**/api/v1/files/file-missing-detail", (route) => route.fulfill({
    status: 404, json: { detail: "File not found" },
  }));
  await page.goto("/files/file-missing-detail");
  await expect(page.getByRole("main").getByRole("alert")).toContainText("ไม่พบไฟล์");

  const expired = { ...initialFile, id: "file-expired-detail", expires_at: "2020-01-01T00:00:00Z" };
  await page.route("**/api/v1/files/file-expired-detail", (route) => route.fulfill({ json: expired }));
  await page.goto("/files/file-expired-detail");
  await expect(page.getByRole("main", { name: "รายละเอียดไฟล์ของฉัน" })).toContainText("ไฟล์หมดอายุแล้ว");
  await expect(page.getByRole("region", { name: "เครื่องมือสำหรับไฟล์นี้" })).toHaveCount(0);

  await page.route("**/api/v1/files?limit=200&offset=0", (route) => route.fulfill({ json: [expired] }));
  await page.goto("/tools/compress?file=file-expired-detail");
  await expect(page.getByRole("main", { name: "รายละเอียดไฟล์ของฉัน" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: /ตั้งค่าและดำเนินการ/ })).toBeDisabled();
});

test("P7E.1 Admin navigation isolates six purpose-specific areas with stable deep links", async ({ page }) => {
  await page.goto("/admin");
  const nav = page.getByRole("navigation", { name: "เมนูผู้ดูแลระบบ" });
  await expect(nav.getByRole("link")).toHaveCount(6);
  await expect(nav.getByRole("link", { name: /ภาพรวม/ })).toHaveAttribute("aria-current", "page");
  await expect(page.locator(".v3AdminOverview")).toBeVisible();
  await expect(page.getByRole("heading", { name: "Service Keys และ Policies" })).toHaveCount(0);

  await nav.getByRole("link", { name: /งานประมวลผล/ }).click();
  await expect(page).toHaveURL(/\/admin\?section=jobs$/);
  await expect(page.getByRole("region", { name: "ข้อมูลคิวงานของระบบ" })).toContainText("คิวและงานประมวลผล");
  await expect(page.getByRole("heading", { name: "สร้าง Service Key" })).toHaveCount(0);
  await page.reload();
  await expect(page.getByRole("navigation", { name: "เมนูผู้ดูแลระบบ" }).getByRole("link", { name: /งานประมวลผล/ })).toHaveAttribute("aria-current", "page");

  await page.getByRole("navigation", { name: "เมนูผู้ดูแลระบบ" }).getByRole("link", { name: /สิทธิ์เข้าถึง/ }).click();
  await expect(page.locator(".v3EffectiveAccess")).toBeVisible();
  await expect(page.getByRole("heading", { name: "Service Keys และ Policies" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Webhook Delivery / DLQ" })).toHaveCount(0);

  await page.goto("/admin?section=storage");
  await expect(page.getByRole("region", { name: "สถานะพื้นที่จัดเก็บ" })).toContainText("Retention");
  await expect(page.getByRole("button", { name: "Reconcile" })).toHaveCount(0);

  await page.goto("/admin?section=diagnostics");
  await expect(page.locator(".v3Diagnostics")).toBeVisible();
  await expect(page.getByRole("heading", { name: "Audit Trail" })).toBeVisible();

  await page.goto("/admin?section=integrations");
  await expect(page.getByRole("heading", { name: "Webhook Delivery / DLQ" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "สร้าง Service Key" })).toHaveCount(0);

  await page.goto("/admin?section=unknown");
  await expect(page.getByRole("navigation", { name: "เมนูผู้ดูแลระบบ" }).getByRole("link", { name: /ภาพรวม/ })).toHaveAttribute("aria-current", "page");
});

test("P7E.1 non-admin principal cannot see Admin areas or privileged panels", async ({ page }) => {
  await page.route("**/api/v1/auth/me", (route) => route.fulfill({
    json: operatorIdentityFixture({ name: "user:viewer", roles: ["viewer"], scopes: ["files:read", "jobs:read"], is_admin: false }),
  }));
  await page.goto("/admin?section=access");
  await expect(page.getByText("บัญชีนี้ไม่มีสิทธิ์ผู้ดูแล")).toBeVisible();
  await expect(page.getByRole("navigation", { name: "เมนูผู้ดูแลระบบ" })).toHaveCount(0);
  await expect(page.getByRole("heading", { name: "สร้าง Service Key" })).toHaveCount(0);
});

test("P7E.2 Admin Overview identifies actionable failures and links to responsible areas", async ({ page }) => {
  let healthy = false;
  await page.route("**/api/v1/admin/status", (route) => route.fulfill({ json: {
    database_ok: healthy, redis_ok: healthy, workers: healthy ? 2 : 0, queue_depth: 4,
    storage_backend: "local", storage_write_ok: healthy, gotenberg_ok: healthy,
    data_dir: "/data", disk: { total: 1024 * 1024 * 1024, used: 100, free: 1024 * 1024 },
    pdfhub_bytes: 2048, files: 3,
    jobs: { queued: 4, running: 0, completed: 2, failed: 0, cancelled: 0 },
    retention_hours: 24, cleanup_temporary_hours: 6,
    clamav_enabled: true, paperless_enabled: false,
    tools: { qpdf: healthy, gs: true },
    auth: { local_admin: false, oidc: true, ldap: false, web_console_auto_login: false },
    principal: "user:admin@example.org",
  } }));
  await page.goto("/admin?section=overview");
  const issues = page.getByRole("region", { name: "รายการตรวจสอบที่ควรดำเนินการ" });
  await expect(issues).toContainText("Database ตอบสนองผิดปกติ");
  await expect(issues).toContainText("Redis / คิวงานไม่พร้อม");
  await expect(issues).toContainText("Storage เขียนข้อมูลไม่ได้");
  await expect(issues).toContainText("มีงานรอแต่ไม่มี Worker");
  await expect(issues).toContainText("เครื่องมือประมวลผลไม่พร้อม");
  await expect(issues.getByRole("link", { name: "ไปตรวจสอบ →" })).toHaveCount(5);
  healthy = true;
  await page.getByRole("button", { name: "ตรวจสถานะใหม่" }).click();
  await expect(issues).toContainText("ไม่พบความผิดปกติจากข้อมูลสถานะที่ระบบตรวจสอบได้");
  await expect(issues.getByRole("link", { name: "ไปตรวจสอบ →" })).toHaveCount(0);
});

test("P7E.2 failed Admin status read offers safe retry instead of perpetual loading", async ({ page }) => {
  let calls = 0;
  await page.route("**/api/v1/admin/status", (route) => {
    calls += 1;
    if (calls === 1) return route.fulfill({ status: 503, json: { detail: "internal DB hostname" } });
    return route.fulfill({ json: {
      database_ok: true, redis_ok: true, workers: 1, queue_depth: 0,
      storage_backend: "local", storage_write_ok: true, gotenberg_ok: true, data_dir: "/data",
      disk: { total: 1000000, used: 10, free: 999990 },
      pdfhub_bytes: 2048, files: 1, jobs: { queued: 0, running: 0, completed: 0, failed: 0, cancelled: 0 },
      retention_hours: 24, cleanup_temporary_hours: 6, clamav_enabled: true, paperless_enabled: false,
      tools: { qpdf: true }, auth: {}, principal: "user:admin@example.org",
    } });
  });
  await page.goto("/admin?section=overview");
  const overviewAlert = page.locator(".v3AdminOverviewScreen [role='alert']");
  await expect(overviewAlert).toContainText("อ่านสถานะระบบไม่ได้");
  await expect(page.getByRole("main")).not.toContainText("internal DB hostname");
  await page.getByRole("button", { name: "ตรวจสถานะใหม่" }).click();
  await expect(page.locator(".v3AdminOverview")).toBeVisible();
  await expect(overviewAlert).toHaveCount(0);
});

test("P7F.1 Admin triage is read-only, paginated, scoped to safe fields and server-filtered", async ({ page }) => {
  const jobs = Array.from({ length: 27 }, (_, idx) => ({
    id: `triage-${String(idx).padStart(2, "0")}`,
    operation: idx % 2 ? "ocr" : "compress",
    status: idx % 2 ? "running" : "failed",
    progress: idx,
    created_at: "2026-10-09T07:00:00Z",
    started_at: null, finished_at: null,
    failure_recorded: idx % 2 === 0,
  }));
  const readUrls: URL[] = [];
  await page.route("**/api/v1/admin/jobs/triage?**", async (route) => {
    const url = new URL(route.request().url());
    readUrls.push(url);
    const filtered = jobs.filter((j) =>
      (!url.searchParams.has("status") || j.status === url.searchParams.get("status"))
      && (!url.searchParams.has("operation") || j.operation === url.searchParams.get("operation"))
    );
    const offset = Number(url.searchParams.get("offset") || 0);
    const limit = Number(url.searchParams.get("limit") || 25);
    await route.fulfill({ json: {
      items: filtered.slice(offset, offset + limit), limit, offset,
      has_more: filtered.length > offset + limit,
    } });
  });

  await page.goto("/admin?section=jobs");
  const section = page.getByRole("region", { name: "รายการงานสำหรับวิเคราะห์ปัญหา" });
  await expect(section).toBeVisible();
  await expect(section.locator(".v3AdminTriageRow")).toHaveCount(25);
  await expect(section).not.toContainText("secret-file-id");
  await expect(section).not.toContainText("user:alice");
  await expect(section.getByRole("button", { name: /Retry|Cancel|Repair/ })).toHaveCount(0);
  await section.getByRole("navigation", { name: "หน้ารายการงานระดับผู้ดูแล" }).getByRole("button", { name: "ถัดไป →" }).click();
  await expect(section.locator(".v3AdminTriageRow")).toHaveCount(2);
  await section.getByLabel("กรองสถานะงานของระบบ").selectOption("failed");
  await expect(section.locator(".v3AdminTriageRow")).toHaveCount(14);
  await section.getByLabel("กรองประเภทงาน").fill("compress");
  await section.getByRole("button", { name: "ใช้ตัวกรอง" }).click();
  await expect(section.locator(".v3AdminTriageRow")).toHaveCount(14);
  expect(readUrls.some((url) => url.searchParams.get("status") === "failed")).toBe(true);
  expect(readUrls.some((url) => url.searchParams.get("operation") === "compress")).toBe(true);
  expect(readUrls.every((url) => url.searchParams.get("limit") === "25")).toBe(true);
  expect(readUrls.every((url) => !url.searchParams.has("mine"))).toBe(true);
});

test("P7F.1 triage denial and audit failure never reveal raw response or enable actions", async ({ page }) => {
  await page.route("**/api/v1/admin/jobs/triage?**", async (route) => route.fulfill({
    status: 503, json: { detail: "secret audit file path" },
  }));
  await page.goto("/admin?section=jobs");
  const section = page.getByRole("region", { name: "รายการงานสำหรับวิเคราะห์ปัญหา" });
  await expect(section.getByRole("alert")).toContainText("ไม่สามารถอ่านรายการงาน");
  await expect(section).not.toContainText("secret audit file path");
  await expect(section.getByRole("button", { name: /Retry|Cancel|Repair/ })).toHaveCount(0);

  await page.route("**/api/v1/auth/me", async (route) => route.fulfill({
    json: operatorIdentityFixture({
      name: "user:viewer", roles: ["viewer"], scopes: ["jobs:read"], is_admin: false,
    }),
  }));
  await page.goto("/admin?section=jobs");
  await expect(page.getByRole("navigation", { name: "เมนูผู้ดูแลระบบ" })).toHaveCount(0);
  await expect(page.getByRole("region", { name: "รายการงานสำหรับวิเคราะห์ปัญหา" })).toHaveCount(0);
});

test("P7F.2 job cancellation requires confirmation and declines without API mutation", async ({ page }) => {
  let calls = 0;
  await page.route("**/api/v1/jobs/job-confirm-cancel", (route) => route.fulfill({ json: {
    id: "job-confirm-cancel", operation: "compress", status: calls ? "cancelled" : "queued", progress: 0,
    input_file_ids: ["file-pdf-1"], output_file_id: null, params: {},
    error: null, requested_by: "web-console:smoke-test",
  } }));
  await page.route("**/api/v1/jobs/job-confirm-cancel/cancel", (route) => {
    calls += 1;
    return route.fulfill({ json: {
      id: "job-confirm-cancel", operation: "compress", status: "cancelled", progress: 100,
      input_file_ids: ["file-pdf-1"], output_file_id: null, params: {},
      error: null, requested_by: "web-console:smoke-test",
    } });
  });

  await page.goto("/jobs/job-confirm-cancel");
  await expect(page.getByRole("button", { name: "ยกเลิกงาน" })).toBeVisible();
  page.once("dialog", (dialog) => void dialog.dismiss());
  await page.getByRole("button", { name: "ยกเลิกงาน" }).click();
  expect(calls).toBe(0);
  page.once("dialog", (dialog) => void dialog.accept());
  await page.getByRole("button", { name: "ยกเลิกงาน" }).click();
  await expect(page.getByRole("main")).toContainText("ยกเลิกงานแล้ว");
  expect(calls).toBe(1);
});

test("P7G.1 Admin Access shows effective role, scopes and quotas without credentials", async ({ page }) => {
  await page.route("**/api/v1/auth/me", (route) => route.fulfill({ json: {
    name: "user:admin@example.org", display_name: "RCAT Administrator", subject: "institution-admin",
    groups: ["pdfhub-admins"], roles: ["admin"], scopes: ["*"], auth_source: "oidc",
    is_admin: true, rate_limit_per_minute: 120, daily_job_limit: 500,
    max_storage_mb: 2048, quota_exempt: false,
  }}));
  await page.goto("/admin?section=access");
  const region = page.getByRole("region", { name: "โควตาที่มีผลจริง" });
  await expect(region).toContainText("120");
  await expect(region).toContainText("500");
  await expect(region).toContainText("2,048");
  await expect(page.locator(".v3EffectiveScopes")).toContainText("*");
  await expect(page.locator(".v3EffectiveAccess")).toContainText("admin");
  await expect(page.locator(".v3EffectiveAccess")).not.toContainText("password");
  await expect(page.locator(".v3EffectiveAccess")).not.toContainText("api_key");
});

test("P7G.1 bootstrap exemption is explicitly distinguished from a zero-valued limit", async ({ page }) => {
  await page.route("**/api/v1/auth/me", (route) => route.fulfill({ json: {
    name: "bootstrap-admin", display_name: "Bootstrap Admin", subject: null,
    groups: [], roles: ["admin"], scopes: ["*"], auth_source: "bootstrap",
    is_admin: true, rate_limit_per_minute: 0, daily_job_limit: 0,
    max_storage_mb: 0, quota_exempt: true,
  }}));
  await page.goto("/admin?section=access");
  const region = page.getByRole("region", { name: "โควตาที่มีผลจริง" });
  await expect(region.getByText("ไม่จำกัด")).toHaveCount(3);
  await expect(region).toContainText("ยกเว้นข้อจำกัดสำหรับ Bootstrap");
});

test("P7G.2 Storage health is manually initiated and never displays paths or file identities", async ({ page }) => {
  let scans = 0;
  await page.route("**/api/v1/admin/storage/health", async (route) => {
    scans += 1;
    await route.fulfill({ json: {
      dry_run: true, backend: "local", database_records: 12, storage_objects: 11,
      issue_count: 4, healthy: false,
      category_counts: { missing_object: 3, orphan_object: 1 },
      // Response must never include object paths. The API type excludes them.
    } });
  });
  await page.goto("/admin?section=storage");
  const section = page.getByRole("region", { name: "ตรวจสอบความสอดคล้องของ Storage" });
  await expect(section).toBeVisible();
  expect(scans).toBe(0);
  await section.getByRole("button", { name: "ตรวจสอบความสอดคล้อง" }).click();
  await expect(section).toContainText("พบรายการผิดปกติ 4 รายการ");
  await expect(section).toContainText("ไฟล์ใน Metadata");
  await expect(section).toContainText("มี Metadata แต่หาไฟล์ไม่พบ");
  await expect(section).toContainText("3");
  expect(scans).toBe(1);
  await expect(section).not.toContainText("/data/");
  await expect(section).not.toContainText("stored_name");
  await expect(section.getByRole("button", { name: /Repair|Delete|Fix/ })).toHaveCount(0);
});

test("P7G.2 Storage health denial and audit outages are presented without raw internals", async ({ page }) => {
  await page.route("**/api/v1/admin/storage/health", async (route) => {
    await route.fulfill({ status: 503, json: { detail: "sensitive audit path /data/private" } });
  });
  await page.goto("/admin?section=storage");
  const section = page.getByRole("region", { name: "ตรวจสอบความสอดคล้องของ Storage" });
  await section.getByRole("button", { name: "ตรวจสอบความสอดคล้อง" }).click();
  await expect(section.getByRole("alert")).toContainText("ตรวจสอบ Storage ไม่สำเร็จ");
  await expect(section).not.toContainText("/data/private");
});

test("P7G.2 revoking a service key requires explicit confirmation", async ({ page }) => {
  let active = true;
  let revocations = 0;
  const record = () => ({
    id: "service-key-1", name: "lab-service",
    scopes: ["files:read"], active,
    policy: { service_name: "lab-service", rate_limit_per_minute: 10,
      daily_job_limit: 20, max_storage_mb: 300, webhook_url: null },
  });
  await page.route("**/api/v1/admin/api-keys", (route) => route.fulfill({ json: [record()] }));
  await page.route("**/api/v1/admin/audit?limit=100", (route) => route.fulfill({ json: [] }));
  await page.route("**/api/v1/admin/webhook-deliveries?limit=100", (route) => route.fulfill({ json: [] }));
  await page.route("**/api/v1/admin/api-keys/service-key-1", (route) => {
    revocations += 1;
    active = false;
    return route.fulfill({ json: record() });
  });
  await page.goto("/admin?section=access");
  await page.getByRole("button", { name: "โหลดข้อมูล Admin" }).click();
  await expect(page.getByText("lab-service", { exact: true })).toBeVisible();
  page.once("dialog", (dialog) => void dialog.dismiss());
  await page.getByRole("button", { name: "Revoke" }).click();
  expect(revocations).toBe(0);
  page.once("dialog", (dialog) => void dialog.accept());
  await page.getByRole("button", { name: "Revoke" }).click();
  await expect(page.getByText("REVOKED", { exact: true })).toBeVisible();
  expect(revocations).toBe(1);
});

test("P7G.2 webhook replay requires consent and never displays raw delivery error", async ({ page }) => {
  let replays = 0;
  let state = "dead";
  const delivery = () => ({
    id: "delivery-integration-1", job_id: "job-private-1",
    service_name: "lab-service", event: "job.completed",
    status: state, attempt_count: 3, max_attempts: 5,
    last_status_code: 503, last_error: "secret /data/storage/private-key",
    updated_at: "2026-10-09T07:00:00Z",
  });
  await page.route("**/api/v1/admin/api-keys", (route) => route.fulfill({ json: [] }));
  await page.route("**/api/v1/admin/audit?limit=100", (route) => route.fulfill({ json: [] }));
  await page.route("**/api/v1/admin/webhook-deliveries?limit=100", (route) => route.fulfill({ json: [delivery()] }));
  await page.route("**/api/v1/admin/webhook-deliveries/delivery-integration-1/retry", (route) => {
    replays += 1;
    state = "queued";
    return route.fulfill({ json: delivery() });
  });
  await page.goto("/admin?section=integrations");
  await page.getByRole("button", { name: "โหลดข้อมูล Admin" }).click();
  await expect(page.getByRole("button", { name: "Replay" })).toBeVisible();
  await expect(page.getByRole("main")).not.toContainText("secret /data/storage/private-key");
  page.once("dialog", (dialog) => void dialog.dismiss());
  await page.getByRole("button", { name: "Replay" }).click();
  expect(replays).toBe(0);
  page.once("dialog", (dialog) => void dialog.accept());
  await page.getByRole("button", { name: "Replay" }).click();
  await expect(page.getByText("QUEUED", { exact: true })).toBeVisible();
  expect(replays).toBe(1);
});

test("P7G.2 updating a service policy is not submitted before confirmation", async ({ page }) => {
  let updates = 0;
  let perMinute = 10;
  const record = () => ({
    id: "service-key-2", name: "quota-service", active: true,
    scopes: ["files:read"],
    policy: { service_name: "quota-service", rate_limit_per_minute: perMinute,
      daily_job_limit: 20, max_storage_mb: 300, webhook_url: null },
  });
  await page.route("**/api/v1/admin/api-keys", (route) => route.fulfill({ json: [record()] }));
  await page.route("**/api/v1/admin/audit?limit=100", (route) => route.fulfill({ json: [] }));
  await page.route("**/api/v1/admin/webhook-deliveries?limit=100", (route) => route.fulfill({ json: [] }));
  await page.route("**/api/v1/admin/service-policies/quota-service", (route) => {
    updates += 1;
    perMinute = 50;
    return route.fulfill({ json: record().policy });
  });
  await page.goto("/admin?section=access");
  await page.getByRole("button", { name: "โหลดข้อมูล Admin" }).click();
  await page.getByRole("button", { name: "Policy" }).click();
  await page.getByRole("main").getByLabel("Requests/min").fill("50");
  page.once("dialog", (dialog) => void dialog.dismiss());
  await page.getByRole("button", { name: "บันทึก Policy" }).click();
  expect(updates).toBe(0);
  page.once("dialog", (dialog) => void dialog.accept());
  await page.getByRole("button", { name: "บันทึก Policy" }).click();
  await expect(page.getByRole("main")).toContainText("บันทึก policy ของ quota-service แล้ว");
  expect(updates).toBe(1);
});

test("P7H.1 user journey survives queued-to-complete refresh, result reload and zero-reupload chaining", async ({ page }) => {
  const output = { ...initialFile, id: "file-h1-output", original_name: "watermarked.pdf", size: 6251 };
  let jobState: "queued" | "completed" = "queued";
  let uploads = 0;
  let originalSubmits = 0;
  let chainedSubmits = 0;
  await page.route("**/api/v1/files?limit=200&offset=0", (route) => route.fulfill({ json: [initialFile, output] }));
  await page.route("**/api/v1/files", (route) => {
    if (route.request().method() === "POST") uploads += 1;
    return route.fallback();
  });
  await page.route("**/api/v1/pdf/watermark", (route) => {
    originalSubmits += 1;
    return route.fulfill({ json: {
      id: "job-h1-start", operation: "watermark", status: "queued", progress: 0,
      input_file_ids: [initialFile.id], output_file_id: null,
      params: {}, error: null, requested_by: "web-console:smoke-test",
    } });
  });
  await page.route("**/api/v1/jobs/job-h1-start", (route) => route.fulfill({ json: {
    id: "job-h1-start", operation: "watermark", status: jobState,
    progress: jobState === "queued" ? 0 : 100,
    input_file_ids: [initialFile.id],
    output_file_id: jobState === "completed" ? output.id : null,
    params: {}, error: null, requested_by: "web-console:smoke-test",
  } }));
  await page.route("**/api/v1/files/file-h1-output", (route) => route.fulfill({ json: output }));
  await page.route("**/api/v1/pdf/compress", (route) => {
    chainedSubmits += 1;
    return route.fulfill({ json: {
      id: "job-h1-next", operation: "compress", status: "queued", progress: 0,
      input_file_ids: [output.id], output_file_id: null,
      params: {}, error: null, requested_by: "web-console:smoke-test",
    } });
  });

  await page.goto("/tools/watermark");
  await page.getByRole("radio", { name: "example.pdf" }).check();
  await page.getByRole("button", { name: /ตั้งค่าและดำเนินการ/ }).click();
  await page.getByLabel("ข้อความ").fill("P7 H1 user journey");
  await page.getByRole("button", { name: "ใส่ลายน้ำ" }).click();
  await expect(page).toHaveURL(/\/jobs\/job-h1-start$/);
  await expect(page.getByRole("main")).toContainText("รอประมวลผล");
  expect(originalSubmits).toBe(1);
  jobState = "completed";
  await page.reload();
  await expect(page.getByRole("link", { name: /ดูผลลัพธ์และดาวน์โหลด/ })).toBeVisible();
  await page.getByRole("link", { name: /ดูผลลัพธ์และดาวน์โหลด/ }).click();
  await expect(page).toHaveURL(/\/jobs\/job-h1-start\/result$/);
  await expect(page.getByText("watermarked.pdf")).toBeVisible();
  await page.reload();
  await expect(page.getByText("watermarked.pdf")).toBeVisible();
  const followOn = page.getByRole("region", { name: "ทำงานต่อด้วยเครื่องมืออื่น" });
  await followOn.getByRole("link", { name: /ลดขนาด PDF/ }).click();
  await expect(page).toHaveURL(/\/tools\/compress\?file=file-h1-output$/);
  await expect(page.locator("#workspace-target")).toContainText("watermarked.pdf");
  const nextRequest = page.waitForRequest("**/api/v1/pdf/compress");
  await page.getByRole("button", { name: "บีบอัด PDF" }).click();
  expect((await nextRequest).postDataJSON()).toEqual({ file_id: output.id });
  expect(chainedSubmits).toBe(1);
  expect(uploads).toBe(0);
});


test("Office intake puts the enabled continue action in view on desktop and advances to step 2", async ({ page }) => {
  await page.setViewportSize({ width: 1649, height: 925 });
  const office = {
    ...initialFile,
    id: "office-docx-1",
    original_name: "Online_RMS_21_2569_final.docx",
    content_type: "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
  };
  await page.route("**/api/v1/files?limit=200&offset=0", (route) => route.fulfill({ json: [office] }));
  await page.goto("/tools/office-to-pdf");

  const next = page.getByRole("button", { name: /ตั้งค่าและดำเนินการ/ });
  await expect(next).toBeDisabled();
  await page.getByRole("radio", { name: office.original_name }).check();
  await expect(next).toBeEnabled();

  const position = await next.boundingBox();
  expect(position).not.toBeNull();
  expect(position!.y + position!.height, "Continue action must be visible at the screenshot viewport height").toBeLessThanOrEqual(925);

  await next.click();
  await expect(page.locator("#workspace-target")).toContainText(office.original_name);
  await expect(page.getByRole("navigation", { name: "ขั้นตอนการทำงาน" }).locator('[aria-current="step"]')).toContainText("ตั้งค่า");
  await expect.poll(() => page.evaluate(() => window.scrollY)).toBe(0);
});

test("Office intake keeps one reachable next-step action fixed on mobile until confirmed", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  const office = {
    ...initialFile,
    id: "office-docx-mobile",
    original_name: "thai-document.docx",
    content_type: "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
  };
  await page.route("**/api/v1/files?limit=200&offset=0", (route) => route.fulfill({ json: [office] }));
  await page.goto("/tools/office-to-pdf");
  await page.getByRole("radio", { name: office.original_name }).check();

  const next = page.getByRole("button", { name: /ตั้งค่าและดำเนินการ/ });
  await expect(next).toBeEnabled();
  await expect(next).toHaveCSS("position", "fixed");
  expect(await next.count()).toBe(1);
  const position = await next.boundingBox();
  expect(position).not.toBeNull();
  expect(position!.y + position!.height).toBeLessThanOrEqual(844);
  expect(position!.x).toBeGreaterThanOrEqual(0);

  await next.click();
  await expect(page.locator("#workspace-target")).toContainText(office.original_name);
  await expect(page.getByRole("navigation", { name: "ขั้นตอนการทำงาน" }).locator('[aria-current="step"]')).toContainText("ตั้งค่า");
  expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(1);
});

test("completed Office job downloads PDF directly from status with visible high-contrast action", async ({ page }) => {
  const file = { ...initialFile, id: "office-output-1", original_name: "converted-office.pdf", size: 12110 };
  await page.route("**/api/v1/jobs/office-completed-1", (route) => route.fulfill({ json: {
    id: "office-completed-1", operation: "office-to-pdf", status: "completed", progress: 100,
    input_file_ids: ["office-original-1"], output_file_id: file.id,
    params: {}, error: null, requested_by: "web-console:smoke-test",
  } }));
  await page.route("**/api/v1/files/office-output-1", (route) => route.fulfill({ json: file }));
  await page.route("**/api/v1/files/office-output-1/download", (route) =>
    route.fulfill({ status: 200, contentType: "application/pdf", body: "%PDF-1.4\n%%EOF\n" }));
  await page.setViewportSize({ width: 1649, height: 925 });
  await page.goto("/jobs/office-completed-1");

  const downloadButton = page.getByRole("button", { name: "ดาวน์โหลด PDF" });
  await expect(downloadButton).toBeVisible();
  await expect(downloadButton).toBeEnabled();
  const display = await downloadButton.evaluate((element) => ({
    background: getComputedStyle(element).backgroundImage,
    color: getComputedStyle(element).color,
    rect: element.getBoundingClientRect().toJSON(),
  }));
  expect(display.background).not.toBe("none");
  expect(display.rect.bottom, "Action must be visible within screenshot viewport").toBeLessThanOrEqual(925);
  await expect(page.getByRole("link", { name: /ดูผลลัพธ์และดาวน์โหลด/ })).toBeVisible();

  const event = page.waitForEvent("download");
  await downloadButton.click();
  expect((await event).suggestedFilename()).toBe("converted-office.pdf");
  await expect(downloadButton).toBeEnabled();
});

test("job status never offers direct download for running or failed jobs", async ({ page }) => {
  await page.route("**/api/v1/jobs/job-running-direct", (route) => route.fulfill({ json: {
    id: "job-running-direct", operation: "office-to-pdf", status: "running", progress: 55,
    input_file_ids: ["docx-1"], output_file_id: "office-output-1",
    params: {}, error: null, requested_by: "web-console:smoke-test",
  } }));
  await page.goto("/jobs/job-running-direct");
  await expect(page.getByRole("progressbar", { name: "ความคืบหน้างาน" })).toBeVisible();
  await expect(page.getByRole("button", { name: "ดาวน์โหลด PDF" })).toHaveCount(0);
  await page.route("**/api/v1/jobs/job-failed-direct", (route) => route.fulfill({ json: {
    id: "job-failed-direct", operation: "office-to-pdf", status: "failed", progress: 100,
    input_file_ids: ["docx-1"], output_file_id: null,
    params: {}, error: null, requested_by: "web-console:smoke-test",
  } }));
  await page.goto("/jobs/job-failed-direct");
  await expect(page.getByRole("button", { name: "ลองประมวลผลใหม่" })).toBeVisible();
  await expect(page.getByRole("button", { name: "ดาวน์โหลด PDF" })).toHaveCount(0);
});

test("job status hides direct download for inaccessible or expired output", async ({ page }) => {
  await page.route("**/api/v1/jobs/job-status-expired", (route) => route.fulfill({ json: {
    id: "job-status-expired", operation: "office-to-pdf", status: "completed", progress: 100,
    input_file_ids: ["docx-1"], output_file_id: "office-output-1",
    params: {}, error: null, requested_by: "web-console:smoke-test",
  } }));
  await page.route("**/api/v1/files/office-output-1", (route) => route.fulfill({ json: {
    ...initialFile, id: "office-output-1", original_name: "converted-office.pdf",
    expires_at: "2020-01-01T00:00:00Z",
  } }));
  await page.goto("/jobs/job-status-expired");
  await expect(page.getByRole("main")).toContainText("ไฟล์ผลลัพธ์หมดอายุแล้ว");
  await expect(page.getByRole("button", { name: "ดาวน์โหลด PDF" })).toHaveCount(0);

  await page.route("**/api/v1/jobs/job-status-denied", (route) => route.fulfill({ json: {
    id: "job-status-denied", operation: "office-to-pdf", status: "completed", progress: 100,
    input_file_ids: ["docx-1"], output_file_id: "office-output-1",
    params: {}, error: null, requested_by: "web-console:smoke-test",
  } }));
  await page.route("**/api/v1/files/office-output-1", (route) => route.fulfill({
    status: 403, json: { detail: "internal principal name" },
  }));
  await page.goto("/jobs/job-status-denied");
  await expect(page.locator(".v3JobDetailCard [role='alert']")).toContainText("ไม่มีสิทธิ์");
  await expect(page.locator(".v3JobDetailCard")).not.toContainText("internal principal name");
  await expect(page.getByRole("button", { name: "ดาวน์โหลด PDF" })).toHaveCount(0);
});

test("job status handles download-time file expiry without showing success", async ({ page }) => {
  await page.route("**/api/v1/jobs/job-status-expired-download", (route) => route.fulfill({ json: {
    id: "job-status-expired-download", operation: "office-to-pdf", status: "completed", progress: 100,
    input_file_ids: ["docx-1"], output_file_id: "office-output-1",
    params: {}, error: null, requested_by: "web-console:smoke-test",
  } }));
  await page.route("**/api/v1/files/office-output-1", (route) => route.fulfill({ json: {
    ...initialFile, id: "office-output-1", original_name: "converted-office.pdf", expires_at: null,
  } }));
  await page.route("**/api/v1/files/office-output-1/download", (route) => route.fulfill({
    status: 410, json: { detail: "internal path" },
  }));
  await page.goto("/jobs/job-status-expired-download");
  await page.getByRole("button", { name: "ดาวน์โหลด PDF" }).click();
  await expect(page.locator(".v3JobDetailCard [role='alert']")).toContainText("หมดอายุหรือไม่พร้อมใช้งาน");
  await expect(page.getByRole("button", { name: "ดาวน์โหลด PDF" })).toBeEnabled();
  await expect(page.locator(".v3JobDetailCard")).not.toContainText("internal path");
});

test("Candy UI baseline capture uses mock-only routes across user and Admin journeys", async ({ page }) => {
  test.skip(process.env.PDFHUB_UI_CAPTURE !== "1", "Opt-in screenshot baseline; not part of functional test runs");
  test.setTimeout(300_000);

  const fs = await import("node:fs/promises");
  const path = await import("node:path");
  const output = path.resolve("test-results", "candy-ui-baseline");
  await fs.mkdir(output, { recursive: true });

  // All screenshots are produced from synthetic identities, files, and jobs:
  // do not connect the gallery to production or commit private documents.
  const office = { ...initialFile, id: "baseline-office-docx", original_name: "ตัวอย่าง_เอกสารราชการ_2569.docx",
    content_type: "application/vnd.openxmlformats-officedocument.wordprocessingml.document" };
  const image = { ...initialFile, id: "baseline-image-png", original_name: "แผนผัง_สวนพฤกษศาสตร์_จำลอง.png",
    content_type: "image/png" };
  const secondImage = { ...initialFile, id: "baseline-image-2", original_name: "รูปภาพ_ทดสอบ_ชื่อยาวเพื่อทดสอบการจัดแถว.png",
    content_type: "image/png" };
  const outputFile = { ...initialFile, id: "baseline-output-pdf", original_name: "ผลการแปลงเอกสาร_ตัวอย่าง.pdf" };
  const mockFiles = [initialFile, office, image, secondImage];
  const mockJob = {
    id: "baseline-job-1", operation: "office-to-pdf", status: "completed", progress: 100,
    input_file_ids: [office.id], output_file_id: outputFile.id, params: {},
    error: null, requested_by: "web-console:smoke-test",
  };

  await page.route("**/api/v1/files?limit=200&offset=0", (route) => route.fulfill({ json: mockFiles }));
  await page.route("**/api/v1/files/library**", (route) => {
    const url = new URL(route.request().url());
    const q = (url.searchParams.get("q") || "").toLowerCase();
    const kind = url.searchParams.get("kind") || "all";
    const filtered = mockFiles.filter((file) =>
      (!q || file.original_name.toLowerCase().includes(q))
      && (kind === "all" || kind === "other" || (kind === "pdf" && file.content_type === "application/pdf") || (kind === "image" && file.content_type.startsWith("image/")))
    );
    return route.fulfill({ json: {
      items: filtered, total: filtered.length, limit: 50, offset: 0, has_more: false,
    } });
  });
  await page.route("**/api/v1/jobs?*", (route) => route.fulfill({ json: [mockJob] }));
  await page.route("**/api/v1/jobs/baseline-job-1", (route) => route.fulfill({ json: mockJob }));
  await page.route("**/api/v1/files/baseline-output-pdf", (route) => route.fulfill({ json: outputFile }));

  const screenshots: { title: string; filename: string }[] = [];
  async function shot(route: string, filename: string, title: string) {
    await page.goto(route);
    await expect(page.locator(".v3Header")).toBeVisible();
    await expect(page.locator(".v3Main").first()).toBeVisible();
    await page.screenshot({ path: path.join(output, filename), animations: "disabled", fullPage: false });
    screenshots.push({ title, filename });
  }

  const viewports = [
    { name: "operator", width: 1649, height: 925 },
    { name: "desktop", width: 1440, height: 900 },
    { name: "laptop", width: 1366, height: 768 },
    { name: "tablet", width: 768, height: 1024 },
    { name: "mobile", width: 390, height: 844 },
  ] as const;

  await page.goto("/");
  await expect(page.locator(".v3Header")).toBeVisible();

  for (const vp of viewports) {
    await page.setViewportSize({ width: vp.width, height: vp.height });

    await page.goto("/tools/office-to-pdf");
    await expect(page.getByRole("radio", { name: office.original_name })).toBeVisible();
    await page.getByRole("radio", { name: office.original_name }).check();
    const officeName = `office-selected-${vp.name}.png`;
    await page.screenshot({ path: path.join(output, officeName), animations: "disabled" });
    screenshots.push({ filename: officeName, title: `Office intake, 1 selected (${vp.width}x${vp.height})` });

    await page.goto("/tools/images-to-pdf");
    await expect(page.getByRole("checkbox", { name: image.original_name })).toBeVisible();
    await page.getByRole("checkbox", { name: image.original_name }).check();
    await page.getByRole("checkbox", { name: secondImage.original_name }).check();
    const imageName = `images-selected-${vp.name}.png`;
    await page.screenshot({ path: path.join(output, imageName), animations: "disabled" });
    screenshots.push({ filename: imageName, title: `Images intake, 2 selected (${vp.width}x${vp.height})` });

    await shot("/jobs/baseline-job-1", `job-completed-${vp.name}.png`, `Completed job (${vp.width}x${vp.height})`);
    await shot("/jobs/baseline-job-1/result", `result-${vp.name}.png`, `Result (${vp.width}x${vp.height})`);
  }

  await page.setViewportSize({ width: 1440, height: 900 });
  await shot("/", "home-desktop.png", "Workspace home");
  await shot("/files", "files-desktop.png", "Files library");
  await shot("/jobs", "my-jobs-desktop.png", "My Jobs");

  for (const slug of [
    "ocr", "merge-pdf", "split-rotate", "compress", "pdf-to-images",
    "images-to-pdf", "watermark", "page-numbers", "pdfa",
    "office-to-pdf", "pdf-stamp", "signed-link", "archive",
  ]) {
    await shot(`/tools/${slug}`, `tool-${slug}.png`, `Tool intake: ${slug}`);
  }

  for (const area of ["overview", "jobs", "access", "storage", "diagnostics", "integrations"]) {
    await shot(`/admin?section=${area}`, `admin-${area}.png`, `Admin: ${area}`);
  }

  const escape = (value: string) => value.replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll('"', "&quot;");
  const cards = screenshots.map(({ filename, title }) =>
    `<figure><a href="${escape(filename)}"><img src="${escape(filename)}" alt="${escape(title)}" loading="lazy"></a><figcaption>${escape(title)}</figcaption></figure>`
  ).join("\n");
  await fs.writeFile(path.join(output, "index.html"),
    `<!doctype html><html lang="th"><meta charset="utf-8"><title>Candy UI mock baseline</title><style>body{font:15px system-ui;background:#f5f5fb;color:#1c2445;margin:2rem}main{display:grid;grid-template-columns:repeat(auto-fit,minmax(310px,1fr));gap:20px}figure{margin:0;background:white;border:1px solid #e5e5ef;border-radius:14px;padding:12px}img{width:100%;height:auto;border:1px solid #eee}figcaption{padding:10px}small{color:#666}</style><h1>RCAT PDF Hub — Mocked UI Baseline</h1><p>2026-10-19 · synthetic data only; screenshot collection is NOT a visual pass/fail claim.</p><small>${screenshots.length} screenshots · Review before accepting Phase A3</small><main>${cards}</main></html>`,
    "utf8");
  expect(screenshots.length).toBe(42);
});


test("T90-1.3 selected-page range preflight checks actual PDF bounds", () => {
  for (const expression of ["1", "z", "1-z", "3-1", "1,3"]) {
    expect(validatePdfPageRange(expression, 3), expression).toBeNull();
  }
  for (const expression of ["", "0", "1,,2", "1-0", "4", "1-4", "1;2", "100001", "z--1"]) {
    expect(validatePdfPageRange(expression, 3), expression).not.toBeNull();
  }
});

test("T90-1.3 organizer extracts selected thumbnails without editing the original", async ({ page }) => {
  await page.route("**/api/v1/pdf/organize", (route) => route.fulfill({
    status: 503, json: { detail: "CI-only: no real queued jobs" },
  }));
  await page.goto("/");
  await page.getByRole("button", { name: /example\.pdf/ }).first().click();
  await page.getByRole("button", { name: /จัดหน้า PDF/ }).click();
  await expect(page.locator(".v3PageThumb")).toHaveCount(3);

  await page.getByRole("button", { name: "ลบหน้า 2" }).click();
  await expect(page.locator(".v3PageThumb")).toHaveCount(2);
  await page.getByRole("button", { name: "คืนค่าหน้าทั้งหมด" }).click();
  await expect(page.locator(".v3PageThumb")).toHaveCount(3);

  const extract = page.getByRole("button", { name: /สร้าง PDF เฉพาะหน้าที่เลือก/ });
  await expect(extract).toBeDisabled();
  await page.getByRole("button", { name: "เลือกหน้า 3 สำหรับแยก" }).click();
  await expect(extract).toBeEnabled();
  const request = page.waitForRequest("**/api/v1/pdf/organize");
  await extract.click();
  expect((await request).postDataJSON()).toMatchObject({
    file_id: initialFile.id, pages: [{ page: 3, rotation: 0 }],
  });
});

test("T90-1.3 page range UI rejects malformed entries before calling API", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: /example\.pdf/ }).first().click();
  await page.getByRole("button", { name: /จัดหน้า PDF/ }).click();
  await expect(page.locator(".v3PageThumb")).toHaveCount(3);
  await page.getByText("เลือกหน้าด้วยช่วงตัวเลข").click();
  const field = page.getByLabel("หน้าที่ต้องการ");
  const submit = page.getByRole("button", { name: /สร้าง PDF จากช่วงหน้าที่ระบุ/ });
  await field.fill("1,,2");
  await expect(submit).toBeDisabled();
  await expect(page.locator(".v3AdvancedDetails [role=\"alert\"]")).toContainText("รูปแบบช่วงหน้า");
  await field.fill("4");
  await expect(submit).toBeDisabled();
  await expect(page.locator(".v3AdvancedDetails [role=\"alert\"]")).toContainText("ไม่มีหน้าที่ 4");
  await field.fill("1,3");
  await expect(submit).toBeEnabled();
});

// T90-1: front-end PDF preflight must match the persisted MIME gate at the API.
// A filename alone must never make a non-PDF eligible for any PDF-only tool.
test("T90-1 PDF tool preflight rejects renamed non-PDF MIME", () => {
  const renamedImage = {
    ...initialFile,
    id: "renamed-non-pdf",
    original_name: "pretends-to-be-pdf.pdf",
    content_type: "image/png",
  };
  const pdfWithUnusualName = {
    ...initialFile,
    id: "verified-pdf",
    original_name: "document-without-pdf-extension.dat",
    content_type: "application/pdf",
  };

  for (const tool of ["ocr", "merge-pdf", "split-rotate", "compress", "watermark", "page-numbers", "pdfa", "pdf-stamp", "pdf-to-images"]) {
    expect(isEligibleToolFile(tool, renamedImage), tool).toBe(false);
    expect(isEligibleToolFile(tool, pdfWithUnusualName), tool).toBe(true);
  }
  expect(validateToolInputs("compress", [renamedImage])).toContain("ไม่รองรับ");
  expect(validateToolInputs("compress", [pdfWithUnusualName])).toBeNull();
});


test("R1 institutional pilot shows only nine approved tools and blocks excluded deep links", async ({ page }) => {
  // Mock only the user-facing authorization status; this is not an OIDC security test.
  await page.route("**/api/v1/auth/config", (route) => route.fulfill({
    json: { ...authConfigFixture, institutional: { rcat_only: true, email_domain: "rcat.ac.th" } },
  }));
  await page.goto("/tools");
  await expect(page.locator(".v4PilotGrid .v4PilotCard")).toHaveCount(9);
  await expect(page.getByRole("link", { name: /Office → PDF/ })).toBeVisible();
  await expect(page.getByRole("link", { name: /ลิงก์ดาวน์โหลด/ })).toHaveCount(0);
  await expect(page.getByRole("link", { name: /คลังเอกสาร/ })).toHaveCount(0);
  await expect(page.getByRole("link", { name: /PDF\/A-2/ })).toHaveCount(0);
  await expect(page.getByRole("link", { name: /ประทับ PDF/ })).toHaveCount(0);

  await page.goto("/tools/signed-link?file=file-pdf-1");
  await expect(page.getByRole("heading", { name: "เครื่องมือนี้ยังไม่เปิดให้ใช้งาน" })).toBeVisible();
  await expect(page.locator(".v3ToolPanel")).toHaveCount(0);
  await expect(page.getByRole("button", { name: /สร้างลิงก์/ })).toHaveCount(0);

  await page.goto("/tools/compress");
  await expect(page.getByRole("heading", { name: "ลดขนาด PDF" })).toBeVisible();
});

test("noninstitutional legacy catalog remains unchanged", async ({ page }) => {
  await page.goto("/tools");
  await expect(page.locator(".v4PilotGrid .v4PilotCard")).toHaveCount(13);
  await expect(page.getByRole("link", { name: /ลิงก์ดาวน์โหลด/ })).toBeVisible();
});
