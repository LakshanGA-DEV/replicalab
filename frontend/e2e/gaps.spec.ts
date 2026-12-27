import { expect, test } from "@playwright/test";
import { readFileSync } from "node:fs";
import { accessible, noSidewaysScroll, register, watch } from "./helpers";

/** What helps a person past the gaps of a paper: its code, the data checks and the advice on runs. */
test("gaps are filled from the code, risky columns are left out, runs are advised", async ({ page }) => {
  const errors = watch(page);
  await register(page, "Kavin Raj");
  await page.goto("/app/projects/new");
  await page.getByLabel("Name").fill("Gaps");
  await page.getByRole("button", { name: "Create project" }).click();
  await expect(page).toHaveURL(/\/paper$/);
  const root = page.url().replace(/\/paper$/, "");
  await page.locator('input[type="file"]').setInputFiles(process.env.PAPER_WITH_MANY_RESULTS!);
  await page.getByRole("button", { name: "Read this PDF" }).click();
  await expect(page.getByRole("heading", { name: "Three networks on three datasets" })).toBeVisible({ timeout: 60_000 });

  // The results can be taken along as a table.
  await page.goto(`${root}/methodology`);
  const [file] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: "CSV" }).click()]);
  expect(file.suggestedFilename()).toBe("published-results.csv");
  const csv = readFileSync(await file.path(), "utf8").trim().split("\r\n");
  expect(csv).toHaveLength(19);
  expect(csv[0]).toMatch(/^metric,value,as printed/);

  // Three settings stand only in the code. One is left out on purpose.
  await page.goto(`${root}/repository`);
  await page.locator('input[type="file"]').setInputFiles(process.env.CODE_ARCHIVE!);
  await page.getByRole("button", { name: "Store and inspect" }).click();
  await expect(page.getByRole("heading", { name: "Fill gaps in the paper" })).toBeVisible();
  await page.getByRole("checkbox", { name: /Epochs/ }).uncheck();
  await accessible(page, "fill gaps");
  await noSidewaysScroll(page, "fill gaps");
  await page.getByRole("button", { name: "Use these 2 settings" }).click();
  await expect(page.getByText("Saved as methodology version 2")).toBeVisible();
  await page.getByRole("link", { name: "Check and approve it" }).click();
  await expect(page.getByText(/The code of code uses it in train\.py, line 1/).first()).toBeVisible();

  // A copy of the target and a record number are named before they are used.
  await page.getByRole("checkbox", { name: /Accuracy of ResNet, SVHN/ }).check();
  await page.getByRole("button", { name: "Save targets" }).click();
  await page.getByRole("button", { name: "Approve version 3" }).click();
  const rows = Array.from({ length: 90 }, (_, i) => `${1000 + i},${(i * 7919) % 31},${i % 3 ? 4 : 9},${i % 3 ? "no" : "yes"}`);
  await page.goto(`${root}/datasets`);
  await page.locator('input[type="file"]').first().setInputFiles({ name: "t.csv", mimeType: "text/csv", buffer: Buffer.from(["record_id,size,code,label", ...rows].join("\n")) });
  await page.getByRole("button", { name: /Store and check|Add|Upload/ }).last().click();
  await expect(page.getByText("Target leakage")).toBeVisible();
  await page.goto(`${root}/experiments/new`);
  await expect(page.getByText("2 columns look risky as inputs")).toBeVisible();
  await accessible(page, "risky columns");
  await page.getByRole("button", { name: "Leave them out" }).click();
  await expect(page.getByText("2 columns look risky as inputs")).toHaveCount(0);
  await expect(page.getByRole("checkbox", { name: "record_id" })).toBeChecked();

  // The paper of the demonstration prints a spread, so the number of runs can be advised.
  const demo = await page.request.post("/api/v1/projects/demo", { headers: { "X-Requested-With": "replicalab", Origin: new URL(page.url()).origin } });
  const id = (await demo.json()).id as string;
  await expect.poll(async () => (await (await page.request.get(`/api/v1/projects/${id}/methodologies`)).json()).length, { timeout: 60_000 }).toBeGreaterThan(0);
  await page.goto(`/app/projects/${id}/verification`);
  await page.getByRole("button", { name: "Set the criteria" }).first().click();
  const dialog = page.getByRole("dialog");
  await expect(dialog.getByText(/runs fit this tolerance/)).toBeVisible();
  await accessible(page, "advice on runs");
  await dialog.getByRole("button", { name: /^Use \d+$/ }).click();
  await expect(dialog.getByRole("button", { name: /^Use \d+$/ })).toHaveCount(0);
  expect(errors).toEqual([]);
});
