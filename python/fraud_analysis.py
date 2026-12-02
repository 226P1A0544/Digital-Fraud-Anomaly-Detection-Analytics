# %% [markdown]
# # Digital Fraud & Anomaly Detection Analytics: Python analysis
#
# **Goal:** show how a Data Analyst can use data to find and understand suspicious transactions.
#
# **What this notebook does, step by step**
# 1. Load the transactions and check data quality
# 2. Explore: where is the fraud, and what does it look like?
# 3. Feature engineering: turn raw columns into fraud signals
# 4. Detect anomalies with two methods: IQR (simple statistics) and Isolation Forest (machine learning)
# 5. Combine signals into one explainable risk score
# 6. Validate: did we really catch the fraud? (precision and recall)
# 7. Save charts and export clean files for Power BI

# %%
import json
import os
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from sklearn.metrics import confusion_matrix, precision_score, recall_score, f1_score
from sklearn.preprocessing import StandardScaler

# Find the project folder whether this runs from the root, python/ or notebooks/
ROOT = next(p for p in [Path.cwd(), *Path.cwd().parents] if (p / "sql").is_dir() and (p / "data").is_dir())
DATA = Path(os.environ.get("FRAUD_CSV", ROOT / "data" / "PS_log.csv"))
CHARTS = ROOT / "outputs" / "charts"
PBI = ROOT / "outputs" / "powerbi"
CHARTS.mkdir(parents=True, exist_ok=True)
PBI.mkdir(parents=True, exist_ok=True)

# Chart style: two colours only (blue = genuine / neutral, orange = fraud)
BLUE, ORANGE, INK, MUTED, GRID = "#2a78d6", "#eb6834", "#0b0b0b", "#52514e", "#e4e3df"
plt.rcParams.update({
    "figure.facecolor": "white", "axes.facecolor": "white", "savefig.facecolor": "white",
    "axes.edgecolor": GRID, "axes.labelcolor": MUTED, "xtick.color": MUTED, "ytick.color": MUTED,
    "text.color": INK, "axes.titlecolor": INK, "axes.titleweight": "bold", "axes.titlesize": 12,
    "axes.spines.top": False, "axes.spines.right": False, "axes.grid": True, "axes.axisbelow": True,
    "grid.color": GRID, "grid.linewidth": 0.8, "font.size": 10, "legend.frameon": False,
})


def save(fig, name):
    fig.savefig(CHARTS / name, dpi=150, bbox_inches="tight")
    plt.close(fig)


print("Reading:", DATA)

# %% [markdown]
# ## 1. Load the data and check quality
# Always start by checking the size, missing values and how rare fraud is.

# %%
df = pd.read_csv(DATA).rename(columns={
    "nameOrig": "name_orig", "oldbalanceOrg": "oldbalance_org", "newbalanceOrig": "newbalance_orig",
    "nameDest": "name_dest", "oldbalanceDest": "oldbalance_dest", "newbalanceDest": "newbalance_dest",
    "isFraud": "is_fraud", "isFlaggedFraud": "is_flagged_fraud",
})
total_rows = len(df)
print(f"Rows: {total_rows:,}   Columns: {df.shape[1]}")
print("Missing values:", int(df.isnull().sum().sum()))
print(f"Fraud rate: {100 * df['is_fraud'].mean():.3f}%  ({int(df['is_fraud'].sum()):,} fraud transactions)")

# %% [markdown]
# **Why this matters:** fraud is a tiny share of all transactions (the data is *imbalanced*).
# A lazy model that says "never fraud" would be over 99% accurate and catch nothing.
# So later we judge detection with **precision** and **recall**, not accuracy.

# %% [markdown]
# ## 2. Explore: where is the fraud?

# %%
by_type = df.groupby("type")["is_fraud"].agg(txns="size", fraud="sum")
by_type["fraud_rate_pct"] = (100 * by_type["fraud"] / by_type["txns"]).round(3)
by_type["fraud_amount"] = df[df.is_fraud == 1].groupby("type")["amount"].sum().reindex(by_type.index).fillna(0).round(2)
by_type = by_type.sort_values("fraud", ascending=False)
by_type

