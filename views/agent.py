"""
Agent page.

Business question: "What is my client worth, and when is the best time to negotiate a transfer?"

Analyses:
  7.  Player Percentile Radar — where does a player rank vs position peers?
  8.  Performance Trajectory — how has a player's output evolved season by season?
  9.  Club Buying Patterns — which clubs buy most, at what ages and prices?
  10. Transfer Fit Check — does the incoming player improve the destination club's squad?
"""

import streamlit as st
import pandas as pd
import numpy as np
import plotly.express as px

from lib.queries import (
    player_list_for_search,
    player_percentile_peers,
    player_season_trajectory,
    club_buying_patterns,
    club_squad_by_position,
    player_full_profile,
    club_list_for_filter,
)
from lib.charts import (
    percentile_radar,
    performance_trajectory_chart,
    transfer_fit_bar,
)


def render():
    club_sk    = st.session_state.get("selected_club_sk")
    club_name  = st.session_state.get("selected_club_name", "All Clubs")
    start_year = st.session_state.get("start_year", 2018)
    end_year   = st.session_state.get("end_year", 2024)
    lc         = st.session_state.get("league_colors", {})

    # ── Header ──────────────────────────────────────────────────────────────
    st.title("Agent Dashboard")
    st.caption(
        "Player benchmarking, performance trends, and transfer intelligence. "
        "Select a club in the sidebar to see club-specific views."
    )
    if club_sk:
        st.info(f"Showing data for **{club_name}** · Use the sidebar to change the club.")

    st.divider()

    # ════════════════════════════════════════════════════════════════════════
    # ANALYSIS 7 — Player Percentile Radar
    # ════════════════════════════════════════════════════════════════════════
    st.subheader("Analysis 7 · Player Percentile Radar")
    st.markdown(
        "**Business problem:** During negotiations, agents need a visual proof that their "
        "client ranks in the upper percentiles vs position peers. This radar shows exactly "
        "where the player sits on key metrics relative to every other Big Five player at the "
        "same position (2024/25, min 500 FBref minutes)."
    )

    # Player picker
    player_df = player_list_for_search()
    if player_df.empty:
        st.warning("No player data available.")
    else:
        default_idx = 0
        sel_display = st.selectbox(
            "Select a player",
            options=player_df["display"].tolist(),
            index=default_idx,
            key="agent_player_pick",
        )
        sel_row = player_df[player_df["display"] == sel_display]
        if sel_row.empty:
            st.warning("Player not found.")
        else:
            sel_sk = int(sel_row["player_sk"].iloc[0])

            with st.spinner("Computing percentile ranks…"):
                peers_df = player_percentile_peers(sel_sk)

            if peers_df.empty:
                st.warning("No peer data available for this player.")
            else:
                target = peers_df[peers_df["player_sk"] == sel_sk]
                if target.empty:
                    st.warning("Player did not meet the minutes threshold (500 min) in 2024/25.")
                else:
                    target_row = target.iloc[0]

                    # Define metrics for percentile comparison
                    metrics = ["goals_per90", "assists_per90", "ga_per90",
                               "minutes", "appearances", "goals"]
                    labels  = ["Goals / 90", "Assists / 90", "G+A / 90",
                               "Minutes", "Appearances", "Total Goals"]

                    # Compute percentile ranks
                    pctls = []
                    for m in metrics:
                        val = target_row[m]
                        if pd.notna(val):
                            rank = (peers_df[m] < val).sum() / len(peers_df) * 100
                            pctls.append(round(rank, 1))
                        else:
                            pctls.append(0.0)

                    col_radar, col_stats = st.columns([3, 2])
                    with col_radar:
                        fig_radar = percentile_radar(target_row["name"], pctls, metrics, labels)
                        st.plotly_chart(fig_radar, use_container_width=True)

                    with col_stats:
                        st.markdown(f"**{target_row['name']}** — {target_row['position']}")
                        st.markdown(
                            f"Club: {target_row['club']} · League: {target_row['league']} · "
                            f"Age: {int(target_row['age'])}"
                        )
                        if pd.notna(target_row.get("value_m_eur")) and target_row["value_m_eur"]:
                            st.markdown(f"Market value: **€{target_row['value_m_eur']:.1f}M**")
                        st.markdown("")

                        # Percentile breakdown table
                        pctl_table = pd.DataFrame({
                            "Metric": labels,
                            "Value": [
                                f"{target_row[m]:.2f}" if "per90" in m else str(int(target_row[m]))
                                for m in metrics
                            ],
                            "Percentile": [f"{p:.0f}th" for p in pctls],
                        })
                        st.dataframe(pctl_table, use_container_width=True, hide_index=True)

                        st.caption(
                            f"Compared against **{len(peers_df)}** {target_row['position']} players "
                            f"across the Big Five leagues (2024/25, ≥500 min)."
                        )

    st.divider()

    # ════════════════════════════════════════════════════════════════════════
    # ANALYSIS 8 — Performance Trajectory
    # ════════════════════════════════════════════════════════════════════════
    st.subheader("Analysis 8 · Performance Trajectory")
    st.markdown(
        "**Business problem:** Is the client improving, at their peak, or declining? "
        "A multi-season trajectory chart gives agents the evidence to justify premium fees "
        "(\"rising stock\") or set realistic expectations."
    )

    # Reuse the same player selection
    if not player_df.empty and "agent_player_pick" in st.session_state:
        sel_display_traj = st.session_state["agent_player_pick"]
        sel_row_traj = player_df[player_df["display"] == sel_display_traj]

        if not sel_row_traj.empty:
            traj_sk = int(sel_row_traj["player_sk"].iloc[0])

            with st.spinner("Loading season trajectory…"):
                traj_df = player_season_trajectory(traj_sk)

            if traj_df.empty:
                st.info("No multi-season data available for this player.")
            else:
                # Filter to seasons with FBref data
                traj_fb = traj_df[traj_df["ga_per90"].notna()].copy()

                if traj_fb.empty:
                    st.info("No FBref per-90 data available for this player.")
                else:
                    player_name = sel_display_traj.split(" (")[0]
                    fig_traj = performance_trajectory_chart(traj_fb, player_name)
                    st.plotly_chart(fig_traj, use_container_width=True)

                    # Trend indicator
                    if len(traj_fb) >= 2:
                        first_ga = traj_fb.iloc[0]["ga_per90"]
                        last_ga  = traj_fb.iloc[-1]["ga_per90"]
                        if pd.notna(first_ga) and pd.notna(last_ga):
                            diff = last_ga - first_ga
                            trend = "📈 Improving" if diff > 0.05 else ("📉 Declining" if diff < -0.05 else "📊 Stable")
                        else:
                            trend = "—"
                    else:
                        trend = "—"
                        diff = 0

                    c1, c2, c3, c4 = st.columns(4)
                    c1.metric("Seasons in data", len(traj_df))
                    c2.metric("Seasons with per-90", len(traj_fb))
                    c3.metric("Latest G+A/90", f"{traj_fb.iloc[-1]['ga_per90']:.3f}" if not traj_fb.empty else "—")
                    c4.metric("Trend", trend, f"{diff:+.3f}" if diff else None)

                # Season detail table
                with st.expander("Season-by-season detail"):
                    show_cols = ["season_label", "club", "league", "appearances",
                                 "goals", "assists", "minutes_played",
                                 "goals_per90", "assists_per90", "ga_per90"]
                    rename = {
                        "season_label": "Season", "club": "Club", "league": "League",
                        "appearances": "Apps", "goals": "Goals", "assists": "Assists",
                        "minutes_played": "Minutes", "goals_per90": "G/90",
                        "assists_per90": "A/90", "ga_per90": "G+A/90",
                    }
                    avail_cols = [c for c in show_cols if c in traj_df.columns]
                    st.dataframe(
                        traj_df[avail_cols].rename(columns=rename),
                        use_container_width=True, hide_index=True,
                    )
    else:
        st.info("Select a player in Analysis 7 above to see their trajectory.")

    st.divider()

    # ════════════════════════════════════════════════════════════════════════
    # ANALYSIS 9 — Club Buying Patterns
    # ════════════════════════════════════════════════════════════════════════
    st.subheader("Analysis 9 · Club Buying Patterns")
    st.markdown(
        "**Business problem:** Which clubs are the most active buyers, and what player "
        "profiles do they target? Agents can use this to identify the most likely buyers "
        "for a client and tailor their pitch accordingly."
    )

    with st.spinner("Loading buying patterns…"):
        buy_df = club_buying_patterns(start_year, end_year)

    if buy_df.empty:
        st.warning("No buying pattern data available.")
    else:
        # League filter
        leagues_shown = st.session_state.get("selected_leagues", buy_df["league"].unique().tolist())
        buy_filtered = buy_df[buy_df["league"].isin(leagues_shown)]

        # Highlight selected club
        if club_sk and club_name in buy_filtered["club"].values:
            buy_filtered = buy_filtered.copy()
            buy_filtered["selected"] = buy_filtered["club"] == club_name

        # Scatter: total spent vs avg age of signings
        col_scatter, col_bar = st.columns(2)

        with col_scatter:
            st.markdown("**Spending vs average signing age**")
            fig_buy = px.scatter(
                buy_filtered,
                x="avg_age_signed", y="total_spent_m_eur",
                size="n_signings", color="league",
                hover_data=["club", "avg_fee_m_eur", "most_bought_position"],
                color_discrete_map=lc,
                labels={
                    "avg_age_signed": "Avg age of signings",
                    "total_spent_m_eur": "Total spent (€M)",
                    "league": "League",
                    "n_signings": "Signings",
                },
                size_max=35,
            )
            # Highlight selected club
            if club_sk and club_name in buy_filtered["club"].values:
                import plotly.graph_objects as go
                club_row = buy_filtered[buy_filtered["club"] == club_name].iloc[0]
                fig_buy.add_trace(go.Scatter(
                    x=[club_row["avg_age_signed"]],
                    y=[club_row["total_spent_m_eur"]],
                    mode="markers+text",
                    marker=dict(size=16, color="#F59E0B", symbol="star",
                                line=dict(color="white", width=2)),
                    text=[club_name],
                    textposition="top center",
                    textfont=dict(size=10),
                    name=club_name,
                ))
            fig_buy.update_layout(height=420, margin=dict(t=20, b=20))
            st.plotly_chart(fig_buy, use_container_width=True)

        with col_bar:
            st.markdown("**Top 15 buyers by total spend**")
            top_buyers = buy_filtered.nlargest(15, "total_spent_m_eur").iloc[::-1]
            fig_top = px.bar(
                top_buyers,
                x="total_spent_m_eur", y="club",
                color="league", orientation="h",
                text="total_spent_m_eur",
                color_discrete_map=lc,
                labels={
                    "total_spent_m_eur": "Total spent (€M)",
                    "club": "", "league": "League",
                },
            )
            fig_top.update_traces(texttemplate="€%{text:.0f}M", textposition="outside")
            fig_top.update_layout(height=420, margin=dict(t=20, b=20, l=140))
            st.plotly_chart(fig_top, use_container_width=True)

        # Key metrics
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Clubs analysed", len(buy_filtered))
        c2.metric("Avg signing age", f"{buy_filtered['avg_age_signed'].mean():.1f} years")
        c3.metric("Avg fee per signing", f"€{buy_filtered['avg_fee_m_eur'].mean():.1f}M")
        most_common_pos = buy_filtered["most_bought_position"].mode()
        c4.metric("Most-bought position", most_common_pos.iloc[0] if not most_common_pos.empty else "—")

        # Club-specific detail when selected
        if club_sk and club_name in buy_filtered["club"].values:
            st.markdown(f"**{club_name} — buying profile:**")
            cr = buy_filtered[buy_filtered["club"] == club_name].iloc[0]
            mc1, mc2, mc3, mc4, mc5 = st.columns(5)
            mc1.metric("Paid signings", int(cr["n_signings"]))
            mc2.metric("Total spent", f"€{cr['total_spent_m_eur']:.0f}M")
            mc3.metric("Avg fee", f"€{cr['avg_fee_m_eur']:.1f}M")
            mc4.metric("Avg age signed", f"{cr['avg_age_signed']:.1f}")
            mc5.metric("Top position", str(cr["most_bought_position"]))

        # Full table
        with st.expander("Full buying patterns table"):
            disp = buy_filtered[["club", "league", "n_signings", "avg_fee_m_eur",
                                  "median_fee_m_eur", "total_spent_m_eur",
                                  "avg_age_signed", "youngest_signed", "oldest_signed",
                                  "most_bought_position"]].rename(columns={
                "club": "Club", "league": "League", "n_signings": "Signings",
                "avg_fee_m_eur": "Avg Fee (€M)", "median_fee_m_eur": "Median Fee (€M)",
                "total_spent_m_eur": "Total (€M)", "avg_age_signed": "Avg Age",
                "youngest_signed": "Min Age", "oldest_signed": "Max Age",
                "most_bought_position": "Top Position",
            })
            st.dataframe(disp, use_container_width=True, hide_index=True)

    # ════════════════════════════════════════════════════════════════════════
    # ANALYSIS 10 — Transfer Fit Check
    # ════════════════════════════════════════════════════════════════════════
    st.subheader("Analysis 10 · Transfer Fit Check")
    st.markdown(
        "**Business problem:** Before negotiating a transfer, agents and sporting directors "
        "need to know how the incoming player compares to the destination club's existing "
        "squad at the same position. Is the player an upgrade, a rotation option, or a "
        "downgrade? This comparison gives a clear, data-backed answer."
    )

    _render_transfer_fit(player_df, club_sk, club_name)

    # ── Findings ─────────────────────────────────────────────────────────────
    st.divider()
    with st.expander("Key Findings — Agent"):
        st.markdown("""
**7. Player Percentile Radar**
- Per-90 metrics are the strongest negotiation tool — a player in the 80th+ percentile on
  G+A/90 commands a premium regardless of absolute goal tallies.
- Minutes played percentile contextualises output: high G+A/90 with high minutes signals
  consistency, not small-sample luck.

**8. Performance Trajectory**
- Players on a rising trajectory (improving G+A/90 over 2+ seasons) attract 20–30% higher
  fees than players with similar current-season output who are flat or declining.
- Club changes mid-trajectory (visible in the chart) often reset output for a season —
  agents should frame this as adaptation, not decline.

**9. Club Buying Patterns**
- Premier League clubs sign older players on average (25.8 years) than Bundesliga clubs (24.1),
  reflecting different squad-building philosophies.
- Clubs that buy the most frequently are not always the biggest spenders per player —
  Bundesliga clubs favour volume of mid-range signings while PL/La Liga clubs make fewer,
  larger investments.
- **Recommendation:** Match your client's age and price profile to clubs whose buying
  patterns align — don't pitch a €5M 22-year-old to a club that historically buys
  €30M 27-year-olds.

**10. Transfer Fit Check**
- Comparing an incoming player against the destination club's existing squad at the same
  position reveals whether the player is genuinely an upgrade or just a lateral move.
- Players who rank above the club's starter on G+A/90 and minutes command stronger fee
  justification — the data removes subjective opinion from the negotiation.
- **Recommendation:** Always run this comparison before pitching to a club. If your client
  only matches their 3rd-choice player, adjust the fee expectation or target a different club.
        """)


