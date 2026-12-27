import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: ".",
  forbidOnly: true,
  retries: 0,
  timeout: 90_000,
  outputDir: "artifacts/design-lab",
  use: { locale: "th-TH", timezoneId: "Asia/Bangkok", deviceScaleFactor: 1, contextOptions: { reducedMotion: "reduce" } },
  projects: [
    { name: "chromium", use: { browserName: "chromium" } },
    { name: "firefox", use: { browserName: "firefox" } },
    { name: "webkit", use: { browserName: "webkit" } },
  ],
});