# %% [markdown]
# **Insight:** fraud appears only in `TRANSFER` and `CASH_OUT`. From here on we analyse just those two types.
# Focusing monitoring on two types instead of five is already a useful business recommendation.

# %% [markdown]
# ## 3. Feature engineering
# Features are new columns that make hidden patterns easy to see.
#
# | Feature | Meaning | Why it helps |
# |---|---|---|
# | `hour_of_day`, `day` | when it happened | fraud behaves differently at night |
# | `is_night` | between midnight and 5:59 AM | genuine traffic drops at night, fraud does not |
# | `is_emptied` | sender balance went to zero | fraudsters drain the whole account |
# | `error_orig` / `error_dest` | accounting difference (should be 0) | a mismatch means something is off |
# | `dest_mismatch` | receiver balance not updated correctly | strong signal in this data |
# | `txns_same_hour` | how many transactions the sender made in the same hour | rapid repeated withdrawals ("velocity") |

# %%
df["hour_of_day"] = df["step"] % 24
df["day"] = (df["step"] - 1) // 24 + 1
df["error_orig"] = (df["oldbalance_org"] - df["amount"] - df["newbalance_orig"]).round(2)
df["error_dest"] = (df["oldbalance_dest"] + df["amount"] - df["newbalance_dest"]).round(2)
df["is_emptied"] = ((df["oldbalance_org"] > 0) & (df["newbalance_orig"] == 0)).astype(int)
df["is_night"] = (df["hour_of_day"] <= 5).astype(int)
df["dest_mismatch"] = (df["error_dest"] != 0).astype(int)
df["txns_same_hour"] = df.groupby(["name_orig", "step"])["amount"].transform("size")

tx = df[df["type"].isin(["TRANSFER", "CASH_OUT"])].copy()
print(f"Analysing {len(tx):,} TRANSFER / CASH_OUT rows, of which {int(tx.is_fraud.sum()):,} are fraud")

# How different are fraud and genuine on each signal?
signals = ["is_emptied", "dest_mismatch", "is_night"]
compare = tx.groupby("is_fraud")[signals].mean().mul(100).round(1)
compare["avg_amount"] = tx.groupby("is_fraud")["amount"].mean().round(0)
compare["pct_velocity_3plus"] = tx.groupby("is_fraud")["txns_same_hour"].apply(lambda s: round(100 * (s >= 3).mean(), 1))
compare.index = compare.index.map({0: "genuine", 1: "fraud"})
compare

# %% [markdown]
# ## 4a. Method A: simple statistics (IQR outlier rule)
# The **IQR rule** marks an amount as an outlier if it is far above the middle 50% of amounts
# *of the same type*. It is simple, fast, and easy to explain to a manager.

# %%
g = tx.groupby("type")["amount"]
q1, q3 = g.transform(lambda s: s.quantile(0.25)), g.transform(lambda s: s.quantile(0.75))
tx["amount_outlier"] = (tx["amount"] > q3 + 1.5 * (q3 - q1)).astype(int)

# z-score within type: how many standard deviations above that type's average?
tx["amount_z"] = (tx["amount"] - g.transform("mean")) / g.transform("std")
tx["z_flag"] = (tx["amount_z"] > 3).astype(int)
print("IQR outliers:", int(tx.amount_outlier.sum()), "  z-score > 3:", int(tx.z_flag.sum()))

# %% [markdown]
# ## 4b. Method B: Isolation Forest (machine learning)
# **How to explain it simply:** imagine splitting the data with random yes/no questions.
# An unusual transaction gets separated from the crowd in very few splits; a normal one needs many.
# Fewer splits means more anomalous. It is **unsupervised**: it never sees the fraud label,
# which is the real-world situation where fraud is not yet known.
#
# `contamination=0.02` means "expect roughly 2% anomalies". It is a tunable assumption.

