"""
Generate a synthetic transaction dataset in the PaySim column format.

Why this exists
---------------
The real PaySim dataset (Kaggle: "Synthetic Financial Datasets For Fraud
Detection", ~6.3M rows) cannot be downloaded without a Kaggle login. This script
creates a smaller dataset (300,000 rows by default) with the SAME columns, so
every SQL query, Python script and Power BI step in this project runs on it
unchanged. When you have the real file, just point the project at it instead.

IMPORTANT: this data is simulated by this script. The fraud patterns in it
(fraud only in TRANSFER / CASH_OUT, accounts drained to zero, mule accounts,
night-time bias, rapid repeat withdrawals) are patterns I deliberately built in,
modelled on what is publicly described about PaySim. So the findings from this
file demonstrate the METHOD; they are not real-world fraud statistics.

Usage
-----
    python generate_data.py --rows 300000 --seed 42 --out PS_log.csv
"""
import argparse

import numpy as np
import pandas as pd

TYPES = np.array(["CASH_OUT", "PAYMENT", "CASH_IN", "TRANSFER", "DEBIT"])
TYPE_P = np.array([0.35, 0.34, 0.22, 0.08, 0.01])

# (median amount, sigma) per transaction type for genuine traffic
AMOUNT_PARAMS = {
    "PAYMENT": (2_200, 1.0),
    "DEBIT": (3_000, 1.1),
    "CASH_IN": (95_000, 1.0),
    "CASH_OUT": (85_000, 1.0),
    "TRANSFER": (90_000, 1.15),
}

# Genuine activity dips at night (index = hour of day, 0-23)
GENUINE_HOUR_W = np.array(
    [0.35, 0.30, 0.25, 0.25, 0.30, 0.45, 0.70, 0.95, 1.20, 1.30, 1.35, 1.40,
     1.40, 1.35, 1.30, 1.30, 1.35, 1.40, 1.45, 1.40, 1.20, 0.95, 0.70, 0.50]
)
# Fraud is almost flat across the day, slightly higher at night
FRAUD_HOUR_W = np.array([1.3] * 6 + [0.9] * 18)

ALL_STEPS = np.arange(1, 744)  # PaySim: 743 hourly steps (~30 days)


def make_ids(rng, prefix, n):
    nums = rng.integers(100_000_000, 2_000_000_000, size=n).astype(str)
    return np.char.add(prefix, nums)


def step_probs(hour_w):
    w = hour_w[ALL_STEPS % 24]
    return w / w.sum()


def dest_side(rng, n, amount, p_zero=0.4, p_not_updated=0.12):
    """Receiver balances. 'Not updated' rows mimic accounting quirks."""
    old_d = np.where(rng.random(n) < p_zero, 0.0, rng.lognormal(np.log(80_000), 1.5, n))
    updated = rng.random(n) >= p_not_updated
    new_d = np.where(updated, old_d + amount, old_d)
    return old_d, new_d


def genuine_rows(rng, n):
    steps = rng.choice(ALL_STEPS, size=n, p=step_probs(GENUINE_HOUR_W))
    types = rng.choice(TYPES, size=n, p=TYPE_P)

    amount = np.empty(n)
    for t, (med, sig) in AMOUNT_PARAMS.items():
        m = types == t
        amount[m] = rng.lognormal(np.log(med), sig, m.sum())
    amount = np.clip(amount.round(2), 1, 8_000_000)

    is_in = types == "CASH_IN"
    out = ~is_in
    old_org = np.zeros(n)
    new_org = np.zeros(n)

    old_in = rng.lognormal(np.log(60_000), 1.5, n)
    old_org[is_in] = old_in[is_in]
    new_org[is_in] = old_in[is_in] + amount[is_in]

    old_out = amount + rng.lognormal(np.log(40_000), 1.5, n)
    u = rng.random(n)
    drain = out & (u < 0.012)                 # genuine full withdrawals
    zero = out & (u >= 0.012) & (u < 0.062)   # zero-balance quirk (also in PaySim)
    old_out[drain] = amount[drain]
    old_org[out] = old_out[out]
    new_org[out] = old_out[out] - amount[out]
    old_org[zero] = 0.0
    new_org[zero] = 0.0

    pay = types == "PAYMENT"
    name_dest = np.where(pay, make_ids(rng, "M", n), make_ids(rng, "C", n))
    old_d, new_d = dest_side(rng, n, amount)
    old_d[pay] = 0.0
    new_d[pay] = 0.0

    name_orig = make_ids(rng, "C", n)

    # A few genuine customers legitimately transact twice in the same hour
    pairs = rng.choice(n, size=(600, 2), replace=False)
    name_orig[pairs[:, 1]] = name_orig[pairs[:, 0]]
    steps[pairs[:, 1]] = steps[pairs[:, 0]]

    return pd.DataFrame({
        "step": steps, "type": types, "amount": amount,
        "nameOrig": name_orig, "oldbalanceOrg": old_org, "newbalanceOrig": new_org,
        "nameDest": name_dest, "oldbalanceDest": old_d, "newbalanceDest": new_d,
        "isFraud": 0,
    })


