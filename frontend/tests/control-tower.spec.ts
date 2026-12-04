import { expect, test } from "@playwright/test";

test("uploads, reviews, verifies a duplicate, and resolves a real checkpoint", async ({ page }, info) => {
  await page.goto("/");
  await expect(page.getByText("No purchase orders yet")).toBeVisible();
  const input = page.getByLabel("Upload purchase order PDF");
  const clean = "../seed/sample_pdfs/PO-2026-420_Clean.pdf";
  const exception = "../seed/sample_pdfs/PO-2026-419_Apex_Overcharge.pdf";
  const cleanUpload = page.waitForResponse((response) =>
    response.url().endsWith("/api/procurement/ingest") && response.request().method() === "POST");
  await input.setInputFiles(clean);
  const accepted = await cleanUpload;
  expect(accepted.status(), await accepted.text()).toBe(202);
  const queue = page.getByRole("table", { name: "Live runs" });
  const cleanRow = queue.getByRole("row").filter({ hasText: "PO-2026-420" });
  await expect(cleanRow.getByText("Approved", { exact: true })).toBeVisible();
  await expect(cleanRow.getByText("$4,200.00")).toBeVisible();

  const exceptionUpload = page.waitForResponse((response) =>
    response.url().endsWith("/api/procurement/ingest") && response.request().method() === "POST");
  await input.setInputFiles(exception);
  const secondAccepted = await exceptionUpload;
  expect(secondAccepted.status(), await secondAccepted.text()).toBe(202);
  const exceptionRow = queue.getByRole("row").filter({ hasText: "PO-2026-419" });
  await expect(exceptionRow.getByText("Needs review", { exact: true })).toBeVisible();
  await expect(exceptionRow.getByText("$18,450.00")).toBeVisible();
  await expect(page.locator("tr.flagged").getByText("SS-316 Valve")).toBeVisible();
  await expect(page.getByText("$1,250.00 overcharge · 20.83% above catalog")).toBeVisible();
  await expect(page.getByRole("heading", { name: "Payment terms mismatch" })).toBeVisible();
  await expect(page.getByText(/US-PROCUREMENT v2026 · Section 4.1/)).toBeVisible();
  await page.screenshot({ path: info.outputPath("control-tower-desktop.png"), fullPage: true });

  await page.getByRole("button", { name: "Audit & Trace" }).click();
  await expect(page.getByText("Deterministic risk gate", { exact: true })).toBeVisible();
  await expect(page.getByText("Review required", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Test Duplicate Upload" }).click();
  await expect(page.getByRole("status")).toContainText("The original run was preserved");
  await expect(exceptionRow.getByText("Duplicate blocked")).toBeVisible();
  await expect(queue.getByRole("row")).toHaveCount(3);

  await page.getByRole("button", { name: "Review", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Finance Director sign-off required" })).toBeVisible();
  await expect(page.getByLabel("Reviewer notes")).toHaveCount(0);
  await page.getByRole("link", { name: "Review flagged evidence" }).click();
  await expect(page).toHaveURL(/#findings-title$/);
  await page.getByRole("radio", { name: /Approve exception/ }).check();
  await expect(page.getByRole("button", { name: "Approve exception" })).toBeDisabled();
  await page.getByLabel("Reviewer notes").fill("Checked the quoted price and payment terms.");
  await page.getByLabel("Reviewer token").fill("demo-procurement-reviewer");
  await page.getByRole("button", { name: "Approve exception" }).click();
  await expect(page.getByRole("alert").filter({ hasText: "Finance Director approval is required" })).toBeVisible();
  await page.getByRole("radio", { name: /Draft dispute email/ }).check();
  await page.getByRole("button", { name: "Draft dispute email" }).click();
  await expect(exceptionRow.getByText("Disputed", { exact: true })).toBeVisible();
  await expect(page.getByRole("link", { name: "Open dispute draft" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Dispute email draft" })).toBeVisible();
  await expect(page.locator("pre")).toContainText("CTR-APX-2026-01");

  await page.setViewportSize({ width: 390, height: 844 });
  await page.reload();
  await expect(page.getByRole("heading", { name: "Procurement runs" })).toBeVisible();
  const scroll = queue.locator("..");
  await expect(scroll).toHaveCSS("overflow-x", "auto");
  const mobileDimensions = await page.evaluate(() => {
    const width = document.documentElement.clientWidth;
    const outside = [...document.querySelectorAll("body *")]
      .filter((element) => !element.closest(".table-scroll"))
      .map((element) => ({ name: element.className.toString(), right: Math.round(element.getBoundingClientRect().right) }))
      .filter((element) => element.right > width + 1);
    return { viewport: window.innerWidth, client: width, outside };
  });
  expect(mobileDimensions.client, JSON.stringify(mobileDimensions)).toBe(390);
  // Chromium can include the intrinsic width of a nested table in the document metric.
  // Check the actual bounds of page controls and the table's own scroll behavior.
  expect(mobileDimensions.outside, JSON.stringify(mobileDimensions)).toEqual([]);
  await scroll.evaluate((region) => { region.scrollLeft = region.scrollWidth; });
  await expect.poll(() => scroll.evaluate((region) => region.scrollLeft)).toBeGreaterThan(0);
  await scroll.evaluate((region) => { region.scrollLeft = 0; });
  await page.screenshot({ path: info.outputPath("control-tower-mobile.png"), fullPage: true });
});

test("inspects and resolves invoice checkpoints using the three-way comparison", async ({ page }, info) => {
  await page.goto("/");
  await page.getByLabel("Document type").selectOption("INVOICE");
  const input = page.getByLabel("Upload purchase order PDF");
  await input.setInputFiles("../seed/sample_pdfs/AP_DEMO_Price_Exception.pdf");
  const queue = page.getByRole("table", { name: "Live runs" });
  const row = queue.getByRole("row").filter({ hasText: "AP-DEMO-RECEIVING" });
  await expect(row.getByText("Needs review", { exact: true })).toBeVisible();
  const comparison = page.getByRole("table", { name: "Three-way invoice comparison" });
  await expect(comparison.getByRole("columnheader", { name: "PO Ordered" })).toBeVisible();
  await expect(comparison.getByRole("columnheader", { name: "Warehouse Received" })).toBeVisible();
  await expect(comparison.getByRole("columnheader", { name: "Vendor Billed" })).toBeVisible();
  await expect(comparison.locator("tr.flagged")).toHaveCount(1);
  await page.screenshot({ path: info.outputPath("ap-three-way-match.png"), fullPage: true });
  await expect(page.getByRole("heading", { name: "Review required" })).toBeVisible();
  await page.getByRole("radio", { name: /Draft dispute email/ }).check();
  await page.getByLabel("Reviewer notes").fill("Vendor needs to correct the unit price against our PO.");
  await page.getByLabel("Reviewer token").fill("demo-procurement-reviewer");
  await page.getByRole("button", { name: "Draft dispute email" }).click();
  await expect(row.getByText("Disputed", { exact: true })).toBeVisible();
  await expect(page.locator("pre")).toContainText("AP-PRICE");
  await expect(page.locator("pre")).toContainText("SS-316 Valve");
  await input.setInputFiles("../seed/sample_pdfs/AP_DEMO_Statement.pdf");
  await expect(page.getByRole("heading", { name: "Statement blocked" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Approval blocked" })).toBeVisible();
  await expect(page.getByText(/Ask the supplier for the original invoice/)).toBeVisible();
  await expect(page.getByRole("radio", { name: /Approve exception/ })).toBeDisabled();
  await expect(page.getByRole("radio", { name: /Reject invoice/ })).toBeEnabled();
});

test("investigates an unknown SKU and keeps document approval blocked", async ({ page }) => {
  await page.goto("/");
  await page.getByLabel("Upload purchase order PDF").setInputFiles("../seed/sample_pdfs/PO-2026-421_Unknown_SKU.pdf");
  const row = page.getByRole("row").filter({ hasText: "PO-2026-421" });
  await expect(row.getByText("Needs review", { exact: true })).toBeVisible();
  await row.click();
  await page.getByRole("link", { name: "Go to SKU investigation" }).click();
  await expect(page).toHaveURL(/#sku-investigation$/);
  await page.getByLabel("Reviewer token").fill("demo-procurement-reviewer");
  await page.getByRole("button", { name: "Investigate line 1" }).click();
  await expect(page.getByText("VLV-X316 → SS-316 Valve (EA)")).toBeVisible();
  await expect(page.getByText(/apex-current:2/)).toBeVisible();
  await page.getByText("Review SKU suggestion").click();
  await page.getByLabel("Feedback reason").fill("Vendor cross-reference agrees");
  await page.getByRole("button", { name: "Record SKU feedback" }).click();
  await expect(page.getByText(/Feedback recorded. Reference:/)).toBeVisible();
  await page.getByRole("button", { name: "Confirm exact alias" }).click();
  await expect(page.getByText("Alias recorded for review. The document approval remains blocked.")).toBeVisible();
  await expect(page.getByRole("radio", { name: /Approve exception/ })).toBeDisabled();
});
