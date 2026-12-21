import { expect, test } from "@playwright/test";
import { authConfigFixture, emptyLibraryPage, integrationStatusFixture, operatorIdentityFixture } from "./api-fixtures";

// Measure the current app without baking today's design debt into expected values.
test("records the core cascade and reviewed merge row with synthetic files", async ({ page }, info) => {
  const files = ["สรุปการจัดซื้อครั้งที่_๑๒_Report-2026.pdf", "appendix.pdf"].map((original_name, index) => ({
    id: `fixture-${index}`, original_name, content_type: "application/pdf", size: 4096,
    sha256: String(index).repeat(64), source_system: "fixture", created_at: "2026-12-01T08:00:00Z", expires_at: null,
  }));
  await page.route("**/api/v1/**", route => {
    const url = new URL(route.request().url());
    const payloads: Record<string, unknown> = {
      "/api/v1/auth/config": authConfigFixture,
      "/api/v1/auth/me": operatorIdentityFixture(),
      "/api/v1/integrations/status": integrationStatusFixture,
      "/api/v1/files": files,
      "/api/v1/files/library": { ...emptyLibraryPage(url.href), items: files, total: 2 },
      "/api/v1/jobs": [],
    };
    return Object.hasOwn(payloads, url.pathname) && route.request().method() === "GET"
      ? route.fulfill({ json: payloads[url.pathname] }) : route.abort();
  });

  const cdp = await page.context().newCDPSession(page);
  await cdp.send("DOM.enable");
  await cdp.send("CSS.enable");
  for (const path of ["/", "/tools", "/files", "/jobs", "/tools/merge-pdf"]) {
    await page.setViewportSize({ width: 1366, height: 768 });
    await page.goto(path);
    await expect(page.locator("h1").first()).toBeVisible();
    await page.evaluate(() => document.fonts.ready);
    const report = await page.evaluate(() => {
      const title = getComputedStyle(document.querySelector("h1")!);
      const controls = Array.from(document.querySelectorAll("button")).filter(b => b.offsetHeight);
      return {
        heading: [title.fontSize, title.fontWeight, title.letterSpacing],
        buttonMin: Math.min(...controls.map(b => b.offsetHeight)),
        textMin: Math.min(...controls.map(b => parseFloat(getComputedStyle(b).fontSize))),
      };
    });
    const { root } = await cdp.send("DOM.getDocument");
    const { nodeId } = await cdp.send("DOM.querySelector", { nodeId: root.nodeId, selector: "h1" });
    const { fonts } = await cdp.send("CSS.getPlatformFontsForNode", { nodeId });
    console.log(path, JSON.stringify(report), fonts.map(f => f.postScriptName));
  }
  for (const file of files) await page.getByRole("checkbox", { name: file.original_name }).check();
  await expect(page.getByRole("button", { name: /ตั้งค่าและดำเนินการ/ })).toBeEnabled();
  const row = page.locator(".v3IntakeReview .v3RecentFile").first();
  await expect(row).toContainText(files[0].original_name);
  for (const width of [1366, 390]) {
    await page.setViewportSize({ width, height: width === 1366 ? 768 : 844 });
    await row.evaluate(el => el.scrollIntoView({ block: "center", behavior: "instant" }));
    console.log(width, await row.evaluate(element => Array.from(element.children, child => {
      const rect = child.getBoundingClientRect();
      return Math.round(rect.y + rect.height / 2 - element.getBoundingClientRect().y);
    })));
    await page.screenshot({ path: info.outputPath(`merge-${width}.png`), animations: "disabled" });
    await row.screenshot({ path: info.outputPath(`row-${width}.png`), animations: "disabled" });
  }
});
