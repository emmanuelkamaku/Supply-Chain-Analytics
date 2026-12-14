"""Reproducible procurement and supply-chain portfolio analysis.

Input: data/original/Supply_Chain_Procurement_Analytics_Portfolio.xlsx
Output: outputs/tables, outputs/charts, outputs/portfolio_database.sqlite, outputs/summary.json
All workbook transactions are fictional portfolio data, not real company records.
"""
from pathlib import Path
import json, sqlite3, warnings
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[1]
INPUT = ROOT / "data" / "original" / "Supply_Chain_Procurement_Analytics_Portfolio.xlsx"
TABLES = ROOT / "outputs" / "tables"
CHARTS = ROOT / "outputs" / "charts"
CLEANED = ROOT / "outputs" / "cleaned_data"
OUTPUTS = ROOT / "outputs"
for folder in (TABLES, CHARTS, CLEANED, OUTPUTS):
    folder.mkdir(parents=True, exist_ok=True)

# 1. Load all operational worksheets into a dictionary of DataFrames.
excel = pd.ExcelFile(INPUT)
raw_frames = {sheet: pd.read_excel(INPUT, sheet_name=sheet) for sheet in excel.sheet_names}

# 2. Basic, transparent cleaning: trim text fields and standardise date columns.
# No rows are silently deleted or imputed. Original workbook remains unchanged.
frames = {}
cleaning_log = []
for sheet, raw_df in raw_frames.items():
    df = raw_df.copy()
    trimmed_cells = 0
    for col in df.select_dtypes(include=["object", "string"]).columns:
        before = df[col].copy()
        df[col] = df[col].map(lambda value: value.strip() if isinstance(value, str) else value)
        trimmed_cells += int((before != df[col]).fillna(False).sum())
    converted_dates = []
    if sheet not in ("Read Me", "Dashboard"):
        for col in df.columns:
            if "date" in str(col).lower() or col in ["Expected Delivery", "Actual Delivery"]:
                parsed = pd.to_datetime(df[col], errors="coerce")
                # Retain the parsed date series; invalid date strings become NaT and are caught by quality checks.
                df[col] = parsed
                converted_dates.append(col)
        table_name = sheet.lower().replace(" ", "_").replace("-", "_")
        df.to_csv(CLEANED / f"{table_name}.csv", index=False)
    frames[sheet] = df
    cleaning_log.append({"table": sheet, "trimmed_text_cells": trimmed_cells,
                         "date_columns_standardised": ", ".join(converted_dates),
                         "rows_before": len(raw_df), "rows_after": len(df),
                         "rows_removed": len(raw_df) - len(df)})
pd.DataFrame(cleaning_log).to_csv(TABLES / "cleaning_log.csv", index=False)

# Create a field-level data dictionary to help reviewers understand the workbook structure.
dictionary_rows = []
for table_name, df in frames.items():
    if table_name in ("Read Me", "Dashboard"):
        continue
    for column in df.columns:
        sample_values = df[column].dropna().astype(str).head(2).tolist()
        dictionary_rows.append({
            "table": table_name,
            "field": column,
            "data_type": str(df[column].dtype),
            "missing_values": int(df[column].isna().sum()),
            "example_values": " | ".join(sample_values)
        })
pd.DataFrame(dictionary_rows).to_csv(TABLES / "data_dictionary.csv", index=False)

# 3. Profile and quality checks. A duplicate row is not the same as a duplicate ID.
profile_rows = []
for name, df in frames.items():
    if name in ("Read Me", "Dashboard"):
        continue
    profile_rows.append({
        "table": name,
        "rows": int(len(df)),
        "columns": int(len(df.columns)),
        "duplicate_full_rows": int(df.duplicated().sum()),
        "missing_cells": int(df.isna().sum().sum()),
        "missing_columns": int(df.isna().sum().gt(0).sum()),
    })
profile = pd.DataFrame(profile_rows)
profile.to_csv(TABLES / "data_quality_profile.csv", index=False)