# %%
features = ["amount", "oldbalance_org", "newbalance_orig", "oldbalance_dest", "newbalance_dest",
            "error_orig", "error_dest", "is_emptied", "hour_of_day", "txns_same_hour"]
X = StandardScaler().fit_transform(tx[features])
iso = IsolationForest(n_estimators=150, contamination=0.02, random_state=42, n_jobs=-1)
tx["iso_flag"] = (iso.fit_predict(X) == -1).astype(int)
tx["anomaly_score"] = (-iso.score_samples(X)).round(4)  # higher = more unusual
print("Isolation Forest flagged:", int(tx.iso_flag.sum()))

# %% [markdown]
# ## 5. Combine the signals into one risk score
# Combining several signals gives the business a tunable review list instead of a single yes/no rule. Each signal adds points.
# The weights are judgement calls (stronger signals get 2 points); you can say that openly.

# %%
tx["risk_score"] = (
    2 * tx["is_emptied"]
    + 1 * tx["dest_mismatch"]
    + 1 * tx["amount_outlier"]
    + 2 * tx["iso_flag"]
    + 1 * tx["is_night"]
    + 2 * (tx["txns_same_hour"] >= 3).astype(int)
)
tx["risk_level"] = pd.cut(tx["risk_score"], bins=[-1, 2, 4, 20], labels=["Low", "Medium", "High"])
tx["risk_level"].value_counts().reindex(["Low", "Medium", "High"])

# %% [markdown]
# ## 6. Validate: did we catch the fraud?
# * **Precision**: of the transactions we flagged, how many were truly fraud? (low = many false alarms)
# * **Recall**: of all real fraud, how many did we catch? (low = money lost)
# * Raising the threshold improves precision but lowers recall. The business chooses the balance.

# %%
def score(name, flag):
    y, p = tx["is_fraud"], flag.astype(int)
    return {"method": name, "flagged": int(p.sum()),
            "precision": round(precision_score(y, p, zero_division=0), 3),
            "recall": round(recall_score(y, p), 3),
            "f1": round(f1_score(y, p), 3)}


all_fraud_total = int(df["is_fraud"].sum())
rows = [
    score("Old rule (is_flagged_fraud)", tx["is_flagged_fraud"]),
    score("z-score > 3 on amount", tx["z_flag"]),
    score("IQR amount outlier", tx["amount_outlier"]),
    score("Isolation Forest alone", tx["iso_flag"]),
    score("Account emptied rule", tx["is_emptied"]),
    score("Combined: Medium + High", tx["risk_level"].isin(["Medium", "High"])),
    score("Combined: High only", tx["risk_level"] == "High"),
]
metrics = pd.DataFrame(rows)
metrics

# %%
high = tx["risk_level"] == "High"
print("Confusion matrix for the High-risk list (rows = actual, cols = predicted)")
print(pd.DataFrame(confusion_matrix(tx["is_fraud"], high.astype(int)),
                   index=["actual genuine", "actual fraud"], columns=["pred genuine", "pred fraud"]))

review_share = 100 * high.sum() / len(tx)
caught = int(tx.loc[high, "is_fraud"].sum())
fraud_amount_total = tx.loc[tx.is_fraud == 1, "amount"].sum()
fraud_amount_caught = tx.loc[high & (tx.is_fraud == 1), "amount"].sum()
print(f"\nReviewing only the High-risk list ({review_share:.2f}% of TRANSFER/CASH_OUT) "
      f"catches {caught:,} of {int(tx.is_fraud.sum()):,} frauds "
      f"= {100 * fraud_amount_caught / fraud_amount_total:.1f}% of the fraud money.")

# %% [markdown]
# **How to read this (be honest about it in your presentation):**
# * The old built-in rule catches almost no fraud (very low recall).
# * Single signals are weak on their own, except the "account emptied" rule, which is strong in this data.
# * The combined score gives the business a **choice**: the *High only* list is very precise (few false alarms,
#   good for a small investigator team), while *Medium + High* catches more fraud (higher recall) but flags more
#   genuine transactions.
# * Precision and recall always trade off. Report *your actual numbers* even if they are not perfect.

