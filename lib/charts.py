"""
Plotly chart factories.

Reusable chart-building functions so the page files don't repeat plotly setup.
Every chart returns a plotly Figure; the page file calls st.plotly_chart on it.
"""

import numpy as np
import plotly.express as px
import plotly.graph_objects as go


def radar_per90(target_row, similar_df, top_n: int = 5):
    """
    Radar chart comparing target player's per-90 profile against top-N similar players.
    """
    fig = go.Figure()

    cats = ["goals_per90", "assists_per90", "ga_per90"]
    labels = ["Goals/90", "Assists/90", "G+A/90"]

    # the target — bold, filled
    fig.add_trace(go.Scatterpolar(
        r=[float(target_row[c]) for c in cats],
        theta=labels,
        fill="toself",
        name=f"{target_row['name']} (target)",
        line=dict(width=3),
    ))

    # similar players — outlines only
    for _, row in similar_df.head(top_n).iterrows():
        fig.add_trace(go.Scatterpolar(
            r=[float(row[c]) for c in cats],
            theta=labels,
            name=f"{row['name']} ({row['fit_score']})",
            opacity=0.6,
        ))

    fig.update_layout(
        polar=dict(radialaxis=dict(visible=True)),
        showlegend=True,
        height=480,
        margin=dict(t=20, b=20),
    )
    return fig


def fit_score_bar(similar_df, top_n: int = 10):
    """Horizontal bar chart of fit scores for top-N similar players."""
    top = similar_df.head(top_n).iloc[::-1]  # reverse so highest is at top
    fig = px.bar(
        top,
        x="fit_score",
        y="name",
        orientation="h",
        text="fit_score",
        labels={"fit_score": "Fit score", "name": ""},
        hover_data=["club", "league", "age", "value_m_eur"],
    )
    fig.update_traces(textposition="outside")
    fig.update_layout(
        height=400,
        margin=dict(t=10, b=20, l=10, r=10),
        xaxis_range=[0, 110],
    )
    return fig


# ─── Foreign vs Domestic charts ───────────────────────────────────────────

def grouped_bar_foreign_domestic(df, metric: str, metric_label: str):
    """Grouped bar chart comparing a per-90 metric for foreign vs domestic players per league."""
    df = df.copy()
    df["Player type"] = df["is_foreign"].map({True: "Foreign", False: "Domestic"})
    fig = px.bar(
        df, x="league", y=metric, color="Player type",
        barmode="group", text=metric,
        labels={metric: metric_label, "league": "League"},
        color_discrete_map={"Foreign": "#636EFA", "Domestic": "#EF553B"},
    )
    fig.update_traces(textposition="outside", texttemplate="%{text:.3f}")
    fig.update_layout(height=420, margin=dict(t=30, b=20))
    return fig


def foreign_proportion_line(df):
    """Multi-line chart of foreign player % over seasons per league."""
    fig = px.line(
        df, x="season_label", y="foreign_pct", color="league",
        markers=True,
        labels={"season_label": "Season", "foreign_pct": "Foreign players (%)", "league": "League"},
    )
    fig.update_layout(height=400, margin=dict(t=30, b=20))
    return fig


# ─── Career Patterns charts ───────────────────────────────────────────────

def peak_age_curve(df, positions=None):
    """
    Line chart with shaded confidence bands (mean +/- 1 std) for G+A/90 by age.
    One line per position group.
    """
    if positions:
        df = df[df["position"].isin(positions)]
    fig = go.Figure()
    colors = px.colors.qualitative.Plotly
    for i, pos in enumerate(df["position"].unique()):
        pos_df = df[df["position"] == pos].sort_values("age")
        color = colors[i % len(colors)]
        fig.add_trace(go.Scatter(
            x=pos_df["age"], y=pos_df["avg_ga_per90"],
            mode="lines+markers", name=pos,
            line=dict(width=2.5, color=color),
        ))
        # Shaded confidence band
        y_upper = pos_df["avg_ga_per90"] + pos_df["std_ga_per90"].fillna(0)
        y_lower = (pos_df["avg_ga_per90"] - pos_df["std_ga_per90"].fillna(0)).clip(lower=0)
        fig.add_trace(go.Scatter(
            x=list(pos_df["age"]) + list(pos_df["age"][::-1]),
            y=list(y_upper) + list(y_lower[::-1]),
            fill="toself", opacity=0.12, showlegend=False,
            hoverinfo="skip", line=dict(color=color, width=0),
        ))
    fig.update_layout(
        xaxis_title="Age", yaxis_title="G+A per 90",
        height=450, margin=dict(t=30, b=20),
        legend_title="Position",
    )
    return fig


