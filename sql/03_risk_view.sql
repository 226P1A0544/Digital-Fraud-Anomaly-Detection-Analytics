-- =====================================================================
-- 03_risk_view.sql : a simple, explainable rule-based risk score
-- Each suspicious behaviour adds points. More points = higher risk.
-- =====================================================================

DROP VIEW IF EXISTS txn_risk;

CREATE VIEW txn_risk AS
SELECT t.*,
       (CASE WHEN type IN ('TRANSFER', 'CASH_OUT') THEN 1 ELSE 0 END)                         -- only these types carry fraud
     + (CASE WHEN oldbalance_org > 0 AND newbalance_orig = 0 THEN 2 ELSE 0 END)               -- account drained
     + (CASE WHEN ROUND(oldbalance_dest + amount, 2) <> ROUND(newbalance_dest, 2) THEN 1 ELSE 0 END)  -- receiver balance not updated
     + (CASE WHEN amount > 200000 THEN 1 ELSE 0 END)                                          -- large amount
     + (CASE WHEN (step % 24) BETWEEN 0 AND 5 THEN 1 ELSE 0 END)                              -- night time
       AS risk_points
FROM transactions t;

-- Q16: how do the risk points line up with real fraud?
SELECT risk_points,
       COUNT(*)                                          AS txns,
       SUM(is_fraud)                                     AS fraud_txns,
       ROUND(100.0 * SUM(is_fraud) / COUNT(*), 2)        AS fraud_rate_pct
FROM txn_risk
GROUP BY risk_points
ORDER BY risk_points;

-- Q17: top 20 highest-risk transactions (the review queue)
SELECT step, type, name_orig, name_dest, amount, risk_points, is_fraud
FROM txn_risk
ORDER BY risk_points DESC, amount DESC
LIMIT 20;
