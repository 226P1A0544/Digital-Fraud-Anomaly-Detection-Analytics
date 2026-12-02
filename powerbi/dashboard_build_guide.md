# Build the Power BI dashboard (step by step)

Power BI Desktop is free but runs on **Windows only**. Download it from the Microsoft Store or from Microsoft's website.

A picture of the target layout is in `outputs/charts/08_dashboard_preview.png`. It is a preview made with Python, not the real Power BI file. The `.pbix` file is what you build following these steps (about 1 to 2 hours the first time).

## Step 0: Load the data

1. Open Power BI Desktop > **Home > Get data > Text/CSV**.
2. Load all files from `outputs/powerbi/`: `scored_transactions.csv`, `daily_summary.csv`, `hourly_summary.csv`, `type_summary.csv`.
3. In Transform data, check the data types (see `dax_measures.md`, section 5), then Close and apply.
4. Create the two lookup tables, the relationships and all the measures from `dax_measures.md`.
5. Save as `powerbi/fraud_dashboard.pbix`.

## Page 1: Executive Overview

Question it answers: *how big is the fraud problem and where does it sit?*

| Visual | Fields |
|---|---|
| 5 **Card** visuals | `Total Transactions`, `Fraud Transactions`, `Fraud Rate %`, `Fraud Amount`, `High Risk Transactions` |
| **Line chart** (fraud trend) | X: `dim_day[day]`, Y: `Fraud Transactions` |
| **Clustered bar** (fraud by type) | Y: `dim_type[type]`, X: `Fraud Transactions` |
| 2 **Slicers** | `dim_type[type]`, `dim_day[day]` (use the *Between* style) |

Chart title tip: write the insight, e.g. "Fraud occurs only in TRANSFER and CASH_OUT".

## Page 2: Fraud Patterns

Question it answers: *what does fraud look like?*

| Visual | Fields |
|---|---|
| **Line chart** (fraud rate by hour) | X: `hourly_summary[hour_of_day]`, Y: `hourly_summary[fraud_rate_pct]` (use Average) |
| **Column chart** (amount band) | X: `scored_transactions[Amount Band]`, Y: `Fraud Rate % (Scored)` |
| **Donut chart** (drained accounts) | Legend: `scored_transactions[is_emptied]`, Values: count of rows, filtered to `is_fraud = 1` (visual-level filter) |
| **Scatter chart** | X: `amount`, Y: `anomaly_score`, Details: `name_orig`, Legend: `is_fraud` (put a Top N filter or sample, as 130K points is heavy) |

## Page 3: High-Risk Transactions

Question it answers: *which transactions should an investigator review first?*

| Visual | Fields |
|---|---|
| 3 **Cards** | `High Risk Precision`, `Fraud Recall (High Risk)`, `Fraud Amount In High Risk` |
| **Table** | `type`, `name_orig`, `name_dest`, `amount`, `risk_score`, `risk_level`, `is_fraud`; sorted by `risk_score` descending, with a visual-level filter `risk_level = High` |
| **Slicer** | `risk_level` |

Conditional formatting: on the table, select the `risk_score` column dropdown > Conditional formatting > Background color > use a white-to-orange scale.

Optional: right-click a point on Page 1 and set up **drill-through** to this page.

## Design tips

- Two colours only: a blue for neutral data and an orange for fraud. Keep fraud the *only* warm colour so the eye goes straight to it.
- KPI cards at the top left, since that is where people look first.
- 5 to 7 visuals per page. Remove gridlines you do not need.
- Add alt text to each visual (Format > General > Alt text) for accessibility.
- Turn on **Format > Edit interactions** to check that clicking a bar filters the other visuals as you expect.

## Quick self-check before presenting

- Do the cards on Page 1 match the numbers in `outputs/key_numbers.json`? (300,000 transactions, 1,138 fraud.)
- Does clicking `TRANSFER` in the type slicer change Page 3's table? (It should, if the relationships are set up.)
- If a card shows the same number whatever you click, a relationship is missing.
