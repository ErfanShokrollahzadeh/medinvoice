import { test, expect, type Page } from "playwright/test";

async function login(page: Page, user: string) {
  await page.goto("/");
  await page.getByLabel("Username").fill(user);
  await page.getByLabel("Password").fill(process.env.DEMO_PASSWORD!);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { name: "Overview" })).toBeVisible();
}
const click = (page: Page, name: string) =>
  page.getByRole("button", { name, exact: true }).click();
test("Staff review, Admin approval and immutable history", async ({ page }) => {
  await login(page, "phase4_staff");
  await page.locator("main").getByRole("link", { name: "Upload PDF" }).click();
  await page.getByLabel("Choose PDF").setInputFiles("/tmp/phase4/german.pdf");
  await click(page, "Upload and open draft");
  await click(page, "Extract PDF");
  await expect(page.getByText("completed · pypdf")).toBeVisible();
  const url = page.url();
  const id = url.split("/").pop();
  const preview = await page.request.get("/api/invoices/" + id + "/preview/");
  expect(preview.headers()["content-type"]).toContain("application/pdf");
  for (const key of [
    "Invoice number",
    "Issue date",
    "Total",
    "Currency",
    "Provider",
    "Patient reference",
    "Line items",
  ])
    await click(page, "Use " + key);
  await expect(page.getByText("Item sum · 1234.56 EUR")).toBeVisible();
  await click(page, "Confirm review");
  await click(page, "Submit for review");
  await expect(page.getByText("Awaiting an Admin decision.")).toBeVisible();
  await expect(page.getByRole("button", { name: "Approve" })).toHaveCount(0);
  const token = (await page.context().cookies()).find(
    (c) => c.name === "csrftoken"
  )!;
  expect(
    (
      await page.request.post("/api/invoices/" + id + "/approve/", {
        headers: { "X-CSRFToken": token.value },
      })
    ).status()
  ).toBe(403);
  await click(page, "Log out");
  await expect(page.getByLabel("Username")).toBeVisible();
  await login(page, "phase4_admin");
  await page.goto(url);
  page.once("dialog", (dialog) => dialog.accept());
  await click(page, "Approve");
  await expect(page.getByText("Invoice approved.")).toBeVisible();
  await expect(
    page.getByLabel("Invoice number", { exact: true })
  ).toBeDisabled();
  await expect(page.locator(".event")).toHaveCount(6);
  await expect(page.locator(".event").first()).toContainText("phase4_admin");
  await page.screenshot({ path: "test-results/review.png", fullPage: true });
  await page.goto("/");
  await expect(page.getByText("DE-123", { exact: true })).toBeVisible();
  await page.screenshot({ path: "test-results/overview.png", fullPage: true });
});
test("bad uploads, backend errors and expired session", async ({ page }) => {
  await login(page, "phase4_staff");
  await page.goto("/#upload");
  const choose = page.getByLabel("Choose PDF");
  await choose.setInputFiles({
    name: "file.txt",
    mimeType: "text/plain",
    buffer: Buffer.from("text"),
  });
  await expect(page.getByRole("alert")).toContainText("Choose a PDF");
  await choose.setInputFiles({
    name: "invalid.pdf",
    mimeType: "application/pdf",
    buffer: Buffer.from("bad"),
  });
  await click(page, "Upload and open draft");
  await expect(page.getByRole("alert")).toContainText("Missing PDF");
  await page.context().clearCookies();
  await page.locator("nav").getByText("Invoices", { exact: true }).click();
  await expect(page.getByLabel("Username")).toBeVisible();
  await expect(page.getByRole("alert")).toContainText("Session expired");
});
