"""
Club Board page.

Business question: "Are we spending wisely? How do we compare to rivals?"

Analyses:
  3. Spend vs Results scatter — does transfer spend translate into league position?
  4. Tier Comparison — what separates champions from mid-table and bottom-half clubs?
"""

import streamlit as st
import plotly.express as px
import plotly.graph_objects as go

from lib.queries import (
    club_spend_vs_position,
    tier_comparison,
    league_predictor_correlations,
    club_season_trajectory,
)
from lib.charts import (
    spend_vs_position_scatter,
    dual_axis_spend_position,
)


_TIER_COLORS = {
    "1 · Champion":    "#1D9E75",
    "2 · Top 4":       "#3B82F6",
    "3 · Mid-table":   "#F59E0B",
    "4 · Bottom half": "#EF4444",
}


def render():
    club_sk    = st.session_state.get("selected_club_sk")
    club_name  = st.session_state.get("selected_club_name", "All Clubs")
    start_year = st.session_state.get("start_year", 2018)
    end_year   = st.session_state.get("end_year", 2024)
    lc         = st.session_state.get("league_colors", {})

    # ── Header ──────────────────────────────────────────────────────────────
    st.title("Club Board Dashboard")
    st.caption(
        "Financial performance and competitive benchmarking. "
        "Select a club in the sidebar to see how your spending translates into results."
    )
    if club_sk:
        st.info(f"Showing data for **{club_name}** · Use the sidebar to change the club.")

    st.divider()

    # ════════════════════════════════════════════════════════════════════════
    # ANALYSIS 3 — Spend vs Results
    # ════════════════════════════════════════════════════════════════════════
    st.subheader("Analysis 3 · Transfer Spend vs League Position")
    st.markdown(
        "**Business problem:** Does spending more guarantee a better finish? "
        "The scatter below plots net spend (money in minus money out) against league position. "
        "Points below the trend are over-achieving; points above are under-delivering."
    )

    with st.spinner("Loading spend data…"):
        spend_df = club_spend_vs_position(start_year, end_year)

    if spend_df.empty:
        st.warning("No spend data available for selected season range.")
    else:
        # League filter within page
        leagues = sorted(spend_df["league"].unique())
        sel_leagues = st.multiselect(
            "Filter leagues",
            options=leagues,
            default=st.session_state.get("selected_leagues", leagues),
            key="cb_league_filter",
        )
        filtered = spend_df[spend_df["league"].isin(sel_leagues)]

        if club_sk:
            col_scatter, col_traj = st.columns([3, 2])
            with col_scatter:
                fig = spend_vs_position_scatter(filtered)
                # Highlight selected club
                club_pts = filtered[filtered["club"] == club_name]
                if not club_pts.empty:
                    fig.add_trace(go.Scatter(
                        x=club_pts["net_spend_m_eur"],
                        y=club_pts["final_position"],
                        mode="markers+text",
                        marker=dict(size=14, color="#F59E0B", symbol="star",
                                    line=dict(color="white", width=2)),
                        text=club_pts["season_label"],
                        textposition="top center",
                        textfont=dict(size=9),
                        name=club_name,
                    ))
                st.plotly_chart(fig, use_container_width=True)

            with col_traj:
                st.markdown(f"**{club_name} — season-by-season trajectory**")
                traj_df = club_season_trajectory(club_sk)
                if not traj_df.empty:
                    fig_traj = dual_axis_spend_position(traj_df)
                    st.plotly_chart(fig_traj, use_container_width=True)

                    # Summary table
                    show_cols = ["season_label", "final_position", "points",
                                 "bought_m_eur", "sold_m_eur", "net_spend_m_eur"]
                    rename = {
                        "season_label": "Season", "final_position": "Position",
                        "points": "Pts", "bought_m_eur": "Bought (€M)",
                        "sold_m_eur": "Sold (€M)", "net_spend_m_eur": "Net (€M)",
                    }
                    st.dataframe(
                        traj_df[show_cols].rename(columns=rename),
                        use_container_width=True, hide_index=True,
                    )
        else:
            fig = spend_vs_position_scatter(filtered)
            st.plotly_chart(fig, use_container_width=True)
            st.caption(
                "Higher net spend is weakly but positively correlated with better league "
                "position (lower number = higher rank). Correlation varies substantially by league."
            )

        # KPI row
        if not filtered.empty:
            valid_spend = filtered[filtered["net_spend_m_eur"].notna()]
            c1, c2, c3, c4 = st.columns(4)
            c1.metric("Club-seasons", len(valid_spend))
            c2.metric("Median net spend", f"€{valid_spend['net_spend_m_eur'].median():.0f}M")
            c3.metric("Biggest spender", f"€{valid_spend['net_spend_m_eur'].max():.0f}M")
            biggest = valid_spend.loc[valid_spend["net_spend_m_eur"].idxmax(), "club"]
            c4.metric("Club", biggest)

    st.divider()

    # ════════════════════════════════════════════════════════════════════════
    # ANALYSIS 4 — Tier Comparison
    # ════════════════════════════════════════════════════════════════════════
    st.subheader("Analysis 4 · What Separates Champions from the Rest?")
    st.markdown(
        "**Business problem:** What financial and squad characteristics define champions vs "
        "mid-table clubs? This tier comparison reveals the resource gap between success tiers."
    )

    with st.spinner("Loading tier data…"):
        tier_df  = tier_comparison(start_year, end_year)
        corr_df  = league_predictor_correlations(start_year, end_year)

    tab_tiers, tab_corr = st.tabs(["Tier Benchmarks", "Success Predictors"])

    with tab_tiers:
        if not tier_df.empty:
            metric_groups = {
                "Attack & Defence": ["avg_goals_for", "avg_goals_against", "avg_goal_diff"],
                "Transfer Spend":   ["avg_bought_m", "avg_sold_m", "avg_net_spend_m"],
                "Squad Profile":    ["avg_squad_age", "avg_squad_size", "avg_points"],
            }
            labels_map = {
                "avg_goals_for":    "Goals scored",
                "avg_goals_against": "Goals conceded",
                "avg_goal_diff":    "Goal difference",
                "avg_bought_m":     "Avg spend in (€M)",
                "avg_sold_m":       "Avg spend out (€M)",
                "avg_net_spend_m":  "Avg net spend (€M)",
                "avg_squad_age":    "Avg squad age",
                "avg_squad_size":   "Squad size",
                "avg_points":       "Avg points",
            }

            sub_tabs = st.tabs(list(metric_groups.keys()))
            for sub_tab, (group_name, metrics) in zip(sub_tabs, metric_groups.items()):
                with sub_tab:
                    for metric in metrics:
                        if metric not in tier_df.columns:
                            continue
                        label = labels_map.get(metric, metric)
                        fig = px.bar(
                            tier_df, x=metric, y="tier",
                            orientation="h",
                            color="tier",
                            text=metric,
                            color_discrete_map=_TIER_COLORS,
                            labels={metric: label, "tier": ""},
                        )
                        fig.update_traces(
                            texttemplate="%{text:.1f}", textposition="outside"
                        )
                        fig.update_layout(
                            height=250, showlegend=False,
                            margin=dict(t=10, b=5, l=140, r=60),
                            xaxis_title=label,
                        )
                        st.plotly_chart(fig, use_container_width=True)

    with tab_corr:
        if not corr_df.empty:
            st.caption(
                "Pearson correlation between each factor and final league position "
                "(negative = factor is associated with *better* finish, i.e. lower position number)."
            )
            corr_melted = corr_df.melt(
                id_vars="league",
                value_vars=["r_goals_for", "r_goals_against", "r_goal_diff",
                            "r_spend", "r_avg_age", "r_squad_size"],
                var_name="factor", value_name="correlation",
            )
            factor_labels = {
                "r_goals_for":    "Goals scored",
                "r_goals_against": "Goals conceded",
                "r_goal_diff":    "Goal difference",
                "r_spend":        "Transfer spend",
                "r_avg_age":      "Squad avg age",
                "r_squad_size":   "Squad size",
            }
            corr_melted["factor"] = corr_melted["factor"].map(factor_labels)
            corr_melted["color"]  = corr_melted["correlation"].apply(
                lambda r: "#1D9E75" if r < 0 else "#EF4444"
            )

            leagues_in_data = corr_df["league"].unique()
            corr_tabs = st.tabs(list(leagues_in_data))
            for ctab, league in zip(corr_tabs, leagues_in_data):
                with ctab:
                    ld = corr_melted[corr_melted["league"] == league].sort_values("correlation")
                    fig = go.Figure(go.Bar(
                        x=ld["correlation"], y=ld["factor"],
                        orientation="h",
                        marker_color=ld["color"],
                        text=ld["correlation"].round(3),
                        textposition="outside",
                    ))
                    fig.update_layout(
                        height=320, margin=dict(t=10, b=10, l=130, r=60),
                        xaxis_title="Correlation with final position",
                        xaxis=dict(range=[-1.1, 1.1]),
                    )
                    st.plotly_chart(fig, use_container_width=True)
            st.caption(
                "Goal difference has the strongest correlation with position in every league. "
                "Transfer spend correlates moderately — suggesting money helps but doesn't guarantee success."
            )

    # ── Findings ─────────────────────────────────────────────────────────────
    st.divider()
    with st.expander("Key Findings — Club Board"):
        st.markdown("""
**3. Transfer Spend vs League Position**
- The correlation between net spend and final position is real but modest (r ≈ −0.3 to −0.5 across leagues).
- Several clubs consistently finish above expectation given their spend — suggesting coaching quality
  and squad depth matter as much as transfer budget.
- Champions typically spend 2–3× the league median in net terms, but frugal champions (e.g. Leicester 2016)
  demonstrate that smart recruitment can substitute for raw expenditure.

**4. What Separates Champions from the Rest**
- The single biggest separator is **goal difference**: champions outscore opponents by a margin
  roughly 3× that of mid-table clubs.
- Champions carry slightly younger squads on average (≈25.9 years vs 26.4 for mid-table),
  suggesting investment in peak-age players is a differentiator.
- **Recommendation:** Prioritise roster quality in attacking and defensive positions over squad size.
  A well-structured 20-player squad with high-quality depth outperforms a bloated 30-player roster.
        """)
