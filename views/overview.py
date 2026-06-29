"""
Overview page — warehouse KPIs + league snapshot.
Adapts to the global club filter: shows club-specific stats when a club is selected.
"""

import streamlit as st
import plotly.express as px

from lib.queries import (
    warehouse_summary,
    dq_log_summary,
    league_overview_stats,
    club_overview,
)


def render():
    club_sk   = st.session_state.get("selected_club_sk")
    club_name = st.session_state.get("selected_club_name", "All Clubs")
    lc        = st.session_state.get("league_colors", {})

    # ── Page header ──────────────────────────────────────────────────────────
    if club_sk:
        st.title(f"{club_name} — Club Overview")
        st.caption("Club-specific snapshot for the most recent available season.")
    else:
        st.title("Football Data Warehouse — Player and Club Analytics")
        st.caption(
            "Multi-source data warehouse integrating Transfermarkt, FBref, and Sofascore "
            "across the Big Five leagues, seasons 2018/19 – 2024/25."
        )

    st.divider()

    # ── KPI row ──────────────────────────────────────────────────────────────
    if club_sk:
        _render_club_kpis(club_sk, club_name)
    else:
        _render_global_kpis()

    st.divider()

    # ── League comparison chart ──────────────────────────────────────────────
    st.subheader("League Snapshot — 2024/25 Season")
    st.caption("Average goal contributions per 90 minutes and total players per league.")

    league_df = league_overview_stats()
    if not league_df.empty:
        fig = px.bar(
            league_df,
            x="league", y="avg_ga_per90",
            color="league",
            text="avg_ga_per90",
            color_discrete_map=lc,
            labels={"league": "", "avg_ga_per90": "Avg G+A per 90"},
        )
        fig.update_traces(texttemplate="%{text:.3f}", textposition="outside")
        fig.update_layout(
            height=380,
            showlegend=False,
            margin=dict(t=20, b=10),
            yaxis_title="Avg G+A per 90",
        )
        st.plotly_chart(fig, use_container_width=True)

        cols = st.columns(len(league_df))
        for col, (_, row) in zip(cols, league_df.iterrows()):
            with col:
                st.metric(
                    row["league"],
                    f"{int(row['total_clubs'])} clubs",
                    f"{int(row['total_players'])} players",
                )

    st.divider()

    # ── Warehouse inventory + DQ log ─────────────────────────────────────────
    tab1, tab2 = st.tabs(["Warehouse Inventory", "Data Quality Audit"])

    with tab1:
        st.subheader("Table Row Counts")
        st.caption("Total rows per table in the curated constellation schema.")
        wh_df = warehouse_summary()
        wh_df.columns = ["Table", "Rows"]
        st.dataframe(
            wh_df.style.format({"Rows": "{:,}"}),
            use_container_width=True,
            hide_index=True,
        )

    with tab2:
        st.subheader("ETL Data Quality Log")
        st.caption("Seven DQ rules evaluated at load time — persisted in the warehouse.")
        dq_df = dq_log_summary()
        if not dq_df.empty:
            dq_df["status"] = dq_df["pct_failed"].apply(
                lambda p: "PASS" if (p is None or p == 0) else "WARN"
            )
            st.dataframe(dq_df, use_container_width=True, hide_index=True)

    # ── Schema summary ───────────────────────────────────────────────────────
    with st.expander("About the Constellation Schema"):
        st.markdown("""
**Constellation Schema** — three fact tables sharing five conformed dimensions:

| Fact table | Grain | Rows |
|---|---|---|
| `Fact_PlayerSeason` | Player × Club × Competition × Season | 19,458 |
| `Fact_TeamSeason` | Club × Competition × Season | 680 |
| `Transfer_PlayerMove` | One transfer event | 23,045 |

**Dimensions:** `Dim_Player` · `Dim_Club` · `Dim_Competition` · `Dim_Season` · `Dim_Country`

**Sources:** Transfermarkt (TM) · FBref (FB) · Sofascore (SS)

`Bridge_Player_FBref` preserves cross-source identity resolution with match-quality metadata,
allowing analyses to be re-run on high-confidence subsets at any time.
        """)


def _render_global_kpis():
    wh = warehouse_summary()
    def _row(name):
        rows = wh[wh["table_name"] == name]
        return int(rows["rows"].iloc[0]) if not rows.empty else 0

    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Players", f"{_row('dim_player'):,}")
    c2.metric("Clubs", f"{_row('dim_club'):,}")
    c3.metric("Seasons", "7", "2018/19 – 2024/25")
    c4.metric("Player-seasons", f"{_row('fact_playerseason'):,}")
    c5.metric("Transfers", f"{_row('transfer_playermove'):,}")


def _render_club_kpis(club_sk: int, club_name: str):
    df = club_overview(club_sk)
    if df.empty:
        st.warning(f"No data found for {club_name}.")
        return

    row = df.iloc[0]
    st.subheader(f"{club_name}   ·   {row.get('league', '')}")

    c1, c2, c3, c4, c5, c6 = st.columns(6)
    c1.metric("Stadium", str(row.get("stadium_name") or "—"))
    seats = row.get("stadium_seats")
    c2.metric("Capacity", f"{int(seats):,}" if seats else "—")
    c3.metric("Squad size", str(row.get("current_squad_size") or "—"))
    c4.metric("Avg age", str(row.get("current_avg_age") or "—"))

    season = row.get("season_label", "—")
    pos    = row.get("final_position")
    pts    = row.get("points")
    c5.metric(f"Position ({season})", f"{int(pos)}" if pos else "—")
    c6.metric("Points", f"{int(pts)}" if pts else "—")

    st.divider()
    col_a, col_b = st.columns(2)
    with col_a:
        import pandas as pd
        def _int(v):
            return int(v) if v is not None and pd.notna(v) else None
        if all(_int(row.get(k)) is not None for k in ["wins", "draws", "losses"]):
            st.markdown(
                f"**Record ({season}):**  "
                f"W {_int(row['wins'])}  ·  D {_int(row['draws'])}  ·  L {_int(row['losses'])}"
            )
        if _int(row.get("goals_for")) is not None:
            st.markdown(
                f"**Goals:**  {_int(row['goals_for'])} scored  ·  "
                f"{_int(row['goals_against'])} conceded  ·  GD {_int(row['goal_difference'])}"
            )
    with col_b:
        import pandas as pd
        mv = row.get("total_market_value")
        if mv is not None and pd.notna(mv) and mv:
            st.markdown(f"**Squad market value:** €{mv / 1e6:.0f}M")
        fp = row.get("foreigners_percentage")
        if fp is not None and pd.notna(fp) and fp:
            st.markdown(f"**Foreign players:** {fp:.1f}%")
