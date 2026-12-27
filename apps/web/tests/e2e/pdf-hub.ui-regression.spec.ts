import { expect, type Locator, Page, test } from "@playwright/test";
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

async function measureContrast(locator: Locator, foreground: string) {
  return locator.evaluate((element, property) => {
    const parseColor = (color: string) => {
      const match = color.match(/^rgba?\((\d+), (\d+), (\d+)(?:, ([\d.]+))?\)$/);
      if (!match) throw new Error(`Expected sRGB, got ${color}`);
      return { rgb: match.slice(1, 4).map(Number), alpha: Number(match[4] ?? 1) };
    };
    const luminance = (rgb: number[]) => {
      const [r, g, b] = rgb.map(value => {
        const v = value / 255;
        return v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4;
      });
      return .2126 * r + .7152 * g + .0722 * b;
    };
    const ink = parseColor(getComputedStyle(element).getPropertyValue(property));
    if (ink.alpha !== 1) throw new Error("Expected opaque foreground");

    // The outline sits outside the control. Composite solid layers in sRGB
    // before computing luminance, stopping only at an opaque backing color.
    const background = [0, 0, 0];
    let remaining = 1;
    let backdrop: Element | null = property === "outline-color" ? element.parentElement : element;
    while (backdrop && remaining > 0) {
      const style = getComputedStyle(backdrop);
      if (style.backgroundImage !== "none" || style.opacity !== "1") throw new Error("Unsupported contrast backdrop");
      const { rgb, alpha } = parseColor(style.backgroundColor);
      rgb.forEach((value, i) => { background[i] += remaining * alpha * value; });
      remaining *= 1 - alpha;
      backdrop = backdrop.parentElement;
    }
    if (remaining !== 0) throw new Error("No opaque backing color");
    const a = luminance(ink.rgb);
    const b = luminance(background);
    return (Math.max(a, b) + .05) / (Math.min(a, b) + .05);
  }, foreground);
}

async function expectContrast(locator: Locator, foreground = "color", minimum = 4.5) {
  const ratio = await measureContrast(locator, foreground);
  expect(ratio, `${locator} ${foreground} contrast`).toBeGreaterThanOrEqual(minimum);
}

test("UI-B2 contrast accounts for translucent surfaces and rejects unknown backdrops", async ({ page }) => {
  await page.setContent('<main style="background: black"><button style="color: black; background: rgba(255,255,255,.5)">Test</button></main>');
  const button = page.getByRole("button");
  expect(await measureContrast(button, "color")).toBeCloseTo(5.28, 2);
  await button.evaluate(el => { el.style.backgroundImage = "linear-gradient(black, white)"; });
  await expect(measureContrast(button, "color")).rejects.toThrow("Unsupported contrast backdrop");
});

