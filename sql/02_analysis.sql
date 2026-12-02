-- =====================================================================
-- 02_analysis.sql : fraud analysis queries
-- Each query starts with a "-- Q<number>: title" line. run_sql.py runs
-- them one by one and saves the result of each to outputs/sql_results/.
-- =====================================================================

-- Q01: data health check
SELECT COUNT(*)                                          AS total_rows,
       COUNT(DISTINCT name_orig)                         AS unique_senders,
       SUM(is_fraud)                                     AS fraud_count,
       ROUND(100.0 * SUM(is_fraud) / COUNT(*), 3)        AS fraud_rate_pct,
       ROUND(SUM(amount), 2)                             AS total_amount,
       COALESCE(ROUND(SUM(CASE WHEN is_fraud = 1 THEN amount END), 2), 0) AS fraud_amount
FROM transactions;

-- Q02: fraud by transaction type
SELECT type,
       COUNT(*)                                          AS total_txns,
       SUM(is_fraud)                                     AS fraud_txns,
       ROUND(100.0 * SUM(is_fraud) / COUNT(*), 3)        AS fraud_rate_pct,
       COALESCE(ROUND(SUM(CASE WHEN is_fraud = 1 THEN amount END), 2), 0) AS fraud_amount
FROM transactions
GROUP BY type
ORDER BY fraud_txns DESC, total_txns DESC;

-- Q03: fraud vs genuine, amount comparison (TRANSFER and CASH_OUT only)
SELECT is_fraud,
       COUNT(*)                  AS txns,
       ROUND(AVG(amount), 2)     AS avg_amount,
       ROUND(MIN(amount), 2)     AS min_amount,
       ROUND(MAX(amount), 2)     AS max_amount
FROM transactions
WHERE type IN ('TRANSFER', 'CASH_OUT')
GROUP BY is_fraud
ORDER BY is_fraud;

-- Q04: account-emptying pattern (sender balance goes to zero)
SELECT type,
       COUNT(*)                                          AS emptied_txns,
       SUM(is_fraud)                                     AS of_which_fraud,
       ROUND(100.0 * SUM(is_fraud) / COUNT(*), 2)        AS pct_fraud_among_emptied
FROM transactions
WHERE oldbalance_org > 0
  AND newbalance_orig = 0
  AND type IN ('TRANSFER', 'CASH_OUT')
GROUP BY type
ORDER BY type;

-- Q05: how much of the fraud empties the account?
SELECT COUNT(*)                                                           AS fraud_txns,
       SUM(CASE WHEN oldbalance_org > 0 AND newbalance_orig = 0 THEN 1 ELSE 0 END) AS fraud_that_emptied,
       ROUND(100.0 * SUM(CASE WHEN oldbalance_org > 0 AND newbalance_orig = 0 THEN 1 ELSE 0 END)
             / COUNT(*), 1)                                               AS pct_of_fraud_emptied
FROM transactions
WHERE is_fraud = 1;

-- Q06: balance mismatch, sender side vs receiver side
-- Normal: old - amount = new (sender)  and  old + amount = new (receiver)
SELECT is_fraud,
       COUNT(*) AS txns,
       ROUND(100.0 * SUM(CASE WHEN ROUND(oldbalance_org - amount, 2) <> ROUND(newbalance_orig, 2)
                              THEN 1 ELSE 0 END) / COUNT(*), 2)  AS pct_sender_mismatch,
       ROUND(100.0 * SUM(CASE WHEN ROUND(oldbalance_dest + amount, 2) <> ROUND(newbalance_dest, 2)
                              THEN 1 ELSE 0 END) / COUNT(*), 2)  AS pct_receiver_mismatch
FROM transactions
WHERE type IN ('TRANSFER', 'CASH_OUT')
GROUP BY is_fraud
ORDER BY is_fraud;

-- Q07: time pattern, fraud rate by hour of day
SELECT (step % 24)                                       AS hour_of_day,
       COUNT(*)                                          AS total_txns,
       SUM(is_fraud)                                     AS fraud_txns,
       ROUND(100.0 * SUM(is_fraud) / COUNT(*), 3)        AS fraud_rate_pct
FROM transactions
GROUP BY (step % 24)
ORDER BY hour_of_day;

-- Q08: daily trend of fraud (day 1 to day 31)
SELECT CAST(FLOOR((step - 1) / 24.0) AS INT) + 1                             AS day_no,
       COUNT(*)                                          AS total_txns,
       SUM(is_fraud)                                     AS fraud_txns,
       COALESCE(ROUND(SUM(CASE WHEN is_fraud = 1 THEN amount END), 2), 0) AS fraud_amount
