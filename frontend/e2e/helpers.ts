import { expect, type Page } from "@playwright/test";
import { readFileSync } from "node:fs";
import { join } from "node:path";

const axe = readFileSync(join(process.cwd(), "node_modules/axe-core/axe.min.js"), "utf8");
export const PASSWORD = "browser-test-password";

/** WCAG 2.2 A and AA rules that a machine can check. This does not replace a manual audit. */
export async function accessible(page: Page, where: string) {
  await page.evaluate(axe);
  const found = await page.evaluate(async () => {
    const run = (window as unknown as { axe: { run: (c: unknown, o: object) => Promise<{ violations: { id: string; nodes: { target: unknown; failureSummary?: string }[] }[] }> } }).axe.run;
    const r = await run(document, { runOnly: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"] });
    return r.violations.map((v) => `${v.id}: ${v.nodes.slice(0, 4).map((n) => `${JSON.stringify(n.target)} ${n.failureSummary?.split("\n")[1]?.trim() ?? ""}`).join(" | ")}`);
  });
  expect.soft(found, `accessibility of ${where}`).toEqual([]);
}

export async function noSidewaysScroll(page: Page, where: string) {
  expect.soft(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth), `sideways scroll on ${where}`).toBeLessThanOrEqual(0);
}

/** Collects script errors and unexpected failed requests. The report is shown in a frame without scripts, which the test tool itself runs into. */
export function watch(page: Page) {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  page.on("console", (m) => { if (m.type() === "error" && !/status of (401|404|409|422)|frame is sandboxed/.test(m.text())) errors.push(m.text()); });
  return errors;
}

export async function register(page: Page, name: string) {
  const email = `${name.toLowerCase().replace(/\W+/g, ".")}.${Date.now()}@example.org`;
  await page.goto("/register");
  await page.getByLabel("Name").fill(name);
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page).toHaveURL(/\/app$/);
  return email;
}
