import AxeBuilder from "@axe-core/playwright";
import { test as base, expect } from "@playwright/test";

/** Every test also fails on a script error, a blocked resource or a page wider than the screen. */
const test = base.extend({
  page: async ({ page }, use) => {
    const problems = [];
    page.on("pageerror", (error) => problems.push(error.message));
    page.on("console", (line) => {
      if (line.type() === "error" && !/GPU|WebGL|swiftshader/i.test(line.text())) problems.push(line.text());
    });
    await use(page);
    const extra = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
    expect(extra, "the page is wider than the screen").toBeLessThanOrEqual(0);
    expect(problems).toEqual([]);
  },
});

async function enter(page, role) {
  await page.goto("/app.html");
  await page.getByRole("button", { name: `Open as ${role}` }).click();
  await expect(page.getByRole("heading", { name: /^Hello, / })).toBeVisible();
}

const tab = (page, name) => page.locator(".tabs").getByRole("link", { name, exact: true }).click();

/** The WCAG 2.2 A and AA rules that a machine can judge. */
async function accessible(page) {
  const { violations } = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"])
    .analyze();
  expect(
    violations.map((rule) => `${rule.id}: ${rule.nodes.map((node) => node.target).join(" | ")}`),
  ).toEqual([]);
}

test("a visitor books a visit on the home page", async ({ page }) => {
  await page.goto("/");
  await page.locator("#list li").first().waitFor();
  await accessible(page);
  await page.getByRole("button", { name: /Book ?Root canal/ }).click();
  await page.locator("[role=group] .pick button").first().click();
  await page.getByRole("button", { name: "Confirm demo booking" }).click();
  await expect(page.getByText("Your demo visit is booked")).toBeVisible();
});

test("a patient cancels a visit and gets a message", async ({ page }) => {
  await enter(page, "patient");
  await page.getByRole("button", { name: "Cancel visit", exact: true }).first().click();
  await page.getByRole("button", { name: "Yes, cancel this visit" }).click();
  await expect(page.getByRole("button", { name: "Yes, cancel this visit" })).toHaveCount(0);
  await tab(page, "Messages");
  // The automation writes it a moment later, and the page looks for news every ten seconds.
  await expect(page.getByText("Your visit was cancelled").first()).toBeVisible({
    timeout: 25_000,
  });
});

test("the assistant books only after Confirm", async ({ page }) => {
  await enter(page, "patient");
  await tab(page, "AI assistant");
  await page.getByText("I am 18 or older").click();
  await page.locator(".say input").fill("Book a cleaning");
  await page.keyboard.press("Enter");
  const proposal = page.locator(".proposal");
  await expect(proposal).toContainText("Cleaning and polishing");
  await proposal.getByRole("button", { name: "Confirm" }).click();
  await expect(page.locator(".talk .done")).toContainText("Booked:");
});

test("a dentist opens a record and adds a note", async ({ page }) => {
  await enter(page, "doctor");
  await page.getByText("Open record").first().click();
  await page.getByText("Add a note").click();
  await page.locator("textarea").fill("Looks good");
  await page.getByText("Save note").click();
  await expect(page.locator("b", { hasText: "Looks good" }).first()).toBeVisible();
});

test("a visitor's job never reaches the public website", async ({ page }) => {
  await enter(page, "admin");
  await tab(page, "Hiring");
  await page.getByText("Add a position").click();
  await page.getByLabel("Title").fill("Written by a visitor");
  await page.getByRole("button", { name: "Add", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Written by a visitor" }).first()).toBeVisible();
  await page.goto("/careers.html");
  await expect(page.getByText("Dental assistant").first()).toBeVisible();
  await expect(page.getByText("Written by a visitor")).toHaveCount(0);
});

const SCREENS = {
  patient: ["Visits", "My record", "Bills", "Messages", "AI assistant"],
  "front desk": ["Today", "Patients", "Bills", "Stock", "My shifts", "Automation"],
  doctor: ["Today", "Patients"],
  accountant: ["Overview", "Expenses"],
  admin: ["Overview", "Team", "Hiring", "Audit log"],
};

for (const [role, names] of Object.entries(SCREENS)) {
  test(`every ${role} screen is accessible`, async ({ page }) => {
    await enter(page, role);
    for (const name of names) {
      await tab(page, name);
      await expect(page.locator(".panel h2").first()).toBeVisible();
      await page.waitForLoadState("networkidle");
      await accessible(page);
    }
  });
}

test("the login, careers and about pages are accessible", async ({ page }) => {
  await page.goto("/app.html");
  await expect(page.getByRole("heading", { name: "Choose a demo login" })).toBeVisible();
  await accessible(page);
  await page.goto("/careers.html");
  await expect(page.getByText("Dental assistant").first()).toBeVisible();
  await accessible(page);
  await page.goto("/about.html");
  await expect(page.getByText(/answered in \d+ ms/)).toBeVisible();
  await accessible(page);
});
