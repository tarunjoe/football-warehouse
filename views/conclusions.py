"""
Conclusions page.

Synthesises findings from all 8 analyses into stakeholder-specific recommendations.
Adapts when a club is selected in the sidebar.
"""

import streamlit as st
import plotly.express as px

from lib.queries import (
    league_overview_stats,
    club_overview,
    club_season_trajectory,
)


_STAKEHOLDERS = [
    {
        "icon": "🔍",
        "title": "Sporting Director",
        "subtitle": "Recruitment strategy & player acquisition",
        "findings": [
            "**Value vs Performance:** A log-linear relationship links market value to goal contributions "
            "(G+A/90), but dispersion is high — bargains exist at every price tier. Players in the "
            "€15–€50M range show the widest value spread, making this the most fertile scouting band.",
            "**Foreign vs Domestic ROI:** Foreign players marginally outperform domestic players on "
            "G+A/90 across all five leagues, likely due to selection effects. The foreign-player premium "
            "is largest in the Premier League and smallest in Ligue 1.",
        ],
        "recommendations": [
            "Prioritise scouting of foreign players in the €10–€40M range with proven per-90 output.",
            "Use the bargain index (G+A/90 ÷ market value) to rank targets before negotiation.",
            "Avoid over-paying for domestic talent in leagues where foreign equivalents deliver more "
            "output at comparable cost.",
        ],
        "color": "#1D9E75",
    },
    {
        "icon": "💼",
        "title": "Club Board",
        "subtitle": "Financial oversight & competitive benchmarking",
        "findings": [
            "**Transfer Spend vs Position:** Net spend correlates moderately with final position "
            "(r ≈ −0.3 to −0.5), but the relationship is far from deterministic. Several clubs "
            "consistently finish above expectation, demonstrating that coaching quality and squad "
            "cohesion matter as much as transfer budget.",
            "**Tier Comparison:** Champions outscore opponents by a goal difference roughly 3× that "
            "of mid-table clubs, carry slightly younger squads (≈25.9 vs 26.4 years avg), and "
            "invest about 2× the league median in net transfer spend.",
        ],
        "recommendations": [
            "Set transfer budgets relative to a target tier, not as a fixed absolute.",
            "Track goal difference as the primary KPI for evaluating squad investment ROI.",
            "Challenge spending proposals for players over 30 who fall outside a clear starting XI plan.",
        ],
        "color": "#3B82F6",
    },
    {
        "icon": "📋",
        "title": "Coach",
        "subtitle": "Squad planning & positional depth",
        "findings": [
            "**Peak Age Curves:** Attackers and midfielders peak between 24–28 years; defenders "
            "peak later (27–30) and decline more gradually. Players under 22 in attacking roles "
            "already match or exceed 30-year-old players in output, validating investment in youth.",
            "**Squad Depth Audit:** Most clubs carry fewer than three depth options at goalkeeper "
            "and centre-back. Clubs with strong 4th-choice quality outperform those that rely on "
            "squad depth at only 11 positions.",
        ],
        "recommendations": [
            "Flag positions where average squad age exceeds 29 or depth falls below 3 — these "
            "are the highest-priority recruitment needs to bring to the sporting director.",
            "Plan squad rotation around peak-age windows: avoid relying on 30+ players for "
            "60+ appearances per season.",
            "Invest in one U22 player per position group as cover — the data shows they "
            "already produce comparable output at a fraction of the cost.",
        ],
        "color": "#F59E0B",
    },
    {
        "icon": "🤝",
        "title": "Agent",
        "subtitle": "Client valuation & transfer timing",
        "findings": [
            "**Market Value by Age:** Attacker values peak at 23–26, midfielders at 25–28, "
            "and defenders at 26–30. The transfer fee data confirms that clubs pay the highest "
            "fees for 22–26 year-olds across all outfield positions.",
            "**Fee Inflation:** Average transfer fees grew ~40% between 2018 and 2023. "
            "The Premier League accounts for ~30% of all Big Five spending. "
            "Post-COVID demand rebounded sharply in 2021–22.",
            "**Percentile Benchmarking:** Players in the 80th+ percentile on G+A/90 command "
            "premium fees regardless of absolute tallies — percentile rank is the strongest "
            "negotiation tool available to agents.",
            "**Club Buying Patterns:** Premier League clubs sign older players (avg 25.8y) "
            "than Bundesliga clubs (avg 24.1y). Matching client age/price to a club's historical "
            "buying profile increases the likelihood of a successful deal.",
        ],
        "recommendations": [
            "For attacking clients, negotiate transfers at 21–23 if selling; target clubs at 19–21 if buying.",
            "Use the percentile radar to build a visual case for your client — show clubs exactly "
            "where the player ranks vs position peers on per-90 metrics.",
            "Match your client's age and price profile to clubs whose buying patterns align — "
            "don't pitch a €5M 22-year-old to a club that historically buys €30M 27-year-olds.",
            "Monitor Premier League and La Liga windows — these markets set the price ceiling.",
        ],
        "color": "#9333EA",
    },
]


