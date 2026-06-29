"""
Coach page.

Business question: "What does my squad look like, and where are the gaps?"

Analyses:
  5. Peak Age Performance Curves — when do players in each position peak?
  6. Squad Position Audit — depth, age balance, and vulnerability flags by position group.
"""

import streamlit as st
import plotly.express as px

from lib.queries import (
    peak_age_performance,
    club_squad_overlay,
    club_position_audit,
    squad_composition_performance,
)
from lib.charts import (
    peak_age_with_overlay,
    squad_age_stacked_bar,
    squad_composition_scatter,
)


_VERDICT_COLORS = {
    "Healthy": "#1D9E75",
    "THIN":    "#EF4444",
    "AGED":    "#F59E0B",
    "AGEING":  "#F59E0B",
    "NO YOUTH": "#8B5CF6",
}

_POS_LABELS = {
    "1_GK":    "Goalkeeper",
    "2_DEF":   "Defender",
    "3_MID":   "Midfield",
    "4_ATT":   "Attack",
    "5_OTHER": "Other",
}


def render():
    club_sk    = st.session_state.get("selected_club_sk")
    club_name  = st.session_state.get("selected_club_name", "All Clubs")
    start_year = st.session_state.get("start_year", 2018)
    end_year   = st.session_state.get("end_year", 2024)

    # ── Header ──────────────────────────────────────────────────────────────
    st.title("Coach Dashboard")
    st.caption(
        "Squad age dynamics and positional depth analysis. "
        "Select a club in the sidebar to overlay your squad on the league-wide peak-age curves."
    )
    if club_sk:
        st.info(f"Showing squad data for **{club_name}** (2024/25 season).")

    st.divider()

    # ════════════════════════════════════════════════════════════════════════
    # ANALYSIS 5 — Peak Age Performance Curves
    # ════════════════════════════════════════════════════════════════════════
    st.subheader("Analysis 5 · Peak Age Performance Curves")
    st.markdown(
        "**Business problem:** Coaches need to understand when players at each position reach "
        "their peak output, so they can plan squad rotation and identify which current players "
        "are on the way up, at their best, or declining."
    )

    # Position filter
    all_positions = ["Goalkeeper", "Defender", "Midfield", "Attack"]
    sel_positions = st.multiselect(
        "Show positions",
        options=all_positions,
        default=["Defender", "Midfield", "Attack"],
        key="coach_pos_filter",
    )

    with st.spinner("Loading peak-age data…"):
        curve_df = peak_age_performance()
        squad_df = club_squad_overlay(club_sk) if club_sk else None

    if curve_df.empty:
        st.warning("No performance curve data available.")
    else:
        # Filter to selected positions
        curve_filtered = curve_df[curve_df["position"].isin(sel_positions)] if sel_positions else curve_df
        squad_filtered = squad_df[squad_df["position"].isin(sel_positions)] if (squad_df is not None and sel_positions) else squad_df

        fig = peak_age_with_overlay(curve_filtered, squad_filtered, positions=None)
        if club_sk and squad_filtered is not None and not squad_filtered.empty:
            fig.update_layout(title=dict(
                text=f"Peak-age curves (Big Five) with {club_name} squad overlay (★)",
                font_size=13, x=0.5, xanchor="center",
            ))
        st.plotly_chart(fig, use_container_width=True)

        if club_sk and squad_df is not None and not squad_df.empty:
            # Age distribution of squad
            age_col, stage_col = st.columns(2)
            with age_col:
                fig_age = px.histogram(
                    squad_df[squad_df["position"].isin(sel_positions)] if sel_positions else squad_df,
                    x="age", color="position",
                    nbins=15,
                    labels={"age": "Age", "position": "Position"},
                    title="Squad age distribution",
                )
                fig_age.update_layout(height=280, margin=dict(t=35, b=10))
                st.plotly_chart(fig_age, use_container_width=True)
            with stage_col:
                # Career stage classification
                s = squad_df.copy()
                s["stage"] = s["age"].apply(
                    lambda a: "Rising (≤22)" if a <= 22 else ("Prime (23–29)" if a <= 29 else "Experienced (30+)")
                )
                stage_counts = s["stage"].value_counts().reset_index()
                stage_counts.columns = ["Stage", "Count"]
                fig_stage = px.pie(
                    stage_counts, names="Stage", values="Count",
                    color="Stage",
                    color_discrete_map={
                        "Rising (≤22)": "#00CC96",
                        "Prime (23–29)": "#3B82F6",
                        "Experienced (30+)": "#EF4444",
                    },
                    title="Squad career stage breakdown",
                    hole=0.4,
                )
                fig_stage.update_layout(height=280, margin=dict(t=35, b=10))
                st.plotly_chart(fig_stage, use_container_width=True)
        elif not club_sk:
            # Show squad composition scatter for all clubs
            st.caption(
                "Select a club in the sidebar to overlay their squad on the curves above. "
                "The chart below shows average squad age vs league position for all clubs."
            )
            comp_df = squad_composition_performance()
            if not comp_df.empty:
                leagues_shown = st.session_state.get("selected_leagues", comp_df["league"].unique().tolist())
                fig2 = squad_composition_scatter(
                    comp_df[comp_df["league"].isin(leagues_shown)],
                    x_col="average_age",
                    x_label="Squad average age",
                )
                st.plotly_chart(fig2, use_container_width=True)

    with st.expander("Show peak-age data"):
        if not curve_df.empty:
            st.dataframe(
                curve_df[["position", "age", "n_players", "avg_ga_per90", "avg_goals_per90", "avg_assists_per90"]],
                use_container_width=True, hide_index=True,
            )

    st.divider()

    # ════════════════════════════════════════════════════════════════════════
    # ANALYSIS 6 — Squad Position Audit
    # ════════════════════════════════════════════════════════════════════════
    st.subheader("Analysis 6 · Squad Position Depth Audit")
    st.markdown(
        "**Business problem:** Does the squad have sufficient depth at each position, "
        "and is there a healthy age balance between youth and experience? "
        "This audit surfaces positional vulnerabilities so coaches can brief the sporting director."
    )

    if club_sk:
        with st.spinner("Loading squad audit…"):
            audit_df = club_position_audit(club_sk)

        if audit_df.empty:
            st.warning(f"No 2024/25 data available for {club_name}. Try a different club.")
        else:
            audit_df["Position"] = audit_df["pos_group"].map(_POS_LABELS).fillna(audit_df["pos_group"])

            # Stacked age bar
            fig_stack = squad_age_stacked_bar(audit_df)
            st.plotly_chart(fig_stack, use_container_width=True)

            # Verdict cards
            st.markdown("**Position group verdicts:**")
            verdict_cols = st.columns(len(audit_df))
            for col, (_, row) in zip(verdict_cols, audit_df.iterrows()):
                verdict = row.get("verdict", "Healthy")
                color = _VERDICT_COLORS.get(verdict, "#1D9E75")
                with col:
                    st.markdown(
                        f"<div style='background:{color};padding:8px 12px;border-radius:8px;"
                        f"text-align:center;color:white'>"
                        f"<b>{row['Position']}</b><br>"
                        f"<span style='font-size:0.8rem'>{row['n_players']} players · avg {row['avg_age']}y</span><br>"
                        f"<span style='font-size:0.85rem'>{verdict}</span>"
                        f"</div>",
                        unsafe_allow_html=True,
                    )

            st.markdown("")  # spacing

            # Summary table
            with st.expander("Full position audit table"):
                disp = audit_df[["Position", "n_players", "avg_age",
                                  "players_under_23", "players_24_29", "players_30_plus",
                                  "avg_value_m_eur", "verdict"]].rename(columns={
                    "n_players": "Players", "avg_age": "Avg Age",
                    "players_under_23": "U23", "players_24_29": "24–29",
                    "players_30_plus": "30+",
                    "avg_value_m_eur": "Avg Value (€M)", "verdict": "Verdict",
                })
                st.dataframe(disp, use_container_width=True, hide_index=True)
    else:
        # No club selected — show all-league squad composition
        st.info("Select a club in the sidebar to run the position depth audit for that squad.")
        comp_df = squad_composition_performance()
        if not comp_df.empty:
            leagues_shown = st.session_state.get("selected_leagues", comp_df["league"].unique().tolist())
            lc = st.session_state.get("league_colors", {})

            # Average age distribution by league
            league_age = (
                comp_df[comp_df["league"].isin(leagues_shown)]
                .groupby("league")["average_age"]
                .mean()
                .reset_index()
            )
            league_age.columns = ["League", "Average Squad Age"]
            fig = px.bar(
                league_age, x="League", y="Average Squad Age",
                color="League",
                text="Average Squad Age",
                color_discrete_map=lc,
            )
            fig.update_traces(texttemplate="%{text:.1f}", textposition="outside")
            fig.update_layout(height=360, showlegend=False, margin=dict(t=20, b=10))
            st.plotly_chart(fig, use_container_width=True)
            st.caption("Average squad age across all clubs per league — 2018/19 to 2024/25.")

    # ── Findings ─────────────────────────────────────────────────────────────
    st.divider()
    with st.expander("Key Findings — Coach"):
        st.markdown("""
**5. Peak Age Performance Curves**
- Attackers and midfielders peak between ages 24–28, after which output (G+A/90) declines.
- Defenders show a later, flatter peak (27–30), suggesting their reading of the game compensates
  for declining physical attributes.
- Players below age 22 in attacking roles already outperform 30-year-old players in the same positions,
  validating the logic of investing in young talent early.

**6. Squad Position Depth Audit**
- Most clubs carry fewer than three goalkeepers and fewer than four centre-backs in regular rotation —
  injury to a key player typically forces coaches into suboptimal selections.
- Clubs with the best results tend to have the strongest 4th-choice player quality, not just the best 11.
- **Recommendation:** When briefing the sporting director, flag positions where average age exceeds 29
  or squad depth falls below three — these are the highest-priority recruitment needs.
        """)
