"""
utils/db.py — Koneksi & query helper
Database : hospital_inventory
Tabel    : medical_inventory
"""
import os
import pandas as pd
import singlestoredb as s2
from dotenv import load_dotenv
import streamlit as st

load_dotenv()

DB    = os.getenv("SINGLESTORE_DATABASE", "hospital_inventory")
TABLE = os.getenv("SINGLESTORE_TABLE",    "medical_inventory")


# ── Koneksi ───────────────────────────────────────────────────────────────────
@st.cache_resource(show_spinner=False)
def get_connection():
    return s2.connect(
        host     = os.getenv("SINGLESTORE_HOST",     "localhost"),
        port     = int(os.getenv("SINGLESTORE_PORT", "3306")),
        user     = os.getenv("SINGLESTORE_USER",     "root"),
        password = os.getenv("SINGLESTORE_PASSWORD", "admin123"),
        database = DB,
    )


def run_query(sql: str, params=None) -> pd.DataFrame:
    conn = get_connection()
    try:
        return pd.read_sql(sql, conn, params=params)
    except Exception:
        st.cache_resource.clear()
        conn = get_connection()
        return pd.read_sql(sql, conn, params=params)


# ── Queries ───────────────────────────────────────────────────────────────────

def get_summary_stats() -> dict:
    df = run_query(f"""
        SELECT
            COUNT(*)                                                        AS total_items,
            SUM(stock_current * unit_price)                                 AS total_value,
            SUM(CASE WHEN stock_status = 'STOCKOUT'  THEN 1 ELSE 0 END)    AS stockout_count,
            SUM(CASE WHEN stock_status = 'LOW_STOCK' THEN 1 ELSE 0 END)    AS low_stock_count,
            SUM(CASE WHEN stock_status = 'OVERSTOCK' THEN 1 ELSE 0 END)    AS overstock_count,
            SUM(CASE WHEN stock_status = 'NORMAL'    THEN 1 ELSE 0 END)    AS normal_count,
            COUNT(DISTINCT hospital)                                        AS hospital_count,
            COUNT(DISTINCT category)                                        AS category_count
        FROM `{DB}`.`{TABLE}`
    """)
    return df.iloc[0].to_dict() if not df.empty else {}


def get_critical_alerts(top_n: int = 20) -> pd.DataFrame:
    return run_query(f"""
        SELECT
            item_id, item_name, category, hospital, province,
            stock_current, stock_minimum, stock_maximum,
            avg_daily_usage, lead_time_days, supplier,
            forecast_30_days, stock_status, criticality, unit_price,
            ROUND(stock_current / NULLIF(avg_daily_usage, 0), 1) AS days_of_stock
        FROM `{DB}`.`{TABLE}`
        WHERE stock_status IN ('STOCKOUT', 'LOW_STOCK')
        ORDER BY
            CASE criticality
                WHEN 'Critical' THEN 1
                WHEN 'High'     THEN 2
                WHEN 'Medium'   THEN 3
                ELSE 4
            END,
            days_of_stock ASC
        LIMIT {top_n}
    """)


def get_overstock_items(top_n: int = 20) -> pd.DataFrame:
    return run_query(f"""
        SELECT
            item_id, item_name, category, hospital, province,
            stock_current, stock_minimum, stock_maximum,
            avg_daily_usage, unit_price,
            (stock_current - stock_maximum)                     AS excess_units,
            ROUND((stock_current - stock_maximum) * unit_price) AS excess_value,
            expiry_date,
            DATEDIFF(expiry_date, CURDATE())                    AS days_to_expiry
        FROM `{DB}`.`{TABLE}`
        WHERE stock_status = 'OVERSTOCK'
        ORDER BY excess_value DESC
        LIMIT {top_n}
    """)


def get_expiry_risk(days_ahead: int = 90) -> pd.DataFrame:
    return run_query(f"""
        SELECT
            item_id, item_name, category, hospital,
            stock_current, expiry_date,
            DATEDIFF(expiry_date, CURDATE()) AS days_to_expiry,
            stock_current * unit_price       AS stock_value
        FROM `{DB}`.`{TABLE}`
        WHERE expiry_date IS NOT NULL
          AND DATEDIFF(expiry_date, CURDATE()) BETWEEN 0 AND {days_ahead}
          AND stock_current > 0
        ORDER BY days_to_expiry ASC
        LIMIT 50
    """)


def get_stock_by_category() -> pd.DataFrame:
    return run_query(f"""
        SELECT
            category,
            COUNT(*)                                                        AS item_count,
            SUM(CASE WHEN stock_status = 'STOCKOUT'  THEN 1 ELSE 0 END)    AS stockout,
            SUM(CASE WHEN stock_status = 'LOW_STOCK' THEN 1 ELSE 0 END)    AS low_stock,
            SUM(CASE WHEN stock_status = 'OVERSTOCK' THEN 1 ELSE 0 END)    AS overstock,
            SUM(CASE WHEN stock_status = 'NORMAL'    THEN 1 ELSE 0 END)    AS normal,
            ROUND(SUM(stock_current * unit_price))                          AS total_value
        FROM `{DB}`.`{TABLE}`
        GROUP BY category
        ORDER BY item_count DESC
    """)


def get_stock_by_hospital() -> pd.DataFrame:
    return run_query(f"""
        SELECT
            hospital, province,
            COUNT(*)                                                         AS item_count,
            SUM(CASE WHEN stock_status IN ('STOCKOUT','LOW_STOCK')
                     THEN 1 ELSE 0 END)                                      AS at_risk,
            ROUND(SUM(stock_current * unit_price) / 1e6, 2)                  AS total_value_M
        FROM `{DB}`.`{TABLE}`
        GROUP BY hospital, province
        ORDER BY at_risk DESC
        LIMIT 30
    """)


def search_items(keyword: str, limit: int = 50) -> pd.DataFrame:
    kw = f"%{keyword.strip()}%"
    return run_query(
        f"""
        SELECT item_id, item_name, category, hospital, province,
               stock_current, stock_minimum, stock_maximum,
               stock_status, criticality, unit_price, avg_daily_usage
        FROM `{DB}`.`{TABLE}`
        WHERE item_name LIKE %s
           OR supplier   LIKE %s
           OR category   LIKE %s
        LIMIT %s
        """,
        params=(kw, kw, kw, limit),
    )


def get_reorder_suggestions() -> pd.DataFrame:
    return run_query(f"""
        SELECT
            item_id, item_name, category, hospital, supplier,
            stock_current, stock_minimum, avg_daily_usage, lead_time_days,
            ROUND(
                avg_daily_usage * lead_time_days
                + (stock_minimum - avg_daily_usage * lead_time_days) * 0.5
            )                                                               AS reorder_point,
            GREATEST(0, stock_maximum - stock_current)                      AS suggested_order_qty,
            ROUND(GREATEST(0, stock_maximum - stock_current) * unit_price)  AS estimated_cost,
            unit_price
        FROM `{DB}`.`{TABLE}`
        WHERE stock_status IN ('STOCKOUT', 'LOW_STOCK')
          AND avg_daily_usage > 0
        ORDER BY
            CASE criticality WHEN 'Critical' THEN 1 WHEN 'High' THEN 2 ELSE 3 END,
            stock_current ASC
        LIMIT 50
    """)
