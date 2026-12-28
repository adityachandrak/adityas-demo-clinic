import AxeBuilder from "@axe-core/playwright";
import { test as base, expect } from "@playwright/test";
import { createHash, createHmac } from "node:crypto";

/** Every test also fails on a script error, a blocked resource or a page wider than the screen. */
const test = base.extend({
  refusals: [0, { option: true }], // How many requests the API should refuse in this test.
  page: async ({ page, refusals }, use) => {
    let refused = 0;
    const problems = [];
    page.on("pageerror", (error) => problems.push(error.message));
    page.on("console", (line) => {
      if (refusals && /status of 40[01] /.test(line.text())) refused += 1;
      else if (line.type() === "error" && !/GPU|WebGL|swiftshader/i.test(line.text()))
        problems.push(line.text());
    });
    await use(page);
    const extra = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
    expect(extra, "the page is wider than the screen").toBeLessThanOrEqual(0);
    expect(problems).toEqual([]);
    expect(refused).toBe(refusals);
  },
});

async function enter(page, role) {
  await page.goto("/app.html");
  await page.getByRole("button", { name: `Open as ${role}` }).click();
  await expect(page.getByRole("heading", { name: /^Hello, / })).toBeVisible();
}

/** CloudFront wants the fingerprint of every body. The website adds it, so a direct request must too. */
const signed = (body) => ({
  "content-type": "application/json",
  "x-amz-content-sha256": createHash("sha256").update(body).digest("hex"),
});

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

test("a visitor books with the keyboard alone", async ({ page }, info) => {
  test.skip(info.project.name !== "desktop", "A phone has no Tab key.");
  await page.goto("/");
  await page.locator("[role=group] .pick button").first().waitFor();
  /** Presses Tab until the wanted element has the focus, which must be visible. */
  const reach = async (wanted) => {
    for (let i = 0; i < 80; i++) {
      await page.keyboard.press("Tab");
      if (await wanted.evaluate((item) => item === document.activeElement)) {
        const ring = await wanted.evaluate((item) => getComputedStyle(item).outlineStyle);
        expect(ring, "the focus is visible").not.toBe("none");
        return;
      }
    }
    throw new Error("The keyboard never gets there");
  };
  await reach(page.locator("[role=group] .pick button").first());
  await page.keyboard.press("Space");
  await reach(page.getByRole("button", { name: "Confirm demo booking" }));
  await page.keyboard.press("Enter");
  await expect(page.getByRole("heading", { name: "Your demo visit is booked" })).toBeFocused();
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

test("a visitor makes an account with a code from their email", async ({ page }, info) => {
  const email = `asha.${info.project.name}.${info.retry}@example.com`;
  await page.goto("/app.html");
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page.getByRole("heading", { name: "Create your account" })).toBeFocused();
  await accessible(page);
  await page.getByLabel("Name").fill("Asha Test");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password", { exact: true }).fill("Correct-horse-9");
  await page.getByRole("button", { name: "Email me a code" }).click();
  await expect(page.getByRole("heading", { name: "Check your email" })).toBeFocused();
  await accessible(page);
  await page.getByRole("button", { name: "Send a new code" }).click();
  await expect(page.getByText("A new code is on its way")).toBeVisible();
  await page.getByLabel("Code from the email").fill("482913"); // The pretend Cognito always sends this one.
  await page.getByRole("button", { name: "Confirm" }).click();
  await expect(page.getByText("This is your own demo account")).toBeVisible();
  await accessible(page);
  await tab(page, "Bills");
  await expect(page.getByText("Check-up and advice (sample)").first()).toBeVisible();
  await page.getByRole("button", { name: "Sign out" }).click();
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await accessible(page);
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password", { exact: true }).fill("Correct-horse-9");
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page.getByText("This is your own demo account")).toBeVisible();
});

/** What an authenticator app shows, now or some 30-second steps from now. */
function appCode(key, steps = 0) {
  let bits = "";
  for (const letter of key)
    bits += "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567".indexOf(letter).toString(2).padStart(5, "0");
  const secret = Buffer.from(bits.match(/.{8}/g).map((byte) => parseInt(byte, 2)));
  const count = Buffer.alloc(8);
  count.writeUInt32BE(Math.floor(Date.now() / 30_000) + steps, 4);
  const digest = createHmac("sha1", secret).update(count).digest();
  const number = digest.readUInt32BE(digest.at(-1) & 15) & 0x7fffffff;
  return String(number % 1_000_000).padStart(6, "0");
}