def transfer_value_age_scatter(df):
    """Scatter of average transfer fee by age, colored by position, bubble = n_transfers."""
    fig = px.scatter(
        df, x="age_at_transfer", y="avg_fee_m_eur",
        color="position", size="n_transfers",
        labels={"age_at_transfer": "Age at transfer", "avg_fee_m_eur": "Avg fee (EUR M)", "position": "Position"},
        hover_data=["n_transfers", "median_fee_m_eur"],
    )
    fig.update_layout(height=450, margin=dict(t=30, b=20))
    return fig


def mobility_comparison_bar(df):
    """Grouped bar comparing avg G+A/90 across Settler/Mover/Nomad by position."""
    fig = px.bar(
        df, x="mobility_type", y="avg_ga_per90", color="position",
        barmode="group", text="avg_ga_per90",
        labels={"mobility_type": "Career type", "avg_ga_per90": "Avg G+A/90", "position": "Position"},
    )
    fig.update_traces(textposition="outside", texttemplate="%{text:.3f}")
    fig.update_layout(height=420, margin=dict(t=30, b=20))
    return fig


# ─── Club Strategy charts ─────────────────────────────────────────────────

def spend_vs_position_scatter(df, add_trendline: bool = True):
    """
    Scatter: net spend on x, league position on y (inverted), colored by league.
    Adds an OLS trendline using numpy if statsmodels is unavailable.
    """
    fig = px.scatter(
        df, x="net_spend_m_eur", y="final_position",
        color="league",
        hover_data=["club", "season_label", "points"],
        labels={"net_spend_m_eur": "Net spend (EUR M)", "final_position": "League position", "league": "League"},
    )
    fig.update_yaxes(autorange="reversed", title="League position (1 = champion)")

    if add_trendline and not df.empty:
        valid = df[df["net_spend_m_eur"].notna() & df["final_position"].notna()]
        if len(valid) > 5:
            x = valid["net_spend_m_eur"].values
            y = valid["final_position"].values
            m, b = np.polyfit(x, y, 1)
            x_range = np.linspace(x.min(), x.max(), 100)
            fig.add_trace(go.Scatter(
                x=x_range, y=m * x_range + b,
                mode="lines", name="Trend (OLS)",
                line=dict(dash="dash", color="grey", width=2),
                showlegend=True,
            ))

    fig.update_layout(height=500, margin=dict(t=30, b=20))
    return fig


def squad_composition_scatter(df, x_col: str, x_label: str):
    """Generic scatter: squad metric (x) vs final position (y), colored by league."""
    fig = px.scatter(
        df, x=x_col, y="final_position",
        color="league",
        hover_data=["club", "season_label", "points"],
        labels={x_col: x_label, "final_position": "League position", "league": "League"},
    )
    fig.update_yaxes(autorange="reversed", title="League position (1 = champion)")
    fig.update_layout(height=420, margin=dict(t=30, b=20))
    return fig


def youth_strategy_scatter(df):
    """Scatter: % young signings vs league position, bubble size = total spend."""
    df = df[df["final_position"].notna()].copy()
    fig = px.scatter(
        df, x="pct_young", y="final_position",
        color="league", size="total_spend_m_eur",
        hover_data=["club", "season_label", "total_signings", "avg_signing_age"],
        labels={
            "pct_young": "% of signings under 23",
            "final_position": "League position",
            "league": "League",
            "total_spend_m_eur": "Total spend (EUR M)",
        },
    )
    fig.update_yaxes(autorange="reversed", title="League position (1 = champion)")
    fig.update_layout(height=500, margin=dict(t=30, b=20))
    return fig


# ─── Transfer Market charts ───────────────────────────────────────────────

def transfer_spend_line(df):
    """Line chart of total transfer spending per league over seasons."""
    fig = px.line(
        df, x="season_label", y="total_spend_m_eur", color="league",
        markers=True,
        labels={"season_label": "Season", "total_spend_m_eur": "Total spend (EUR M)", "league": "League"},
    )
    fig.update_layout(height=420, margin=dict(t=30, b=20))
    return fig


