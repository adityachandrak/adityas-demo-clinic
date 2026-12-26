import { defineConfig, devices } from "@playwright/test";

// Needs the built website (npm --prefix frontend run build) and backend/requirements-dev.txt.
export default defineConfig({
  testDir: ".",
  outputDir: "results",
  workers: 1, // One small pretend database serves every test.
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? [["list"], ["github"]] : "list",
  timeout: 45_000,
  expect: { timeout: 10_000 },
  use: {
    baseURL: "http://127.0.0.1:8124",
    locale: "en-IN",
    timezoneId: "Asia/Kolkata",
    screenshot: "only-on-failure",
    launchOptions: {
      executablePath: process.env.CHROMIUM || undefined, // The one Playwright downloaded, unless told otherwise.
      args: ["--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader"],
    },
  },
  projects: [
    { name: "desktop", use: { ...devices["Desktop Chrome"] } },
    { name: "phone", use: { ...devices["Pixel 7"] } },
  ],
  webServer: {
    command: `${process.env.PYTHON ?? "python3"} server.py`,
    url: "http://127.0.0.1:8124/api/health",
    timeout: 60_000,
    stdout: "ignore",
  },
});
