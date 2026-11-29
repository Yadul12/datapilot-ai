import { describe, expect, it } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";
import { DynamicChart } from "@/components/DynamicChart";
import { Badge, Button, Card } from "@/components/ui/primitives";
import { formatMetricValue } from "@/lib/api";
import { cn } from "@/lib/utils";

describe("DataPilot AI Frontend Unit & Component Suite", () => {
  it("formats USD, percentage, margin, ratio, and integer metric values accurately", () => {
    expect(formatMetricValue(125430.5, "USD")).toBe("$125,430.50");
    expect(formatMetricValue(4.85, "percentage")).toBe("4.85%");
    expect(formatMetricValue(54.2, undefined, "gross_margin_pct")).toBe("54.20%");
    expect(formatMetricValue(3.4, "ratio")).toBe("3.40x");
    expect(formatMetricValue(50000, "number")).toBe("50,000");
    expect(formatMetricValue(null)).toBe("—");
  });

  it("renders shadcn/ui Button, Badge, and Card primitives with cn class merging", () => {
    expect(cn("px-2 py-1", "px-4")).toBe("py-1 px-4");
    render(
      <Card>
        <Badge variant="success">AST Verified</Badge>
        <Button variant="primary">Approve & Execute</Button>
      </Card>
    );
    expect(screen.getByText("AST Verified")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Approve & Execute/i })).toBeInTheDocument();
  });

  it("renders DynamicChart with recommended chart badge, underlying table, and chart switcher", () => {
    const rows = [
      { brand_name: "AURA Luxury", average_order_value: 612.4, completed_orders: 1420 },
      { brand_name: "KronoSwiss", average_order_value: 598.1, completed_orders: 1380 },
    ];
    render(
      <DynamicChart
        recommendation={{
          chart_type: "bar",
          available_chart_types: ["bar", "line", "donut", "table"],
          suitable_for_chart: true,
          title: "Average Order Value by Brand",
          subtitle: "Brand AOV Comparison",
          x_key: "brand_name",
          y_keys: ["average_order_value"],
          x_label: "Brand",
          y_label: "AOV ($)",
          unit: "USD",
          reason: "Categorical comparison across brands.",
        }}
        columns={["brand_name", "average_order_value", "completed_orders"]}
        rows={rows}
      />
    );

    expect(screen.getByText("Average Order Value by Brand")).toBeInTheDocument();
    expect(screen.getByText(/Recommended: BAR/i)).toBeInTheDocument();
    expect(screen.getByText("AURA Luxury")).toBeInTheDocument();
    expect(screen.getByText("$612.40")).toBeInTheDocument();

    const lineBtn = screen.getByRole("button", { name: /Line/i });
    fireEvent.click(lineBtn);
    expect(screen.getByText("KronoSwiss")).toBeInTheDocument();
  });

  it("falls back to clean empty message when zero rows are returned", () => {
    render(<DynamicChart columns={["brand_name"]} rows={[]} />);
    expect(screen.getByText(/No data rows returned for this query/i)).toBeInTheDocument();
  });
});