# Check primary keys and foreign keys.
pk_map = {
    "Suppliers": "Supplier ID", "Products": "Product ID", "Warehouses": "Warehouse ID",
    "Purchase Orders": "PO Number", "PO Lines": "PO Line ID", "Inventory Movements": "Movement ID",
    "Customer Orders": "Order ID", "Deliveries": "Delivery ID", "Transport Providers": "Provider ID",
    "Vehicles": "Vehicle ID", "Routes": "Route ID", "Transport Trips": "Trip ID",
    "Monthly Budget": "Budget ID", "Operating Expenses": "Expense ID", "Demand Forecast": "Forecast ID",
    "Stock Counts": "Count ID"
}
pk_rows = []
for table, key in pk_map.items():
    df = frames[table]
    pk_rows.append({"table": table, "primary_key": key,
                    "null_key_count": int(df[key].isna().sum()),
                    "duplicate_key_count": int(df[key].duplicated().sum())})
pk_audit = pd.DataFrame(pk_rows)
pk_audit.to_csv(TABLES / "primary_key_audit.csv", index=False)

fk_specs = [
    ("Purchase Orders", "Supplier ID", "Suppliers", "Supplier ID"),
    ("Purchase Orders", "Warehouse ID", "Warehouses", "Warehouse ID"),
    ("PO Lines", "PO Number", "Purchase Orders", "PO Number"),
    ("PO Lines", "Product ID", "Products", "Product ID"),
    ("Inventory Movements", "Product ID", "Products", "Product ID"),
    ("Inventory Movements", "Warehouse ID", "Warehouses", "Warehouse ID"),
    ("Customer Orders", "Product ID", "Products", "Product ID"),
    ("Deliveries", "Order ID", "Customer Orders", "Order ID"),
    ("Deliveries", "Product ID", "Products", "Product ID"),
    ("Deliveries", "Trip ID", "Transport Trips", "Trip ID"),
    ("Vehicles", "Provider ID", "Transport Providers", "Provider ID"),
    ("Transport Trips", "Vehicle ID", "Vehicles", "Vehicle ID"),
    ("Transport Trips", "Provider ID", "Transport Providers", "Provider ID"),
    ("Transport Trips", "Route ID", "Routes", "Route ID"),
    ("Stock Counts", "Product ID", "Products", "Product ID"),
    ("Stock Counts", "Warehouse ID", "Warehouses", "Warehouse ID"),
]
fk_rows = []
for child, child_col, parent, parent_col in fk_specs:
    parent_values = set(frames[parent][parent_col].dropna())
    invalid = frames[child][child_col].notna() & ~frames[child][child_col].isin(parent_values)
    fk_rows.append({"child_table": child, "child_column": child_col,
                    "parent_table": parent, "parent_column": parent_col,
                    "orphan_count": int(invalid.sum())})
fk_audit = pd.DataFrame(fk_rows)
fk_audit.to_csv(TABLES / "foreign_key_audit.csv", index=False)

# 3. Procurement and supplier analysis.
po = frames["Purchase Orders"].copy()
for col in ["Order Date", "Expected Delivery", "Actual Delivery"]:
    po[col] = pd.to_datetime(po[col], errors="coerce")
po_lines = frames["PO Lines"].copy()
line_totals = po_lines.groupby("PO Number", as_index=False)["Line Total (KES)"].sum().rename(columns={"Line Total (KES)": "PO Lines Total (KES)"})
po_recon = po[["PO Number", "PO Total (KES)"]].merge(line_totals, on="PO Number", how="left")
po_recon["Difference (KES)"] = po_recon["PO Total (KES)"] - po_recon["PO Lines Total (KES)"]
po_recon.to_csv(TABLES / "purchase_order_reconciliation.csv", index=False)

po_supplier = po.groupby(["Supplier ID", "Supplier Name"], as_index=False).agg(
    purchase_orders=("PO Number", "nunique"), procurement_spend_kes=("PO Total (KES)", "sum"))
