# Football Data Warehouse: Player and Club Analytics

[![Open in Streamlit](https://static.streamlit.io/badges/streamlit_badge_black_white.svg)](https://football-warehouse.streamlit.app)

**Live dashboard: [football-warehouse.streamlit.app](https://football-warehouse.streamlit.app)**

A data warehouse project analysing player and club performance across the **Big Five European football leagues** (Premier League, La Liga, Bundesliga, Serie A, Ligue 1) over seven seasons (2018/19 to 2024/25).

Built on **DuckDB** with a constellation schema and surfaced through an interactive **Streamlit dashboard** organised around four stakeholder perspectives.

---

## Highlights

- **6,530** players, **144** clubs, **19,458** player-seasons and **23,045** transfers
- **3 data sources** joined into one warehouse, with **96%** of players matched across them
- Five-step player matching (exact, manual overrides, word order, contained name, fuzzy) with accent-aware name cleanup
- Data-quality rules logged to an audit table, with **0** key-integrity failures

---

## Dashboard Pages

| Page | Stakeholder | Analyses |
|---|---|---|
| Overview | All | Warehouse KPIs, league snapshot, data quality audit |
| Sporting Director | Recruitment | Value vs Performance, Foreign/Domestic ROI |
| Club Board | Executives | Spend vs Results, Tier Comparison |
| Coach | Technical Staff | Peak Age Curves, Squad Position Audit |
| Agent | Player Representatives | Percentile Radar, Performance Trajectory, Buying Patterns, Transfer Fit Check |
| Conclusions | All | Cross-stakeholder findings and recommendations |

A global sidebar filter (league, club, season range) applies to every page. Select a club to switch any analysis from a league-wide overview to a club-specific drill-down.

---

## Tech Stack

- **Database:** DuckDB (constellation schema with 3 fact tables, 5 conformed dimensions and 2 bridge tables)
- **Dashboard:** Streamlit
- **Visualisations:** Plotly
- **Data processing:** Pandas, NumPy
- **Name matching:** thefuzz

## Data Sources

- **Transfermarkt:** player market values, transfer fees, club metadata
- **FBref:** per-90 player statistics
- **Sofascore:** league standings and team-season results

**Scope:** Big Five leagues · 2018/19 to 2024/25 · 6,530 players · 23,045 transfers

---

## Running the App

```bash
# Install dependencies
pip install -r requirements.txt

# Run the dashboard
streamlit run app.py
```

The app will open at `http://localhost:8501`.

---

## Project Structure

```
streamlit_app/
├── app.py              # Entry point, sidebar filters and page routing
├── requirements.txt    # Python dependencies
├── lib/
│   ├── db.py           # DuckDB connection (cached)
│   ├── queries.py      # All SQL query functions
│   └── charts.py       # Reusable Plotly chart factories
└── views/
    ├── overview.py
    ├── sporting_director.py
    ├── club_board.py
    ├── coach.py
    ├── agent.py
    └── conclusions.py
```

---

Built by [Tarun Joseph Suresh](https://www.tarunjoseph.dev/)