test("UI-B2 scoped shadcn sizes resolve under the built cascade", async ({ page }) => {
  // Use the built stylesheet URLs and a static React tree, without app hydration.
  const load = createJiti(__filename, { jsx: true, alias: { "@": process.cwd() } });
  const { foundationSample } = load("../design-lab/foundation.tsx") as typeof import("../design-lab/foundation");
  await page.goto("/admin/login");
  const links = await page.locator('link[rel="stylesheet"]').evaluateAll(nodes => nodes.map(n => n.outerHTML).join(""));
  await page.setContent(`<!doctype html><html lang="th"><head>${links}</head><body>${foundationSample()}</body></html>`);
  await page.evaluate(() => document.fonts.ready);
  expect(await automatedAccessibilityFindings(page)).toEqual([]);
  const input = page.getByRole("textbox", { name: "ชื่อไฟล์ PDF" });
  const small = page.getByRole("button", { name: "ย้อนกลับ" });
  const link = page.getByRole("link", { name: "ดูผลลัพธ์" });
  const icon = page.getByRole("button", { name: "เลื่อนขึ้น" });
  const download = page.getByRole("button", { name: "ดาวน์โหลด" });
  const remove = page.getByRole("button", { name: "ลบ" });
  const variants = [
    { control: input, height: 48, weight: "400" },
    { control: small, height: 44, weight: "600" },
    { control: download, height: 48, weight: "600" },
    { control: link, height: 48, weight: "600" },
    { control: remove, height: 52, weight: "600" },
    { control: icon, height: 44, weight: "600" },
  ];
  await expect(download).toBeDisabled();
  await expect(icon.locator("svg")).toHaveAttribute("aria-hidden", "true");
  await expect(input).toHaveCSS("font-family", /RCAT Looped/);
  await expect(page.locator("label")).toHaveCSS("font-weight", "600");
  await expect(page.locator("label")).toHaveCSS("font-size", "16px");
  await expect(link).toHaveCSS("text-decoration-line", "none");
  await expect(page.getByRole("main")).toHaveCSS("line-height", "28.05px");
  await page.keyboard.press("Tab");
  await expect(input).toBeFocused();
  await expect(input).toHaveCSS("outline-style", "solid");
  await expect(input).toHaveCSS("outline-width", "3px");
  await expectContrast(input, "outline-color", 3);
  const filename = "สรุปคำสั่งฉบับที่_๑๒.pdf";
  await input.fill(filename);
  await page.keyboard.press("Tab");
  await expect(small).toBeFocused();
  await page.keyboard.press("Tab");
  await expect(link).toBeFocused();
  await expect(link).toHaveCSS("outline-style", "solid");
  await page.keyboard.press("Enter");
  await expect(page.locator("#finish")).toBeFocused();

  for (const { control } of variants) {
    await expectContrast(control);
  }
  await expectContrast(input, "border-top-color", 3);
  const normal = await small.evaluate(el => getComputedStyle(el).backgroundColor);
  await small.hover();
  const hover = await small.evaluate(el => getComputedStyle(el).backgroundColor);
  expect(hover).not.toBe(normal);
  await expectContrast(small);
  await page.mouse.down();
  await expectContrast(small);
  const active = await small.evaluate(el => getComputedStyle(el).backgroundColor);
  await page.mouse.up();
  expect([normal, hover]).not.toContain(active);
  await page.mouse.move(0, 0);
  await input.evaluate(el => el.setAttribute("aria-invalid", "true"));
  await expectContrast(input, "border-top-color", 3);
  await expect(input).toHaveCSS("border-top-color", "rgb(165, 27, 49)");
  await icon.evaluate(el => el.setAttribute("aria-pressed", "true"));
  await expectContrast(icon);
  await expect(icon).toHaveCSS("background-color", "rgb(238, 234, 255)");

  for (const scale of [1, 2]) {
    await page.evaluate(value => { document.documentElement.style.fontSize = `${value * 100}%`; }, scale);
    for (const width of [320, 390, 479, 480, 481, 768, 1024, 1120, 1121, 1366, 1440, 1649]) {
      await page.setViewportSize({ width, height: 844 });
      // Single-line native inputs scroll long values. Check both ends and the full stored value.
      if (scale === 2 && width === 320) {
        await input.press("End");
        await expect.poll(() => input.evaluate(el => (el as HTMLInputElement).selectionStart)).toBe(filename.length);
        await expect.poll(() => input.evaluate(el => el.scrollLeft)).toBeGreaterThan(0);
        await input.press("Home");
        await expect.poll(() => input.evaluate(el => el.scrollLeft)).toBe(0);
        await expect(input).toHaveValue(filename);
        await input.fill("ปีนี้.pdf");
      }
      const context = `${width}px at ${scale * 100}%`;
      await expect(page.getByRole("heading", { level: 1 })).toHaveCSS("font-size", `${(width <= 480 ? 24 : 32) * scale}px`);
      expect(await page.evaluate(() => document.documentElement.scrollWidth > document.documentElement.clientWidth), context).toBe(false);
      await Promise.all(variants.map(async ({ control, height, weight }) => {
        const metrics = await control.evaluate(el => {
          const style = getComputedStyle(el);
          return {
            font: style.fontSize, weight: style.fontWeight, height: el.getBoundingClientRect().height,
            clipped: el.scrollHeight > el.clientHeight + 1 || el.scrollWidth > el.clientWidth + 1,
          };
        });
        expect(metrics, `${context} ${control}`).toEqual({ font: `${16 * scale}px`, weight, height: height * scale, clipped: false });
      }));
    }
  }
});

test("UI-B2 Merge adapter preserves accessible names, CTA clearance and contrast", async ({ page }) => {
  const files = ["รายงานผล_๑.pdf", "ภาคผนวก_๒.pdf"].map((original_name, index) => ({
    id: `file-pdf-${index + 1}`, original_name, content_type: "application/pdf", size: 4096,
    sha256: "a".repeat(64), created_at: "2026-08-31T08:00:00Z", expires_at: null, source_system: "smoke-test",
  }));
  await page.route("**/api/v1/files?limit=200&offset=0", route => route.fulfill({ json: files }));
  await page.goto("/tools/merge-pdf");
  const main = page.getByRole("main");
  await expect(main).toHaveAttribute("data-rcat-ui", "v1");
  for (const file of files) await page.getByRole("checkbox", { name: file.original_name }).check();
  const next = page.getByRole("button", { name: /ตั้งค่าและดำเนินการ/ });
  await expect(next).toBeEnabled();
  expect(await automatedAccessibilityFindings(page)).toEqual([]);
  await expectContrast(next);
  await expectContrast(page.getByRole("searchbox"), "border-top-color", 3);
  await expectContrast(main.getByText("application/pdf").first());
  const moveDown = page.getByRole("button", { name: `เลื่อน ${files[0].original_name} ลง` });
  await expectContrast(moveDown);
  // A hovered row paints over the translucent review card. Exercise both backdrops.
  await page.mouse.move(1, 1);
  await next.focus();
  await page.keyboard.press("Tab");
  await expect(moveDown).toBeFocused();
  const focused = moveDown.and(page.locator(":focus-visible"));
  await expectContrast(focused, "outline-color", 3);
  await moveDown.hover();
  await expectContrast(focused, "outline-color", 3);
  for (const [width, height] of [[799, 844], [800, 844], [801, 844], [1366, 739], [1366, 740], [1366, 741]]) {
    await page.setViewportSize({ width, height });
    await expect(next).toHaveCSS("position", width <= 800 || height <= 740 ? "fixed" : "static");
    await expect(next).toBeInViewport({ ratio: 1 });
  }
});

