import { expect, test } from "@playwright/test";

test.describe("DataPilot AI End-to-End Enterprise BI Verification", () => {
  test("verifies Executive Overview, Preview-Before-Execute AI Analyst, SQL Security, ER Map, MCP Inspector, Reports, and Admin", async ({
    page,
  }) => {
    await page.goto("/");

    // 1. Verify Executive Overview loads live PostgreSQL KPIs and Demo Dataset disclosure
    await expect(
      page.getByText("Executive Business Intelligence Overview")
    ).toBeVisible();
    await expect(page.getByText(/DEMO DATASET \(SEED 42\)/i)).toBeVisible();
    await expect(
      page.getByText("Recognized Revenue", { exact: true })
    ).toBeVisible();

    // 2. Navigate to AI Business Analyst & verify Preview SQL Before Execution workflow
    await page.getByRole("link", { name: "AI Business Analyst" }).click();
    await expect(
      page.getByText("AI Business Analyst & Governed NL2SQL Copilot")
    ).toBeVisible();

    // Enable Preview SQL Before Execution mode
    await page.getByLabel("Preview SQL before execution").check();
    await page.getByRole("button", { name: "Show gross margin by brand." }).click();

    // Verify SQL preview halts before execution and shows EXPLAIN approval gate
    await expect(
      page.getByText(/SQL Preview — Awaiting Approval/i).first()
    ).toBeVisible({ timeout: 15000 });

    // Approve & Execute Query
    await page
      .getByRole("button", { name: /Approve & Execute Query/i })
      .first()
      .click();
    await expect(
      page.getByText(/Pandas Validated: 16 rows/i).first()
    ).toBeVisible({ timeout: 15000 });

    // Disable preview mode and verify SQL Injection attack rejection
    await page.getByLabel("Preview SQL before execution").uncheck();
    await page
      .getByRole("button", { name: /Test SQL Injection Block/i })
      .click();
    await expect(
      page.getByText(/Blocked by SQL Security Engine/i).first()
    ).toBeVisible({ timeout: 15000 });

    // 3. Navigate to Data Explorer -> Table Relationships (ER Map), Semantic Metrics, and live MCP invocation
    await page.getByRole("link", { name: "Data Explorer & MCP" }).click();
    await expect(
      page.getByText("Data Explorer, Semantic Metrics Layer & Official MCP Server")
    ).toBeVisible();

    await page.getByRole("button", { name: /Table Relationships/i }).click();
    await expect(
      page.getByText(/Approved Star & Snowflake Foreign-Key Join Graph/i)
    ).toBeVisible();

    await page.getByRole("button", { name: /Semantic Metrics/i }).click();
    await expect(page.getByText("Gross Margin (%)")).toBeVisible();

    await page.getByRole("button", { name: /MCP Server Inspector/i }).click();
    await page.getByRole("button", { name: /Invoke MCP Tool/i }).click();
    await expect(page.getByText(/Typed MCP Protocol Response/i)).toBeVisible({
      timeout: 10000,
    });

    // 4. Navigate to Saved Reports
    await page.getByRole("link", { name: "Reports & Exports" }).click();
    await expect(
      page.getByText("Saved Executive Reports & Briefings")
    ).toBeVisible();
    await expect(
      page.getByRole("button", { name: /Generate New Report/i })
    ).toBeVisible();

    // 5. Navigate to Administration & Evaluation
    await page.getByRole("link", { name: "Admin & Evaluation" }).click();
    await expect(
      page.getByText("Role-Based Data Access Control (RBAC) Matrix")
    ).toBeVisible();
    await expect(
      page.getByText(/Recent Security & Permission Rejection Audit Log/i)
    ).toBeVisible();
  });
});