received = po[(po["Actual Delivery"].notna()) & (po["PO Status"].isin(["Received", "Partially Received"]))].copy()
received["Delivery Delay Days"] = (received["Actual Delivery"] - received["Expected Delivery"]).dt.days
status_audit = po.groupby("PO Status", as_index=False).agg(
    purchase_orders=("PO Number", "nunique"),
    actual_delivery_dates=("Actual Delivery", lambda s: int(s.notna().sum()))
)
status_audit["Status-Date Exception"] = np.where(
    (status_audit["PO Status"] == "Pending") & (status_audit["actual_delivery_dates"] > 0),
    "Pending status has actual delivery date; review status", "No exception detected by this check")
status_audit.to_csv(TABLES / "purchase_order_status_audit.csv", index=False)
supplier_delivery = received.groupby(["Supplier ID", "Supplier Name"], as_index=False).agg(
    orders_with_actual_date=("PO Number", "nunique"),
    on_time_rate_pct=("Delivery Delay Days", lambda s: round((s <= 0).mean() * 100, 1)),
    average_delay_days=("Delivery Delay Days", "mean"))
supplier = po_supplier.merge(supplier_delivery, on=["Supplier ID", "Supplier Name"], how="left")
supplier["average_delay_days"] = supplier["average_delay_days"].round(1)
supplier["spend_share_pct"] = (supplier["procurement_spend_kes"] / supplier["procurement_spend_kes"].sum() * 100).round(1)
supplier = supplier.sort_values("procurement_spend_kes", ascending=False)
supplier.to_csv(TABLES / "supplier_performance.csv", index=False)

# 4. Inventory analysis: report the supplied stock summary, but flag its limitations.
stock = frames["Stock Summary"].copy()
stock["At or Below Reorder"] = stock["Calculated Stock Balance"] <= stock["Reorder Level"]
stock["At or Below Safety"] = stock["Calculated Stock Balance"] <= stock["Safety Stock"]
stock.to_csv(TABLES / "inventory_stock_status.csv", index=False)
stock_by_status = stock["Stock Status"].value_counts().rename_axis("Stock Status").reset_index(name="Locations")
stock_by_status.to_csv(TABLES / "inventory_status_counts.csv", index=False)

# 5. Customer fulfilment / delivery analysis.
deliveries = frames["Deliveries"].copy()
delivered_units = int(deliveries["Quantity Delivered"].sum())
ordered_units = int(deliveries["Quantity Ordered"].sum())
fill_rate = delivered_units / ordered_units * 100 if ordered_units else np.nan
delivery_status = deliveries["Delivery Status"].value_counts().rename_axis("Delivery Status").reset_index(name="Records")
delivery_status.to_csv(TABLES / "delivery_status.csv", index=False)

# 6. Transport efficiency analysis.
trips = frames["Transport Trips"].copy()
trips["Cost per KM (KES)"] = trips["Total Transport Cost (KES)"] / trips["Distance (KM)"].replace(0, np.nan)
trips["Cost per Unit (KES)"] = trips["Total Transport Cost (KES)"] / trips["Quantity Transported (Units)"].replace(0, np.nan)
route = trips.groupby(["Route ID", "Route Name"], as_index=False).agg(
    trips=("Trip ID", "nunique"), spend_kes=("Total Transport Cost (KES)", "sum"),
    distance_km=("Distance (KM)", "sum"), units=("Quantity Transported (Units)", "sum"))
route["weighted_cost_per_km_kes"] = route["spend_kes"] / route["distance_km"]
route["weighted_cost_per_unit_kes"] = route["spend_kes"] / route["units"].replace(0, np.nan)
route = route.sort_values("spend_kes", ascending=False)
route.to_csv(TABLES / "route_efficiency.csv", index=False)

# 7. Budget versus operating expenses (these are not purchase-order procurement spend).
budget = frames["Monthly Budget"].groupby("Cost Category", as_index=False)["Budget Amount (KES)"].sum()
actual = frames["Operating Expenses"].groupby("Cost Category", as_index=False)["Actual Amount (KES)"].sum()
budget_actual = budget.merge(actual, on="Cost Category", how="outer").fillna(0)
budget_actual["Variance (KES)"] = budget_actual["Budget Amount (KES)"] - budget_actual["Actual Amount (KES)"]
budget_actual["Budget Utilisation (%)"] = np.where(budget_actual["Budget Amount (KES)"] != 0,
    budget_actual["Actual Amount (KES)"] / budget_actual["Budget Amount (KES)"] * 100, np.nan)