test.describe("settings of an own account", () => {
  // An old password, two wrong codes, and an account that is gone.
  test.use({ refusals: 4 });
  test("a new password, an authenticator app, and goodbye", async ({ page }, info) => {
    const email = `binu.${info.project.name}.${info.retry}@example.com`;
    const password = page.getByLabel("Password", { exact: true });
    const press = (name) => page.getByRole("button", { name, exact: true }).click();
    await page.goto("/app.html");
    await press("Create account");
    await page.getByLabel("Name").fill("Binu Test");
    await page.getByLabel("Email").fill(email);
    await password.fill("Correct-horse-9");
    await press("Email me a code");
    await page.getByLabel("Code from the email").fill("482913");
    await press("Confirm");
    await expect(page.getByText("This is your own demo account")).toBeVisible();
    await press("Sign out");

    await press("Sign in");
    await press("Forgot password?");
    await expect(page.getByRole("heading", { name: "Forgot your password?" })).toBeFocused();
    await accessible(page);
    await page.getByLabel("Email").fill(email);
    await press("Email me a code");
    await page.getByLabel("Code from the email").fill("482913");
    await page.getByLabel("New password").fill("Better-horse-10");
    await accessible(page);
    await press("Save and sign in");
    await expect(page.getByText("This is your own demo account")).toBeVisible();

    await tab(page, "Account");
    await press("Set it up");
    await password.fill("Correct-horse-9");
    await press("Show the QR code");
    await expect(page.getByText("Wrong password.")).toBeVisible(); // The old one.
    await password.fill("Better-horse-10");
    await press("Show the QR code");
    await expect(page.getByRole("img", { name: "QR code" })).toBeVisible();
    await accessible(page);
    const key = (await page.locator(".key").textContent()).replaceAll(" ", "");
    await page.getByLabel("Code from the app").fill("000000");
    await press("Turn on");
    await expect(page.getByText("That code is wrong")).toBeVisible();
    await page.getByLabel("Code from the app").fill(appCode(key));
    await press("Turn on");
    await expect(page.getByRole("button", { name: "Turn it off" })).toBeVisible();
    await press("Sign out");

    await press("Sign in");
    await page.getByLabel("Email").fill(email);
    await password.fill("Better-horse-10");
    await press("Sign in");
    await expect(page.getByRole("heading", { name: "One more code" })).toBeFocused();
    await accessible(page);
    await page.getByLabel("Code from the app").fill("000000");
    await press("Sign in");
    await expect(page.getByText("That code is wrong")).toBeVisible();
    await page.getByLabel("Code from the app").fill(appCode(key, 1));
    await press("Sign in");
    await tab(page, "Account");
    await press("Delete my account");
    await password.fill("Better-horse-10");
    await press("Delete everything");
    await expect(page.getByText("Your account is deleted.")).toBeVisible();
    await press("Sign in");
    await page.getByLabel("Email").fill(email);
    await password.fill("Better-horse-10");
    await press("Sign in");
    await expect(page.getByText("Wrong email or password.")).toBeVisible();
  });
});