def league_goals_heatmap(df):
    """
    Heatmap of total goals scored per league per season.
    df columns: league, season_label, total_goals (or another metric).
    """
    pivot = df.pivot_table(index="league", columns="season_label", values="total_goals", aggfunc="sum")
    fig = go.Figure(go.Heatmap(
        z=pivot.values,
        x=list(pivot.columns),
        y=list(pivot.index),
        colorscale="YlOrRd",
        text=pivot.values.astype(int),
        texttemplate="%{text}",
        hovertemplate="League: %{y}<br>Season: %{x}<br>Goals: %{z}<extra></extra>",
    ))
    fig.update_layout(
        xaxis_title="Season", yaxis_title="",
        height=320, margin=dict(t=20, b=20),
    )
    return fig


def points_spread_box(df):
    """
    Box plot of points distribution per league across all seasons.
    df: league, season_label, all club rows with points column.
    """
    fig = px.box(
        df, x="league", y="points", color="league",
        labels={"league": "League", "points": "Points"},
        points="all",
    )
    fig.update_layout(
        height=440, showlegend=False, margin=dict(t=20, b=20),
        xaxis_title="", yaxis_title="Points (per club per season)",
    )
    return fig


def champions_timeline(df):
    """
    Scatter/text chart showing which club won each league each season.
    df: league, season_label, start_year, champion, points.
    """
    fig = px.scatter(
        df, x="season_label", y="league", color="league",
        text="champion", size="points",
        size_max=30,
        labels={"season_label": "Season", "league": "League"},
    )
    fig.update_traces(textposition="top center", textfont_size=9)
    fig.update_layout(
        height=380, showlegend=False, margin=dict(t=20, b=30),
    )
    return fig


def discipline_bar(df, metric: str, label: str):
    """Grouped bar of cards per league over seasons."""
    fig = px.bar(
        df, x="season_label", y=metric, color="league",
        barmode="group",
        labels={"season_label": "Season", metric: label, "league": "League"},
    )
    fig.update_layout(height=400, margin=dict(t=20, b=20))
    return fig


def fee_inflation_chart(df):
    """Line chart showing average and median fee inflation year-over-year."""
    fig = go.Figure()
    fig.add_trace(go.Scatter(
        x=df["transfer_year"], y=df["avg_fee_m_eur"],
        mode="lines+markers", name="Avg fee",
        line=dict(width=2.5, color="#636EFA"),
    ))
    fig.add_trace(go.Scatter(
        x=df["transfer_year"], y=df["median_fee_m_eur"],
        mode="lines+markers", name="Median fee",
        line=dict(width=2.5, color="#EF553B", dash="dash"),
    ))
    fig.add_trace(go.Scatter(
        x=df["transfer_year"], y=df["p90_fee_m_eur"],
        mode="lines", name="Top 10% fee",
        line=dict(width=1.5, color="#FECB52", dash="dot"),
    ))
    fig.update_layout(
        xaxis_title="Year", yaxis_title="Transfer fee (EUR M)",
        height=420, margin=dict(t=30, b=20),
    )
    return fig


# ─── Talent Pipeline charts ───────────────────────────────────────────────

def nationality_heatmap(df):
    """
    Heatmap: origin country (y) × destination league (x), value = n_players.
    df columns: nationality, league, n_players.
    """
    pivot = df.pivot_table(index="nationality", columns="league", values="n_players", aggfunc="sum", fill_value=0)
    # keep top 25 nationalities by total players
    pivot = pivot.loc[pivot.sum(axis=1).nlargest(25).index]
    fig = go.Figure(go.Heatmap(
        z=pivot.values,
        x=list(pivot.columns),
        y=list(pivot.index),
        colorscale="Blues",
        text=pivot.values.astype(int),
        texttemplate="%{text}",
        hovertemplate="Country: %{y}<br>League: %{x}<br>Players: %{z}<extra></extra>",
    ))
    fig.update_layout(
        xaxis_title="Destination league", yaxis_title="Player nationality",
        height=700, margin=dict(t=20, b=20, l=130),
    )
    return fig


def confederation_stacked_bar(df):
    """
    Stacked bar: league on x, confederation proportion on y.
    df columns: league, confederation, n_players.
    """
    fig = px.bar(
        df, x="league", y="n_players", color="confederation",
        barmode="stack",
        labels={"league": "League", "n_players": "Players", "confederation": "Confederation"},
        color_discrete_map={
            "europa": "#636EFA",
            "asien": "#EF553B",
            "amerika": "#00CC96",
            "afrika": "#FECB52",
        },
    )
    fig.update_layout(height=420, margin=dict(t=20, b=20))
    return fig


