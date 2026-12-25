import { expect, test } from "@playwright/test";
import { PASSWORD, register, watch } from "./helpers";

test("from the paper to the report, only through the interface", async ({ page }) => {
  const errors = watch(page);
  await register(page, "Asha Rao");
  await page.getByRole("button", { name: "Open the demonstration" }).click();
  await expect(page).toHaveURL(/\/app\/projects\/\w+$/);

  // The worker reads the paper, then a person has to approve what was found.
  await expect(page.getByRole("note").getByText("needs your review")).toBeVisible({ timeout: 60_000 });
  await page.getByRole("link", { name: "Methodology", exact: true }).click();
  await expect(page.getByRole("region", { name: "Published results" })).toContainText("89.72%");

  // A correction makes a new version and keeps what the paper says.
  await page.getByRole("button", { name: "Change max_depth" }).click();
  await page.getByLabel("Value", { exact: true }).fill("12");
  await page.getByLabel("Reason", { exact: true }).fill("Checked in the appendix");
  await page.getByRole("button", { name: "Save as a new version" }).click();
  await expect(page.getByText("The paper says 10")).toBeVisible();
  await page.getByRole("button", { name: "Change max_depth" }).click();
  await page.getByLabel("Value", { exact: true }).fill("10");
  await page.getByRole("button", { name: "Save as a new version" }).click();
  await page.getByRole("button", { name: "Approve version 3" }).click();
  await expect(page.getByText("Version 3 approved")).toBeVisible();

  // Plan: values come from the paper, and nothing runs yet.
  await page.getByRole("link", { name: "Experiments" }).last().click();
  await page.getByRole("link", { name: "Plan an experiment" }).first().click();
  await expect(page.getByLabel("n_estimators")).toHaveValue("200");
  await page.getByLabel("Seeds").fill("0-4");
  await page.getByRole("button", { name: "Check this plan" }).click();
  await expect(page.getByRole("heading", { name: "Approve this experiment" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Runs", exact: true })).toHaveCount(0);

  // The criteria are locked before anything runs.
  await page.getByRole("button", { name: "Set the criteria" }).click();
  await page.getByLabel("Tolerance (points)").first().fill("3");
  await page.getByRole("button", { name: "Lock these criteria" }).click();
  await expect(page.getByText("Criteria version 1", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Approve and run 5 times" }).click();

  // Execution, decision and the second check.
  await expect(page.getByRole("heading", { name: "Decision" })).toBeVisible({ timeout: 120_000 });
  await expect(page.getByText("Audit confirmed")).toBeVisible({ timeout: 30_000 });
  await expect(page.getByRole("region", { name: "Runs" }).getByText("Completed")).toHaveCount(5);
  await page.getByRole("button", { name: /Logs/ }).first().click();
  await expect(page.getByRole("dialog").getByText("predictions.csv")).toBeVisible();
  await page.keyboard.press("Escape");

  await page.getByRole("link", { name: "Open the verification" }).click();
  await expect(page.getByRole("heading", { name: "Every check" })).toBeVisible();
  const manifest = page.waitForEvent("download");
  await page.getByRole("link", { name: "Manifest" }).click();
  expect((await manifest).suggestedFilename()).toMatch(/^manifest-.*\.json$/);

  await page.getByRole("button", { name: "Create a report" }).click();
  await expect(page).toHaveURL(/\/reports$/);
  await expect(page.frameLocator("iframe").getByRole("heading", { name: "Published and reproduced results" })).toBeVisible();

  await page.getByRole("link", { name: "Audit", exact: true }).click();
  await page.getByRole("button", { name: "Check the chain" }).click();
  await expect(page.getByText("The chain is intact")).toBeVisible();
  expect(errors).toEqual([]);
});

test("roles limit what the interface offers, and strangers see nothing", async ({ page, browser }) => {
  await register(page, "Owner One");
  await page.getByRole("button", { name: "Open the demonstration" }).click();
  await expect(page.getByRole("note").getByText("needs your review")).toBeVisible({ timeout: 60_000 });
  const project = page.url();

  const other = await (await browser.newContext()).newPage();
  const email = await register(other, "Viewer Two");
  await other.goto(project);
  await expect(other.getByText("This could not be loaded")).toBeVisible();

  await page.goto(`${project}/settings`);
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Role", { exact: true }).selectOption("VIEWER");
  await page.getByRole("button", { name: "Invite" }).click();
  await expect(page.getByText("Invited as viewer")).toBeVisible();

  await other.goto("/app/collaborators");
  await other.getByRole("button", { name: "Accept" }).click();
  await other.goto(`${project}/methodology`);
  await expect(other.getByRole("heading", { name: "Published results" })).toBeVisible();
  await expect(other.getByRole("button", { name: /Approve version/ })).toHaveCount(0);
  await expect(other.getByRole("button", { name: /^Change / })).toHaveCount(0);
  await other.close();
});

test("signing in and out", async ({ page }) => {
  const email = await register(page, "Kiran Das");
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page).toHaveURL(/\/login/);
  await page.goto("/app/usage");
  await expect(page).toHaveURL(/\/login\?next=%2Fapp%2Fusage/);
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill("not the password");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("alert").first()).toContainText("not correct");
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).toHaveURL(/\/app\/usage/);
});

test("the keyboard reaches navigation, search and dialogs", async ({ page }) => {
  await register(page, "Meera Iyer");
  await page.reload();
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  await page.keyboard.press("Tab");
  await expect(page.getByRole("link", { name: "Skip to the content" })).toBeFocused();
  await page.keyboard.press("Control+k");
  await expect(page.getByRole("searchbox", { name: "Project or paper title" })).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog")).toHaveCount(0);
});
