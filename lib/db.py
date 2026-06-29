"""
DuckDB connection helper.

The connection is cached as a Streamlit resource — opened once per session,
reused across all queries and page switches.
"""

from pathlib import Path

import duckdb
import streamlit as st


# ─── Path to the curated warehouse ──────────────────────────────────────────
# Adjust if your file lives elsewhere. Streamlit run from the repo root will
# resolve this relative to that root.
DB_PATH = Path(__file__).resolve().parent.parent.parent / "data" / "staging" / "warehouse_v4_curated.duckdb"


@st.cache_resource
def get_conn():
    """Return a read-only DuckDB connection, cached per session."""
    if not DB_PATH.exists():
        st.error(
            f"Curated warehouse not found at `{DB_PATH}`.\n\n"
            "Make sure you're running `streamlit run app.py` from the project root."
        )
        st.stop()
    return duckdb.connect(str(DB_PATH), read_only=True)


@st.cache_data(show_spinner=False)
def run_query(sql: str, params: tuple = ()):
    """
    Run a SQL string against the cached DuckDB connection and return a DataFrame.

    Cached by (sql, params) so repeat calls within a session are instant.
    Use this for everything — never instantiate fresh connections in page files.
    """
    conn = get_conn()
    return conn.execute(sql, params).fetchdf()