# %% [markdown]
# ## 7. Charts

# %%
# Chart 1: fraud count by type
t = by_type.reset_index()
fig, ax = plt.subplots(figsize=(7, 4))
ax.bar(t["type"], t["fraud"], color=[ORANGE if v > 0 else BLUE for v in t["fraud"]], width=0.55)
for i, (v, r) in enumerate(zip(t["fraud"], t["fraud_rate_pct"])):
    ax.text(i, v + max(t["fraud"]) * 0.02, f"{v:,}\n({r}% of type)", ha="center", fontsize=9, color=INK)
ax.set_title("Fraud occurs only in TRANSFER and CASH_OUT")
ax.set_ylabel("Fraud transactions")
ax.set_ylim(0, max(t["fraud"]) * 1.2)
save(fig, "01_fraud_by_type.png")

# Chart 2: fraud rate by hour of day
h = df.groupby("hour_of_day")["is_fraud"].agg(["size", "sum"])
h["rate"] = 100 * h["sum"] / h["size"]
fig, ax = plt.subplots(figsize=(8, 4))
ax.axvspan(-0.5, 5.5, color=GRID, alpha=0.6, lw=0)
ax.plot(h.index, h["rate"], color=ORANGE, lw=2, marker="o", ms=5)
ax.text(2.5, h["rate"].max() * 1.02, "night", ha="center", fontsize=9, color=MUTED)
ax.set_title("Fraud rate is highest at night, when genuine traffic is lowest")
ax.set_xlabel("Hour of day")
ax.set_ylabel("Fraud rate (% of transactions)")
ax.set_xticks(range(0, 24, 3))
save(fig, "02_fraud_rate_by_hour.png")

# Chart 3: amount, genuine vs fraud (log scale)
fig, ax = plt.subplots(figsize=(6, 4.2))
bp = ax.boxplot([tx.loc[tx.is_fraud == 0, "amount"], tx.loc[tx.is_fraud == 1, "amount"]],
                tick_labels=["Genuine", "Fraud"], patch_artist=True, widths=0.5, showfliers=False,
                medianprops={"color": INK, "lw": 1.5})
for patch, c in zip(bp["boxes"], [BLUE, ORANGE]):
    patch.set(facecolor=c, alpha=0.75, edgecolor=c)
ax.set_yscale("log")
ax.set_title("Fraudulent transactions are much larger")
ax.set_ylabel("Amount (log scale)")
save(fig, "03_amount_genuine_vs_fraud.png")

# Chart 4: fraud rate by amount band
bands = pd.cut(tx["amount"], [0, 10_000, 100_000, 500_000, np.inf],
               labels=["< 10K", "10K to 100K", "100K to 500K", "> 500K"])
b = tx.groupby(bands, observed=True)["is_fraud"].agg(["size", "sum"])
b["rate"] = 100 * b["sum"] / b["size"]
fig, ax = plt.subplots(figsize=(7, 4))
ax.bar(b.index.astype(str), b["rate"], color=BLUE, width=0.55)
for i, (r, n) in enumerate(zip(b["rate"], b["sum"])):
    ax.text(i, r + b["rate"].max() * 0.02, f"{r:.1f}%\n({n:,} fraud)", ha="center", fontsize=9)
ax.set_title("The bigger the transaction, the higher the fraud rate")
ax.set_ylabel("Fraud rate (% of TRANSFER / CASH_OUT)")
ax.set_ylim(0, b["rate"].max() * 1.25)
save(fig, "04_fraud_rate_by_amount_band.png")