def supply_country_bar(df):
    """Horizontal bar of top countries by number of players."""
    top = df.head(20).iloc[::-1]
    fig = px.bar(
        top, x="n_players", y="nationality",
        color="confederation", orientation="h",
        text="n_players",
        labels={"n_players": "Players", "nationality": "", "confederation": "Confederation"},
        color_discrete_map={
            "europa": "#636EFA",
            "asien": "#EF553B",
            "amerika": "#00CC96",
            "afrika": "#FECB52",
        },
    )
    fig.update_traces(textposition="outside")
    fig.update_layout(height=560, margin=dict(t=20, b=20, l=130))
    return fig


# ─── Player Valuation charts ──────────────────────────────────────────────

def value_age_curve(df, positions=None):
    """Line chart of average market value by age per position."""
    if positions:
        df = df[df["position"].isin(positions)]
    fig = go.Figure()
    colors = px.colors.qualitative.Plotly
    for i, pos in enumerate(df["position"].unique()):
        pos_df = df[df["position"] == pos].sort_values("age")
        fig.add_trace(go.Scatter(
            x=pos_df["age"], y=pos_df["avg_value_m_eur"],
            mode="lines+markers", name=pos,
            line=dict(width=2.5, color=colors[i % len(colors)]),
        ))
    fig.update_layout(
        xaxis_title="Age", yaxis_title="Avg market value (EUR M)",
        height=450, margin=dict(t=30, b=20), legend_title="Position",
    )
    return fig


def value_vs_performance_scatter(df, position_filter=None):
    """
    Scatter: market value (x) vs G+A per 90 (y), colored by league.
    Points above the trend line = outperforming their value.
    Points below = underperforming.
    """
    if position_filter and position_filter != "All":
        df = df[df["position"] == position_filter]

    df = df[df["value_m_eur"] > 0].copy()

    fig = px.scatter(
        df, x="value_m_eur", y="avg_ga_per90",
        color="league",
        hover_data=["name", "club", "age", "sub_position", "seasons"],
        labels={
            "value_m_eur": "Market value (EUR M)",
            "avg_ga_per90": "Avg G+A per 90",
            "league": "League",
        },
        opacity=0.75,
    )

    # Add trend line using numpy
    valid = df[df["value_m_eur"].notna() & df["avg_ga_per90"].notna()]
    if len(valid) > 10:
        log_x = np.log1p(valid["value_m_eur"].values)
        y = valid["avg_ga_per90"].values
        m, b = np.polyfit(log_x, y, 1)
        x_range = np.linspace(valid["value_m_eur"].min(), valid["value_m_eur"].max(), 200)
        y_trend = m * np.log1p(x_range) + b
        fig.add_trace(go.Scatter(
            x=x_range, y=y_trend,
            mode="lines", name="Expected (log trend)",
            line=dict(dash="dash", color="grey", width=2),
        ))

    fig.update_layout(height=500, margin=dict(t=30, b=20))
    return fig


def value_by_role_bar(df):
    """Horizontal bar chart of avg market value by sub_position."""
    df_sorted = df.sort_values("avg_value_m_eur", ascending=True)
    fig = px.bar(
        df_sorted, x="avg_value_m_eur", y="sub_position",
        color="position_group", orientation="h",
        text="avg_value_m_eur",
        labels={
            "avg_value_m_eur": "Avg market value (EUR M)",
            "sub_position": "",
            "position_group": "Position group",
        },
    )
    fig.update_traces(textposition="outside", texttemplate="%{text:.1f}M")
    fig.update_layout(height=460, margin=dict(t=20, b=20, l=150))
    return fig


# ─── Stakeholder-oriented chart factories ─────────────────────────────────

def donut_chart(labels, values, title: str = "", colors=None):
    """Generic donut chart for proportional breakdowns (e.g. foreign vs domestic)."""
    fig = go.Figure(go.Pie(
        labels=labels,
        values=values,
        hole=0.45,
        textinfo="label+percent",
        textfont_size=13,
        marker=dict(colors=colors or px.colors.qualitative.Plotly),
    ))
    fig.update_layout(
        title=dict(text=title, x=0.5, xanchor="center", font_size=14),
        height=320,
        margin=dict(t=50, b=20, l=20, r=20),
        showlegend=True,
    )
    return fig