budget_actual = budget_actual.sort_values("Variance (KES)")
budget_actual.to_csv(TABLES / "budget_vs_actual.csv", index=False)

# 8. Demand forecast accuracy: calculate MAPE from raw forecast and actual columns.
forecast = frames["Demand Forecast"].copy()
forecast["Absolute Error"] = (forecast["Actual Demand"] - forecast["Forecast Demand"]).abs()
forecast["Absolute Percentage Error (%)"] = np.where(forecast["Actual Demand"] != 0,
    forecast["Absolute Error"] / forecast["Actual Demand"] * 100, np.nan)
forecast_product = forecast.groupby(["Product ID", "Product Name"], as_index=False).agg(
    periods=("Forecast ID", "nunique"), forecast_units=("Forecast Demand", "sum"),
    actual_units=("Actual Demand", "sum"), mean_absolute_error=("Absolute Error", "mean"),
    mape_pct=("Absolute Percentage Error (%)", "mean"))
forecast_product[["mean_absolute_error", "mape_pct"]] = forecast_product[["mean_absolute_error", "mape_pct"]].round(2)
forecast_product = forecast_product.sort_values("mape_pct", ascending=False)
forecast_product.to_csv(TABLES / "forecast_accuracy_by_product.csv", index=False)

# 9. Stock count variance analysis.
counts = frames["Stock Counts"].copy()
counts.to_csv(TABLES / "stock_count_variances.csv", index=False)

# 10. Charts. Each chart is saved as a PNG for the website and GitHub README.
def save_bar(df, x, y, title, xlabel, ylabel, filename, horizontal=False, rotate=0):
    plt.figure(figsize=(10, 5.5))
    if horizontal:
        plt.barh(df[x].astype(str), df[y])
        plt.gca().invert_yaxis()
    else:
        plt.bar(df[x].astype(str), df[y])
        plt.xticks(rotation=rotate, ha="right" if rotate else "center")
    plt.title(title); plt.xlabel(xlabel); plt.ylabel(ylabel); plt.tight_layout()
    plt.savefig(CHARTS / filename, dpi=160); plt.close()

save_bar(supplier.head(8), "Supplier Name", "procurement_spend_kes", "Top suppliers by purchase-order spend", "Supplier", "KES", "top_suppliers_spend.png", horizontal=True)
save_bar(supplier.sort_values("on_time_rate_pct", ascending=False), "Supplier Name", "on_time_rate_pct", "Supplier on-time delivery rate", "Supplier", "On-time delivery (%)", "supplier_ontime_rate.png", horizontal=True)
save_bar(stock_by_status, "Stock Status", "Locations", "Inventory locations by stock status", "Stock status", "Number of locations", "stock_status.png")
save_bar(route, "Route Name", "weighted_cost_per_km_kes", "Weighted transport cost per kilometre by route", "Route", "KES per km", "route_cost_per_km.png", horizontal=True)
save_bar(budget_actual, "Cost Category", "Budget Utilisation (%)", "Operating expense budget utilisation", "Cost category", "Budget utilisation (%)", "budget_utilisation.png", rotate=25)
save_bar(forecast_product.head(8), "Product Name", "mape_pct", "Products with highest forecast MAPE", "Product", "MAPE (%)", "forecast_error_top_products.png", horizontal=True)

# 11. Store the source tables in SQLite so SQL queries can be run locally.
db_path = OUTPUTS / "portfolio_database.sqlite"
if db_path.exists(): db_path.unlink()
with sqlite3.connect(db_path) as conn:
    for name, df in frames.items():
        if name in ("Read Me", "Dashboard"):
            continue
        table_name = name.lower().replace(" ", "_").replace("-", "_")
        df.to_sql(table_name, conn, index=False, if_exists="replace")