def fraud_rows(rng, n, mules):
    """Classic account takeover: drain the victim, send to a mule account."""
    steps = rng.choice(ALL_STEPS, size=n, p=step_probs(FRAUD_HOUR_W))
    types = rng.choice(["TRANSFER", "CASH_OUT"], size=n, p=[0.5, 0.5])
    amount = np.clip(rng.lognormal(np.log(450_000), 0.9, n).round(2), 20_000, 9_000_000)

    full_drain = rng.random(n) < 0.93
    old_org = np.where(full_drain, amount, amount * rng.uniform(1.05, 1.8, n)).round(2)
    new_org = (old_org - amount).round(2)

    old_d, new_d = dest_side(rng, n, amount, p_zero=0.6, p_not_updated=0.6)
    return pd.DataFrame({
        "step": steps, "type": types, "amount": amount,
        "nameOrig": make_ids(rng, "C", n), "oldbalanceOrg": old_org, "newbalanceOrig": new_org,
        "nameDest": rng.choice(mules, size=n), "oldbalanceDest": old_d, "newbalanceDest": new_d,
        "isFraud": 1,
    })


def burst_rows(rng, n_accounts, mules):
    """Rapid repeated withdrawals from one account inside a single hour."""
    rows = []
    for _ in range(n_accounts):
        step = int(rng.choice(ALL_STEPS, p=step_probs(FRAUD_HOUR_W)))
        sender = str(make_ids(rng, "C", 1)[0])
        balance = float(rng.lognormal(np.log(300_000), 0.6))
        for _ in range(int(rng.integers(3, 7))):
            amt = round(balance * float(rng.uniform(0.2, 0.45)), 2)
            old, new = round(balance, 2), round(balance - amt, 2)
            old_d, new_d = dest_side(rng, 1, np.array([amt]), p_zero=0.5, p_not_updated=0.5)
            rows.append({
                "step": step, "type": "CASH_OUT", "amount": amt,
                "nameOrig": sender, "oldbalanceOrg": old, "newbalanceOrig": new,
                "nameDest": str(rng.choice(mules)), "oldbalanceDest": float(old_d[0]),
                "newbalanceDest": float(new_d[0]), "isFraud": 1,
            })
            balance = new
    return pd.DataFrame(rows)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rows", type=int, default=300_000)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--out", default="PS_log.csv")
    args = ap.parse_args()

    rng = np.random.default_rng(args.seed)
    mules = make_ids(rng, "C", 250)

    bursts = burst_rows(rng, 30, mules)
    n_fraud_main = int(args.rows * 0.0033)
    n_genuine = args.rows - n_fraud_main - len(bursts)

    df = pd.concat(
        [genuine_rows(rng, n_genuine), fraud_rows(rng, n_fraud_main, mules), bursts],
        ignore_index=True,
    )
    df = df.sort_values("step", kind="stable").reset_index(drop=True)

    # The "existing simple rule": flag very large transfers
    df["isFlaggedFraud"] = ((df["type"] == "TRANSFER") & (df["amount"] > 3_000_000)).astype(int)

    money = ["amount", "oldbalanceOrg", "newbalanceOrig", "oldbalanceDest", "newbalanceDest"]
    df[money] = df[money].round(2)
    df.to_csv(args.out, index=False)

    print(f"rows={len(df):,}  fraud={df['isFraud'].sum():,}  "
          f"fraud_rate={100 * df['isFraud'].mean():.3f}%  flagged_by_rule={df['isFlaggedFraud'].sum()}")


if __name__ == "__main__":
    main()