def dual_axis_spend_position(df):
    """
    Dual-axis chart: bar = net spend (EUR M), line = league position (inverted).
    df must have: season_label, net_spend_m_eur, final_position, points.
    """
    fig = go.Figure()

    # Bar: net spend
    colors = ["#1D9E75" if v >= 0 else "#EF4444" for v in df["net_spend_m_eur"]]
    fig.add_trace(go.Bar(
        x=df["season_label"],
        y=df["net_spend_m_eur"],
        name="Net spend (EUR M)",
        marker_color=colors,
        yaxis="y1",
        text=df["net_spend_m_eur"].apply(lambda v: f"+{v:.1f}M" if v >= 0 else f"{v:.1f}M"),
        textposition="outside",
    ))

    # Line: league position (inverted axis so 1 is top)
    if "final_position" in df.columns and df["final_position"].notna().any():
        fig.add_trace(go.Scatter(
            x=df["season_label"],
            y=df["final_position"],
            name="League position",
            mode="lines+markers+text",
            line=dict(color="#3B82F6", width=2.5),
            marker=dict(size=9),
            text=df["final_position"].astype("Int64").astype(str),
            textposition="top center",
            textfont=dict(size=11, color="#3B82F6"),
            yaxis="y2",
        ))

    fig.update_layout(
        yaxis=dict(title=dict(text="Net spend (EUR M)", font=dict(color="#1D9E75"))),
        yaxis2=dict(
            title=dict(text="League position", font=dict(color="#3B82F6")),
            overlaying="y",
            side="right",
            autorange="reversed",
            showgrid=False,
        ),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
        height=450,
        margin=dict(t=40, b=20),
        barmode="relative",
    )
    return fig


def peak_age_with_overlay(curve_df, squad_df=None, positions=None):
    """
    Peak age curves (solid lines) with optional squad player dots overlaid.
    curve_df: position, age, avg_ga_per90, std_ga_per90
    squad_df: name, position, age, ga_per90
    """
    if positions:
        curve_df = curve_df[curve_df["position"].isin(positions)]
        if squad_df is not None:
            squad_df = squad_df[squad_df["position"].isin(positions)]

    fig = go.Figure()
    colors = px.colors.qualitative.Plotly
    pos_color = {}

    for i, pos in enumerate(curve_df["position"].unique()):
        c = colors[i % len(colors)]
        pos_color[pos] = c
        pos_df = curve_df[curve_df["position"] == pos].sort_values("age")

        fig.add_trace(go.Scatter(
            x=pos_df["age"], y=pos_df["avg_ga_per90"],
            mode="lines", name=pos,
            line=dict(width=2.5, color=c),
        ))
        # Confidence band
        y_upper = pos_df["avg_ga_per90"] + pos_df["std_ga_per90"].fillna(0)
        y_lower = (pos_df["avg_ga_per90"] - pos_df["std_ga_per90"].fillna(0)).clip(lower=0)
        fig.add_trace(go.Scatter(
            x=list(pos_df["age"]) + list(pos_df["age"][::-1]),
            y=list(y_upper) + list(y_lower[::-1]),
            fill="toself", opacity=0.10, showlegend=False,
            hoverinfo="skip", line=dict(color=c, width=0),
        ))

    # Squad overlay dots
    if squad_df is not None and not squad_df.empty:
        valid = squad_df.dropna(subset=["age", "ga_per90"])
        for pos in valid["position"].unique():
            p_df = valid[valid["position"] == pos]
            c = pos_color.get(pos, "grey")
            fig.add_trace(go.Scatter(
                x=p_df["age"], y=p_df["ga_per90"],
                mode="markers",
                name=f"{pos} (squad)",
                marker=dict(size=9, color=c, symbol="circle", line=dict(color="white", width=1.5)),
                text=p_df["name"],
                hovertemplate="<b>%{text}</b><br>Age: %{x}<br>G+A/90: %{y:.3f}<extra></extra>",
            ))

    fig.update_layout(
        xaxis_title="Age",
        yaxis_title="G+A per 90",
        height=480,
        margin=dict(t=30, b=20),
        legend_title="Position",
    )
    return fig


