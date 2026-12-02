import { expect, test } from "@playwright/test";

test("opens the planner with the embedded Facility Trust Desk", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Planner", exact: true })).toBeVisible();
  await expect(page.getByText("Facility Trust Desk", { exact: true })).toBeVisible();
});

test("keeps NFHS district context on a separate context axis", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByText("Separate context axis", { exact: true })).toBeVisible();
  await expect(page.getByText("NFHS district context", { exact: true })).toBeVisible();
});

test("shows geography conflicts without silently accepting district assignment", async ({ page }) => {
  await page.goto("/");
  await page.getByLabel("Facility record").selectOption({ label: "Lifecare Hospital" });
  await expect(page.getByRole("alert").getByText("Location conflict")).toBeVisible();
  await expect(page.getByText(/City: Siwan/)).toBeVisible();
  await expect(page.getByText(/excluded from confident planning results/i)).toBeVisible();
});

test("saves and reopens a scenario", async ({ page }) => {
  const scenarioName = "E2E saved scenario";
  await page.goto("/");
  await page.getByRole("button", { name: "Save scenario" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Name").fill(scenarioName);
  await dialog.getByRole("button", { name: "Save scenario" }).click();
  await expect(dialog).toBeHidden();
  const openNavigation = page.getByRole("button", { name: "Open navigation" });
  if (await openNavigation.isVisible()) {
    await openNavigation.click();
  }
  await page.getByRole("button", { name: "Scenarios" }).click();
  await expect(page.getByRole("heading", { name: scenarioName, exact: true })).toBeVisible();
});

test("does not expose Referral Copilot in default navigation", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("navigation").getByText("Referral Copilot")).toHaveCount(0);
});

test("keeps Tavily verification reviewer-triggered and cached by default", async ({ page }) => {
  await page.goto("/");
  const openNavigation = page.getByRole("button", { name: "Open navigation" });
  if (await openNavigation.isVisible()) {
    await openNavigation.click();
  }
  await page.getByRole("button", { name: "Verification Queue", exact: true }).click();
  await page.getByRole("button", { name: "Check external sources" }).click();
  await expect(page.getByText("Cached mode made no external request.")).toBeVisible();
});

test("keeps public scenario notes private and the review queue read-only", async ({ browser, page, request }) => {
  const health = await request.get("/api/health");
  expect(health.ok()).toBeTruthy();
  test.skip((await health.json()).identity_mode !== "public_demo", "Requires the public demo mode.");

  const scenarioName = "Private public-demo scenario";
  const scenarioRequests: string[] = [];
  page.on("request", (outgoing) => {
    if (new URL(outgoing.url()).pathname.startsWith("/api/scenarios")) {
      scenarioRequests.push(outgoing.url());
    }
  });
  await page.goto("/");
  await expect(page.getByText(/frozen Darbhanga snapshot/)).toBeVisible();
  await page.getByRole("button", { name: "Save scenario" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Name").fill(scenarioName);
  await dialog.getByLabel("Decision notes").fill("Notes stored in this browser.");
  await dialog.getByRole("button", { name: "Save scenario" }).click();
  await expect(dialog).toBeHidden();

  await page.reload();
  const navigation = page.getByRole("button", { name: "Open navigation" });
  if (await navigation.isVisible()) await navigation.click();
  await page.getByRole("button", { name: "Scenarios", exact: true }).click();
  await expect(page.getByRole("heading", { name: scenarioName })).toBeVisible();
  await expect(page.getByText("darbhanga-demo-core-v1")).toBeVisible();
  await expect(page.getByText("0 supported records out of 15 observed.")).toBeVisible();
  await expect(page.getByText("Notes stored in this browser.")).toBeVisible();
  expect(scenarioRequests).toEqual([]);

  const otherContext = await browser.newContext();
  try {
    const otherPage = await otherContext.newPage();
    await otherPage.goto(page.url());
    const otherNavigation = otherPage.getByRole("button", { name: "Open navigation" });
    if (await otherNavigation.isVisible()) await otherNavigation.click();
    await otherPage.getByRole("button", { name: "Scenarios", exact: true }).click();
    await expect(otherPage.getByText(/save and reopen planning scenarios on this browser/i)).toBeVisible();
    await expect(otherPage.getByText(scenarioName)).toHaveCount(0);
  } finally {
    await otherContext.close();
  }

  if (await navigation.isVisible()) await navigation.click();
  await page.getByRole("button", { name: "Verification Queue", exact: true }).click();
  await expect(page.getByText(/read-only queue/)).toBeVisible();
  await expect(page.getByRole("button", { name: "Confirm decision" })).toHaveCount(0);
  await page.getByRole("button", { name: "Check external sources" }).click();
  await expect(page.getByText("Cached mode made no external request.")).toBeVisible();
});
