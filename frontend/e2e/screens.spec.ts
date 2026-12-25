import { expect, test, type Page } from "@playwright/test";
import { accessible, noSidewaysScroll, watch } from "./helpers";

/** Runs against the finished demonstration of `replicalab demo`. */
const [email, password] = [process.env.DEMO_EMAIL ?? "demo@replicalab.example", process.env.DEMO_PASSWORD ?? ""];
const sizes = { desktop: [1440, 900], tablet: [834, 1112], mobile: [390, 844] } as const;
const global = ["/app", "/app/projects", "/app/projects/new", "/app/experiments", "/app/datasets", "/app/repositories", "/app/reports", "/app/evaluation", "/app/agents", "/app/usage", "/app/collaborators", "/app/settings"];
const inside = ["", "/paper", "/methodology", "/graph", "/datasets", "/repository", "/experiments", "/experiments/new", "/verification", "/reports", "/audit", "/settings"];

async function settled(page: Page) {
  await expect(page.getByRole("heading", { level: 1 }).first()).toBeVisible();
  await expect(page.locator(".skeleton")).toHaveCount(0);
  await page.waitForTimeout(400);
}

for (const [name, [width, height]] of Object.entries(sizes))
  for (const theme of name === "desktop" ? ["dark", "light"] : ["dark"])
    test(`every screen: ${name}, ${theme}`, async ({ page }) => {
      test.skip(!password, "Set DEMO_PASSWORD to the password of the demonstration account.");
      test.setTimeout(400_000);
      const errors = watch(page);
      await page.setViewportSize({ width, height });
      for (const path of ["/", "/login", "/register", "/missing"]) {
        await page.goto(path);
        await page.waitForTimeout(1200);
        await noSidewaysScroll(page, path);
        await accessible(page, path);
      }
      await page.goto("/login");
      await page.getByLabel("Email").fill(email);
      await page.getByLabel("Password").fill(password);
      await page.getByRole("button", { name: "Sign in" }).click();
      await expect(page).toHaveURL(/\/app$/);
      const headers = { "X-Requested-With": "replicalab", Origin: new URL(page.url()).origin };
      await page.request.patch("/api/v1/me", { data: { theme }, headers });
      const project = (await (await page.request.get("/api/v1/projects")).json()).items.at(-1).id as string;
      const experiments = (await (await page.request.get(`/api/v1/projects/${project}/experiments`)).json()) as { id: string }[];
      const root = `/app/projects/${project}`;
      const paths = [...global, ...inside.map((p) => root + p), ...experiments.map((e) => `${root}/experiments/${e.id}`), `${root}/experiments/compare?ids=${experiments.map((e) => e.id).join(",")}`];
      for (const path of paths) {
        await page.goto(path);
        await settled(page);
        await noSidewaysScroll(page, path);
        await accessible(page, `${path} (${name}, ${theme})`);
        if (process.env.SCREENSHOTS) await page.screenshot({ path: `${process.env.SCREENSHOTS}/${name}-${theme}-${path.replace(root, "project").replace(/\?.*/, "").replace(/\W+/g, "-")}.png`, fullPage: true });
      }
      await page.request.patch("/api/v1/me", { data: { theme: "dark" }, headers });
      expect(errors).toEqual([]);
    });