def squad_age_stacked_bar(df):
    """
    Stacked bar: position group on x, counts by age segment on y.
    df must have: pos_group, players_under_23, players_24_29, players_30_plus.
    """
    pos_labels = {"1_GK": "GK", "2_DEF": "DEF", "3_MID": "MID", "4_ATT": "ATT", "5_OTHER": "Other"}
    df = df.copy()
    df["pos_label"] = df["pos_group"].map(pos_labels).fillna(df["pos_group"])

    fig = go.Figure()
    fig.add_trace(go.Bar(name="Under 23", x=df["pos_label"], y=df["players_under_23"],
                         marker_color="#00CC96", text=df["players_under_23"], textposition="inside"))
    fig.add_trace(go.Bar(name="24–29 (prime)", x=df["pos_label"], y=df["players_24_29"],
                         marker_color="#3B82F6", text=df["players_24_29"], textposition="inside"))
    fig.add_trace(go.Bar(name="30+ (experienced)", x=df["pos_label"], y=df["players_30_plus"],
                         marker_color="#EF4444", text=df["players_30_plus"], textposition="inside"))
    fig.update_layout(
        barmode="stack",
        xaxis_title="Position group",
        yaxis_title="Number of players",
        height=380,
        margin=dict(t=20, b=20),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
    )
    return fig


def percentile_radar(player_name, percentiles, metrics, labels):
    """
    Radar chart showing one player's percentile ranks across multiple metrics.
    percentiles: list of floats 0-100
    metrics: list of metric names (internal)
    labels: list of display labels
    """
    fig = go.Figure()
    fig.add_trace(go.Scatterpolar(
        r=percentiles + [percentiles[0]],    # close the polygon
        theta=labels + [labels[0]],
        fill="toself",
        fillcolor="rgba(59, 130, 246, 0.15)",
        line=dict(color="#3B82F6", width=2.5),
        name=player_name,
    ))
    # Add 50th-percentile reference ring
    fig.add_trace(go.Scatterpolar(
        r=[50] * (len(labels) + 1),
        theta=labels + [labels[0]],
        mode="lines",
        line=dict(color="rgba(150,150,150,0.4)", dash="dot", width=1),
        name="50th pctl",
        showlegend=True,
    ))
    fig.update_layout(
        polar=dict(
            radialaxis=dict(visible=True, range=[0, 100], tickvals=[25, 50, 75, 100]),
        ),
        height=420,
        margin=dict(t=30, b=20),
        showlegend=True,
    )
    return fig


def performance_trajectory_chart(df, player_name):
    """
    Multi-line chart showing a player's G/90, A/90, G+A/90 across seasons.
    df must have: season_label, goals_per90, assists_per90, ga_per90, club.
    """
    fig = go.Figure()
    fig.add_trace(go.Scatter(
        x=df["season_label"], y=df["ga_per90"],
        mode="lines+markers", name="G+A / 90",
        line=dict(width=3, color="#3B82F6"),
        marker=dict(size=8),
    ))
    fig.add_trace(go.Scatter(
        x=df["season_label"], y=df["goals_per90"],
        mode="lines+markers", name="Goals / 90",
        line=dict(width=2, color="#EF4444", dash="dash"),
        marker=dict(size=6),
    ))
    fig.add_trace(go.Scatter(
        x=df["season_label"], y=df["assists_per90"],
        mode="lines+markers", name="Assists / 90",
        line=dict(width=2, color="#1D9E75", dash="dot"),
        marker=dict(size=6),
    ))
    # Add club labels under each point
    fig.add_trace(go.Scatter(
        x=df["season_label"], y=df["ga_per90"],
        mode="text",
        text=df["club"],
        textposition="bottom center",
        textfont=dict(size=8, color="grey"),
        showlegend=False,
    ))
    fig.update_layout(
        xaxis_title="Season",
        yaxis_title="Per 90 minutes",
        height=380,
        margin=dict(t=20, b=20),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
    )
    return fig


def transfer_fit_bar(incoming_name, incoming_vals, squad_names, squad_vals, metric_label):
    """
    Horizontal bar comparing an incoming player vs each squad member on a single metric.
    incoming_vals: single float value for the incoming player.
    squad_vals: list of floats for each squad member.
    """
    all_names = list(squad_names) + [f"★ {incoming_name}"]
    all_vals  = list(squad_vals) + [incoming_vals]
    colors    = ["#94A3B8"] * len(squad_names) + ["#F59E0B"]

    # Sort by value
    paired = sorted(zip(all_vals, all_names, colors), key=lambda x: x[0])
    sorted_vals, sorted_names, sorted_colors = zip(*paired) if paired else ([], [], [])

    fig = go.Figure(go.Bar(
        x=list(sorted_vals),
        y=list(sorted_names),
        orientation="h",
        marker_color=list(sorted_colors),
        text=[f"{v:.2f}" if v else "" for v in sorted_vals],
        textposition="outside",
    ))
    fig.update_layout(
        xaxis_title=metric_label,
        height=max(250, 40 * len(all_names)),
        margin=dict(t=10, b=10, l=140, r=60),
    )
    return fig
