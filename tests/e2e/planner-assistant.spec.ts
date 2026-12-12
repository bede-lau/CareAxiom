import { expect, test } from "@playwright/test";

test.use({
  launchOptions: {
    args: ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"],
  },
});

function exampleWav() {
  const bytes = Buffer.alloc(44 + 22_050 * 2);
  bytes.write("RIFF", 0);
  bytes.writeUInt32LE(bytes.length - 8, 4);
  bytes.write("WAVEfmt ", 8);
  bytes.writeUInt32LE(16, 16);
  bytes.writeUInt16LE(1, 20);
  bytes.writeUInt16LE(1, 22);
  bytes.writeUInt32LE(22_050, 24);
  bytes.writeUInt32LE(44_100, 28);
  bytes.writeUInt16LE(2, 32);
  bytes.writeUInt16LE(16, 34);
  bytes.write("data", 36);
  bytes.writeUInt32LE(bytes.length - 44, 40);
  return bytes;
}

for (const source of ["upload", "microphone"] as const) {
  test(`reviews and routes a voice note from ${source}`, async ({ page }) => {
    const transcript = source === "upload"
      ? "Tunjukkan tinjauan NFHS di Darbhanga."
      : "请显示达尔班加的资料核查清单。";
    await page.route("**/api/planner/transcribe?*", async (route) => {
      const outgoing = route.request();
      const audio = outgoing.postDataBuffer();
      expect(outgoing.headers()["content-type"]).toBe("audio/wav");
      expect(audio?.toString("ascii", 0, 4)).toBe("RIFF");
      expect(audio?.readUInt16LE(22)).toBe(1);
      expect(audio?.readUInt32LE(24)).toBe(16_000);
      expect(audio?.readUInt16LE(34)).toBe(16);
      expect(new URL(outgoing.url()).searchParams.get("language"))
        .toBe(source === "upload" ? "ms" : "zh");
      await route.fulfill({ json: { transcript } });
    });
    await page.goto("/");
    const assistant = page.locator("details.planner-assistant");
    await expect(assistant).not.toHaveAttribute("open");
    await expect(page.getByRole("heading", { name: "Planner", exact: true })).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(
      await page.evaluate(() => document.documentElement.clientWidth),
    );
    await assistant.locator("summary").first().click();
    await assistant.getByLabel("Audio language").selectOption(source === "upload" ? "ms" : "zh");

    if (source === "upload") {
      await assistant.getByLabel("Upload a voice note").setInputFiles({
        buffer: exampleWav(), mimeType: "audio/wav", name: "district-question.wav",
      });
    } else {
      await assistant.getByRole("button", { name: "Record", exact: true }).click();
      await expect(assistant.getByRole("status")).toHaveText("Recording…");
      // Record enough frames to pass the minimum audio duration.
      await page.waitForTimeout(450);
      await assistant.getByRole("button", { name: "Stop recording" }).click();
    }

    await assistant.getByRole("button", { name: "Transcribe", exact: true }).click();
    const question = assistant.getByLabel("Question or transcript");
    await expect(question).toHaveValue(transcript);
    await expect(assistant.locator(".assistant-results")).toHaveCount(0);
    await question.fill(`${transcript} `);
    await assistant.getByRole("button", { name: "Ask planner" }).click();
    if (source === "upload") {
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
  await assistant.getByLabel("Question or transcript")
    .fill("Show emergency surgery documentation in Darbhanga within 50 km.");
  await assistant.getByRole("button", { name: "Ask planner" }).click();
  await expect(assistant.getByRole("heading", { name: "Documentary evidence" })).toBeVisible();
  await expect(assistant.getByText(/50 km straight-line radius/)).toBeVisible();
  await assistant.getByRole("button", { name: "Use these planner filters" }).click();
  await expect(page.getByRole("combobox", { name: "Capability", exact: true }))
    .toHaveValue("emergency_surgery_documentation");
  await expect(page.getByRole("button", { name: "50 km" })).toHaveAttribute("aria-pressed", "true");
});
