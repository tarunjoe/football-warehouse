"""
Sporting Director page.

Business question: "Who should we sign, and are we getting value for money?"

Analyses:
  1. Value vs Performance scatter — identify undervalued players
  2. Foreign vs Domestic ROI — which recruitment strategy delivers better output?
"""

import streamlit as st
import plotly.express as px
import plotly.graph_objects as go
import numpy as np

from lib.queries import (
    value_vs_performance,
    foreign_domestic_per90,
    foreign_proportion_by_season,
    club_foreign_domestic,
)
from lib.charts import (
    value_vs_performance_scatter,
    grouped_bar_foreign_domestic,
    foreign_proportion_line,
    donut_chart,
)


_POSITION_COLORS = {
    "Attack":    "#EF4444",
    "Midfield":  "#3B82F6",
    "Defender":  "#1D9E75",
}


def render():
    club_sk    = st.session_state.get("selected_club_sk")
    club_name  = st.session_state.get("selected_club_name", "All Clubs")
    start_year = st.session_state.get("start_year", 2018)
    end_year   = st.session_state.get("end_year", 2024)

    # ── Header ──────────────────────────────────────────────────────────────
    st.title("Sporting Director Dashboard")
    st.caption(
        "Identifying recruitment opportunities and evaluating the ROI of transfer strategy. "
        "Select a club in the sidebar to see club-specific insights."
    )
    if club_sk:
        st.info(f"Showing data for **{club_name}** · Use the sidebar to change the club.")

    st.divider()

    # ════════════════════════════════════════════════════════════════════════
    # ANALYSIS 1 — Value vs Performance
    # ════════════════════════════════════════════════════════════════════════
    st.subheader("Analysis 1 · Player Value vs On-Pitch Output")
    st.markdown(
        "**Business problem:** Are players priced fairly relative to what they produce? "
        "Players above the trend line deliver more goal contributions per 90 than their market "
        "value suggests — these are the targets to prioritise."
    )

    # Position filter
    pos_filter = st.selectbox(
        "Filter by position",
        ["All", "Attack", "Midfield", "Defender"],
        key="sd_pos_filter",
    )

    with st.spinner("Loading value vs performance data…"):
        vp_df = value_vs_performance(start_year, end_year)

    if vp_df.empty:
        st.warning("No data available for selected season range.")
    else:
        # Highlight club's players if selected
        if club_sk:
            vp_df["highlight"] = vp_df["club"].apply(
                lambda c: "Your club" if c == club_name else "Other clubs"
            )
            scatter_df = vp_df.copy()
        else:
            scatter_df = vp_df.copy()

        fig = value_vs_performance_scatter(scatter_df, position_filter=pos_filter)

        # Overlay club's players in a distinct colour when club selected
        if club_sk:
            club_pts = scatter_df[scatter_df["club"] == club_name]
            if pos_filter != "All":
                club_pts = club_pts[club_pts["position"] == pos_filter]
            if not club_pts.empty:
                fig.add_trace(go.Scatter(
                    x=club_pts["value_m_eur"],
                    y=club_pts["avg_ga_per90"],
                    mode="markers+text",
                    marker=dict(size=12, color="#F59E0B", symbol="star",
                                line=dict(color="white", width=1.5)),
                    text=club_pts["name"],
                    textposition="top center",
                    textfont=dict(size=9),
                    name=club_name,
                    hovertemplate="<b>%{text}</b><br>Value: €%{x}M<br>G+A/90: %{y:.3f}<extra></extra>",
                ))
        st.plotly_chart(fig, use_container_width=True)

        # KPI row
        valid = vp_df[vp_df["value_m_eur"] > 0]
        if pos_filter != "All":
            valid = valid[valid["position"] == pos_filter]
        col1, col2, col3, col4 = st.columns(4)
        col1.metric("Players analysed", f"{len(valid):,}")
        col2.metric("Avg market value", f"€{valid['value_m_eur'].mean():.1f}M")
        col3.metric("Avg G+A/90", f"{valid['avg_ga_per90'].mean():.3f}")
        if club_sk:
            club_vp = valid[valid["club"] == club_name]
            col4.metric(f"{club_name} players", len(club_vp))
        else:
            col4.metric("Leagues covered", valid["league"].nunique())

        # Bargain-index table when club selected
        if club_sk:
            club_vp = valid[valid["club"] == club_name].copy()
            if not club_vp.empty:
                club_vp["bargain_index"] = (
                    club_vp["avg_ga_per90"] / club_vp["value_m_eur"].replace(0, float("nan"))
                ).round(4)
                club_vp_sorted = club_vp.sort_values("bargain_index", ascending=False)
                with st.expander(f"Squad bargain index — {club_name}"):
                    st.caption(
                        "Bargain index = G+A per 90 ÷ market value (EUR M). "
                        "Higher = more output per euro of valuation."
                    )
                    st.dataframe(
                        club_vp_sorted[["name", "position", "age", "value_m_eur",
                                        "avg_ga_per90", "bargain_index"]].rename(columns={
                            "name": "Player", "position": "Position", "age": "Age",
                            "value_m_eur": "Value (€M)", "avg_ga_per90": "G+A/90",
                            "bargain_index": "Bargain Index",
                        }),
                        use_container_width=True,
                        hide_index=True,
                    )

        with st.expander("Show raw data"):
            st.dataframe(
                vp_df[["name", "position", "club", "league", "age", "value_m_eur",
                         "avg_ga_per90", "avg_goals_per90", "avg_assists_per90"]],
                use_container_width=True, hide_index=True,
            )

    st.divider()

    # ════════════════════════════════════════════════════════════════════════
    # ANALYSIS 2 — Foreign vs Domestic ROI
    # ════════════════════════════════════════════════════════════════════════
    st.subheader("Analysis 2 · Foreign vs Domestic Recruitment ROI")
    st.markdown(
        "**Business problem:** Should we invest in international recruitment or prioritise "
        "domestic talent? This analysis compares on-pitch output (G+A/90) and proportion "
        "trends for foreign and domestic players across all five leagues."
    )

    tab_perf, tab_trend = st.tabs(["Performance Comparison", "Proportion Trend"])

    with tab_perf:
        if club_sk:
            # Club-specific donut + bar
            col_left, col_right = st.columns([1, 2])
            with col_left:
                fd_df = club_foreign_domestic(club_sk, start_year, end_year)
                if not fd_df.empty:
                    labels = fd_df["is_foreign"].map({True: "Foreign", False: "Domestic"})
                    fig_donut = donut_chart(
                        labels=labels.tolist(),
                        values=fd_df["n_players"].tolist(),
                        title=f"{club_name} player split",
                        colors=["#636EFA", "#EF553B"],
                    )
                    st.plotly_chart(fig_donut, use_container_width=True)
            with col_right:
                if not fd_df.empty:
                    fd_df["Player type"] = fd_df["is_foreign"].map({True: "Foreign", False: "Domestic"})
                    fig_bar = px.bar(
                        fd_df, x="Player type", y="avg_ga_per90",
                        color="Player type",
                        text="avg_ga_per90",
                        color_discrete_map={"Foreign": "#636EFA", "Domestic": "#EF553B"},
                        labels={"avg_ga_per90": "Avg G+A per 90", "Player type": ""},
                        title=f"Avg G+A/90 — {club_name} ({start_year}–{end_year})",
                    )
                    fig_bar.update_traces(texttemplate="%{text:.3f}", textposition="outside")
                    fig_bar.update_layout(height=320, showlegend=False, margin=dict(t=40, b=10))
                    st.plotly_chart(fig_bar, use_container_width=True)

                    # Mini metrics
                    for _, r in fd_df.iterrows():
                        label = "Foreign" if r["is_foreign"] else "Domestic"
                        st.metric(
                            f"{label} players",
                            f"{int(r['n_players'])}",
                            f"Avg G+A/90: {r['avg_ga_per90']:.3f}",
                        )
        else:
            with st.spinner("Loading per-90 comparison…"):
                fd_df = foreign_domestic_per90(start_year, end_year)
            if not fd_df.empty:
                fd_agg = (
                    fd_df.groupby(["league", "is_foreign"])
                    .agg(avg_ga_per90=("avg_ga_per90", "mean"),
                         n_players=("n_players", "sum"))
                    .reset_index()
                )
                metric_tab1, metric_tab2, metric_tab3 = st.tabs(["G+A / 90", "Goals / 90", "Assists / 90"])
                for tab, col in zip([metric_tab1, metric_tab2, metric_tab3],
                                    ["avg_ga_per90", "avg_goals_per90", "avg_assists_per90"]):
                    with tab:
                        agg = fd_df.groupby(["league", "is_foreign"])[col].mean().reset_index()
                        fig = grouped_bar_foreign_domestic(agg, col, col.replace("avg_", "").replace("_", " ").title())
                        st.plotly_chart(fig, use_container_width=True)

    with tab_trend:
        with st.spinner("Loading proportion trend…"):
            prop_df = foreign_proportion_by_season()
        if not prop_df.empty:
            leagues = st.session_state.get("selected_leagues", prop_df["league"].unique().tolist())
            fig = foreign_proportion_line(prop_df[prop_df["league"].isin(leagues)])
            st.plotly_chart(fig, use_container_width=True)
            st.caption(
                "All five leagues have maintained or slightly increased their foreign-player share "
                "over the period, with the Premier League and Bundesliga leading at ~60%."
            )

    # ── Findings ─────────────────────────────────────────────────────────────
    st.divider()
    with st.expander("Key Findings — Sporting Director"):
        st.markdown("""
**1. Value vs Performance**
- A log-linear relationship exists between market value and G+A/90, but variance is high —
  meaning bargains are findable at every price tier.
- Mid-valuation players (€15–€50M) show the widest spread: some dramatically outperform
  their price tag, offering the best risk-adjusted value for sporting directors.

**2. Foreign vs Domestic ROI**
- Across all five leagues, foreign players marginally outperform domestic players on G+A/90,
  likely reflecting a selection effect — clubs import foreign talent specifically because it
  is above average.
- The foreign-player premium varies by league: the Premier League pays significantly more
  for foreign recruits than for domestic ones, while Ligue 1 shows near parity.
- **Recommendation:** Focus scouting on foreign players in the €10–€40M range with proven
  per-90 output — this segment shows the best bargain density relative to domestic alternatives.
        """)
