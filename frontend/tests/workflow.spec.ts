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
  const job = page.getByRole("status", { name: "Extraction job" });
  await expect(job).toContainText("Job ");
  await job.screenshot({ path: "test-results/job.png" });
  await expect(job).toContainText("Completed · pypdf", { timeout: 65000 });
  await expect(job).toContainText("Attempts 1");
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
  const ledger = page.getByRole("region", { name: "Simulated finances" });
  async function record(
    action: string,
    ref: string,
    value: string,
    expected?: string
  ) {
    await click(page, action);
    await ledger.getByLabel("Reference", { exact: true }).fill(ref);
    await ledger
      .getByLabel(expected ? "Claimed amount" : "Amount", { exact: true })
      .fill(value);
    if (expected) await ledger.getByLabel("Expected amount").fill(expected);
    page.once("dialog", (dialog) => dialog.accept());
    await click(page, "Confirm simulation");
    await expect(ledger.getByRole("status")).toHaveText(
      "Simulated entry recorded."
    );
    await expect(ledger.getByText(ref, { exact: false })).toBeVisible();
  }
  await record("Record payment", "PAY-A", "1000.00");
  await expect(ledger.getByText("234.56 EUR", { exact: true })).toBeVisible();
  await record("Record payment", "PAY-B", "234.56");
  await record("Open claim", "CLAIM-A", "1000.00", "800.00");
  await record("Record receipt", "RCPT-A", "500.00");
  await record("Record receipt", "RCPT-B", "300.00");
  await expect(ledger.locator('dt:has-text("Outstanding") + dd')).toHaveText(
    "0.00 EUR"
  );
  await expect(ledger.locator('dt:has-text("Out of pocket") + dd')).toHaveText(
    "434.56 EUR"
  );
  await page.getByRole("link", { name: "Reconciliation" }).click();
  await expect(
    page.getByRole("cell", { name: "434.56 EUR", exact: true })
  ).toBeVisible();
  const csv = await page.request.get("/api/invoices/reports/?export=csv");
  expect(csv.status()).toBe(200);
  expect(await csv.text()).toContain("434.56");
  await page.screenshot({ path: "test-results/finance.png", fullPage: true });
  await page.goto("/");
  await expect(page.getByText("DE-123", { exact: true })).toBeVisible();
  await page.screenshot({ path: "test-results/overview.png", fullPage: true });
});
test("bad uploads, backend errors and expired session", async ({ page }) => {
  await login(page, "phase4_staff");
  await page.goto("/#upload");
  const upload = page.getByRole("region", {
    name: "Upload invoice",
    exact: true,
  });
  const uploadError = upload.getByRole("alert");
  const choose = upload.getByLabel("Choose PDF");
  await choose.setInputFiles({
    name: "file.txt",
    mimeType: "text/plain",
    buffer: Buffer.from("text"),
  });
  await expect(uploadError).toContainText("Choose a PDF");
  await choose.setInputFiles({
    name: "invalid.pdf",
    mimeType: "application/pdf",
    buffer: Buffer.from("bad"),
  });
  await click(page, "Upload and open draft");
  await expect(uploadError).toContainText("Missing PDF");
  await page.context().clearCookies();
  expect(
    (await page.request.get("/api/invoices/reports/?export=csv")).status()
  ).toBe(403);
  await page.locator("nav").getByText("Invoices", { exact: true }).click();
  await expect(page.getByLabel("Username")).toBeVisible();
  const signIn = page.getByRole("form", { name: "Sign in", exact: true });
  await expect(signIn.getByRole("alert")).toContainText("Session expired");
});
