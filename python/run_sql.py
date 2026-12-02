"""
Run the SQL files against the CSV using DuckDB and save every result.

DuckDB is a small SQL engine that needs no server and speaks almost the same
SQL as PostgreSQL, so you can run the whole project with just `pip install duckdb`.

    python python/run_sql.py                     # uses data/PS_log.csv
    python python/run_sql.py path/to/PS_log.csv  # or your own file

Outputs: outputs/sql_results/Qxx_*.csv and outputs/sql_results/all_results.md
"""
import re
import sys
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parent.parent
csv_path = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else ROOT / "data" / "PS_log.csv"
out_dir = ROOT / "outputs" / "sql_results"
out_dir.mkdir(parents=True, exist_ok=True)
for old in out_dir.glob("*"):
    old.unlink()

con = duckdb.connect()  # in-memory database

# 01: create table (strip psql-only lines), then load the CSV
setup_sql = (ROOT / "sql" / "01_setup.sql").read_text()
con.execute(setup_sql)
con.execute(f"COPY transactions FROM '{csv_path.as_posix()}' (HEADER, DELIMITER ',')")
print(f"Loaded {con.execute('SELECT COUNT(*) FROM transactions').fetchone()[0]:,} rows from {csv_path.name}")

# 03 first (the view), then 02 + 03 queries are executed in order
con.execute(re.split(r"-- Q\d+:", (ROOT / "sql" / "03_risk_view.sql").read_text())[0])


def split_queries(text):
    """Return [(id, title, sql)] for every '-- Qnn: title' block."""
    parts = re.split(r"^-- (Q\d+): (.+)$", text, flags=re.M)
    return [(parts[i], parts[i + 1].strip(), parts[i + 2].strip())
            for i in range(1, len(parts), 3)]


queries = split_queries((ROOT / "sql" / "02_analysis.sql").read_text())
queries += split_queries((ROOT / "sql" / "03_risk_view.sql").read_text())
queries.sort(key=lambda q: int(q[0][1:]))

def tidy(df):
    """Show whole-number columns as integers (DuckDB returns some sums as floats)."""
    for c in df.columns:
        if df[c].dtype.kind == "f" and df[c].notna().all() and (df[c] % 1 == 0).all():
            df[c] = df[c].astype("int64")
    return df


md = ["# SQL results\n"]
for qid, title, sql in queries:
    df = tidy(con.execute(sql).df())
    slug = re.sub(r"[^a-z0-9]+", "_", title.lower()).strip("_")
    df.to_csv(out_dir / f"{qid}_{slug}.csv", index=False)
    md.append(f"## {qid}: {title}\n")
    md.append(df.to_markdown(index=False, floatfmt=",.2f") + "\n")
    print(f"{qid} ok  ({len(df)} rows)  {title}")

(out_dir / "all_results.md").write_text("\n".join(md))
print(f"\nSaved results to {out_dir}")