# Chart 5: risk level concentration
lv = tx.groupby("risk_level", observed=True)["is_fraud"].agg(["size", "sum"]).reindex(["Low", "Medium", "High"])
share_tx, share_fr = 100 * lv["size"] / lv["size"].sum(), 100 * lv["sum"] / lv["sum"].sum()
fig, ax = plt.subplots(figsize=(7, 4))
x = np.arange(3)
ax.bar(x - 0.2, share_tx, 0.38, color=BLUE, label="% of all transactions")
ax.bar(x + 0.2, share_fr, 0.38, color=ORANGE, label="% of all fraud")
for xi, v in zip(x - 0.2, share_tx):
    ax.text(xi, v + 1.2, f"{v:.1f}%", ha="center", fontsize=9)
for xi, v in zip(x + 0.2, share_fr):
    ax.text(xi, v + 1.2, f"{v:.1f}%", ha="center", fontsize=9)
ax.set_xticks(x, lv.index.astype(str))
ax.set_ylim(0, 110)
ax.set_title(f"Medium + High risk is {share_tx[1:].sum():.1f}% of transactions but holds {share_fr[1:].sum():.0f}% of the fraud")
ax.set_ylabel("Share (%)")
ax.legend(loc="upper center")
save(fig, "05_risk_level_concentration.png")

# Chart 6: daily fraud trend
d = df.groupby("day")["is_fraud"].sum()
fig, ax = plt.subplots(figsize=(8, 3.8))
ax.plot(d.index, d.values, color=ORANGE, lw=2)
ax.set_title("Fraud transactions per day")
ax.set_xlabel("Day")
ax.set_ylabel("Fraud transactions")
ax.set_ylim(0, d.max() * 1.15)
save(fig, "06_daily_fraud_trend.png")

# Chart 7: precision and recall by method
m = metrics.iloc[::-1]
y = np.arange(len(m))
fig, ax = plt.subplots(figsize=(8, 4.6))
ax.barh(y + 0.2, m["precision"], 0.38, color=BLUE, label="Precision")
ax.barh(y - 0.2, m["recall"], 0.38, color=ORANGE, label="Recall")
for yi, v in zip(y + 0.2, m["precision"]):
    ax.text(v + 0.01, yi, f"{v:.2f}", va="center", fontsize=8)
for yi, v in zip(y - 0.2, m["recall"]):
    ax.text(v + 0.01, yi, f"{v:.2f}", va="center", fontsize=8)
ax.set_yticks(y, m["method"])
ax.set_xlim(0, 1.12)
ax.set_title("Precision vs recall: the combined score lets the business choose the trade-off")
ax.set_xlabel("Score (0 to 1)")
ax.legend(loc="upper right")
save(fig, "07_method_comparison.png")

# %%
# Dashboard preview: the layout to rebuild in Power BI (a picture, not the .pbix)
fig = plt.figure(figsize=(16, 9))
gs = fig.add_gridspec(3, 4, height_ratios=[0.5, 1.6, 1.6], hspace=0.55, wspace=0.3)
kpis = [("Total transactions", f"{total_rows:,}"),
        ("Fraud transactions", f"{int(df.is_fraud.sum()):,}"),
        ("Fraud rate", f"{100 * df.is_fraud.mean():.2f}%"),
        ("Fraud amount", f"{df.loc[df.is_fraud == 1, 'amount'].sum() / 1e6:,.0f}M")]
for i, (label, val) in enumerate(kpis):
    ax = fig.add_subplot(gs[0, i]); ax.axis("off")
    ax.text(0.5, 0.62, val, ha="center", va="center", fontsize=26, fontweight="bold", color=ORANGE if i else INK)
    ax.text(0.5, 0.12, label, ha="center", va="center", fontsize=11, color=MUTED)

