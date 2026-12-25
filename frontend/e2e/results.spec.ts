import { expect, test } from "@playwright/test";
import { accessible, noSidewaysScroll, register, watch } from "./helpers";

test("a person chooses what to reproduce from a paper with many results", async ({ page }) => {
  const errors = watch(page);
  await register(page, "Nila Raman");
  await page.goto("/app/projects/new");
  await page.getByLabel("Name").fill("Three networks");
  await page.getByRole("button", { name: "Create project" }).click();
  await expect(page).toHaveURL(/\/paper$/);
  await page.locator('input[type="file"]').setInputFiles(process.env.PAPER_WITH_MANY_RESULTS!);
  await page.getByRole("button", { name: "Read this PDF" }).click();
  await expect(page.getByRole("heading", { name: "Three networks on three datasets" })).toBeVisible({ timeout: 60_000 });
  await page.getByRole("link", { name: "Methodology", exact: true }).click();

  // Nothing is chosen for the person, and a long list starts short.
  const table = page.getByRole("region", { name: "Published results" });
  await expect(page.getByText("Choose what to reproduce")).toBeVisible();
  await expect(table.locator("tbody tr")).toHaveCount(12);
  await page.getByRole("button", { name: "Show all 18" }).click();
  await expect(table.locator("tbody tr")).toHaveCount(18);
  await accessible(page, "results");
  await noSidewaysScroll(page, "results");

  // Search, then choose. A second accuracy replaces the first.
  await page.getByLabel("Search results").fill("vgg cifar");
  await expect(table.locator("tbody tr")).toHaveCount(2);
  await page.getByRole("checkbox", { name: /Accuracy of VGG, CIFAR-10/ }).check();
  await page.getByLabel("Search results").fill("");
  await page.getByRole("checkbox", { name: /Accuracy of ResNet, SVHN/ }).check();
  await page.getByRole("checkbox", { name: /ROC-AUC.* of ResNet, SVHN/ }).check();
  await expect(page.getByText("2 targets chosen")).toBeVisible();
  await expect(page.getByRole("checkbox", { name: /Accuracy of VGG, CIFAR-10/ })).not.toBeChecked();
  await page.getByRole("button", { name: "Save targets" }).click();
  await expect(page.getByRole("button", { name: "Approve version 2" })).toBeVisible();
  await expect(page.getByText("Choose what to reproduce")).toHaveCount(0);
  await expect(table.locator("tbody tr").first()).toContainText("92.1");

  // Editing one value keeps everything else, including the chosen targets.
  await page.getByRole("region", { name: "Published results" }).scrollIntoViewIfNeeded();
  await page.getByRole("button", { name: "Edit", exact: true }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Search results").fill("mlp mnist");
  await dialog.getByLabel("Value", { exact: true }).first().fill("94.9%");
  await accessible(page, "edit results");
  await dialog.getByRole("button", { name: "Save as a new version" }).click();
  await expect(page.getByRole("button", { name: "Approve version 3" })).toBeVisible();
  await expect(page.getByRole("checkbox", { checked: true, name: /^Reproduce/ })).toHaveCount(2);
  await page.getByLabel("Search results").fill("mlp mnist accuracy");
  await expect(table).toContainText("94.90%");
  expect(errors).toEqual([]);
});
