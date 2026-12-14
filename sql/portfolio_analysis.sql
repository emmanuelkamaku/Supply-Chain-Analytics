-- SUPPLY CHAIN & PROCUREMENT ANALYTICS PORTFOLIO
-- Database: SQLite | Tables created by scripts/run_analysis.py
-- All source data is fictional practice data, not real company records.

-- 1. Total purchase-order spend by supplier.
SELECT
    "Supplier ID",
    "Supplier Name",
    COUNT(DISTINCT "PO Number") AS purchase_orders,
    ROUND(SUM("PO Total (KES)"), 2) AS procurement_spend_kes
FROM purchase_orders
GROUP BY "Supplier ID", "Supplier Name"
ORDER BY procurement_spend_kes DESC;

-- 2. Supplier delivery punctuality.
-- Only POs with an Actual Delivery date are included in this measure.
SELECT
    "Supplier Name",
    COUNT(*) AS orders_with_actual_date,
    ROUND(100.0 * SUM(CASE WHEN julianday("Actual Delivery") <= julianday("Expected Delivery") THEN 1 ELSE 0 END) / COUNT(*), 1) AS on_time_delivery_pct,
    ROUND(AVG(julianday("Actual Delivery") - julianday("Expected Delivery")), 2) AS average_delay_days
FROM purchase_orders
WHERE "Actual Delivery" IS NOT NULL
  AND "PO Status" IN ('Received', 'Partially Received')
GROUP BY "Supplier Name"
ORDER BY on_time_delivery_pct DESC;

-- 3. Reconcile purchase order headers against their detail lines.
SELECT
    po."PO Number",
    ROUND(po."PO Total (KES)", 2) AS header_total_kes,
    ROUND(SUM(pol."Line Total (KES)"), 2) AS line_total_kes,
    ROUND(po."PO Total (KES)" - SUM(pol."Line Total (KES)"), 2) AS difference_kes
FROM purchase_orders AS po
JOIN po_lines AS pol ON po."PO Number" = pol."PO Number"
GROUP BY po."PO Number", po."PO Total (KES)"
HAVING ABS(po."PO Total (KES)" - SUM(pol."Line Total (KES)")) > 0.01
ORDER BY ABS(difference_kes) DESC;

-- 4. Inventory locations at or below reorder level.
SELECT
    "Product Name",
    "Warehouse Name",
    "Calculated Stock Balance",
    "Reorder Level",
    "Safety Stock",
    "Stock Status"
FROM stock_summary
WHERE "Calculated Stock Balance" <= "Reorder Level"
ORDER BY "Calculated Stock Balance" ASC;

-- 5. Delivery fill rate by region.
SELECT
    "Region",
    SUM("Quantity Ordered") AS units_ordered,
    SUM("Quantity Delivered") AS units_delivered,
    ROUND(100.0 * SUM("Quantity Delivered") / NULLIF(SUM("Quantity Ordered"), 0), 1) AS fill_rate_pct
FROM deliveries
GROUP BY "Region"
ORDER BY fill_rate_pct ASC;

-- 6. Transport efficiency by route.
SELECT
    "Route Name",
    COUNT(*) AS trip_count,
    ROUND(SUM("Total Transport Cost (KES)"), 2) AS total_transport_cost_kes,
    ROUND(SUM("Distance (KM)"), 1) AS total_distance_km,
    ROUND(SUM("Quantity Transported (Units)"), 0) AS total_units,
    ROUND(SUM("Total Transport Cost (KES)") / NULLIF(SUM("Distance (KM)"), 0), 2) AS weighted_cost_per_km_kes,
    ROUND(SUM("Total Transport Cost (KES)") / NULLIF(SUM("Quantity Transported (Units)"), 0), 2) AS weighted_cost_per_unit_kes
FROM transport_trips
GROUP BY "Route Name"
ORDER BY weighted_cost_per_km_kes DESC;

-- 7. Budget versus operating expenses by cost category.
-- This is not the same as purchase-order spend.
SELECT
    b."Cost Category",
    ROUND(SUM(b."Budget Amount (KES)"), 2) AS budget_kes,
    ROUND(COALESCE(e.actual_kes, 0), 2) AS actual_expenses_kes,
    ROUND(SUM(b."Budget Amount (KES)") - COALESCE(e.actual_kes, 0), 2) AS variance_kes,
    ROUND(100.0 * COALESCE(e.actual_kes, 0) / NULLIF(SUM(b."Budget Amount (KES)"), 0), 1) AS utilisation_pct
FROM monthly_budget AS b
LEFT JOIN (
    SELECT "Cost Category", SUM("Actual Amount (KES)") AS actual_kes
    FROM operating_expenses
    GROUP BY "Cost Category"
) AS e ON b."Cost Category" = e."Cost Category"
GROUP BY b."Cost Category", e.actual_kes
ORDER BY variance_kes ASC;

-- 8. Demand forecast accuracy by product (MAPE).
WITH forecast_errors AS (
    SELECT
        "Product ID",
        "Product Name",
        ABS("Actual Demand" - "Forecast Demand") AS absolute_error,
        CASE WHEN "Actual Demand" <> 0
             THEN 100.0 * ABS("Actual Demand" - "Forecast Demand") / "Actual Demand"
             ELSE NULL END AS absolute_percentage_error
    FROM demand_forecast
)
SELECT
    "Product ID",
    "Product Name",
    ROUND(AVG(absolute_error), 2) AS mean_absolute_error_units,
    ROUND(AVG(absolute_percentage_error), 2) AS mape_pct
FROM forecast_errors
GROUP BY "Product ID", "Product Name"
ORDER BY mape_pct DESC;

-- 9. Stock-count discrepancies requiring investigation.
SELECT
    "Count ID",
    "Product Name",
    "Warehouse Name",
    "Book Quantity",
    "Physical Quantity",
    "Variance",
    "Count Result"
FROM stock_counts
WHERE "Count Result" = 'Investigate'
ORDER BY ABS("Variance") DESC;

-- 10. Basic duplicate check on the purchase-order identifier.
SELECT "PO Number", COUNT(*) AS occurrences
FROM purchase_orders
GROUP BY "PO Number"
HAVING COUNT(*) > 1;


-- 11. Identify purchase orders whose status conflicts with a recorded actual delivery date.
SELECT "PO Number", "PO Status", "Expected Delivery", "Actual Delivery"
FROM purchase_orders
WHERE "PO Status" = 'Pending' AND "Actual Delivery" IS NOT NULL;