ax = fig.add_subplot(gs[1, 0:2])
ax.plot(d.index, d.values, color=ORANGE, lw=2); ax.set_title("Fraud transactions per day"); ax.set_ylim(0, d.max() * 1.15)
ax = fig.add_subplot(gs[1, 2:4])
ax.bar(t["type"], t["fraud"], color=[ORANGE if v > 0 else BLUE for v in t["fraud"]], width=0.55)
ax.set_title("Fraud by transaction type")
ax = fig.add_subplot(gs[2, 0:2])
ax.axvspan(-0.5, 5.5, color=GRID, alpha=0.6, lw=0); ax.plot(h.index, h["rate"], color=ORANGE, lw=2, marker="o", ms=4)
ax.set_title("Fraud rate by hour of day (%)")
ax = fig.add_subplot(gs[2, 2:4]); ax.axis("off")
top = tx[tx.risk_level == "High"].sort_values(["risk_score", "amount"], ascending=False).head(6)
cells = [[r.type, f"{r.amount:,.0f}", int(r.risk_score), "Yes" if r.is_fraud else "No"] for r in top.itertuples()]
tbl = ax.table(cellText=cells, colLabels=["Type", "Amount", "Risk score", "Confirmed fraud"], loc="center", cellLoc="center")
tbl.auto_set_font_size(False); tbl.set_fontsize(10); tbl.scale(1, 1.6)
for (r, c), cell in tbl.get_celld().items():
    cell.set_edgecolor(GRID)
    if r == 0:
        cell.set_facecolor("#f1f0ec"); cell.set_text_props(fontweight="bold")
ax.set_title("Top high-risk transactions", pad=14)
fig.suptitle("Fraud & Anomaly Detection: dashboard layout preview", fontsize=16, fontweight="bold", y=0.98)
save(fig, "08_dashboard_preview.png")
print("Charts saved to", CHARTS)

# %% [markdown]
# ## 8. Export for Power BI

# %%
export_cols = ["step", "day", "hour_of_day", "type", "name_orig", "name_dest", "amount",
               "oldbalance_org", "newbalance_orig", "error_orig", "error_dest", "is_emptied",
               "dest_mismatch", "is_night", "txns_same_hour", "amount_outlier", "iso_flag",
               "anomaly_score", "risk_score", "risk_level", "is_fraud"]
tx[export_cols].to_csv(PBI / "scored_transactions.csv", index=False)

daily = df.groupby(["day", "type"]).agg(txns=("amount", "size"), fraud=("is_fraud", "sum"),
                                         total_amount=("amount", "sum")).reset_index()
daily["fraud_amount"] = daily.merge(
    df[df.is_fraud == 1].groupby(["day", "type"])["amount"].sum().rename("fa").reset_index(),
    on=["day", "type"], how="left")["fa"].fillna(0).values
daily.round(2).to_csv(PBI / "daily_summary.csv", index=False)

hourly = df.groupby("hour_of_day").agg(txns=("amount", "size"), fraud=("is_fraud", "sum")).reset_index()
hourly["fraud_rate_pct"] = (100 * hourly["fraud"] / hourly["txns"]).round(3)
hourly.to_csv(PBI / "hourly_summary.csv", index=False)

by_type.reset_index().to_csv(PBI / "type_summary.csv", index=False)
tx[tx.risk_level == "High"].sort_values(["risk_score", "amount"], ascending=False).head(500)[export_cols] \
    .to_csv(PBI / "high_risk_top500.csv", index=False)
metrics.to_csv(PBI / "method_comparison.csv", index=False)

key = {
    "total_rows": int(total_rows),
    "fraud_count": int(df.is_fraud.sum()),
    "fraud_rate_pct": round(100 * df.is_fraud.mean(), 3),
    "fraud_amount": round(float(df.loc[df.is_fraud == 1, "amount"].sum()), 2),
    "scored_rows": int(len(tx)),
    "high_risk_rows": int(high.sum()),
    "high_risk_pct_of_scored": round(review_share, 2),
    "high_risk_fraud_caught": caught,
    "pct_of_fraud_money_in_high_risk": round(100 * fraud_amount_caught / fraud_amount_total, 1),
    "metrics": rows,
}
(ROOT / "outputs" / "key_numbers.json").write_text(json.dumps(key, indent=2))
print("Exports saved to", PBI)
for f in sorted(PBI.glob("*.csv")):
    print(f"  {f.name:28s} {f.stat().st_size / 1e6:6.2f} MB")
