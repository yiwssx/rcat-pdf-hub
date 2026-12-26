import { expect, test, type Page } from "@playwright/test";
import { createJiti } from "jiti";
import { readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";

// Playwright transforms JSX into component-test descriptors. React SSR needs real JSX.
const load = createJiti(__filename, { jsx: true, alias: { "@": process.cwd() } });
const { specimen, evidence, controlSample } = load("./specimen.tsx") as typeof import("./specimen");
// Actual shell, legacy, directory and lab breakpoints. rem queries use the UA default.
const boundaries = [400, 480, 580, 620, 650, 680, 700, 720, 740, 760, 800, 820, 896, 900, 1020, 1050, 1120, 1121, 1210];
const widths = new Set([320, 390, 768, 1024, 1366, 1440, 1649, ...boundaries.flatMap(w => [w - 1, w, w + 1])]);

async function openLab(page: Page) {
  const html = specimen();
  await page.setContent(html);
  await page.evaluate(() => document.fonts.ready);
  await expect(page.getByRole("heading", { level: 1 })).toHaveCount(1);
  await expect(page.getByRole("article")).toHaveCount(4);
  for (const id of ["A", "B", "C", "D"]) {
    await expect(page.getByRole("article", { name: new RegExp(`^${id}\\s*Noto`) })).toHaveCount(1);
  }
  expect(await page.evaluate(() => Array.from(document.fonts, face => face.status))).toEqual(Array(4).fill("loaded"));
  return html;
}

test("measures the small variant under the current cascade", async ({ page }) => {
  await page.setContent(controlSample());
  await expect(page.getByRole("button")).toBeVisible();
  console.log(await page.locator("button,input").evaluateAll(nodes => nodes.map(node => {
    const css = getComputedStyle(node);
    return [node.tagName, css.height, css.minHeight, css.fontSize, css.fontWeight];
  })));
});

test("Thai and English specimen uses the existing readability floor", async ({ page, browserName }) => {
  await openLab(page);
  expect(await page.evaluate(() => parseFloat(getComputedStyle(document.body).fontSize))).toBeGreaterThanOrEqual(17);
  const input = page.getByRole("textbox", { name: "ชื่อไฟล์ผลลัพธ์" }).first();
  await page.keyboard.press("Tab");
  await expect(input).toBeFocused();
  await expect(input).toHaveCSS("outline-style", "solid");
  await input.fill("หนังสือรับรอง_ปีนี้.pdf");
  await page.keyboard.press("Tab");
  await page.keyboard.press("Enter");
  await expect(page.getByRole("table", { name: "ข้อมูลเอกสาร" })).toBeVisible();
  await page.keyboard.press("Tab");
  const link = page.getByRole("link", { name: "ดูผลเปรียบเทียบ" }).first();
  await expect(link).toBeFocused();
  await expect(link).toHaveCSS("outline-style", "solid");
  const base = await link.evaluate(el => getComputedStyle(el).backgroundColor);
  await link.hover();
  expect(await link.evaluate(el => getComputedStyle(el).backgroundColor)).not.toBe(base);
  await expect(page.getByRole("button").first()).toBeDisabled();
  await page.keyboard.press("Enter");
  await expect(page.locator("#review")).toBeFocused();

  if (browserName === "chromium") {
    const session = await page.context().newCDPSession(page);
    await session.send("DOM.enable");
    await session.send("CSS.enable");
    const { root } = await session.send("DOM.getDocument");
    for (const family of ["Sans", "Looped"]) {
      const selector = `[data-family="${family}"] .sample-file strong`;
      const { nodeId } = await session.send("DOM.querySelector", { nodeId: root.nodeId, selector });
      const { fonts } = await session.send("CSS.getPlatformFontsForNode", { nodeId });
      console.log(family, fonts);
      expect(fonts.length).toBeGreaterThan(0);
      for (const font of fonts) {
        expect(font.isCustomFont).toBe(true);
        expect(font.familyName).toBe(family === "Sans" ? "Noto Sans Thai" : "Noto Sans Thai Looped");
      }
    }
  }
});

test("contrast for opaque copy, metadata, actions and focus", async ({ page }) => {
  await openLab(page);
  const ratios = await page.evaluate(() => {
    function luminance(rgb: string) {
      if (!rgb.startsWith("rgb(")) throw Error("Review transparency or color space before comparing " + rgb);
      const [r, g, b] = rgb.match(/[\d.]+/g)!.map(value => {
        const channel = Number(value) / 255;
        return channel <= 0.04045 ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4;
      });
      return 0.2126 * r + 0.7152 * g + 0.0722 * b;
    }
    function ratio(a: string, b: string) {
      const x = luminance(a), y = luminance(b);
      return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05);
    }
    const style = (selector: string) => getComputedStyle(document.querySelector(selector)!);
    const surface = style("article").backgroundColor;
    const input = document.querySelector("input")!;
    input.focus();
    return {
      copy: ratio(style("article p").color, surface),
      metadata: ratio(style("small").color, style(".sample-file").backgroundColor),
      action: ratio(style("a").color, style("a").backgroundColor),
      border: ratio(style("input").borderTopColor, surface),
      focus: ratio(style("input").outlineColor, surface),
    };
  });
  console.log("contrast", ratios);
  expect(Math.min(ratios.copy, ratios.metadata, ratios.action)).toBeGreaterThanOrEqual(4.5);
  expect(Math.min(ratios.border, ratios.focus)).toBeGreaterThanOrEqual(3);
});