FROM transactions
GROUP BY CAST(FLOOR((step - 1) / 24.0) AS INT) + 1
ORDER BY day_no;

-- Q09: fraud by amount band
SELECT CASE WHEN amount < 10000   THEN '1. below 10K'
            WHEN amount < 100000  THEN '2. 10K to 100K'
            WHEN amount < 500000  THEN '3. 100K to 500K'
            ELSE                       '4. above 500K' END AS amount_band,
       COUNT(*)                                          AS total_txns,
       SUM(is_fraud)                                     AS fraud_txns,
       ROUND(100.0 * SUM(is_fraud) / COUNT(*), 3)        AS fraud_rate_pct
FROM transactions
WHERE type IN ('TRANSFER', 'CASH_OUT')
GROUP BY 1
ORDER BY 1;

-- Q10: statistical outliers using a CTE and z-score (within each type)
WITH type_stats AS (
    SELECT type,
           AVG(amount)    AS avg_amt,
           STDDEV(amount) AS sd_amt
    FROM transactions
    GROUP BY type
)
SELECT t.step, t.type, t.name_orig, t.amount,
       ROUND((t.amount - s.avg_amt) / s.sd_amt, 2)       AS z_score,
       t.is_fraud
FROM transactions t
JOIN type_stats s ON t.type = s.type
WHERE (t.amount - s.avg_amt) / s.sd_amt > 3
ORDER BY z_score DESC
LIMIT 25;

-- Q11: how many fraud rows does the z-score > 3 rule catch?
WITH type_stats AS (
    SELECT type, AVG(amount) AS avg_amt, STDDEV(amount) AS sd_amt
    FROM transactions
    GROUP BY type
)
SELECT COUNT(*)                                          AS rows_flagged_by_zscore,
       SUM(t.is_fraud)                                   AS of_which_fraud
FROM transactions t
JOIN type_stats s ON t.type = s.type
WHERE (t.amount - s.avg_amt) / s.sd_amt > 3;

-- Q12: velocity check, same sender, several transactions in one hour
SELECT name_orig, step,
       COUNT(*)                  AS txns_in_same_hour,
       ROUND(SUM(amount), 2)     AS total_amount,
       MAX(is_fraud)             AS any_fraud
FROM transactions
GROUP BY name_orig, step
HAVING COUNT(*) >= 3
ORDER BY txns_in_same_hour DESC, total_amount DESC
LIMIT 25;

-- Q13: suspicious receiving (mule) accounts, ranked by fraud received
SELECT name_dest,
       COUNT(*)                                          AS txns_received,
       SUM(is_fraud)                                     AS fraud_received,
       COALESCE(ROUND(SUM(CASE WHEN is_fraud = 1 THEN amount END), 2), 0) AS fraud_amount_received
FROM transactions
WHERE type IN ('TRANSFER', 'CASH_OUT')
GROUP BY name_dest
HAVING SUM(is_fraud) >= 3
ORDER BY fraud_received DESC, fraud_amount_received DESC
LIMIT 15;

-- Q14: how well did the OLD rule (is_flagged_fraud) work?
SELECT SUM(is_flagged_fraud)                                     AS flagged_by_old_rule,
       SUM(CASE WHEN is_flagged_fraud = 1 AND is_fraud = 1 THEN 1 ELSE 0 END) AS flagged_and_fraud,
       (SELECT SUM(is_fraud) FROM transactions)                  AS total_fraud,
       ROUND(100.0 * SUM(CASE WHEN is_flagged_fraud = 1 AND is_fraud = 1 THEN 1 ELSE 0 END)
             / (SELECT SUM(is_fraud) FROM transactions), 2)      AS pct_of_fraud_caught
FROM transactions;

-- Q15: running total of fraud amount by day (window function)
WITH daily AS (
    SELECT CAST(FLOOR((step - 1) / 24.0) AS INT) + 1 AS day_no,
           SUM(CASE WHEN is_fraud = 1 THEN amount ELSE 0 END) AS fraud_amount
    FROM transactions
    GROUP BY CAST(FLOOR((step - 1) / 24.0) AS INT) + 1
)
SELECT day_no,
       ROUND(fraud_amount, 2)                                    AS fraud_amount,
       ROUND(SUM(fraud_amount) OVER (ORDER BY day_no), 2)        AS cumulative_fraud_amount
FROM daily
ORDER BY day_no;
