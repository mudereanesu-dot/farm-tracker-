import sqlite3
from datetime import date
import pandas as pd
import streamlit as st

DB_PATH = "farm_inventory.db"

# -------------------- DATABASE SETUP --------------------
def get_conn():
    return sqlite3.connect(DB_PATH, check_same_thread=False)

def init_db():
    conn = get_conn()
    cur = conn.cursor()

    cur.execute("""
        CREATE TABLE IF NOT EXISTS items_master (
            item_id TEXT PRIMARY KEY,
            item_name TEXT NOT NULL,
            category TEXT NOT NULL,
            unit TEXT NOT NULL,
            unit_cost REAL NOT NULL,
            reorder_point REAL NOT NULL
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS stock_in (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            txn_date TEXT NOT NULL,
            item_id TEXT NOT NULL,
            supplier TEXT,
            qty REAL NOT NULL,
            total_cost REAL NOT NULL,
            FOREIGN KEY (item_id) REFERENCES items_master (item_id)
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS stock_out (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            txn_date TEXT NOT NULL,
            item_id TEXT NOT NULL,
            block_name TEXT NOT NULL,
            qty REAL NOT NULL,
            issued_to TEXT,
            FOREIGN KEY (item_id) REFERENCES items_master (item_id)
        )
    """)

    # Seed realistic sample data if the database is empty
    cur.execute("SELECT COUNT(*) FROM items_master")
    if cur.fetchone()[0] == 0:
        sample_items = [
            ("FERT-01", "Compound D Fertilizer", "Fertilizer", "50kg Bag", 38.00, 15),
            ("FERT-02", "Ammonium Nitrate (AN)", "Fertilizer", "50kg Bag", 42.00, 10),
            ("SEED-01", "Cabbage Seed (Star 3301)", "Seed", "100g Tin", 25.00, 5),
            ("CHEM-01", "Lambda-Cyhalothrin", "Chemical", "1L Bottle", 14.50, 6),
            ("FUEL-01", "Diesel", "Fuel", "Litre", 1.55, 200),
        ]
        cur.executemany(
            "INSERT INTO items_master VALUES (?, ?, ?, ?, ?, ?)", sample_items
        )

        sample_in = [
            ("2026-12-01", "FERT-01", "ZFC Agro-Dealer", 40, 1520.00),
            ("2026-12-01", "FERT-02", "ZFC Agro-Dealer", 25, 1050.00),
            ("2026-12-02", "SEED-01", "SeedCo", 10, 250.00),
            ("2026-12-03", "CHEM-01", "Agrichem", 12, 174.00),
            ("2026-12-04", "FUEL-01", "Local Depot", 500, 775.00),
        ]
        cur.executemany(
            "INSERT INTO stock_in (txn_date, item_id, supplier, qty, total_cost) VALUES (?, ?, ?, ?, ?)",
            sample_in,
        )

        sample_out = [
            ("2026-12-05", "FERT-01", "Block A - Cabbage", 20, "Team 1"),
            ("2026-12-06", "SEED-01", "Block A - Cabbage", 6, "Nursery Lead"),
            ("2026-12-07", "FUEL-01", "Tractor B - Land Prep", 180, "Operator J."),
            ("2026-12-10", "FERT-02", "Block B - Maize", 18, "Team 2"),
            ("2026-12-12", "CHEM-01", "Block A - Cabbage", 4, "Spray Team"),
            ("2026-12-15", "FUEL-01", "Block B - Maize", 150, "Operator J."),
        ]
        cur.executemany(
            "INSERT INTO stock_out (txn_date, item_id, block_name, qty, issued_to) VALUES (?, ?, ?, ?, ?)",
            sample_out,
        )

    conn.commit()
    conn.close()

# -------------------- QUERY HELPERS --------------------
def get_stock_summary():
    conn = get_conn()
    query = """
        SELECT
            m.item_id,
            m.item_name,
            m.category,
            m.unit,
            m.unit_cost,
            m.reorder_point,
            COALESCE(si.total_in, 0) AS total_in,
            COALESCE(so.total_out, 0) AS total_out,
            (COALESCE(si.total_in, 0) - COALESCE(so.total_out, 0)) AS stock_on_hand,
            ROUND((COALESCE(si.total_in, 0) - COALESCE(so.total_out, 0)) * m.unit_cost, 2) AS stock_value
        FROM items_master m
        LEFT JOIN (
            SELECT item_id, SUM(qty) AS total_in
            FROM stock_in
            GROUP BY item_id
        ) si ON m.item_id = si.item_id
        LEFT JOIN (
            SELECT item_id, SUM(qty) AS total_out
            FROM stock_out
            GROUP BY item_id
        ) so ON m.item_id = so.item_id
        ORDER BY m.category, m.item_name
    """
    df = pd.read_sql_query(query, conn)
    conn.close()
    df["status"] = df.apply(
        lambda r: "LOW STOCK" if r["stock_on_hand"] <= r["reorder_point"] else "OK",
        axis=1,
    )
    return df

def get_cost_by_block():
    conn = get_conn()
    query = """
        SELECT
            so.block_name,
            m.category,
            ROUND(SUM(so.qty * m.unit_cost), 2) AS total_cost
        FROM stock_out so
        JOIN items_master m ON so.item_id = m.item_id
        GROUP BY so.block_name, m.category
        ORDER BY so.block_name, total_cost DESC
    """
    df = pd.read_sql_query(query, conn)
    conn.close()
    return df

