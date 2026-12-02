import { expect, test } from "@playwright/test";

const shot = (name: string) => ({ path: `e2e/screenshots/${name}.png`, fullPage: true });

test("overview shows counts, activity and the mock banner", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByTestId("mock-banner")).toBeVisible();
  await expect(page.getByTestId("stat-total")).toContainText(/\d/);
  await expect(page.getByTestId("stat-phishing")).toContainText("Agent finding");
  await expect(page.getByTestId("activity").locator("figure")).toBeVisible();
  await expect(page.getByTestId("no-test-report")).toBeVisible();
  await page.screenshot(shot("overview"));
});

test("range toggle updates the URL", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("radio", { name: "7d" }).click();
  await expect(page).toHaveURL(/range=7d/);
  await expect(page.getByTestId("activity")).toContainText("last 7 days");
});

test("emails list filters, searches and opens an investigation", async ({ page }) => {
  await page.goto("/emails");
  await expect(page.getByTestId("email-table")).toBeVisible();
  await page.screenshot(shot("emails"));

  await page.getByRole("radio", { name: "Spam" }).click();
  await expect(page).toHaveURL(/label=spam/);
  for (const badge of await page.getByTestId("email-table").locator("tbody tr").all()) {
    await expect(badge).toContainText("Spam");
  }

  await page.getByRole("textbox", { name: "Search sender or subject" }).fill("mailbox");
  await expect(page).toHaveURL(/q=mailbox/);
  await page
    .getByRole("link", { name: /mailbox storage full/ })
    .first()
    .click();

  await expect(page.getByTestId("email-subject")).toHaveText(/mailbox storage full/);
  await expect(page.getByTestId("email-body").locator("mark").first()).toBeVisible();
  await expect(page.getByTestId("url-list")).toContainText("hxxp://mail-quota[.]example");
  await expect(page.getByTestId("email-body").locator("a")).toHaveCount(0);
  await page.getByTestId("evidence-list").getByRole("button").first().click();
  await page.screenshot(shot("investigation"));
});

test("sidebar shortcut shows agent failures with a retry", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("link", { name: /Agent failures/ }).click();
  await expect(page).toHaveURL(/status=agent_failed/);
  await page.getByTestId("email-table").locator("tbody tr a").first().click();
  await expect(page.getByTestId("agent-panel")).toContainText("The agents could not finish");
  await page.screenshot(shot("agent-failed"));
  await page.getByRole("button", { name: "Retry agents" }).click();
  await expect(page.getByTestId("agent-panel")).toContainText(/Agents running/);
});

test("evaluation says not yet available", async ({ page }) => {
  await page.goto("/evaluation");
  await expect(page.getByTestId("eval-test_report")).toContainText("Not yet available");
  await page.screenshot(shot("evaluation"));
});

test("stat cards open the filtered email list", async ({ page }) => {
  for (const [id, url, check] of [
    ["stat-legit", /label=legitimate/, "Legitimate"],
    ["stat-spam", /label=spam/, "Spam"],
    ["stat-phishing", /phishing=yes/, "Likely phishing"],
  ] as const) {
    await page.goto("/");
    await page.getByTestId(id).click();
    await expect(page).toHaveURL(url);
    const rows = page.getByTestId("email-table").locator("tbody tr");
    await expect(rows.first()).toBeVisible();
    for (const row of await rows.all()) await expect(row).toContainText(check);
  }
});