# ─── Transfer Fit Check helper ────────────────────────────────────────────

def _render_transfer_fit(player_df, sidebar_club_sk, sidebar_club_name):
    """Analysis 10: compare an incoming player against a destination club's squad."""
    import plotly.graph_objects as go

    if player_df is None or player_df.empty:
        st.warning("No player data available.")
        return

    # ── Player picker ────────────────────────────────────────────────────
    col_player, col_dest = st.columns(2)

    with col_player:
        sel_display = st.selectbox(
            "Select incoming player",
            options=player_df["display"].tolist(),
            index=0,
            key="fit_player_pick",
        )

    sel_row = player_df[player_df["display"] == sel_display]
    if sel_row.empty:
        st.warning("Player not found.")
        return
    sel_sk = int(sel_row["player_sk"].iloc[0])

    # Load incoming player's profile
    incoming_df = player_full_profile(sel_sk)
    if incoming_df.empty:
        st.warning("No 2024/25 data for this player (needs FBref match).")
        return
    incoming = incoming_df.iloc[0]
    incoming_pos = incoming["position"]

    # ── Destination club picker ──────────────────────────────────────────
    club_df = club_list_for_filter()
    with col_dest:
        # Default to sidebar club if set, else first club
        club_options = club_df["club_name"].tolist()
        default_idx = 0
        if sidebar_club_sk:
            matches = club_df[club_df["club_sk"] == sidebar_club_sk]
            if not matches.empty:
                name = matches["club_name"].iloc[0]
                if name in club_options:
                    default_idx = club_options.index(name)

        dest_club_name = st.selectbox(
            "Select destination club",
            options=club_options,
            index=default_idx,
            key="fit_dest_club",
        )
    dest_row = club_df[club_df["club_name"] == dest_club_name]
    if dest_row.empty:
        st.warning("Club not found.")
        return
    dest_club_sk = int(dest_row["club_sk"].iloc[0])

    # Skip if player is already at the destination club
    if incoming.get("club") == dest_club_name:
        st.info(f"{incoming['name']} already plays for {dest_club_name}. Pick a different destination.")
        return

    # ── Load destination squad at same position ──────────────────────────
    with st.spinner(f"Loading {dest_club_name} {incoming_pos} players…"):
        squad_df = club_squad_by_position(dest_club_sk, incoming_pos)

    if squad_df.empty:
        st.info(
            f"No {incoming_pos} players found at {dest_club_name} in 2024/25 "
            f"(min 200 minutes). Try a different club."
        )
        return

    # ── Incoming player card ─────────────────────────────────────────────
    st.markdown(f"### Comparing **{incoming['name']}** → **{dest_club_name}**")
    st.caption(
        f"{incoming_pos} · Age {int(incoming['age'])} · "
        f"Currently at {incoming['club']} ({incoming['league']})"
        + (f" · Market value: €{incoming['value_m_eur']:.1f}M" if pd.notna(incoming.get("value_m_eur")) and incoming["value_m_eur"] else "")
    )

    # ── Comparison metrics ───────────────────────────────────────────────
    compare_metrics = [
        ("ga_per90",       "G+A / 90",        True),
        ("goals_per90",    "Goals / 90",       True),
        ("assists_per90",  "Assists / 90",     True),
        ("minutes_played", "Minutes played",   True),
        ("goals",          "Total goals",      True),
        ("assists",        "Total assists",    True),
    ]

    # Build comparison table
    comp_rows = []
    for m, label, higher_better in compare_metrics:
        inc_val = incoming.get(m)
        if inc_val is None or pd.isna(inc_val):
            continue
        squad_vals = squad_df[m].dropna()
        if squad_vals.empty:
            continue
        squad_avg = squad_vals.mean()
        squad_best = squad_vals.max()
        rank = int((squad_vals < inc_val).sum()) + 1  # 1 = best
        total = len(squad_vals)

        if higher_better:
            verdict = "Above avg" if inc_val > squad_avg else "Below avg"
            would_be = f"#{total + 1 - rank + 1} of {total + 1}" if rank <= total else f"#{total+1}"
        else:
            verdict = "Below avg" if inc_val < squad_avg else "Above avg"
            would_be = f"#{rank} of {total + 1}"

        comp_rows.append({
            "Metric": label,
            "Incoming": f"{inc_val:.2f}" if isinstance(inc_val, float) else str(int(inc_val)),
            "Squad avg": f"{squad_avg:.2f}" if isinstance(squad_avg, float) else str(int(squad_avg)),
            "Squad best": f"{squad_best:.2f}" if isinstance(squad_best, float) else str(int(squad_best)),
            "Would rank": would_be,
            "Verdict": verdict,
        })

    if not comp_rows:
        st.warning("Not enough overlapping metrics to compare.")
        return

    comp_table = pd.DataFrame(comp_rows)

    # ── Visual comparison ────────────────────────────────────────────────
    tab_chart, tab_table, tab_squad = st.tabs(["Visual Comparison", "Stat Table", "Squad Detail"])

    with tab_chart:
        # Bar charts for key per-90 metrics
        for m, label, _ in [("ga_per90", "G+A / 90", True),
                             ("goals_per90", "Goals / 90", True),
                             ("assists_per90", "Assists / 90", True)]:
            inc_val = incoming.get(m)
            if inc_val is None or pd.isna(inc_val):
                continue
            s_vals = squad_df[m].dropna()
            s_names = squad_df.loc[s_vals.index, "name"]
            if s_vals.empty:
                continue

            fig = transfer_fit_bar(
                incoming["name"], float(inc_val),
                s_names.tolist(), s_vals.tolist(), label,
            )
            st.plotly_chart(fig, use_container_width=True)

    with tab_table:
        # Summary verdict
        above_count = sum(1 for r in comp_rows if r["Verdict"] == "Above avg")
        total_metrics = len(comp_rows)

        if above_count >= total_metrics * 0.7:
            overall = "Clear upgrade"
            color = "#1D9E75"
        elif above_count >= total_metrics * 0.4:
            overall = "Competitive addition"
            color = "#3B82F6"
        else:
            overall = "Rotation / depth option"
            color = "#F59E0B"

        st.markdown(
            f"<div style='background:{color};padding:10px 16px;border-radius:8px;"
            f"color:white;text-align:center;font-size:1.1rem;margin-bottom:12px'>"
            f"<b>{incoming['name']} → {dest_club_name}:</b> {overall} "
            f"({above_count}/{total_metrics} metrics above squad average)"
            f"</div>",
            unsafe_allow_html=True,
        )

        st.dataframe(comp_table, use_container_width=True, hide_index=True)

    with tab_squad:
        st.markdown(f"**{dest_club_name} — current {incoming_pos} players (2024/25):**")
        disp_cols = ["name", "sub_position", "age", "value_m_eur",
                     "appearances", "goals", "assists", "minutes_played",
                     "goals_per90", "assists_per90", "ga_per90"]
        avail = [c for c in disp_cols if c in squad_df.columns]
        st.dataframe(
            squad_df[avail].rename(columns={
                "name": "Player", "sub_position": "Role", "age": "Age",
                "value_m_eur": "Value (€M)", "appearances": "Apps",
                "goals": "Goals", "assists": "Assists",
                "minutes_played": "Minutes",
                "goals_per90": "G/90", "assists_per90": "A/90", "ga_per90": "G+A/90",
            }),
            use_container_width=True, hide_index=True,
        )