for (const mode of ["normal", "double", "spacing", "fallback"]) {
  test(`reflows Thai marks, filenames and controls · ${mode}`, async ({ page }) => {
    await openLab(page);
    if (mode === "fallback") {
      await page.addStyleTag({ content: `
        .lab { font-family: "Noto Sans Thai", "Leelawadee UI", Tahoma, Arial, sans-serif; }
        .lab article[data-family] { font-family: inherit; }` });
      const family = await page.evaluate(() => getComputedStyle(document.body).fontFamily);
      expect(family).toContain("Noto Sans Thai");
      const families = await page.locator("article, article strong, article input, article a").evaluateAll(
        nodes => [...new Set(nodes.map(node => getComputedStyle(node).fontFamily))],
      );
      expect(families).toEqual([family]);
    }
    if (mode === "double") await page.addStyleTag({ content: "html { font-size: 200% }" });
    if (mode === "spacing") await page.addStyleTag({ content: `
      .lab * { line-height: 1.5 !important; letter-spacing: .12em !important; word-spacing: .16em !important; }
      .lab p { margin-block-end: 2em !important; }` });
    await page.locator("details").evaluateAll(items => items.forEach(item => item.setAttribute("open", "")));
    for (const width of widths) {
      await page.setViewportSize({ width, height: width === 1366 ? 551 : 844 });
      const report = await page.evaluate(() => {
        const issues: string[] = [];
        const root = document.documentElement;
        if (root.scrollWidth > root.clientWidth) issues.push("document");
        for (const node of document.querySelectorAll<HTMLElement>("main, article, article *, footer, h1")) {
          if (!node.clientWidth || node instanceof SVGElement) continue;
          const rect = node.getBoundingClientRect();
          if (node.scrollWidth > node.clientWidth + 1 || node.scrollHeight > node.clientHeight + 1 ||
              rect.left < -1 || rect.right > root.clientWidth + 1) {
            issues.push([node.tagName, node.clientWidth, node.scrollWidth, node.clientHeight, node.scrollHeight].join(" "));
          }
          if (node.matches("button, a, summary, input") && Math.min(rect.height, rect.width) < 44) issues.push("target");
        }
        for (const actions of document.querySelectorAll(".sample-actions")) {
          const [link, button] = Array.from(actions.children, child => child.getBoundingClientRect());
          if (link.right > button.left && link.bottom > button.top) issues.push("overlapping actions");
        }
        const sizes = Array.from(document.querySelectorAll("article p"), p => parseFloat(getComputedStyle(p).fontSize));
        return { issues, sizes };
      });
      expect(report.issues, `width ${width}`).toEqual([]);
      expect(Math.min(...report.sizes)).toBeGreaterThanOrEqual(mode === "double" ? 34 : 17);
    }
  });
}

test("collects repeatable comparison renders", async ({ page, browserName, browser }, info) => {
  const html = await openLab(page);
  console.log(browserName, browser.version());
  if (browserName === "chromium") writeFileSync(info.outputPath("lab.html"), html);
  for (const width of [1366, 390]) {
    await page.setViewportSize({ width, height: width === 1366 ? 768 : 844 });
    const metrics = await page.locator("article").evaluateAll(cards => cards.map(card => {
      const box = (selector: string) => card.querySelector(selector)!.getBoundingClientRect();
      return [box("p").height, box("strong").height, box("input").height, box("a").height, box("a").bottom];
    }));
    console.log(width, JSON.stringify(metrics));
    const capture = () => page.screenshot({ fullPage: true, animations: "disabled", caret: "hide" });
    const image = await capture();
    expect((await capture()).equals(image), "render changed between captures").toBe(true);
    const name = `comparison-${width}.png`;
    writeFileSync(info.outputPath(name), image);
    if (browserName === "chromium" && process.env.RCAT_COMPARE === "1") {
      expect(image.equals(readFileSync(join(evidence, name))), `review difference in ${info.outputPath(name)}`).toBe(true);
    }
  }
});