def render():
    club_sk    = st.session_state.get("selected_club_sk")
    club_name  = st.session_state.get("selected_club_name", "All Clubs")
    lc         = st.session_state.get("league_colors", {})

    # ── Header ──────────────────────────────────────────────────────────────
    st.title("Conclusions & Recommendations")
    st.caption(
        "Synthesis of 11 analyses across 4 stakeholder perspectives. "
        "All findings are derived from the Smart Signings constellation schema."
    )

    # ── Club summary banner ──────────────────────────────────────────────────
    if club_sk:
        _render_club_summary(club_sk, club_name, lc)
        st.divider()

    # ── League-wide snapshot ─────────────────────────────────────────────────
    st.subheader("Overall Warehouse Context")
    league_df = league_overview_stats()
    if not league_df.empty:
        col_a, col_b = st.columns([2, 1])
        with col_a:
            fig = px.bar(
                league_df, x="league", y="avg_ga_per90",
                color="league", text="avg_ga_per90",
                color_discrete_map=lc,
                labels={"league": "", "avg_ga_per90": "Avg G+A per 90 (2024/25)"},
            )
            fig.update_traces(texttemplate="%{text:.3f}", textposition="outside")
            fig.update_layout(height=300, showlegend=False, margin=dict(t=15, b=10))
            st.plotly_chart(fig, use_container_width=True)
        with col_b:
            st.markdown("**Warehouse scope:**")
            for _, row in league_df.iterrows():
                st.markdown(
                    f"- **{row['league']}:** {int(row['total_clubs'])} clubs · "
                    f"{int(row['total_players'])} players"
                )
            st.markdown("")
            st.markdown(
                "7 seasons · 3 data sources · 19,458 player-seasons · 23,045 transfers"
            )

    st.divider()

    # ── Stakeholder sections ─────────────────────────────────────────────────
    st.subheader("Findings & Recommendations by Stakeholder")

    for s in _STAKEHOLDERS:
        with st.expander(f"{s['title']} — {s['subtitle']}", expanded=False):
            col_left, col_right = st.columns([1, 1])

            with col_left:
                st.markdown(
                    f"<div style='border-left:4px solid {s['color']};padding-left:12px'>"
                    f"<b>Key Findings</b></div>",
                    unsafe_allow_html=True,
                )
                for finding in s["findings"]:
                    st.markdown(f"- {finding}")

            with col_right:
                st.markdown(
                    f"<div style='border-left:4px solid {s['color']};padding-left:12px'>"
                    f"<b>Recommendations</b></div>",
                    unsafe_allow_html=True,
                )
                for rec in s["recommendations"]:
                    st.markdown(f"- {rec}")

    st.divider()

    # ── Integrated insight ───────────────────────────────────────────────────
    st.subheader("Cross-Stakeholder Insight")
    st.markdown("""
The warehouse reveals a consistent theme across all four perspectives: **measured, data-driven
decision-making outperforms raw financial power**.

| Business question | Key finding | Decision implication |
|---|---|---|
| Who to sign? | G+A/90 ÷ market value identifies under-priced talent | Prioritise metric-led scouting over reputation |
| Does money buy success? | Correlation is real (r ≈ −0.4) but not deterministic | Optimise spend allocation, not total spend |
| When do players peak? | Position-specific windows (23–30) are measurable | Align squad age profile with next 3-year horizon |
| When to negotiate? | Fee inflation is persistent; PL sets the price ceiling | Use league benchmarks, not single-club comparables |

The constellation schema enables **these cross-domain queries** — something impossible with
the source datasets in their original, siloed form.
    """)

    st.divider()

    # ── Limitations & future work ────────────────────────────────────────────
    with st.expander("Limitations & Future Work"):
        st.markdown("""
**Data limitations:**
- FBref advanced metrics are only available for players successfully matched via the identity bridge
  (~75% of players). Unmatched players are missing per-90 stats.
- Market values are point-in-time snapshots from Transfermarkt and may not reflect mid-season fluctuations.
- Sofascore standings cover only the final table, not intermediate points during the season.

**Methodological notes:**
- The `is_foreign` flag is derived from comparing player citizenship to competition country —
  this may misclassify dual nationals or naturalised players.
- Transfer fee data has a significant volume of NULLs (loan moves, free transfers),
  which are excluded from fee-based analyses.

**Future extensions:**
- Add defensive metrics (tackles, interceptions, pressures) from FBref to extend the analysis
  beyond goal contributions.
- Incorporate Opta or StatsBomb event data for tactical position analysis.
- Extend the constellation with Dim_Date granularity to enable within-season performance trends.
- Build a live dashboard with quarterly data refreshes via scheduled ETL.
        """)


def _render_club_summary(club_sk: int, club_name: str, lc: dict):
    """Club-specific summary block at the top of conclusions."""
    info = club_overview(club_sk)
    traj = club_season_trajectory(club_sk)

    st.subheader(f"Club Summary — {club_name}")

    if not info.empty:
        row = info.iloc[0]
        c1, c2, c3, c4 = st.columns(4)
        import pandas as pd
        def _safe_int(v):
            return int(v) if v is not None and pd.notna(v) else None
        c1.metric("League", str(row.get("league") or "—"))
        pos_val = _safe_int(row.get("final_position"))
        c2.metric("Latest finish", f"{pos_val}" if pos_val is not None else "—",
                  f"{row.get('season_label', '')}")
        pts_val = _safe_int(row.get("points"))
        c3.metric("Points", f"{pts_val}" if pts_val is not None else "—")
        mv = row.get("total_market_value")
        mv_ok = mv is not None and pd.notna(mv) and mv
        c4.metric("Squad value", f"€{mv/1e6:.0f}M" if mv_ok else "—")

    if not traj.empty:
        fig = px.line(
            traj, x="season_label", y="points",
            markers=True,
            labels={"season_label": "Season", "points": "Points"},
            title=f"{club_name} — points trajectory",
        )
        fig.update_layout(height=220, margin=dict(t=30, b=10))
        st.plotly_chart(fig, use_container_width=True)