# 12. Assemble headline findings and caveats for the website.
stock_below_reorder = int((stock["Calculated Stock Balance"] <= stock["Reorder Level"]).sum())
stock_negative = int((stock["Calculated Stock Balance"] < 0).sum())
negative_count = int((counts["Variance"] < 0).sum())
positive_count = int((counts["Variance"] > 0).sum())
summary = {
    "project_period": "January-December 2025",
    "currency": "KES",
    "fictional_data_notice": "All suppliers, customers, transactions, costs and records are fictional practice data, not actual company records.",
    "operational_tables": int(len(profile)),
    "operational_records": int(profile["rows"].sum()),
    "rows_removed_during_cleaning": int(sum(x["rows_removed"] for x in cleaning_log)),
    "text_cells_trimmed": int(sum(x["trimmed_text_cells"] for x in cleaning_log)),
    "purchase_orders": int(len(po)),
    "purchase_order_spend_kes": round(float(po["PO Total (KES)"].sum()), 2),
    "po_line_reconciliation_mismatches_over_1_cent": int((po_recon["Difference (KES)"].abs() > 0.01).sum()),
    "supplier_count": int(len(supplier)),
    "supplier_delivery_records_used": int(len(received)),
    "pending_pos_with_actual_delivery_date": int(((po["PO Status"] == "Pending") & po["Actual Delivery"].notna()).sum()),
    "overall_on_time_delivery_pct": round(float((received["Delivery Delay Days"] <= 0).mean() * 100), 1),
    "average_delivery_delay_days": round(float(received["Delivery Delay Days"].mean()), 2),
    "delivery_records": int(len(deliveries)),
    "units_ordered_for_delivery": ordered_units,
    "units_delivered": delivered_units,
    "delivery_fill_rate_pct": round(float(fill_rate), 1),
    "transport_trip_count": int(len(trips)),
    "transport_spend_kes": round(float(trips["Total Transport Cost (KES)"].sum()), 2),
    "weighted_transport_cost_per_km_kes": round(float(trips["Total Transport Cost (KES)"].sum() / trips["Distance (KM)"].sum()), 2),
    "budget_total_kes": round(float(budget_actual["Budget Amount (KES)"].sum()), 2),
    "operating_expense_total_kes": round(float(budget_actual["Actual Amount (KES)"].sum()), 2),
    "budget_overrun_categories": budget_actual.loc[budget_actual["Variance (KES)"] < 0, "Cost Category"].tolist(),
    "forecast_records": int(len(forecast)),
    "forecast_mape_pct": round(float(forecast["Absolute Percentage Error (%)"].mean()), 2),
    "forecast_mean_absolute_error_units": round(float(forecast["Absolute Error"].mean()), 2),
    "stock_locations_at_or_below_reorder": stock_below_reorder,
    "stock_locations_below_zero_in_source_summary": stock_negative,
    "stock_count_records_to_investigate": int((counts["Count Result"] == "Investigate").sum()),
    "stock_count_negative_variances": negative_count,
    "stock_count_positive_variances": positive_count,
    "quality_duplicate_rows_total": int(profile["duplicate_full_rows"].sum()),
    "quality_missing_cells_total": int(profile["missing_cells"].sum()),
    "quality_primary_key_duplicates": int(pk_audit["duplicate_key_count"].sum()),
    "quality_foreign_key_orphans": int(fk_audit["orphan_count"].sum()),
    "caveats": [
        "The dataset is fully synthetic and is for demonstrating analytical methods only.",
        "The source stock summary contains negative balances in some product-warehouse combinations. Treat this as a data/control exception, not as a verified physical stock position. Opening balances and paired transfer records are not sufficiently evidenced in the source movements.",
        "Budget versus operating expenses compares those two worksheets only. Purchase-order procurement spend is a separate purchasing commitment measure and must not be added to or directly compared with operating expenses without a defined accounting policy.",
        "Supplier on-time performance includes only Received and Partially Received purchase orders with actual dates. Ten POs marked Pending also have actual delivery dates; these status/date conflicts are excluded from the punctuality calculation and should be corrected in a real system.",
        "Transport trip costs and transport-category operating expenses are separate illustrative datasets and are not linked transaction-by-transaction."
    ]
}
(OUTPUTS / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")

print(json.dumps(summary, indent=2))
print("\nAudit outputs saved to", OUTPUTS)
