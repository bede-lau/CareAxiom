import { expect, test } from "@playwright/test";

for (const [language, question] of [
  ["Malay", "Tunjukkan tinjauan NFHS di Darbhanga."],
  ["Mandarin", "请显示达尔班加的资料核查清单。"],
]) {
  test(`routes typed ${language} questions without voice controls`, async ({ page }) => {
    await page.goto("/");
    const assistant = page.locator("details.planner-assistant");
    await expect(assistant).not.toHaveAttribute("open");
    await expect(page.getByRole("heading", { name: "Planner", exact: true })).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(
      await page.evaluate(() => document.documentElement.clientWidth),
    );
    await assistant.locator("summary").first().click();
    await expect(assistant.locator('input[type="file"], audio, select')).toHaveCount(0);
    await expect(assistant).not.toContainText(/voice|recording|transcribe|microphone/i);
    const submit = assistant.getByRole("button", { name: "Ask planner" });
    await expect(submit).toBeDisabled();
    await assistant.getByLabel("Question", { exact: true }).fill(question);
    await expect(assistant.locator(".assistant-results")).toHaveCount(0);
    await submit.click();
    if (language === "Malay") {
      await expect(assistant.getByRole("heading", { name: "NFHS-5 district survey" })).toBeVisible();
      await expect(assistant.getByText(/institutional births · 69.9%/i)).toBeVisible();
    } else {
      await expect(assistant.getByRole("heading", { name: "Verification queue" })).toBeVisible();
      await expect(assistant.getByText(/records match this scope/)).toBeVisible();
      await expect(assistant.getByText("Lifecare Hospital", { exact: true })).toBeVisible();
      await expect(assistant.getByText("Skin Hair Laser Clinic", { exact: true })).toBeVisible();
    }
  });
}

test("asks from text and applies the returned documentary filters", async ({ page }) => {
  await page.goto("/");
  const assistant = page.locator("details.planner-assistant");
  await assistant.locator("summary").first().click();
  await assistant.getByLabel("Question")
    .fill("Show emergency surgery documentation in Darbhanga within 50 km.");
  await assistant.getByRole("button", { name: "Ask planner" }).click();
  await expect(assistant.getByRole("heading", { name: "Documentary evidence" })).toBeVisible();
  await expect(assistant.getByText(/50 km straight-line radius/)).toBeVisible();
  await assistant.getByRole("button", { name: "Use these planner filters" }).click();
  await expect(page.getByRole("combobox", { name: "Capability", exact: true }))
    .toHaveValue("emergency_surgery_documentation");
  await expect(page.getByRole("button", { name: "50 km" })).toHaveAttribute("aria-pressed", "true");
});