test("UI-A3 Merge CTA focus is unobscured when reversing at 200% desktop", async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  const files = [
    "รายงานผลการจัดทำโครงการและรายละเอียดประกอบการตรวจรับ_๑.pdf",
    "ภาคผนวกข้อมูลสำหรับการตรวจสอบรายการเอกสาร_๒.pdf",
    "เอกสารประกอบการเรียนการสอนและประเมินผล_๓.pdf",
  ].concat(Array.from({length: 5}, (_, i) => `เอกสารประกอบการตรวจรับและรายละเอียด_ส่วนที่${i+4}.pdf`)).map((original_name, index) => ({
    id: `file-pdf-${index + 1}`, original_name, content_type: "application/pdf", size: 4096,
    sha256: "a".repeat(64), created_at: "2026-08-31T08:00:00Z", expires_at: null, source_system: "smoke-test",
  }));
  await page.route("**/api/v1/files?limit=200&offset=0", route => route.fulfill({ json: files }));
  await page.goto("/tools/merge-pdf");
  await page.evaluate(() => { document.documentElement.style.fontSize = "200%"; });
  await page.evaluate(() => document.fonts.ready);
  for (const file of files) await page.getByRole("checkbox", { name: file.original_name }).check();
  const next = page.getByRole("button", { name: /ตั้งค่าและดำเนินการ/ });
  const moveDown = page.getByRole("button", { name: `เลื่อน ${files[0].original_name} ลง` });
  await next.focus();
  await page.keyboard.press("Tab");
  await expect(moveDown).toBeFocused();
  // Scroll the review list while focus remains on its first action, as a keyboard user may do.
  await next.evaluate(el => {
    const topbar = document.querySelector(".v4Topbar")!;
    for (let pass = 0; pass < 4; pass++) {
      window.scrollBy(0, el.getBoundingClientRect().top - topbar.getBoundingClientRect().bottom + 12);
    }
  });
  await expect(moveDown).toBeFocused();
  const obscuredBefore = await next.evaluate(el => el.getBoundingClientRect().top < document.querySelector(".v4Topbar")!.getBoundingClientRect().bottom);
  expect(obscuredBefore, "Precondition: the review CTA is partly behind the sticky header before reverse focus").toBe(true);
  await page.keyboard.press("Shift+Tab");
  await expect(next).toBeFocused();
  const geometry = await next.evaluate(el => {
    const rect = el.getBoundingClientRect();
    const style = getComputedStyle(el);
    const margin = Number.parseFloat(style.outlineWidth) + Number.parseFloat(style.outlineOffset);
    const header = document.querySelector(".v4Topbar")!;
    return { top: rect.top - margin, bottom: rect.bottom + margin, headerBottom: header.getBoundingClientRect().bottom,
      viewportBottom: window.innerHeight, hit: el.contains(document.elementFromPoint(rect.left + rect.width / 2, rect.top + rect.height / 2)) };
  });
  expect(geometry, JSON.stringify(geometry)).toMatchObject({ hit: true });
  expect(geometry.top, JSON.stringify(geometry)).toBeGreaterThanOrEqual(geometry.headerBottom);
  expect(geometry.bottom, JSON.stringify(geometry)).toBeLessThanOrEqual(geometry.viewportBottom);
  const status = page.getByRole("status", { name: "สถานะการจัดลำดับไฟล์" });
  await expect(status).toHaveText("");
  await moveDown.click();
  await expect(status).toHaveText(`ย้าย ${files[0].original_name} ไปตำแหน่ง 2 จาก ${files.length}`);
  await page.getByRole("button", { name: `นำ ${files[0].original_name} ออก` }).click();
  await expect(status).toHaveText(`นำ ${files[0].original_name} ออก เหลือ ${files.length - 1} รายการ`);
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