/** Makes an account, turns on the authenticator app and signs in with it, as everyone who works here must. */
async function teamAccount(page, name, email, meanwhile = async () => {}) {
  const password = page.getByLabel("Password", { exact: true });
  const press = (label) => page.getByRole("button", { name: label, exact: true }).click();
  await page.goto("/app.html");
  await press("Create account");
  await page.getByLabel("Name").fill(name);
  await page.getByLabel("Email").fill(email);
  await password.fill("Correct-horse-9");
  await press("Email me a code");
  await page.getByLabel("Code from the email").fill("482913");
  await press("Confirm");
  await tab(page, "Account");
  await press("Set it up");
  await password.fill("Correct-horse-9");
  await press("Show the QR code");
  const key = (await page.locator(".key").textContent()).replaceAll(" ", "");
  await page.getByLabel("Code from the app").fill(appCode(key));
  await press("Turn on");
  await expect(page.getByRole("button", { name: "Turn it off" })).toBeVisible();
  await meanwhile();
  await page.getByRole("button", { name: "Sign out" }).click();
  await press("Sign in");
  await page.getByLabel("Email").fill(email);
  await password.fill("Correct-horse-9");
  await press("Sign in");
  await page.getByLabel("Code from the app").fill(appCode(key, 1));
  await press("Sign in");
  await expect(page.getByText(/This is (your own demo|the owner's) account/)).toBeVisible();
}

test("a visitor becomes a doctor only when the owner says yes", async ({ page, browser, request }, info) => {
  test.slow();
  const mail = (name) => `${name}.${info.project.name}.${info.retry}@example.com`;
  const theirs = await browser.newContext(info.project.use);
  const owner = await theirs.newPage();
  await teamAccount(owner, "Olga Test", mail("olga"), () =>
    request.post("/appoint-owner", { data: mail("olga") }),
  );
  await teamAccount(page, "Dev Test", mail("dev"), async () => {
    await page.getByRole("button", { name: "Ask for a role" }).click();
    await page.locator("select[name=role]").selectOption("doctor");
    await accessible(page);
    await page.getByRole("button", { name: "Send request" }).click();
    await expect(page.getByText("Waiting for the clinic's owner")).toBeVisible();
    await expect(page.locator(".tabs").getByRole("link", { name: "Patients" })).toHaveCount(0);

    // The admin demo that everyone can open sees the request and cannot decide.
    const open = await browser.newContext(info.project.use);
    const visitor = await open.newPage();
    await enter(visitor, "admin");
    await tab(visitor, "Team");
    const seen = visitor.locator("li", { hasText: "Only the owner can decide" }).first();
    await expect(seen).toBeVisible();
    await expect(seen.getByRole("button")).toHaveCount(0);
    await open.close();

    await tab(owner, "Team");
    const row = owner
      .locator("li", { hasText: "Wants to work as: doctor" })
      .filter({ hasNotText: "(sample)" })
      .filter({ has: owner.getByRole("button", { name: "Approve" }) })
      .first();
    await accessible(owner);
    await row.getByRole("button", { name: "Approve" }).click();
    await expect(owner.getByRole("button", { name: "End role" }).first()).toBeVisible();
  });
  await expect(page.getByText("You work here as: doctor")).toBeVisible();
  await tab(page, "Patients");
  await page.locator(".rows button, .rows a").first().click();
  await expect(page.getByText("Add a note")).toBeVisible();
  await tab(page, "Account");
  await accessible(page);
  await page.getByRole("button", { name: "Give up this role" }).click();
  await expect(page.getByText("You are a patient again")).toBeVisible();
  await expect(page.locator(".tabs").getByRole("link", { name: "Patients" })).toHaveCount(0);
  await theirs.close();
});

test("the demo admin can try the approval on a sample", async ({ page }) => {
  await enter(page, "admin");
  await tab(page, "Team");
  const sample = page.locator("li", { hasText: "(sample)" });
  const waiting = sample.filter({
    has: page.getByRole("button", { name: "Approve" }),
  });
  await expect(waiting.first()).toBeVisible();
  const before = await waiting.count();
  await waiting.first().getByRole("button", { name: "Approve" }).click();
  await expect(waiting).toHaveCount(before - 1);
  await expect(page.locator("li", { hasText: "visitor@example.com" }).first()).toBeVisible();
});

test.describe("Pay now", () => {
  test.use({ refusals: 1 }); // One wrong code.
  test("a patient pays a bill online and every screen follows", async ({ page, browser }, info) => {
    test.slow();
    const desk = await browser.newContext(info.project.use);
    const admin = await desk.newPage();
    await enter(admin, "admin");
    const income = admin.locator(".facts div", { hasText: "Income" }).locator("dd");
    await expect(income).toBeVisible();
    const before = await income.textContent();

    await enter(page, "patient");
    await tab(page, "Bills");
    await page
      .getByRole("link", { name: /^Pay now/ })
      .first()
      .click();
    await expect(page.getByText("This is a simulation.")).toBeVisible();
    await expect(page.locator(".pay input:not([type=radio])")).toHaveCount(0); // Nowhere to type a real card.
    await accessible(page);
    const pay = page.getByRole("button", { name: /^Pay ₹/ });
    await page.getByLabel("Netbanking").check();
    await pay.click();
    await page.getByRole("button", { name: "Decline" }).click();
    await expect(page.getByRole("heading", { name: "The payment failed" })).toBeVisible();
    await accessible(page);
    await page.getByRole("button", { name: "Try again" }).click();
    await pay.click();
    const field = page.getByLabel("Demo code");
    await expect(field).toBeVisible();
    const code = await page.locator(".pay p b").textContent();
    await accessible(page);
    await field.fill(code === "000000" ? "111111" : "000000");
    await page.getByRole("button", { name: /^Approve/ }).click();
    await expect(page.getByText("You can try 2 more times")).toBeVisible();
    await field.fill(code);
    await page.getByRole("button", { name: /^Approve/ }).click();
    await expect(page.getByRole("heading", { name: "Payment received" })).toBeVisible();
    await expect(page.getByText(/Reference DEMO-/)).toBeVisible();
    await accessible(page);
    await page.getByRole("link", { name: "Back to Bills" }).click();
    await expect(page.getByText(/Paid online by netbanking \(demo\)/).first()).toBeVisible();
    await tab(page, "Messages");
    await expect(page.getByText(/paid online \(demo\)/).first()).toBeVisible({
      timeout: 25_000,
    });

    // Nobody touches the admin's screen. It looks again every 30 seconds.
    await expect(income).not.toHaveText(before, { timeout: 40_000 });
    await tab(admin, "Audit log");
    await expect(admin.getByText("Invoice paid online").first()).toBeVisible();
    await tab(admin, "Automation");
    await expect(admin.getByText(/a receipt for .* paid online \(demo\)/).first()).toBeVisible();
    await desk.close();
  });
});

test("medicine goes from the prescription to the bill, the desk and off the shelf", async ({
  page,
  browser,
}, info) => {
  test.slow();
  const open = async (role) => {
    const other = await (await browser.newContext(info.project.use)).newPage();
    await enter(other, role);
    return other;
  };
  const medicine = "Amoxicillin 500 mg";
  const row = (where, text) => where.locator(".rows > li", { hasText: text });
  const desk = await open("front desk");
  await tab(desk, "Stock");
  const shelf = row(desk, `${medicine}`).filter({ hasText: "reorder at" });
  const amount = async () => Number(/(\d+) strip/.exec(await shelf.locator(".what span").textContent())[1]);
  await expect(shelf).toBeVisible();
  const before = await amount();

  await enter(page, "doctor");
  await tab(page, "Patients");
  await row(page, "Neha Verma").getByRole("button").click();
  await page.getByRole("button", { name: "Write a prescription" }).click();
  await page.getByLabel("Who gives it").selectOption({
    label: await page.locator("option", { hasText: medicine }).textContent(),
  });
  await page.getByLabel("Quantity").fill("2");
  await page.getByLabel("How to take it").fill("Twice a day");
  await accessible(page);
  await page.getByRole("button", { name: "Save prescription" }).click();
  await expect(page.getByText("2 from the clinic, on the bill").first()).toBeVisible();

  // The desk's own screen shows it without a click: it looks again every 30 seconds.
  const waiting = row(desk, "Neha Verma").filter({
    hasText: `2 × ${medicine}`,
  });
  await expect(waiting).toContainText("Not paid", { timeout: 40_000 });
  await expect(shelf).toContainText(`${before - 2} strip free, 2 reserved`, {
    timeout: 40_000,
  });
  await accessible(desk);
  await waiting.getByRole("button", { name: "Handed over" }).click();
  await expect(waiting.getByRole("button")).toHaveCount(0); // Now on the list of unpaid medicine.

  await tab(desk, "Bills");
  const bill = row(desk, "Neha Verma")
    .filter({ hasText: `${medicine} × 2` })
    .first(); // The newest. The other screen size made one too.
  await bill.getByRole("button", { name: "Mark paid" }).click();
  await expect(bill).toContainText("Paid");
  await tab(desk, "Automation");
  await expect(desk.getByText(`2 × ${medicine} paid, so it left the stock.`).first()).toBeVisible({
    timeout: 25_000,
  });
  await tab(desk, "Stock");
  await expect(shelf).toContainText(`${before - 2} strip, reorder at`, {
    timeout: 40_000,
  });
  await expect(waiting).toHaveCount(0);
  await desk.context().close();
});

test("a completed visit uses supplies, drafts the order, and the goods arrive", async ({
  page,
  browser,
}, info) => {
  test.skip(
    info.project.name !== "desktop",
    "The demo has one patient in the chair, and both screens share the clinic.",
  );
  test.slow();
  const item = "Gutta-percha points";
  await enter(page, "front desk");
  const row = (text) => page.locator(".rows > li", { hasText: text });
  if (
    !(await row("Root canal").filter({ hasText: "Checked in" }).count()) &&
    new Date(Date.now() + 19_800_000).getUTCDay() === 0
  )
    await page
      .getByLabel("Day")
      .fill(new Date(Date.now() + 19_800_000 - 86_400_000).toISOString().slice(0, 10));
  await row("Priya Sharma").getByRole("button", { name: "Complete" }).click();
  await tab(page, "Automation");
  await expect(page.getByText(/Root canal: .*4 × Gutta-percha points.* left the stock/)).toBeVisible({
    timeout: 25_000,
  });
  await tab(page, "Stock");
  const order = row(`32 × ${item}`);
  await expect(order).toContainText("Draft");

  const admin = await (await browser.newContext(info.project.use)).newPage();
  await enter(admin, "admin");
  await tab(admin, "Stock");
  await admin
    .locator(".rows > li", { hasText: `32 × ${item}` })
    .getByRole("button", { name: "Approve" })
    .click();
  await expect(admin.locator(".rows > li", { hasText: `32 × ${item}` })).toContainText("Approved");
  await admin.context().close();

  await order.getByRole("button", { name: "Received" }).click({ timeout: 40_000 });
  await page.evaluate(() => scrollTo(0, 0)); // The menu on top must not half cover a button.
  await accessible(page);
  await page.getByRole("button", { name: "Add to stock" }).click();
  await expect(order).toContainText("Received");
  await expect(row(item).filter({ hasText: "reorder at" })).toContainText("60 piece");
});

/** The whole demo in one go, the way docs/PHASE-16.md shows it to people. */
test("one visitor, from sign-up to working as a doctor", async ({ page, browser, request }, info) => {
  test.skip(info.project.name !== "desktop", "Each part also runs on a phone, in its own test.");
  test.setTimeout(180_000);
  const press = (where, name) => where.getByRole("button", { name, exact: true }).click();
  const open = async () => (await browser.newContext(info.project.use)).newPage();
  const email = `kavya.${info.retry}@example.com`;
  const owner = await open();
  const ownerEmail = `omar.${info.retry}@example.com`;
  await teamAccount(owner, "Omar Test", ownerEmail, () =>
    request.post("/appoint-owner", { data: ownerEmail }),
  );
  const income = owner.locator(".facts div", { hasText: "Income" }).locator("dd");
  const before = await income.textContent();

  // Sign up, and book.
  const password = page.getByLabel("Password", { exact: true });
  await page.goto("/app.html");
  await press(page, "Create account");
  await page.getByLabel("Name").fill("Kavya Test");
  await page.getByLabel("Email").fill(email);
  await password.fill("Correct-horse-9");
  await press(page, "Email me a code");
  await page.getByLabel("Code from the email").fill("482913");
  await press(page, "Confirm");
  await expect(page.getByText("This is your own demo account")).toBeVisible();
  await page.goto("/");
  await page.getByRole("button", { name: /Book ?Tooth filling/ }).click();
  await page.locator("[role=group] .pick button").first().click();
  const [saved] = await Promise.all([
    page.waitForResponse((answer) => answer.url().endsWith("/api/appointments")),
    press(page, "Confirm demo booking"),
  ]);
  const visit = await saved.json();
  await expect(page.getByText("Your demo visit is booked")).toBeVisible();

  // The front desk. Its screen offers Check in on the day itself, so the test asks the API instead.
  const desk = await open();
  await enter(desk, "front desk");
  const { token } = await (
    await request.post("/api/demo-session", {
      headers: signed('{"role":"staff"}'),
      data: '{"role":"staff"}',
    })
  ).json();
  for (const status of ["checked_in", "completed"]) {
    const body = JSON.stringify({ status });
    const answer = await request.patch(`/api/appointments/${visit.id}`, {
      headers: { ...signed(body), "x-clinic-token": token },
      data: body,
    });
    expect(answer.ok()).toBe(true);
  }
  await tab(desk, "Automation");
  await expect(desk.getByText(/Tooth filling: .* left the stock/).first()).toBeVisible({ timeout: 25_000 });

  // The bill made itself. Pay it, and the owner's income goes up.
  await page.goto("/app.html#bills");
  const bill = page.locator(".rows > li", { hasText: "Tooth filling" });
  await bill.getByRole("link", { name: /^Pay now/ }).click();
  await page.getByRole("button", { name: /^Pay ₹/ }).click();
  await expect(page.getByLabel("Demo code")).toBeVisible();
  await page.getByLabel("Demo code").fill(await page.locator(".pay p b").textContent());
  await page.getByRole("button", { name: /^Approve/ }).click();
  await expect(page.getByRole("heading", { name: "Payment received" })).toBeVisible();
  await tab(page, "Messages");
  await expect(page.getByText(/paid online \(demo\)/).first()).toBeVisible({ timeout: 25_000 });
  await expect(income).not.toHaveText(before, { timeout: 40_000 });

  // A forgotten password.
  await press(page, "Sign out");
  await press(page, "Sign in");
  await press(page, "Forgot password?");
  await page.getByLabel("Email").fill(email);
  await press(page, "Email me a code");
  await page.getByLabel("Code from the email").fill("482913");
  await page.getByLabel("New password").fill("Better-horse-10");
  await press(page, "Save and sign in");

  // The second code, a request, and the owner's yes.
  await tab(page, "Account");
  await press(page, "Set it up");
  await password.fill("Better-horse-10");
  await press(page, "Show the QR code");
  const key = (await page.locator(".key").textContent()).replaceAll(" ", "");
  await page.getByLabel("Code from the app").fill(appCode(key));
  await press(page, "Turn on");
  await press(page, "Ask for a role");
  await page.locator("select[name=role]").selectOption("doctor");
  await press(page, "Send request");
  await expect(page.getByText("Waiting for the clinic's owner")).toBeVisible();
  await tab(owner, "Team");
  await owner
    .locator("li", { hasText: "Wants to work as: doctor" })
    .filter({ hasNotText: "(sample)" })
    .getByRole("button", { name: "Approve" })
    .first()
    .click();
  await expect(owner.getByRole("button", { name: "End role" }).first()).toBeVisible();
  await press(page, "Sign out");
  await press(page, "Sign in");
  await page.getByLabel("Email").fill(email);
  await password.fill("Better-horse-10");
  await press(page, "Sign in");
  await page.getByLabel("Code from the app").fill(appCode(key, 1));
  await press(page, "Sign in");
  await expect(page.getByText("You work here as: doctor")).toBeVisible();
  await expect(page.locator(".tabs").getByRole("link", { name: "Patients" })).toBeVisible();
  await Promise.all([owner, desk].map((other) => other.context().close()));
});

test("a dentist opens a record and adds a note", async ({ page }) => {
  await enter(page, "doctor");
  await tab(page, "Patients"); // Not Today, which is empty on Sundays.
  await page.locator(".rows button, .rows a").first().click();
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
  "front desk": ["Today", "Patients", "Bills", "Stock", "My shifts", "Automation", "AI assistant"],
  doctor: ["Today", "Patients", "Stock", "My shifts", "AI assistant"],
  accountant: ["Overview", "Bills", "Expenses", "Stock", "My shifts"],
  admin: [
    "Overview",
    "Today",
    "Patients",
    "Bills",
    "Expenses",
    "Stock",
    "Team",
    "Hiring",
    "Audit log",
    "Automation",
    "AI assistant",
  ],
};

/** The smallest phone in use, which is also how a wide screen looks at 400% zoom. Nothing may stick out. */
async function fitsSmallPhone(page) {
  const before = page.viewportSize();
  await page.setViewportSize({ width: 320, height: 640 });
  const out = await page.evaluate(() =>
    [...document.querySelectorAll("main *, nav *")]
      .filter((item) => {
        const box = item.getBoundingClientRect();
        const scrolls = item.closest(".tabs, .chart, .off-screen") !== null;
        return box.width > 0 && box.height > 0 && !scrolls && (box.right > 321 || box.left < -1);
      })
      .map((item) => `${item.tagName} ${item.className} ${item.textContent.slice(0, 30)}`),
  );
  expect(out, "wider than a small phone").toEqual([]);
  await page.setViewportSize(before);
}

for (const [role, names] of Object.entries(SCREENS)) {
  test(`every ${role} screen is accessible and fits a small phone`, async ({ page }) => {
    test.slow();
    await enter(page, role);
    for (const name of names) {
      await tab(page, name);
      await expect(page.locator(".panel h2").first()).toBeVisible();
      await page.waitForLoadState("networkidle");
      await accessible(page);
      await fitsSmallPhone(page);
    }
  });
}

test("the login, careers and about pages are accessible and fit a small phone", async ({ page }) => {
  await page.goto("/app.html");
  await expect(page.getByRole("heading", { name: "Choose a demo login" })).toBeVisible();
  await accessible(page);
  await fitsSmallPhone(page);
  await page.goto("/careers.html");
  await expect(page.getByText("Dental assistant").first()).toBeVisible();
  await accessible(page);
  await fitsSmallPhone(page);
  await page.goto("/about.html");
  await expect(page.getByText(/answered in \d+ ms/)).toBeVisible();
  await accessible(page);
  await fitsSmallPhone(page);
});