def get_recent_transactions():
    conn = get_conn()
    df_in = pd.read_sql_query(
        """
        SELECT txn_date AS Date, 'IN' AS Type, m.item_name AS Item,
               qty AS Qty, supplier AS Party_or_Block, total_cost AS Cost_USD
        FROM stock_in si
        JOIN items_master m ON si.item_id = m.item_id
        ORDER BY txn_date DESC, si.id DESC
        """,
        conn,
    )
    df_out = pd.read_sql_query(
        """
        SELECT txn_date AS Date, 'OUT' AS Type, m.item_name AS Item,
               qty AS Qty, block_name AS Party_or_Block, ROUND(qty * m.unit_cost, 2) AS Cost_USD
        FROM stock_out so
        JOIN items_master m ON so.item_id = m.item_id
        ORDER BY txn_date DESC, so.id DESC
        """,
        conn,
    )
    conn.close()
    return df_in, df_out

# -------------------- STREAMLIT UI --------------------
st.set_page_config(page_title="Farm Inventory Tracker", layout="wide")
init_db()

st.title("Farm Inventory & Cost Allocation Tracker")
st.caption("Built with Python, Streamlit & SQLite — sample data loaded for demonstration.")

summary_df = get_stock_summary()
tab_dash, tab_in, tab_out, tab_cost, tab_logs = st.tabs(
    ["Dashboard", "Log Stock In", "Log Stock Out", "Cost by Block", "Transaction Logs"]
)

# --- TAB 1: DASHBOARD ---
with tab_dash:
    total_value = summary_df["stock_value"].sum()
    low_stock_count = (summary_df["status"] == "LOW STOCK").sum()
    total_items = len(summary_df)

    c1, c2, c3 = st.columns(3)
    c1.metric("Total Inventory Value", f"${total_value:,.2f}")
    c2.metric("Active Items Tracked", total_items)
    c3.metric("Low-Stock Alerts", int(low_stock_count))

    if low_stock_count > 0:
        st.warning("Items at or below reorder point:")
        st.dataframe(
            summary_df[summary_df["status"] == "LOW STOCK"][
                ["item_id", "item_name", "stock_on_hand", "reorder_point", "unit"]
            ],
            use_container_width=True,
            hide_index=True,
        )

    st.subheader("Current Stock on Hand")
    st.dataframe(
        summary_df[
            [
                "item_id",
                "item_name",
                "category",
                "stock_on_hand",
                "unit",
                "unit_cost",
                "stock_value",
                "status",
            ]
        ],
        use_container_width=True,
        hide_index=True,
    )

# --- TAB 2: LOG STOCK IN ---
with tab_in:
    st.subheader("Record Delivery / Purchase (Stock In)")
    item_options = {
        f"{row['item_id']} — {row['item_name']}": row["item_id"]
        for _, row in summary_df.iterrows()
    }
    with st.form("stock_in_form", clear_on_submit=True):
        txn_date = st.date_input("Date", value=date.today())
        selected_label = st.selectbox("Item", list(item_options.keys()))
        supplier = st.text_input("Supplier Name", placeholder="e.g., ZFC Agro-Dealer")
        qty = st.number_input("Quantity Received", min_value=0.1, step=1.0)
        total_cost = st.number_input("Total Purchase Cost (USD)", min_value=0.0, step=10.0)
        submitted = st.form_submit_button("Save Stock In")

        if submitted:
            conn = get_conn()
            conn.execute(
                "INSERT INTO stock_in (txn_date, item_id, supplier, qty, total_cost) VALUES (?, ?, ?, ?, ?)",
                (str(txn_date), item_options[selected_label], supplier, qty, total_cost),
            )
            conn.commit()
            conn.close()
            st.success(f"Recorded {qty} units of {selected_label}.")
            st.rerun()

# --- TAB 3: LOG STOCK OUT ---
with tab_out:
    st.subheader("Issue Inputs to Field / Equipment (Stock Out)")
    with st.form("stock_out_form", clear_on_submit=True):
        out_date = st.date_input("Date Issued", value=date.today())
        out_label = st.selectbox("Item Issued", list(item_options.keys()))
        block_name = st.text_input("Crop Block / Enterprise", placeholder="e.g., Block A - Cabbage")
        issued_to = st.text_input("Issued To / Team", placeholder="e.g., Team 1")
        out_qty = st.number_input("Quantity Issued", min_value=0.1, step=1.0)
        out_submitted = st.form_submit_button("Save Stock Out")

        if out_submitted:
            if not block_name.strip():
                st.error("Please enter a Crop Block / Enterprise.")
            else:
                conn = get_conn()
                conn.execute(
                    "INSERT INTO stock_out (txn_date, item_id, block_name, qty, issued_to) VALUES (?, ?, ?, ?, ?)",
                    (str(out_date), item_options[out_label], block_name.strip(), out_qty, issued_to),
                )
                conn.commit()
                conn.close()
                st.success(f"Issued {out_qty} units of {out_label} to {block_name}.")
                st.rerun()

# --- TAB 4: COST BY BLOCK ---
with tab_cost:
    st.subheader("Input Cost Allocation by Block")
    cost_df = get_cost_by_block()
    if not cost_df.empty:
        block_totals = cost_df.groupby("block_name", as_index=False)["total_cost"].sum()
        st.bar_chart(block_totals.set_index("block_name")["total_cost"])
        st.dataframe(cost_df, use_container_width=True, hide_index=True)
    else:
        st.info("No stock issues recorded yet.")

# --- TAB 5: TRANSACTION LOGS ---
with tab_logs:
    df_in, df_out = get_recent_transactions()
    st.subheader("Stock In History")
    st.dataframe(df_in, use_container_width=True, hide_index=True)
    st.subheader("Stock Out History")
    st.dataframe(df_out, use_container_width=True, hide_index=True)