# DAX measures and model setup

DAX is Power BI's formula language. A **measure** is a formula that recalculates automatically whenever the viewer clicks a slicer or a chart.

These match the files in `outputs/powerbi/`:

| File | Rows contain | Use it for |
|---|---|---|
| `daily_summary.csv` | one row per day and type, **all 5 types** | KPI cards and the daily trend |
| `hourly_summary.csv` | one row per hour of day | fraud rate by hour |
| `type_summary.csv` | one row per transaction type | fraud by type |
| `scored_transactions.csv` | one row per **TRANSFER / CASH_OUT** transaction, with risk scores | risk levels, high-risk table, amount bands |
| `high_risk_top500.csv` | the 500 riskiest rows | optional small table |
| `method_comparison.csv` | precision / recall per method | optional comparison chart |

> Note: `scored_transactions` holds only TRANSFER and CASH_OUT (the only types that contain fraud), so **headline KPIs come from `daily_summary`**, which covers all transactions.

## 1. Two small lookup tables (so one slicer filters every table)

Modeling > New table:

```dax
dim_type = DATATABLE("type", STRING, {{"TRANSFER"}, {"CASH_OUT"}, {"PAYMENT"}, {"CASH_IN"}, {"DEBIT"}})
```

```dax
dim_day = SELECTCOLUMNS(GENERATESERIES(1, 31, 1), "day", [Value])
```

Then open **Model view** and drag to create one-to-many relationships (one side first):

- `dim_type[type]` to `daily_summary[type]`
- `dim_type[type]` to `scored_transactions[type]`
- `dim_day[day]` to `daily_summary[day]`
- `dim_day[day]` to `scored_transactions[day]`

Use `dim_type[type]` and `dim_day[day]` in your slicers. Without these tables, a slicer on one table does not filter the other.

## 2. Headline measures (from `daily_summary`)

```dax
Total Transactions = SUM(daily_summary[txns])

Fraud Transactions = SUM(daily_summary[fraud])

Fraud Rate % = DIVIDE([Fraud Transactions], [Total Transactions])

Total Amount = SUM(daily_summary[total_amount])

Fraud Amount = SUM(daily_summary[fraud_amount])

Avg Fraud Amount = DIVIDE([Fraud Amount], [Fraud Transactions])
```

Format `Fraud Rate %` as a percentage with 2 decimals.

**Explain:** `DIVIDE` is a safe division (no error when the denominator is zero).

## 3. Risk measures (from `scored_transactions`)

```dax
High Risk Transactions =
CALCULATE(COUNTROWS(scored_transactions), scored_transactions[risk_level] = "High")

Fraud Caught In High Risk =
CALCULATE(
    COUNTROWS(scored_transactions),
    scored_transactions[risk_level] = "High",
    scored_transactions[is_fraud] = 1
)

High Risk Precision = DIVIDE([Fraud Caught In High Risk], [High Risk Transactions])

Fraud Recall (High Risk) =
DIVIDE([Fraud Caught In High Risk], CALCULATE(SUM(daily_summary[fraud]), ALL(daily_summary)))

Fraud Amount In High Risk =
CALCULATE(
    SUM(scored_transactions[amount]),
    scored_transactions[risk_level] = "High",
    scored_transactions[is_fraud] = 1
)
```

**Explain:** `CALCULATE` evaluates a calculation after changing the filter. For example, "count rows, but only where risk level is High". **Precision** = of the High-risk flags, how many were real fraud. **Recall** = of all real fraud, how many sit in the High-risk list.

## 4. Calculated column: amount band (on `scored_transactions`)

Table view > New column:

```dax
Amount Band =
SWITCH(
    TRUE(),
    scored_transactions[amount] < 10000,  "1. Below 10K",
    scored_transactions[amount] < 100000, "2. 10K to 100K",
    scored_transactions[amount] < 500000, "3. 100K to 500K",
    "4. Above 500K"
)
```

And a measure for the chart:

```dax
Fraud Rate % (Scored) =
DIVIDE(
    CALCULATE(COUNTROWS(scored_transactions), scored_transactions[is_fraud] = 1),
    COUNTROWS(scored_transactions)
)
```

## 5. Data types to confirm in Power Query

Home > Transform data. Set: `amount`, balances, `anomaly_score`: Decimal number. `step`, `day`, `hour_of_day`, `risk_score`, `is_fraud`: Whole number. `type`, `name_orig`, `name_dest`, `risk_level`: Text.

To sort `risk_level` as Low, Medium, High (not alphabetically): add a column `risk_order` with `SWITCH(scored_transactions[risk_level], "Low", 1, "Medium", 2, "High", 3)`, then Column tools > Sort by column > `risk_order`.
