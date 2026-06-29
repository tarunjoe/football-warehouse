"""
Smart Signings — Football Data Warehouse (v2)
Stakeholder-oriented dashboard with global club filter.

Run with:
    streamlit run app.py

Architecture:
    - app.py           : sidebar nav + global filters (this file)
    - lib/db.py        : DuckDB connection (cached)
    - lib/queries.py   : all SQL queries as named functions
    - lib/charts.py    : reusable plotly chart factories
    - pages/*.py       : one render() function per page
"""

import streamlit as st

from lib.queries import club_list_for_filter
from views import (
    overview,
    sporting_director,
    club_board,
    coach,
    agent,
    conclusions,
)


# ─── Page config (must be first Streamlit call) ─────────────────────────────
st.set_page_config(
    page_title="A Football Data Warehouse for Player and Club Analytics",
    page_icon="⚽",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ─── Shared colour palette (pages import from here via session_state) ────────
LEAGUE_COLORS = {
    "Premier League":  "#3B82F6",
    "La Liga":         "#EF4444",
    "Bundesliga":      "#F59E0B",
    "Serie A":         "#1D9E75",
    "Ligue 1":         "#8B5CF6",
}

SECTIONS = {
    "Overview":             overview.render,
    "Sporting Director":    sporting_director.render,
    "Club Board":           club_board.render,
    "Coach":                coach.render,
    "Agent":                agent.render,
    "Conclusions":          conclusions.render,
}

STAKEHOLDER_ICONS = {
    "Overview":             "",
    "Sporting Director":    "",
    "Club Board":           "",
    "Coach":                "",
    "Agent":                "",
    "Conclusions":          "",
}

# ─── Load club list once per session ────────────────────────────────────────
@st.cache_data(show_spinner=False)
def _get_club_df():
    return club_list_for_filter()

club_df = _get_club_df()

# ─── Sidebar ─────────────────────────────────────────────────────────────────
with st.sidebar:
    st.markdown("## Football Data Warehouse")
    st.caption("Player and Club Analytics · Big Five Leagues")
    st.divider()

    # ── League filter ────────────────────────────────────────────────────────
    all_leagues = sorted(club_df["league"].unique())
    selected_leagues = st.multiselect(
        "League",
        options=all_leagues,
        default=all_leagues,
        help="Filter the club dropdown below by league.",
    )

    # ── Club filter (cascades from leagues) ──────────────────────────────────
    filtered_clubs = club_df[club_df["league"].isin(selected_leagues)].sort_values(
        ["league", "club_name"]
    )
    club_options = ["All Clubs"] + filtered_clubs["club_name"].tolist()
    selected_club_name = st.selectbox(
        "Club",
        options=club_options,
        help="Select a club to drill into club-specific analytics.",
    )

    # Resolve to club_sk (or None)
    if selected_club_name == "All Clubs":
        selected_club_sk = None
    else:
        row = filtered_clubs[filtered_clubs["club_name"] == selected_club_name]
        selected_club_sk = int(row["club_sk"].iloc[0]) if not row.empty else None

    # ── Season range ─────────────────────────────────────────────────────────
    season_labels = ["2018/19", "2019/20", "2020/21", "2021/22", "2022/23", "2023/24", "2024/25"]
    start_label, end_label = st.select_slider(
        "Season range",
        options=season_labels,
        value=("2018/19", "2024/25"),
        help="Restrict analyses to this range of seasons.",
    )
    year_map = {lbl: 2018 + i for i, lbl in enumerate(season_labels)}
    start_year = year_map[start_label]
    end_year   = year_map[end_label]

    st.divider()

    # ── Page navigation ──────────────────────────────────────────────────────
    nav_labels = list(SECTIONS.keys())
    nav_choice = st.radio(
        "Navigate",
        options=nav_labels,
        label_visibility="collapsed",
    )
    choice = nav_choice

    st.divider()
    st.caption(
        "Data: Transfermarkt · FBref · Sofascore  \n"
        "Scope: Big Five leagues, 2018/19–2024/25"
    )

# ─── Store global filters in session_state so pages can read them ────────────
st.session_state["selected_club_sk"]   = selected_club_sk
st.session_state["selected_club_name"] = selected_club_name
st.session_state["selected_leagues"]   = selected_leagues
st.session_state["start_year"]         = start_year
st.session_state["end_year"]           = end_year
st.session_state["league_colors"]      = LEAGUE_COLORS

# ─── Route to selected section ──────────────────────────────────────────────
SECTIONS[choice]()
