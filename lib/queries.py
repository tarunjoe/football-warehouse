"""
SQL query library.

Every query the app uses lives here as a named function returning a DataFrame.
Page files import these — page files contain ZERO SQL strings.

Why centralized:
    - One place to edit when the schema changes
    - Easy to find which queries are used where
    - Swappable to Supabase later (just change db.run_query)
    - Each query @st.cache_data means it runs once per session
"""

from .db import run_query


# ─── Warehouse metadata ──────────────────────────────────────────────────────

def warehouse_summary():
    """Row counts and table metadata for the Overview page."""
    return run_query("""
        SELECT 'dim_player'            AS table_name, COUNT(*) AS rows FROM Dim_Player
        UNION ALL SELECT 'dim_club',             COUNT(*) FROM Dim_Club
        UNION ALL SELECT 'dim_competition',      COUNT(*) FROM Dim_Competition
        UNION ALL SELECT 'dim_country',          COUNT(*) FROM Dim_Country
        UNION ALL SELECT 'dim_season',           COUNT(*) FROM Dim_Season
        UNION ALL SELECT 'fact_playerseason',    COUNT(*) FROM Fact_PlayerSeason
        UNION ALL SELECT 'fact_teamseason',      COUNT(*) FROM Fact_TeamSeason
        UNION ALL SELECT 'transfer_playermove',  COUNT(*) FROM Transfer_PlayerMove
        UNION ALL SELECT 'bridge_player_fbref',  COUNT(*) FROM Bridge_Player_FBref
        UNION ALL SELECT 'bridge_player_position', COUNT(*) FROM Bridge_Player_Position
        UNION ALL SELECT 'dq_log',               COUNT(*) FROM dq_log
        ORDER BY rows DESC
    """)


def dq_log_summary():
    """Audit trail of data-quality rules applied during ETL."""
    return run_query("""
        SELECT rule_id, rule_name, severity,
               rows_checked, rows_failed,
               ROUND(100.0 * rows_failed / NULLIF(rows_checked, 0), 2) AS pct_failed
        FROM dq_log
        ORDER BY rule_id
    """)


# ─── Signing-engine queries ─────────────────────────────────────────────────

def player_list_for_search():
    """All FBref-matched players for the autocomplete picker."""
    return run_query("""
        SELECT DISTINCT
            dp.player_sk,
            dp.name || ' (' || dp.primary_position || ', '
                    || COALESCE(dctry.country_name, '?') || ')' AS display
        FROM Dim_Player dp
        JOIN Fact_PlayerSeason fps ON dp.player_sk = fps.player_sk
        LEFT JOIN Dim_Country  dctry ON dp.country_sk = dctry.country_sk
        WHERE fps.fbref_mp IS NOT NULL
        ORDER BY display
    """)


def player_profile(player_sk: int):
    """Latest-season stat fingerprint for the target player."""
    return run_query("""
        SELECT
            dp.name,
            dp.primary_position AS position,
            dctry.country_name  AS nationality,
            DATE_DIFF('year', dp.date_of_birth, MAKE_DATE(2025, 7, 1)) AS age,
            ROUND(dp.market_value_in_eur / 1e6, 1) AS value_m_eur,
            dc.name             AS current_club,
            dcomp.name          AS league,
            fps.fbref_goals     AS goals,
            fps.fbref_assists   AS assists,
            fps.fbref_minutes   AS minutes,
            fps.goals_per90,
            fps.assists_per90,
            fps.ga_per90
        FROM Dim_Player dp
        JOIN Fact_PlayerSeason fps ON dp.player_sk = fps.player_sk
        JOIN Dim_Club          dc  ON fps.club_sk = dc.club_sk
        JOIN Dim_Competition   dcomp ON fps.competition_sk = dcomp.competition_sk
        JOIN Dim_Season        ds  ON fps.season_sk = ds.season_sk
        LEFT JOIN Dim_Country  dctry ON dp.country_sk = dctry.country_sk
        WHERE dp.player_sk = ?
          AND ds.tm_season = '2024'
          AND fps.fbref_minutes >= 500
        ORDER BY fps.fbref_minutes DESC
        LIMIT 1
    """, (player_sk,))


def similar_players(player_sk: int, n: int = 10):
    """
    Find similar players via euclidean-distance similarity on per-90 stats.
    Excludes the target itself, and limits to players with comparable minutes.

    Returns a DataFrame ranked by similarity (lower distance = more similar).
    """
    return run_query("""
        WITH target AS (
            SELECT
                fps.goals_per90, fps.assists_per90, fps.ga_per90,
                dp.primary_position AS pos
            FROM Fact_PlayerSeason fps
            JOIN Dim_Player dp ON fps.player_sk = dp.player_sk
            JOIN Dim_Season ds ON fps.season_sk = ds.season_sk
            WHERE fps.player_sk = ?
              AND ds.tm_season = '2024'
              AND fps.fbref_minutes >= 500
            LIMIT 1
        ),
        candidates AS (
            SELECT
                dp.player_sk,
                dp.name,
                dp.primary_position AS position,
                dctry.country_name  AS nationality,
                DATE_DIFF('year', dp.date_of_birth, MAKE_DATE(2025, 7, 1)) AS age,
                ROUND(dp.market_value_in_eur / 1e6, 1) AS value_m_eur,
                dc.name             AS club,
                dcomp.name          AS league,
                fps.fbref_goals     AS goals,
                fps.fbref_assists   AS assists,
                fps.fbref_minutes   AS minutes,
                fps.goals_per90,
                fps.assists_per90,
                fps.ga_per90,
                -- euclidean distance on the three per-90 metrics
                SQRT(
                    POW(fps.goals_per90   - (SELECT goals_per90   FROM target), 2) +
                    POW(fps.assists_per90 - (SELECT assists_per90 FROM target), 2) +
                    POW(fps.ga_per90      - (SELECT ga_per90      FROM target), 2)
                ) AS distance
            FROM Fact_PlayerSeason fps
            JOIN Dim_Player dp    ON fps.player_sk      = dp.player_sk
            JOIN Dim_Club   dc    ON fps.club_sk        = dc.club_sk
            JOIN Dim_Competition dcomp ON fps.competition_sk = dcomp.competition_sk
            JOIN Dim_Season ds    ON fps.season_sk      = ds.season_sk
            LEFT JOIN Dim_Country dctry ON dp.country_sk = dctry.country_sk
            WHERE ds.tm_season = '2024'
              AND fps.fbref_minutes >= 500
              AND fps.player_sk <> ?
              AND dp.primary_position = (SELECT pos FROM target)
        )
        SELECT
            *,
            -- fit score: 0–100, inverted distance
            ROUND(GREATEST(0, 100 - distance * 30), 1) AS fit_score
        FROM candidates
     ORDER BY distance ASC
        LIMIT ?
    """, (player_sk, player_sk, n))


# ─── Barça squad audit ──────────────────────────────────────────────────────

def barca_squad():
    """First-team squad for Barcelona 2024/25 (≥500 minutes filter)."""
    return run_query("""
        SELECT
            dp.name,
            DATE_DIFF('year', dp.date_of_birth, MAKE_DATE(2025, 7, 1)) AS age,
            dp.primary_position AS position,
            dp.sub_position     AS specific_role,
            dp.foot,
            STRING_AGG(DISTINCT bpp.position_code, ',' ORDER BY bpp.position_code) AS fbref_positions,
            ROUND(dp.market_value_in_eur / 1e6, 1)         AS value_m_eur,
            ROUND(dp.highest_market_value_in_eur / 1e6, 1) AS peak_value_m_eur,
            SUM(fps.goals)          AS goals_24_25,
            SUM(fps.assists)        AS assists_24_25,
            SUM(fps.appearances)    AS apps_24_25,
            SUM(fps.minutes_played) AS mins_24_25,
            ROUND(AVG(fps.goals_per90), 2) AS g_per90_24_25
        FROM Dim_Player dp
        JOIN Fact_PlayerSeason fps ON dp.player_sk = fps.player_sk
        JOIN Dim_Club          dc  ON fps.club_sk  = dc.club_sk
        JOIN Dim_Season        ds  ON fps.season_sk = ds.season_sk
        LEFT JOIN Bridge_Player_Position bpp ON dp.player_sk = bpp.player_sk
        WHERE dc.club_id = 131
          AND ds.tm_season = '2024'
        GROUP BY dp.player_sk, dp.name, dp.date_of_birth, dp.primary_position,
                 dp.sub_position, dp.foot, dp.market_value_in_eur, dp.highest_market_value_in_eur
        HAVING SUM(fps.minutes_played) >= 500
        ORDER BY position, age
    """)


def barca_position_gap():
    """
    Aggregate Barça's squad by position group with a 'verdict' column flagging
    thin/aged/no-youth gaps. Returns one row per position group.
    """
    return run_query("""
        WITH squad AS (
            SELECT
                dp.player_sk,
                DATE_DIFF('year', dp.date_of_birth, MAKE_DATE(2025, 7, 1)) AS age,
                dp.market_value_in_eur,
                CASE
                    WHEN dp.primary_position = 'Goalkeeper' THEN '1_GK'
                    WHEN dp.primary_position = 'Defender'   THEN '2_DEF'
                    WHEN dp.primary_position = 'Midfield'   THEN '3_MID'
                    WHEN dp.primary_position = 'Attack'     THEN '4_ATT'
                    ELSE '5_OTHER'
                END AS pos_group
            FROM Dim_Player dp
            JOIN Fact_PlayerSeason fps ON dp.player_sk = fps.player_sk
            JOIN Dim_Club          dc  ON fps.club_sk  = dc.club_sk
            JOIN Dim_Season        ds  ON fps.season_sk = ds.season_sk
            WHERE dc.club_id = 131
              AND ds.tm_season = '2024'
            GROUP BY dp.player_sk, dp.date_of_birth, dp.primary_position, dp.market_value_in_eur
            HAVING SUM(fps.minutes_played) >= 500
        )
        SELECT
            pos_group,
            COUNT(*)                                     AS n_players,
            ROUND(AVG(age), 1)                           AS avg_age,
            SUM(CASE WHEN age >= 30 THEN 1 ELSE 0 END)   AS players_30_plus,
            SUM(CASE WHEN age <= 23 THEN 1 ELSE 0 END)   AS players_under_23,
            ROUND(AVG(market_value_in_eur) / 1e6, 1)     AS avg_value_m_eur,
            CASE
                WHEN COUNT(*) < 3                                        THEN '⚠ THIN (<3 players)'
                WHEN AVG(age) >= 30                                      THEN '⚠ AGED (avg ≥30)'
                WHEN SUM(CASE WHEN age <= 23 THEN 1 ELSE 0 END) = 0
                     AND pos_group != '1_GK'                              THEN '⚠ NO YOUTH'
                WHEN SUM(CASE WHEN age >= 30 THEN 1 ELSE 0 END) >= COUNT(*) / 2.0
                                                                          THEN '⚠ HALF SQUAD 30+'
                ELSE '✓ healthy'
            END AS verdict
        FROM squad
        GROUP BY pos_group
        ORDER BY pos_group
    """)


def barca_signing_recommendations(target_position: str, max_value_m: int = 60):
    """
    Recommend signings for a given position group (TM's primary_position).
    Filters: under-25, in Barça's realistic budget band, FBref-matched, ≥900 mins.
    """
    return run_query("""
        SELECT
            dp.name,
            dctry.country_name AS nationality,
            DATE_DIFF('year', dp.date_of_birth, MAKE_DATE(2025, 7, 1)) AS age,
            dp.primary_position AS position,
            STRING_AGG(DISTINCT bpp.position_code, ',') AS fbref_pos,
            dc.name    AS current_club,
            dcomp.name AS league,
            ROUND(dp.market_value_in_eur / 1e6, 1)      AS value_m_eur,
            fps.fbref_goals,
            fps.fbref_assists,
            (fps.fbref_goals + fps.fbref_assists)       AS ga,
            ROUND(fps.fbref_minutes / 90.0, 1)          AS nineties,
            fps.goals_per90,
            fps.assists_per90,
            fps.ga_per90,
            ROUND(
                (fps.fbref_goals + fps.fbref_assists)
                / NULLIF(dp.market_value_in_eur / 1e6, 0), 2
            ) AS ga_per_m_eur,
            fts.final_position AS club_finish_24_25
        FROM Fact_PlayerSeason fps
        JOIN Dim_Player     dp    ON fps.player_sk      = dp.player_sk
        JOIN Dim_Country    dctry ON fps.country_sk     = dctry.country_sk
        JOIN Dim_Club       dc    ON fps.club_sk        = dc.club_sk
        JOIN Dim_Competition dcomp ON fps.competition_sk = dcomp.competition_sk
        JOIN Dim_Season     ds    ON fps.season_sk      = ds.season_sk
        JOIN Bridge_Player_Position bpp
                              ON dp.player_sk = bpp.player_sk
                             AND bpp.position_order = 1
        LEFT JOIN Fact_TeamSeason fts
                              ON fts.club_sk        = fps.club_sk
                             AND fts.season_sk      = fps.season_sk
                             AND fts.competition_sk = fps.competition_sk
        WHERE ds.tm_season = '2024'
          AND fps.fbref_mp IS NOT NULL
          AND fps.fbref_minutes >= 900
          AND DATE_DIFF('year', dp.date_of_birth, MAKE_DATE(2025, 7, 1)) <= 25
          AND dp.market_value_in_eur BETWEEN 5000000 AND (? * 1000000)
          AND dc.club_id != 131
          AND dp.primary_position = ?
        GROUP BY fps.player_sk, dp.name, dctry.country_name, dp.date_of_birth,
                 dp.primary_position, dc.name, dcomp.name, dp.market_value_in_eur,
                 fps.fbref_goals, fps.fbref_assists, fps.fbref_minutes,
                 fps.goals_per90, fps.assists_per90, fps.ga_per90, fts.final_position
        ORDER BY
            CASE WHEN ? = 'Defender' THEN fps.fbref_minutes ELSE NULL END DESC NULLS LAST,
            fps.ga_per90 DESC NULLS LAST
        LIMIT 20
    """, (max_value_m, target_position, target_position))


# ─── Foreign vs Domestic queries ───────────────────────────────────────────

def foreign_domestic_per90(start_year: int = 2018, end_year: int = 2024):
    """Per-90 performance comparison of foreign vs domestic players by league and position."""
    return run_query("""
        SELECT
            dcomp.name                           AS league,
            fps.is_foreign,
            bpp.position_code                    AS position,
            COUNT(DISTINCT fps.player_sk)        AS n_players,
            ROUND(AVG(fps.goals_per90), 3)       AS avg_goals_per90,
            ROUND(AVG(fps.assists_per90), 3)     AS avg_assists_per90,
            ROUND(AVG(fps.ga_per90), 3)          AS avg_ga_per90,
            ROUND(AVG(fps.fbref_minutes), 0)     AS avg_minutes
        FROM Fact_PlayerSeason fps
        JOIN Dim_Competition dcomp ON fps.competition_sk = dcomp.competition_sk
        JOIN Dim_Season      ds    ON fps.season_sk      = ds.season_sk
        JOIN Dim_Player      dp    ON fps.player_sk      = dp.player_sk
        LEFT JOIN Bridge_Player_Position bpp ON dp.player_sk = bpp.player_sk
                                            AND bpp.position_order = 1
        WHERE fps.fbref_minutes >= 500
          AND fps.fbref_mp IS NOT NULL
          AND fps.is_foreign IS NOT NULL
          AND ds.start_year BETWEEN ? AND ?
        GROUP BY dcomp.name, fps.is_foreign, bpp.position_code
        ORDER BY dcomp.name, fps.is_foreign
    """, (start_year, end_year))


def foreign_proportion_by_season():
    """Percentage of foreign players per league per season."""
    return run_query("""
        SELECT
            dcomp.name                           AS league,
            ds.season_label,
            ds.start_year,
            COUNT(DISTINCT fps.player_sk)        AS total_players,
            COUNT(DISTINCT CASE WHEN fps.is_foreign THEN fps.player_sk END) AS foreign_count,
            ROUND(100.0 * COUNT(DISTINCT CASE WHEN fps.is_foreign THEN fps.player_sk END)
                  / NULLIF(COUNT(DISTINCT fps.player_sk), 0), 1) AS foreign_pct
        FROM Fact_PlayerSeason fps
        JOIN Dim_Competition dcomp ON fps.competition_sk = dcomp.competition_sk
        JOIN Dim_Season      ds    ON fps.season_sk      = ds.season_sk
        WHERE fps.minutes_played >= 450
          AND fps.is_foreign IS NOT NULL
        GROUP BY dcomp.name, ds.season_label, ds.start_year
        ORDER BY dcomp.name, ds.start_year
    """)


def foreign_transfer_cost(start_year: int = 2018, end_year: int = 2024):
    """Average transfer fee for foreign vs domestic signings by league."""
    return run_query("""
        SELECT
            dcomp.name                           AS league,
            fps.is_foreign,
            COUNT(DISTINCT tpm.player_sk)        AS n_transfers,
            ROUND(AVG(tpm.fee_eur) / 1e6, 2)    AS avg_fee_m_eur,
            ROUND(MEDIAN(tpm.fee_eur) / 1e6, 2)  AS median_fee_m_eur
        FROM Transfer_PlayerMove tpm
        JOIN Dim_Player      dp    ON tpm.player_sk    = dp.player_sk
        JOIN Dim_Club        dc    ON tpm.to_club_sk   = dc.club_sk
        JOIN Dim_Competition dcomp ON dc.domestic_competition_id = dcomp.competition_id
        JOIN Fact_PlayerSeason fps ON fps.player_sk     = tpm.player_sk
                                  AND fps.club_sk       = tpm.to_club_sk
        WHERE tpm.fee_eur > 0
          AND fps.is_foreign IS NOT NULL
          AND EXTRACT(YEAR FROM tpm.transfer_date) BETWEEN ? AND ?
        GROUP BY dcomp.name, fps.is_foreign
        ORDER BY dcomp.name, fps.is_foreign
    """, (start_year, end_year))


# ─── Career Patterns queries ──────────────────────────────────────────────

def peak_age_performance():
    """G+A per 90 by age and position for peak-age curve analysis."""
    return run_query("""
        SELECT
            dp.primary_position                  AS position,
            DATE_DIFF('year', dp.date_of_birth,
                      MAKE_DATE(ds.start_year + 1, 1, 1)) AS age,
            COUNT(DISTINCT fps.player_sk)        AS n_players,
            ROUND(AVG(fps.goals_per90), 3)       AS avg_goals_per90,
            ROUND(AVG(fps.assists_per90), 3)     AS avg_assists_per90,
            ROUND(AVG(fps.ga_per90), 3)          AS avg_ga_per90,
            ROUND(STDDEV(fps.ga_per90), 3)       AS std_ga_per90
        FROM Fact_PlayerSeason fps
        JOIN Dim_Player  dp ON fps.player_sk = dp.player_sk
        JOIN Dim_Season  ds ON fps.season_sk = ds.season_sk
        WHERE fps.fbref_minutes >= 500
          AND fps.fbref_mp IS NOT NULL
          AND dp.date_of_birth IS NOT NULL
          AND dp.primary_position != 'Missing'
        GROUP BY dp.primary_position, age
        HAVING COUNT(DISTINCT fps.player_sk) >= 5
        ORDER BY dp.primary_position, age
    """)


def career_mobility(start_year: int = 2018, end_year: int = 2024):
    """Player mobility classification (Settler/Mover/Nomad) vs performance across all seasons."""
    return run_query("""
        WITH player_club_count AS (
            SELECT
                player_sk,
                COUNT(DISTINCT to_club_sk) AS n_clubs
            FROM Transfer_PlayerMove
            WHERE to_club_sk IS NOT NULL
            GROUP BY player_sk
        ),
        classified AS (
            SELECT
                pcc.player_sk,
                pcc.n_clubs,
                CASE
                    WHEN pcc.n_clubs <= 2 THEN 'Settler (1-2 clubs)'
                    WHEN pcc.n_clubs <= 4 THEN 'Mover (3-4 clubs)'
                    ELSE 'Nomad (5+ clubs)'
                END AS mobility_type
            FROM player_club_count pcc
        )
        SELECT
            c.mobility_type,
            dp.primary_position                  AS position,
            ds.season_label,
            COUNT(DISTINCT fps.player_sk)        AS n_players,
            ROUND(AVG(fps.goals_per90), 3)       AS avg_goals_per90,
            ROUND(AVG(fps.assists_per90), 3)     AS avg_assists_per90,
            ROUND(AVG(fps.ga_per90), 3)          AS avg_ga_per90,
            ROUND(AVG(c.n_clubs), 1)             AS avg_clubs,
            ROUND(AVG(dp.market_value_in_eur) / 1e6, 2) AS avg_value_m_eur
        FROM classified c
        JOIN Fact_PlayerSeason fps ON c.player_sk = fps.player_sk
        JOIN Dim_Player        dp  ON fps.player_sk = dp.player_sk
        JOIN Dim_Season        ds  ON fps.season_sk = ds.season_sk
        WHERE fps.fbref_minutes >= 500
          AND fps.fbref_mp IS NOT NULL
          AND dp.primary_position != 'Missing'
          AND ds.start_year BETWEEN ? AND ?
        GROUP BY c.mobility_type, dp.primary_position, ds.season_label
        ORDER BY c.mobility_type, dp.primary_position
    """, (start_year, end_year))


def transfer_value_by_age():
    """Average transfer fee by player age at time of transfer."""
    return run_query("""
        SELECT
            DATE_DIFF('year', dp.date_of_birth, tpm.transfer_date) AS age_at_transfer,
            dp.primary_position                  AS position,
            COUNT(*)                             AS n_transfers,
            ROUND(AVG(tpm.fee_eur) / 1e6, 2)    AS avg_fee_m_eur,
            ROUND(MEDIAN(tpm.fee_eur) / 1e6, 2) AS median_fee_m_eur,
            ROUND(AVG(tpm.market_value_eur) / 1e6, 2) AS avg_market_value_m_eur
        FROM Transfer_PlayerMove tpm
        JOIN Dim_Player dp ON tpm.player_sk = dp.player_sk
        WHERE tpm.fee_eur > 0
          AND dp.date_of_birth IS NOT NULL
          AND tpm.transfer_date IS NOT NULL
          AND dp.primary_position != 'Missing'
        GROUP BY age_at_transfer, dp.primary_position
        HAVING COUNT(*) >= 3
        ORDER BY age_at_transfer
    """)


def career_moves_distribution():
    """Distribution of number of career moves across players."""
    return run_query("""
        SELECT
            n_moves,
            COUNT(*) AS n_players
        FROM (
            SELECT player_sk, COUNT(*) AS n_moves
            FROM Transfer_PlayerMove
            WHERE to_club_sk IS NOT NULL
            GROUP BY player_sk
        )
        GROUP BY n_moves
        ORDER BY n_moves
    """)


# ─── Club Strategy queries ────────────────────────────────────────────────

def club_spend_vs_position(start_year: int = 2018, end_year: int = 2024):
    """Net spend per club-season with league position for scatter analysis."""
    return run_query("""
        WITH club_season_spend AS (
            SELECT
                tpm.to_club_sk                   AS club_sk,
                EXTRACT(YEAR FROM tpm.transfer_date) AS transfer_year,
                SUM(tpm.fee_eur)                 AS total_bought
            FROM Transfer_PlayerMove tpm
            WHERE tpm.fee_eur > 0
              AND tpm.transfer_date IS NOT NULL
            GROUP BY tpm.to_club_sk, EXTRACT(YEAR FROM tpm.transfer_date)
        ),
        club_season_sold AS (
            SELECT
                tpm.from_club_sk                 AS club_sk,
                EXTRACT(YEAR FROM tpm.transfer_date) AS transfer_year,
                SUM(tpm.fee_eur)                 AS total_sold
            FROM Transfer_PlayerMove tpm
            WHERE tpm.fee_eur > 0
              AND tpm.transfer_date IS NOT NULL
            GROUP BY tpm.from_club_sk, EXTRACT(YEAR FROM tpm.transfer_date)
        )
        SELECT
            dc.name                              AS club,
            dcomp.name                           AS league,
            ds.season_label,
            ds.start_year,
            fts.final_position,
            fts.points,
            fts.goal_difference,
            fts.squad_size,
            fts.average_age,
            ROUND(COALESCE(b.total_bought, 0) / 1e6, 1) AS bought_m_eur,
            ROUND(COALESCE(s.total_sold, 0) / 1e6, 1)   AS sold_m_eur,
            ROUND((COALESCE(b.total_bought, 0) - COALESCE(s.total_sold, 0)) / 1e6, 1) AS net_spend_m_eur
        FROM Fact_TeamSeason fts
        JOIN Dim_Club        dc    ON fts.club_sk        = dc.club_sk
        JOIN Dim_Competition dcomp ON fts.competition_sk = dcomp.competition_sk
        JOIN Dim_Season      ds    ON fts.season_sk      = ds.season_sk
        LEFT JOIN club_season_spend b ON b.club_sk = fts.club_sk AND b.transfer_year = ds.start_year
        LEFT JOIN club_season_sold  s ON s.club_sk = fts.club_sk AND s.transfer_year = ds.start_year
        WHERE ds.start_year BETWEEN ? AND ?
        ORDER BY dcomp.name, ds.start_year, fts.final_position
    """, (start_year, end_year))


def squad_composition_performance():
    """Squad age, size, and performance data from Fact_TeamSeason."""
    return run_query("""
        SELECT
            dc.name                              AS club,
            dcomp.name                           AS league,
            ds.season_label,
            ds.start_year,
            fts.final_position,
            fts.points,
            fts.average_age,
            fts.squad_size,
            fts.goal_difference,
            fts.goals_for,
            fts.goals_against
        FROM Fact_TeamSeason fts
        JOIN Dim_Club        dc    ON fts.club_sk        = dc.club_sk
        JOIN Dim_Competition dcomp ON fts.competition_sk = dcomp.competition_sk
        JOIN Dim_Season      ds    ON fts.season_sk      = ds.season_sk
        ORDER BY dcomp.name, ds.start_year, fts.final_position
    """)


def club_youth_vs_established(start_year: int = 2018, end_year: int = 2024):
    """Club transfer strategy: % young (<23) vs established signings and resulting league finish."""
    return run_query("""
        WITH incoming AS (
            SELECT
                tpm.to_club_sk                   AS club_sk,
                EXTRACT(YEAR FROM tpm.transfer_date) AS transfer_year,
                DATE_DIFF('year', dp.date_of_birth, tpm.transfer_date) AS age_at_signing,
                tpm.fee_eur
            FROM Transfer_PlayerMove tpm
            JOIN Dim_Player dp ON tpm.player_sk = dp.player_sk
            WHERE tpm.fee_eur > 0
              AND dp.date_of_birth IS NOT NULL
              AND tpm.transfer_date IS NOT NULL
        ),
        club_strategy AS (
            SELECT
                club_sk,
                transfer_year,
                COUNT(*)                                     AS total_signings,
                SUM(CASE WHEN age_at_signing < 23 THEN 1 ELSE 0 END) AS young_signings,
                SUM(CASE WHEN age_at_signing >= 23 THEN 1 ELSE 0 END) AS established_signings,
                ROUND(100.0 * SUM(CASE WHEN age_at_signing < 23 THEN 1 ELSE 0 END)
                      / COUNT(*), 1)                          AS pct_young,
                ROUND(AVG(age_at_signing), 1)                AS avg_signing_age,
                ROUND(SUM(fee_eur) / 1e6, 1)                AS total_spend_m_eur
            FROM incoming
            GROUP BY club_sk, transfer_year
            HAVING COUNT(*) >= 2
        )
        SELECT
            dc.name                              AS club,
            dcomp.name                           AS league,
            ds.season_label,
            cs.transfer_year                     AS start_year,
            cs.total_signings,
            cs.young_signings,
            cs.established_signings,
            cs.pct_young,
            cs.avg_signing_age,
            cs.total_spend_m_eur,
            fts.final_position,
            fts.points,
            fts.goal_difference
        FROM club_strategy cs
        JOIN Dim_Club        dc    ON cs.club_sk = dc.club_sk
        JOIN Dim_Competition dcomp ON dc.domestic_competition_id = dcomp.competition_id
        JOIN Dim_Season      ds    ON cs.transfer_year = ds.start_year
        LEFT JOIN Fact_TeamSeason fts ON fts.club_sk = cs.club_sk
                                     AND fts.season_sk = ds.season_sk
        WHERE cs.transfer_year BETWEEN ? AND ?
        ORDER BY dcomp.name, cs.transfer_year, fts.final_position
    """, (start_year, end_year))


# ─── Transfer Market Trends queries ───────────────────────────────────────

def transfer_volume_by_season():
    """Transfer volume and total spending per league per season."""
    return run_query("""
        SELECT
            dcomp.name                           AS league,
            ds.season_label,
            ds.start_year,
            COUNT(*)                             AS n_transfers,
            SUM(CASE WHEN tpm.fee_eur > 0 THEN 1 ELSE 0 END) AS paid_transfers,
            SUM(CASE WHEN tpm.fee_eur IS NULL OR tpm.fee_eur = 0 THEN 1 ELSE 0 END) AS free_transfers,
            ROUND(COALESCE(SUM(tpm.fee_eur), 0) / 1e6, 1) AS total_spend_m_eur,
            ROUND(AVG(CASE WHEN tpm.fee_eur > 0 THEN tpm.fee_eur END) / 1e6, 2) AS avg_fee_m_eur,
            ROUND(MAX(tpm.fee_eur) / 1e6, 1)    AS max_fee_m_eur
        FROM Transfer_PlayerMove tpm
        JOIN Dim_Club        dc    ON tpm.to_club_sk = dc.club_sk
        JOIN Dim_Competition dcomp ON dc.domestic_competition_id = dcomp.competition_id
        JOIN Dim_Season      ds    ON EXTRACT(YEAR FROM tpm.transfer_date) = ds.start_year
        WHERE tpm.transfer_date IS NOT NULL
        GROUP BY dcomp.name, ds.season_label, ds.start_year
        ORDER BY dcomp.name, ds.start_year
    """)


def top_transfers_by_season(start_year: int = 2018, end_year: int = 2024):
    """Top transfers by fee in each season."""
    return run_query("""
        SELECT
            dp.name                              AS player,
            dp.primary_position                  AS position,
            dc_from.name                         AS from_club,
            dc_to.name                           AS to_club,
            dcomp.name                           AS to_league,
            ds.season_label,
            ds.start_year,
            ROUND(tpm.fee_eur / 1e6, 1)          AS fee_m_eur,
            DATE_DIFF('year', dp.date_of_birth, tpm.transfer_date) AS age_at_transfer
        FROM Transfer_PlayerMove tpm
        JOIN Dim_Player      dp      ON tpm.player_sk    = dp.player_sk
        JOIN Dim_Club        dc_from ON tpm.from_club_sk = dc_from.club_sk
        JOIN Dim_Club        dc_to   ON tpm.to_club_sk   = dc_to.club_sk
        JOIN Dim_Competition dcomp   ON dc_to.domestic_competition_id = dcomp.competition_id
        JOIN Dim_Season      ds      ON EXTRACT(YEAR FROM tpm.transfer_date) = ds.start_year
        WHERE tpm.fee_eur > 0
          AND tpm.transfer_date IS NOT NULL
          AND ds.start_year BETWEEN ? AND ?
        ORDER BY tpm.fee_eur DESC
        LIMIT 50
    """, (start_year, end_year))


def transfer_fee_inflation():
    """Year-over-year average transfer fee trend across all leagues."""
    return run_query("""
        SELECT
            EXTRACT(YEAR FROM tpm.transfer_date) AS transfer_year,
            COUNT(*)                             AS n_paid_transfers,
            ROUND(AVG(tpm.fee_eur) / 1e6, 2)    AS avg_fee_m_eur,
            ROUND(MEDIAN(tpm.fee_eur) / 1e6, 2)  AS median_fee_m_eur,
            ROUND(SUM(tpm.fee_eur) / 1e6, 1)    AS total_spend_m_eur,
            ROUND(PERCENTILE_CONT(0.75) WITHIN GROUP (ORDER BY tpm.fee_eur) / 1e6, 2) AS p75_fee_m_eur,
            ROUND(PERCENTILE_CONT(0.90) WITHIN GROUP (ORDER BY tpm.fee_eur) / 1e6, 2) AS p90_fee_m_eur
        FROM Transfer_PlayerMove tpm
        WHERE tpm.fee_eur > 0
          AND tpm.transfer_date IS NOT NULL
        GROUP BY EXTRACT(YEAR FROM tpm.transfer_date)
        HAVING COUNT(*) >= 10
        ORDER BY transfer_year
    """)


# ─── Executive Summary queries ────────────────────────────────────────────

def league_overview_stats():
    """High-level stats per league for the executive summary."""
    return run_query("""
        SELECT
            dcomp.name                           AS league,
            COUNT(DISTINCT dp.player_sk)         AS total_players,
            COUNT(DISTINCT dc.club_sk)           AS total_clubs,
            ROUND(AVG(CASE WHEN fps.fbref_mp IS NOT NULL THEN fps.ga_per90 END), 3) AS avg_ga_per90,
            ROUND(AVG(CASE WHEN fps.is_foreign THEN 1.0 ELSE 0.0 END) * 100, 1) AS foreign_pct,
            SUM(fps.goals)                       AS total_goals,
            SUM(fps.assists)                     AS total_assists
        FROM Fact_PlayerSeason fps
        JOIN Dim_Player      dp    ON fps.player_sk      = dp.player_sk
        JOIN Dim_Club        dc    ON fps.club_sk        = dc.club_sk
        JOIN Dim_Competition dcomp ON fps.competition_sk = dcomp.competition_sk
        JOIN Dim_Season      ds    ON fps.season_sk      = ds.season_sk
        WHERE ds.tm_season = '2024'
          AND fps.is_foreign IS NOT NULL
        GROUP BY dcomp.name
        ORDER BY dcomp.name
    """)


# ─── League Competitiveness queries ──────────────────────────────────────

def league_competitiveness_by_season():
    """Points spread, goal stats, and competitive balance per league per season."""
    return run_query("""
        SELECT
            dcomp.name                            AS league,
            ds.season_label,
            ds.start_year,
            COUNT(*)                              AS n_clubs,
            MAX(fts.points)                       AS max_points,
            MIN(fts.points)                       AS min_points,
            MAX(fts.points) - MIN(fts.points)     AS points_range,
            ROUND(STDDEV(fts.points), 1)          AS points_std,
            SUM(fts.goals_for)                    AS total_goals,
            ROUND(AVG(fts.goals_for), 1)          AS avg_goals_for,
            ROUND(AVG(fts.goals_against), 1)      AS avg_goals_against,
            MAX(fts.goals_for)                    AS most_goals,
            MIN(fts.goals_for)                    AS fewest_goals,
            ROUND(AVG(fts.wins), 1)               AS avg_wins,
            ROUND(AVG(fts.losses), 1)             AS avg_losses
        FROM Fact_TeamSeason fts
        JOIN Dim_Competition dcomp ON fts.competition_sk = dcomp.competition_sk
        JOIN Dim_Season      ds    ON fts.season_sk      = ds.season_sk
        GROUP BY dcomp.name, ds.season_label, ds.start_year
        ORDER BY dcomp.name, ds.start_year
    """)


def league_top_bottom_clubs():
    """Top and bottom 3 clubs per league per season for dominance analysis."""
    return run_query("""
        SELECT
            dcomp.name                         AS league,
            ds.season_label,
            ds.start_year,
            dc.name                            AS club,
            fts.final_position,
            fts.points,
            fts.wins,
            fts.draws,
            fts.losses,
            fts.goals_for,
            fts.goals_against,
            fts.goal_difference
        FROM Fact_TeamSeason fts
        JOIN Dim_Club        dc    ON fts.club_sk        = dc.club_sk
        JOIN Dim_Competition dcomp ON fts.competition_sk = dcomp.competition_sk
        JOIN Dim_Season      ds    ON fts.season_sk      = ds.season_sk
        ORDER BY dcomp.name, ds.start_year, fts.final_position
    """)


def league_discipline_by_season():
    """Yellow and red card totals per league per season."""
    return run_query("""
        SELECT
            dcomp.name                           AS league,
            ds.season_label,
            ds.start_year,
            SUM(fps.yellow_cards)                AS total_yellows,
            SUM(fps.red_cards)                   AS total_reds,
            COUNT(DISTINCT fps.player_sk)        AS n_players,
            ROUND(AVG(fps.yellow_cards), 2)      AS avg_yellow_per_player,
            ROUND(AVG(fps.red_cards), 3)         AS avg_red_per_player,
            ROUND(SUM(fps.yellow_cards) * 1.0 / NULLIF(COUNT(DISTINCT fts.team_season_sk), 0), 1) AS yellows_per_match
        FROM Fact_PlayerSeason fps
        JOIN Dim_Competition dcomp ON fps.competition_sk = dcomp.competition_sk
        JOIN Dim_Season      ds    ON fps.season_sk      = ds.season_sk
        LEFT JOIN Fact_TeamSeason fts ON fts.competition_sk = fps.competition_sk
                                    AND fts.season_sk = fps.season_sk
        WHERE fps.yellow_cards IS NOT NULL
        GROUP BY dcomp.name, ds.season_label, ds.start_year
        ORDER BY dcomp.name, ds.start_year
    """)


def champions_over_seasons():
    """League champions (position=1) across all seasons."""
    return run_query("""
        SELECT
            dcomp.name                         AS league,
            ds.season_label,
            ds.start_year,
            dc.name                            AS champion,
            fts.points,
            fts.wins,
            fts.goals_for,
            fts.goal_difference,
            ROUND(fts.average_age, 1)          AS squad_avg_age,
            fts.squad_size
        FROM Fact_TeamSeason fts
        JOIN Dim_Club        dc    ON fts.club_sk        = dc.club_sk
        JOIN Dim_Competition dcomp ON fts.competition_sk = dcomp.competition_sk
        JOIN Dim_Season      ds    ON fts.season_sk      = ds.season_sk
        WHERE fts.final_position = 1
        ORDER BY dcomp.name, ds.start_year
    """)


# ─── Talent Pipeline queries ──────────────────────────────────────────────

def talent_origin_by_league(start_year: int = 2018, end_year: int = 2024):
    """Player nationality distribution by destination league and season."""
    return run_query("""
        SELECT
            dcomp.name                           AS league,
            dctry.country_name                   AS nationality,
            dctry.confederation,
            ds.season_label,
            ds.start_year,
            COUNT(DISTINCT fps.player_sk)        AS n_players,
            ROUND(AVG(fps.minutes_played), 0)    AS avg_minutes,
            ROUND(AVG(fps.ga_per90), 3)          AS avg_ga_per90
        FROM Fact_PlayerSeason fps
        JOIN Dim_Competition dcomp ON fps.competition_sk = dcomp.competition_sk
        JOIN Dim_Season      ds    ON fps.season_sk      = ds.season_sk
        JOIN Dim_Country     dctry ON fps.country_sk     = dctry.country_sk
        WHERE fps.minutes_played >= 450
          AND ds.start_year BETWEEN ? AND ?
        GROUP BY dcomp.name, dctry.country_name, dctry.confederation, ds.season_label, ds.start_year
        ORDER BY dcomp.name, n_players DESC
    """, (start_year, end_year))


def confederation_breakdown(start_year: int = 2018, end_year: int = 2024):
    """Player distribution across leagues grouped by confederation of origin."""
    return run_query("""
        SELECT
            dcomp.name                           AS league,
            dctry.confederation,
            ds.start_year,
            COUNT(DISTINCT fps.player_sk)        AS n_players,
            ROUND(AVG(fps.ga_per90), 3)          AS avg_ga_per90,
            ROUND(AVG(fps.minutes_played), 0)    AS avg_minutes
        FROM Fact_PlayerSeason fps
        JOIN Dim_Competition dcomp ON fps.competition_sk = dcomp.competition_sk
        JOIN Dim_Season      ds    ON fps.season_sk      = ds.season_sk
        JOIN Dim_Country     dctry ON fps.country_sk     = dctry.country_sk
        WHERE fps.minutes_played >= 450
          AND ds.start_year BETWEEN ? AND ?
        GROUP BY dcomp.name, dctry.confederation, ds.start_year
        ORDER BY dcomp.name, n_players DESC
    """, (start_year, end_year))


def top_supplying_countries(league: str = None, start_year: int = 2018, end_year: int = 2024):
    """Top 20 countries supplying players to Big Five leagues."""
    if league and league != "All":
        return run_query("""
            SELECT
                dctry.country_name                   AS nationality,
                dctry.confederation,
                COUNT(DISTINCT fps.player_sk)        AS n_players,
                COUNT(DISTINCT fps.player_season_sk) AS player_seasons,
                ROUND(AVG(fps.minutes_played), 0)    AS avg_minutes,
                ROUND(AVG(fps.ga_per90), 3)          AS avg_ga_per90
            FROM Fact_PlayerSeason fps
            JOIN Dim_Competition dcomp ON fps.competition_sk = dcomp.competition_sk
            JOIN Dim_Season      ds    ON fps.season_sk      = ds.season_sk
            JOIN Dim_Country     dctry ON fps.country_sk     = dctry.country_sk
            WHERE fps.minutes_played >= 450
              AND ds.start_year BETWEEN ? AND ?
              AND dcomp.name = ?
            GROUP BY dctry.country_name, dctry.confederation
            ORDER BY n_players DESC
            LIMIT 20
        """, (start_year, end_year, league))
    else:
        return run_query("""
            SELECT
                dctry.country_name                   AS nationality,
                dctry.confederation,
                COUNT(DISTINCT fps.player_sk)        AS n_players,
                COUNT(DISTINCT fps.player_season_sk) AS player_seasons,
                ROUND(AVG(fps.minutes_played), 0)    AS avg_minutes,
                ROUND(AVG(fps.ga_per90), 3)          AS avg_ga_per90
            FROM Fact_PlayerSeason fps
            JOIN Dim_Competition dcomp ON fps.competition_sk = dcomp.competition_sk
            JOIN Dim_Season      ds    ON fps.season_sk      = ds.season_sk
            JOIN Dim_Country     dctry ON fps.country_sk     = dctry.country_sk
            WHERE fps.minutes_played >= 450
              AND ds.start_year BETWEEN ? AND ?
            GROUP BY dctry.country_name, dctry.confederation
            ORDER BY n_players DESC
            LIMIT 25
        """, (start_year, end_year))


def country_pipeline_heatmap(start_year: int = 2018, end_year: int = 2024):
    """Country x League player count matrix for heatmap visualisation."""
    return run_query("""
        SELECT
            dctry.country_name                   AS nationality,
            dcomp.name                           AS league,
            COUNT(DISTINCT fps.player_sk)        AS n_players
        FROM Fact_PlayerSeason fps
        JOIN Dim_Competition dcomp ON fps.competition_sk = dcomp.competition_sk
        JOIN Dim_Season      ds    ON fps.season_sk      = ds.season_sk
        JOIN Dim_Country     dctry ON fps.country_sk     = dctry.country_sk
        WHERE fps.minutes_played >= 450
          AND ds.start_year BETWEEN ? AND ?
        GROUP BY dctry.country_name, dcomp.name
        HAVING COUNT(DISTINCT fps.player_sk) >= 3
        ORDER BY n_players DESC
    """, (start_year, end_year))


# ─── Player Valuation queries ─────────────────────────────────────────────

def market_value_by_age_position(start_year: int = 2018, end_year: int = 2024):
    """Average market value by age and position — multi-season curve."""
    return run_query("""
        SELECT
            dp.primary_position                  AS position,
            DATE_DIFF('year', dp.date_of_birth,
                      MAKE_DATE(ds.start_year + 1, 1, 1)) AS age,
            COUNT(DISTINCT dp.player_sk)         AS n_players,
            ROUND(AVG(dp.market_value_in_eur) / 1e6, 2) AS avg_value_m_eur,
            ROUND(MEDIAN(dp.market_value_in_eur) / 1e6, 2) AS median_value_m_eur,
            ROUND(AVG(dp.highest_market_value_in_eur) / 1e6, 2) AS avg_peak_value_m_eur
        FROM Dim_Player dp
        JOIN Fact_PlayerSeason fps ON dp.player_sk = fps.player_sk
        JOIN Dim_Season        ds  ON fps.season_sk = ds.season_sk
        WHERE dp.market_value_in_eur > 0
          AND dp.date_of_birth IS NOT NULL
          AND dp.primary_position != 'Missing'
          AND ds.start_year BETWEEN ? AND ?
        GROUP BY dp.primary_position, age
        HAVING COUNT(DISTINCT dp.player_sk) >= 5
        ORDER BY dp.primary_position, age
    """, (start_year, end_year))


def value_vs_performance(start_year: int = 2022, end_year: int = 2024):
    """Market value vs on-pitch output for identifying over/under-valued players."""
    return run_query("""
        SELECT
            dp.name,
            dp.primary_position                  AS position,
            dp.sub_position,
            dctry.country_name                   AS nationality,
            DATE_DIFF('year', dp.date_of_birth, MAKE_DATE(2025, 7, 1)) AS age,
            dc.name                              AS club,
            dcomp.name                           AS league,
            ROUND(dp.market_value_in_eur / 1e6, 1) AS value_m_eur,
            ROUND(AVG(fps.ga_per90), 3)          AS avg_ga_per90,
            ROUND(AVG(fps.goals_per90), 3)       AS avg_goals_per90,
            ROUND(AVG(fps.assists_per90), 3)     AS avg_assists_per90,
            ROUND(AVG(fps.fbref_minutes), 0)     AS avg_minutes,
            COUNT(DISTINCT ds.season_sk)         AS seasons
        FROM Dim_Player dp
        JOIN Fact_PlayerSeason fps ON dp.player_sk = fps.player_sk
        JOIN Dim_Club          dc  ON fps.club_sk   = dc.club_sk
        JOIN Dim_Competition dcomp ON fps.competition_sk = dcomp.competition_sk
        JOIN Dim_Season        ds  ON fps.season_sk = ds.season_sk
        LEFT JOIN Dim_Country dctry ON dp.country_sk = dctry.country_sk
        WHERE dp.market_value_in_eur > 0
          AND dp.market_value_in_eur < 300000000
          AND fps.fbref_minutes >= 500
          AND fps.fbref_mp IS NOT NULL
          AND dp.primary_position NOT IN ('Goalkeeper', 'Missing')
          AND ds.start_year BETWEEN ? AND ?
        GROUP BY dp.player_sk, dp.name, dp.primary_position, dp.sub_position,
                 dctry.country_name, dp.date_of_birth, dc.name, dcomp.name,
                 dp.market_value_in_eur
        HAVING COUNT(DISTINCT ds.season_sk) >= 1
        ORDER BY dp.market_value_in_eur DESC
    """, (start_year, end_year))


def value_by_sub_position():
    """Average market value and performance by specific role (sub_position)."""
    return run_query("""
        SELECT
            dp.sub_position,
            dp.primary_position                  AS position_group,
            COUNT(DISTINCT dp.player_sk)         AS n_players,
            ROUND(AVG(dp.market_value_in_eur) / 1e6, 2) AS avg_value_m_eur,
            ROUND(MEDIAN(dp.market_value_in_eur) / 1e6, 2) AS median_value_m_eur,
            ROUND(MAX(dp.market_value_in_eur) / 1e6, 1)    AS max_value_m_eur,
            ROUND(AVG(fps.ga_per90), 3)          AS avg_ga_per90
        FROM Dim_Player dp
        JOIN Fact_PlayerSeason fps ON dp.player_sk = fps.player_sk
        JOIN Dim_Season        ds  ON fps.season_sk = ds.season_sk
        WHERE dp.market_value_in_eur > 0
          AND dp.sub_position IS NOT NULL
          AND fps.fbref_minutes >= 500
          AND fps.fbref_mp IS NOT NULL
          AND ds.tm_season = '2024'
        GROUP BY dp.sub_position, dp.primary_position
        ORDER BY avg_value_m_eur DESC
    """)


def most_valuable_players(position: str = None, min_age: int = 15, max_age: int = 40):
    """Top players by current market value with performance stats."""
    if position and position != "All":
        return run_query("""
            SELECT
                dp.name,
                dp.primary_position              AS position,
                dp.sub_position,
                dctry.country_name               AS nationality,
                DATE_DIFF('year', dp.date_of_birth, MAKE_DATE(2025, 7, 1)) AS age,
                dc.name                          AS club,
                dcomp.name                       AS league,
                ROUND(dp.market_value_in_eur / 1e6, 1)         AS value_m_eur,
                ROUND(dp.highest_market_value_in_eur / 1e6, 1) AS peak_value_m_eur,
                fps.goals_per90,
                fps.assists_per90,
                fps.ga_per90,
                fps.fbref_minutes                AS minutes
            FROM Dim_Player dp
            JOIN Fact_PlayerSeason fps ON dp.player_sk = fps.player_sk
            JOIN Dim_Club          dc  ON fps.club_sk   = dc.club_sk
            JOIN Dim_Competition dcomp ON fps.competition_sk = dcomp.competition_sk
            JOIN Dim_Season        ds  ON fps.season_sk = ds.season_sk
            LEFT JOIN Dim_Country dctry ON dp.country_sk = dctry.country_sk
            WHERE dp.market_value_in_eur > 0
              AND ds.tm_season = '2024'
              AND fps.fbref_minutes >= 500
              AND dp.primary_position = ?
              AND DATE_DIFF('year', dp.date_of_birth, MAKE_DATE(2025, 7, 1)) BETWEEN ? AND ?
            ORDER BY dp.market_value_in_eur DESC
            LIMIT 25
        """, (position, min_age, max_age))
    else:
        return run_query("""
            SELECT
                dp.name,
                dp.primary_position              AS position,
                dp.sub_position,
                dctry.country_name               AS nationality,
                DATE_DIFF('year', dp.date_of_birth, MAKE_DATE(2025, 7, 1)) AS age,
                dc.name                          AS club,
                dcomp.name                       AS league,
                ROUND(dp.market_value_in_eur / 1e6, 1)         AS value_m_eur,
                ROUND(dp.highest_market_value_in_eur / 1e6, 1) AS peak_value_m_eur,
                fps.goals_per90,
                fps.assists_per90,
                fps.ga_per90,
                fps.fbref_minutes                AS minutes
            FROM Dim_Player dp
            JOIN Fact_PlayerSeason fps ON dp.player_sk = fps.player_sk
            JOIN Dim_Club          dc  ON fps.club_sk   = dc.club_sk
            JOIN Dim_Competition dcomp ON fps.competition_sk = dcomp.competition_sk
            JOIN Dim_Season        ds  ON fps.season_sk = ds.season_sk
            LEFT JOIN Dim_Country dctry ON dp.country_sk = dctry.country_sk
            WHERE dp.market_value_in_eur > 0
              AND ds.tm_season = '2024'
              AND fps.fbref_minutes >= 500
              AND dp.primary_position NOT IN ('Goalkeeper', 'Missing')
              AND DATE_DIFF('year', dp.date_of_birth, MAKE_DATE(2025, 7, 1)) BETWEEN ? AND ?
            ORDER BY dp.market_value_in_eur DESC
            LIMIT 25
        """, (min_age, max_age))


# ─── Club Strategy (improved) queries ────────────────────────────────────

def tier_comparison(start_year: int = 2018, end_year: int = 2024):
    """
    Key metrics averaged by finishing tier (Champion / Top 4 / Mid / Bottom half).
    Includes spend, goals, squad stats. Used for clear bar comparisons.
    """
    return run_query("""
        WITH spend AS (
            SELECT
                b.club_sk,
                b.yr                               AS start_year,
                COALESCE(b.bought, 0)              AS bought,
                COALESCE(s.sold, 0)                AS sold,
                COALESCE(b.bought, 0) - COALESCE(s.sold, 0) AS net
            FROM (
                SELECT to_club_sk AS club_sk, EXTRACT(YEAR FROM transfer_date) AS yr,
                       SUM(fee_eur) AS bought
                FROM Transfer_PlayerMove
                WHERE fee_eur > 0 AND transfer_date IS NOT NULL
                GROUP BY 1, 2
            ) b
            FULL OUTER JOIN (
                SELECT from_club_sk AS club_sk, EXTRACT(YEAR FROM transfer_date) AS yr,
                       SUM(fee_eur) AS sold
                FROM Transfer_PlayerMove
                WHERE fee_eur > 0 AND transfer_date IS NOT NULL
                GROUP BY 1, 2
            ) s ON b.club_sk = s.club_sk AND b.yr = s.yr
        )
        SELECT
            CASE
                WHEN fts.final_position = 1                        THEN '1 · Champion'
                WHEN fts.final_position <= 4                       THEN '2 · Top 4'
                WHEN fts.final_position <= 10                      THEN '3 · Mid-table'
                ELSE                                                    '4 · Bottom half'
            END                                    AS tier,
            COUNT(*)                               AS n_club_seasons,
            ROUND(AVG(fts.points), 1)              AS avg_points,
            ROUND(AVG(fts.wins), 1)                AS avg_wins,
            ROUND(AVG(fts.losses), 1)              AS avg_losses,
            ROUND(AVG(fts.goals_for), 1)           AS avg_goals_for,
            ROUND(AVG(fts.goals_against), 1)       AS avg_goals_against,
            ROUND(AVG(fts.goal_difference), 1)     AS avg_goal_diff,
            ROUND(AVG(fts.average_age), 1)         AS avg_squad_age,
            ROUND(AVG(fts.squad_size), 1)          AS avg_squad_size,
            ROUND(AVG(COALESCE(sp.bought, 0)) / 1e6, 1) AS avg_bought_m,
            ROUND(AVG(COALESCE(sp.sold, 0)) / 1e6, 1)   AS avg_sold_m,
            ROUND(AVG(COALESCE(sp.net, 0)) / 1e6, 1)    AS avg_net_spend_m
        FROM Fact_TeamSeason fts
        JOIN Dim_Season ds ON fts.season_sk = ds.season_sk
        LEFT JOIN spend sp ON sp.club_sk = fts.club_sk AND sp.start_year = ds.start_year
        WHERE ds.start_year BETWEEN ? AND ?
        GROUP BY tier
        ORDER BY tier
    """, (start_year, end_year))


def goals_vs_position_all(start_year: int = 2018, end_year: int = 2024):
    """Goals for, goals against, and goal difference per club-season with position."""
    return run_query("""
        SELECT
            dc.name                            AS club,
            dcomp.name                         AS league,
            ds.season_label,
            ds.start_year,
            fts.final_position,
            fts.points,
            fts.goals_for,
            fts.goals_against,
            fts.goal_difference,
            fts.wins,
            fts.losses,
            fts.draws,
            fts.average_age,
            fts.squad_size
        FROM Fact_TeamSeason fts
        JOIN Dim_Club        dc    ON fts.club_sk        = dc.club_sk
        JOIN Dim_Competition dcomp ON fts.competition_sk = dcomp.competition_sk
        JOIN Dim_Season      ds    ON fts.season_sk      = ds.season_sk
        WHERE ds.start_year BETWEEN ? AND ?
        ORDER BY dcomp.name, ds.start_year, fts.final_position
    """, (start_year, end_year))


def league_predictor_correlations(start_year: int = 2018, end_year: int = 2024):
    """
    Per-league Pearson correlations between candidate predictors and final position.
    Used for the 'What actually predicts success?' bar chart.
    """
    return run_query("""
        WITH spend AS (
            SELECT
                to_club_sk AS club_sk,
                EXTRACT(YEAR FROM transfer_date) AS yr,
                SUM(fee_eur) AS bought
            FROM Transfer_PlayerMove
            WHERE fee_eur > 0 AND transfer_date IS NOT NULL
            GROUP BY 1, 2
        )
        SELECT
            dcomp.name                                          AS league,
            ROUND(CORR(fts.goals_for,    fts.final_position), 3) AS r_goals_for,
            ROUND(CORR(fts.goals_against, fts.final_position), 3) AS r_goals_against,
            ROUND(CORR(fts.goal_difference, fts.final_position), 3) AS r_goal_diff,
            ROUND(CORR(COALESCE(sp.bought, 0), fts.final_position), 3) AS r_spend,
            ROUND(CORR(fts.average_age,  fts.final_position), 3) AS r_avg_age,
            ROUND(CORR(fts.squad_size,   fts.final_position), 3) AS r_squad_size
        FROM Fact_TeamSeason fts
        JOIN Dim_Competition dcomp ON fts.competition_sk = dcomp.competition_sk
        JOIN Dim_Season      ds    ON fts.season_sk      = ds.season_sk
        LEFT JOIN spend sp ON sp.club_sk = fts.club_sk AND sp.yr = ds.start_year
        WHERE ds.start_year BETWEEN ? AND ?
        GROUP BY dcomp.name
        ORDER BY dcomp.name
    """, (start_year, end_year))


# ─── Champion Blueprint queries ───────────────────────────────────────────

def champion_profiles(start_year: int = 2018, end_year: int = 2024):
    """Full stats for every league champion across all seasons."""
    return run_query("""
        WITH spend AS (
            SELECT
                to_club_sk AS club_sk,
                EXTRACT(YEAR FROM transfer_date) AS yr,
                SUM(fee_eur) AS bought
            FROM Transfer_PlayerMove WHERE fee_eur > 0 AND transfer_date IS NOT NULL
            GROUP BY 1, 2
        ),
        sold AS (
            SELECT
                from_club_sk AS club_sk,
                EXTRACT(YEAR FROM transfer_date) AS yr,
                SUM(fee_eur) AS total_sold
            FROM Transfer_PlayerMove WHERE fee_eur > 0 AND transfer_date IS NOT NULL
            GROUP BY 1, 2
        )
        SELECT
            dc.name                            AS club,
            dcomp.name                         AS league,
            ds.season_label,
            ds.start_year,
            fts.points,
            fts.wins,
            fts.draws,
            fts.losses,
            fts.goals_for,
            fts.goals_against,
            fts.goal_difference,
            fts.squad_size,
            ROUND(fts.average_age, 1)          AS avg_age,
            ROUND(COALESCE(b.bought, 0) / 1e6, 1) AS bought_m,
            ROUND(COALESCE(s.total_sold, 0) / 1e6, 1) AS sold_m,
            ROUND((COALESCE(b.bought, 0) - COALESCE(s.total_sold, 0)) / 1e6, 1) AS net_spend_m
        FROM Fact_TeamSeason fts
        JOIN Dim_Club        dc    ON fts.club_sk        = dc.club_sk
        JOIN Dim_Competition dcomp ON fts.competition_sk = dcomp.competition_sk
        JOIN Dim_Season      ds    ON fts.season_sk      = ds.season_sk
        LEFT JOIN spend b ON b.club_sk = fts.club_sk AND b.yr = ds.start_year
        LEFT JOIN sold  s ON s.club_sk = fts.club_sk AND s.yr = ds.start_year
        WHERE fts.final_position = 1
          AND ds.start_year BETWEEN ? AND ?
        ORDER BY dcomp.name, ds.start_year
    """, (start_year, end_year))


def champion_vs_average(start_year: int = 2018, end_year: int = 2024):
    """
    Side-by-side: champion stats vs league-wide average for each season.
    Used for the 'How far above average were champions?' chart.
    """
    return run_query("""
        WITH spend AS (
            SELECT to_club_sk AS club_sk, EXTRACT(YEAR FROM transfer_date) AS yr,
                   SUM(fee_eur) AS bought
            FROM Transfer_PlayerMove WHERE fee_eur > 0 AND transfer_date IS NOT NULL
            GROUP BY 1, 2
        ),
        all_clubs AS (
            SELECT
                dcomp.name AS league,
                ds.start_year,
                ds.season_label,
                fts.club_sk,
                fts.final_position,
                fts.points,
                fts.goals_for,
                fts.goals_against,
                fts.goal_difference,
                fts.average_age,
                fts.squad_size,
                COALESCE(sp.bought, 0) AS bought
            FROM Fact_TeamSeason fts
            JOIN Dim_Competition dcomp ON fts.competition_sk = dcomp.competition_sk
            JOIN Dim_Season      ds    ON fts.season_sk      = ds.season_sk
            LEFT JOIN spend sp ON sp.club_sk = fts.club_sk AND sp.yr = ds.start_year
            WHERE ds.start_year BETWEEN ? AND ?
        )
        SELECT
            a.league,
            a.season_label,
            a.start_year,
            -- Champion values
            MAX(CASE WHEN a.final_position = 1 THEN a.points END)       AS champ_points,
            MAX(CASE WHEN a.final_position = 1 THEN a.goals_for END)    AS champ_gf,
            MAX(CASE WHEN a.final_position = 1 THEN a.goals_against END) AS champ_ga,
            MAX(CASE WHEN a.final_position = 1 THEN a.goal_difference END) AS champ_gd,
            MAX(CASE WHEN a.final_position = 1 THEN a.average_age END)  AS champ_age,
            MAX(CASE WHEN a.final_position = 1 THEN a.bought END) / 1e6 AS champ_bought_m,
            -- League averages (all clubs)
            ROUND(AVG(a.points), 1)       AS avg_points,
            ROUND(AVG(a.goals_for), 1)    AS avg_gf,
            ROUND(AVG(a.goals_against), 1) AS avg_ga,
            ROUND(AVG(a.goal_difference), 1) AS avg_gd,
            ROUND(AVG(a.average_age), 1)  AS avg_age,
            ROUND(AVG(a.bought) / 1e6, 1) AS avg_bought_m
        FROM all_clubs a
        GROUP BY a.league, a.season_label, a.start_year
        ORDER BY a.league, a.start_year
    """, (start_year, end_year))


def champion_player_profile(start_year: int = 2018, end_year: int = 2024):
    """
    Aggregate player stats for champion squads vs non-champion squads.
    Shows what the champion squad's players looked like on-pitch.
    """
    return run_query("""
        SELECT
            CASE WHEN fts.final_position = 1 THEN 'Champion squad'
                 WHEN fts.final_position <= 4 THEN 'Top 4 squad'
                 ELSE 'Other squads'
            END AS squad_type,
            COUNT(DISTINCT fps.player_sk) AS n_players,
            ROUND(AVG(fps.goals_per90), 3)    AS avg_goals_per90,
            ROUND(AVG(fps.assists_per90), 3)  AS avg_assists_per90,
            ROUND(AVG(fps.ga_per90), 3)       AS avg_ga_per90,
            ROUND(AVG(fps.fbref_minutes), 0)  AS avg_minutes,
            SUM(fps.goals)                    AS total_goals,
            SUM(fps.assists)                  AS total_assists,
            ROUND(AVG(fp.yellow_cards), 2)    AS avg_yellows
        FROM Fact_TeamSeason fts
        JOIN Dim_Season ds ON fts.season_sk = ds.season_sk
        JOIN Fact_PlayerSeason fps ON fps.club_sk = fts.club_sk
                                  AND fps.season_sk = fts.season_sk
                                  AND fps.competition_sk = fts.competition_sk
        JOIN Fact_PlayerSeason fp  ON fp.player_sk = fps.player_sk
                                  AND fp.season_sk  = fps.season_sk
        WHERE fps.fbref_minutes >= 450
          AND fps.fbref_mp IS NOT NULL
          AND ds.start_year BETWEEN ? AND ?
        GROUP BY squad_type
        ORDER BY avg_ga_per90 DESC
    """, (start_year, end_year))


def club_wins_record(start_year: int = 2018, end_year: int = 2024):
    """
    Title wins, top-4 finishes, and relegation battles per club.
    Shows club dominance and consistency over the dataset window.
    """
    return run_query("""
        SELECT
            dc.name                            AS club,
            dcomp.name                         AS league,
            COUNT(*)                           AS seasons_played,
            SUM(CASE WHEN fts.final_position = 1 THEN 1 ELSE 0 END)  AS titles,
            SUM(CASE WHEN fts.final_position <= 4 THEN 1 ELSE 0 END) AS top4_finishes,
            SUM(CASE WHEN fts.final_position <= 6 THEN 1 ELSE 0 END) AS top6_finishes,
            ROUND(AVG(fts.final_position), 1)  AS avg_position,
            ROUND(AVG(fts.points), 1)          AS avg_points,
            ROUND(AVG(fts.goals_for), 1)       AS avg_goals_for,
            ROUND(AVG(fts.goals_against), 1)   AS avg_goals_against,
            ROUND(AVG(fts.average_age), 1)     AS avg_squad_age,
            MIN(fts.final_position)            AS best_finish,
            MAX(fts.final_position)            AS worst_finish
        FROM Fact_TeamSeason fts
        JOIN Dim_Club        dc    ON fts.club_sk        = dc.club_sk
        JOIN Dim_Competition dcomp ON fts.competition_sk = dcomp.competition_sk
        JOIN Dim_Season      ds    ON fts.season_sk      = ds.season_sk
        WHERE ds.start_year BETWEEN ? AND ?
        GROUP BY dc.name, dcomp.name
        HAVING COUNT(*) >= 2
        ORDER BY dcomp.name, titles DESC, avg_position ASC
    """, (start_year, end_year))


# ─── Club filter / stakeholder-oriented queries ───────────────────────────

def club_list_for_filter():
    """All clubs with their league for the sidebar club dropdown."""
    return run_query("""
        SELECT dc.club_sk, dc.name AS club_name, dcomp.name AS league
        FROM Dim_Club dc
        JOIN Dim_Competition dcomp ON dc.domestic_competition_id = dcomp.competition_id
        ORDER BY dcomp.name, dc.name
    """)


def club_overview(club_sk: int):
    """Single-club KPIs for the most recent available season."""
    return run_query("""
        SELECT
            dc.name                              AS club,
            dcomp.name                           AS league,
            dc.stadium_name,
            dc.stadium_seats,
            dc.squad_size                        AS current_squad_size,
            dc.average_age                       AS current_avg_age,
            dc.foreigners_percentage,
            fts.season_label,
            fts.final_position,
            fts.points,
            fts.wins,
            fts.draws,
            fts.losses,
            fts.goals_for,
            fts.goals_against,
            fts.goal_difference,
            fts.total_market_value
        FROM Dim_Club dc
        JOIN Dim_Competition dcomp ON dc.domestic_competition_id = dcomp.competition_id
        LEFT JOIN (
            SELECT fts.*, ds.season_label
            FROM Fact_TeamSeason fts
            JOIN Dim_Season ds ON fts.season_sk = ds.season_sk
            WHERE fts.club_sk = ?
            ORDER BY ds.start_year DESC
            LIMIT 1
        ) fts ON fts.club_sk = dc.club_sk
        WHERE dc.club_sk = ?
    """, (club_sk, club_sk))


def club_foreign_domestic(club_sk: int, start_year: int = 2018, end_year: int = 2024):
    """Foreign vs domestic player split + performance for a specific club."""
    return run_query("""
        SELECT
            fps.is_foreign,
            COUNT(DISTINCT fps.player_sk)        AS n_players,
            ROUND(AVG(fps.ga_per90), 3)          AS avg_ga_per90,
            ROUND(AVG(fps.goals_per90), 3)       AS avg_goals_per90,
            ROUND(AVG(fps.assists_per90), 3)     AS avg_assists_per90,
            ROUND(AVG(fps.fbref_minutes), 0)     AS avg_minutes
        FROM Fact_PlayerSeason fps
        JOIN Dim_Club dc    ON fps.club_sk  = dc.club_sk
        JOIN Dim_Season ds  ON fps.season_sk = ds.season_sk
        WHERE dc.club_sk = ?
          AND ds.start_year BETWEEN ? AND ?
          AND fps.fbref_minutes >= 450
          AND fps.is_foreign IS NOT NULL
        GROUP BY fps.is_foreign
        ORDER BY fps.is_foreign
    """, (club_sk, start_year, end_year))


def club_season_trajectory(club_sk: int):
    """Club's final position, points, and net spend across all seasons."""
    return run_query("""
        WITH bought AS (
            SELECT EXTRACT(YEAR FROM transfer_date) AS yr, SUM(fee_eur) AS total_bought
            FROM Transfer_PlayerMove
            WHERE to_club_sk = ? AND fee_eur > 0 AND transfer_date IS NOT NULL
            GROUP BY yr
        ),
        sold AS (
            SELECT EXTRACT(YEAR FROM transfer_date) AS yr, SUM(fee_eur) AS total_sold
            FROM Transfer_PlayerMove
            WHERE from_club_sk = ? AND fee_eur > 0 AND transfer_date IS NOT NULL
            GROUP BY yr
        )
        SELECT
            ds.season_label,
            ds.start_year,
            fts.final_position,
            fts.points,
            fts.wins,
            fts.losses,
            fts.goals_for,
            fts.goals_against,
            ROUND(COALESCE(b.total_bought, 0) / 1e6, 1) AS bought_m_eur,
            ROUND(COALESCE(s.total_sold,   0) / 1e6, 1) AS sold_m_eur,
            ROUND((COALESCE(b.total_bought, 0) - COALESCE(s.total_sold, 0)) / 1e6, 1) AS net_spend_m_eur
        FROM Fact_TeamSeason fts
        JOIN Dim_Season ds ON fts.season_sk = ds.season_sk
        LEFT JOIN bought b ON b.yr = ds.start_year
        LEFT JOIN sold  s ON s.yr = ds.start_year
        WHERE fts.club_sk = ?
        ORDER BY ds.start_year
    """, (club_sk, club_sk, club_sk))


def club_squad_overlay(club_sk: int):
    """Players with age + per-90 stats for coach page peak-age overlay."""
    return run_query("""
        SELECT
            dp.name,
            dp.primary_position                  AS position,
            dp.sub_position,
            DATE_DIFF('year', dp.date_of_birth, MAKE_DATE(2025, 7, 1)) AS age,
            ROUND(fps.goals_per90, 3)            AS goals_per90,
            ROUND(fps.assists_per90, 3)          AS assists_per90,
            ROUND(fps.ga_per90, 3)               AS ga_per90,
            fps.fbref_minutes                    AS minutes,
            fps.appearances
        FROM Fact_PlayerSeason fps
        JOIN Dim_Player dp  ON fps.player_sk = dp.player_sk
        JOIN Dim_Club dc    ON fps.club_sk   = dc.club_sk
        JOIN Dim_Season ds  ON fps.season_sk = ds.season_sk
        WHERE dc.club_sk = ?
          AND ds.tm_season = '2024'
          AND fps.fbref_minutes >= 300
          AND dp.date_of_birth IS NOT NULL
          AND dp.primary_position NOT IN ('Missing')
        ORDER BY dp.primary_position, age
    """, (club_sk,))


def club_position_audit(club_sk: int):
    """Position group depth + age audit for coach page — works for any club."""
    return run_query("""
        WITH squad AS (
            SELECT
                dp.player_sk,
                DATE_DIFF('year', dp.date_of_birth, MAKE_DATE(2025, 7, 1)) AS age,
                dp.market_value_in_eur,
                CASE
                    WHEN dp.primary_position = 'Goalkeeper' THEN '1_GK'
                    WHEN dp.primary_position = 'Defender'   THEN '2_DEF'
                    WHEN dp.primary_position = 'Midfield'   THEN '3_MID'
                    WHEN dp.primary_position = 'Attack'     THEN '4_ATT'
                    ELSE '5_OTHER'
                END AS pos_group
            FROM Dim_Player dp
            JOIN Fact_PlayerSeason fps ON dp.player_sk = fps.player_sk
            JOIN Dim_Club          dc  ON fps.club_sk  = dc.club_sk
            JOIN Dim_Season        ds  ON fps.season_sk = ds.season_sk
            WHERE dc.club_sk = ?
              AND ds.tm_season = '2024'
            GROUP BY dp.player_sk, dp.date_of_birth, dp.primary_position, dp.market_value_in_eur
            HAVING SUM(fps.minutes_played) >= 300
        )
        SELECT
            pos_group,
            COUNT(*)                                       AS n_players,
            ROUND(AVG(age), 1)                             AS avg_age,
            SUM(CASE WHEN age >= 30 THEN 1 ELSE 0 END)     AS players_30_plus,
            SUM(CASE WHEN age BETWEEN 24 AND 29 THEN 1 ELSE 0 END) AS players_24_29,
            SUM(CASE WHEN age <= 23 THEN 1 ELSE 0 END)     AS players_under_23,
            ROUND(AVG(market_value_in_eur) / 1e6, 1)       AS avg_value_m_eur,
            CASE
                WHEN COUNT(*) < 3                                          THEN 'THIN'
                WHEN AVG(age) >= 30                                        THEN 'AGED'
                WHEN SUM(CASE WHEN age <= 23 THEN 1 ELSE 0 END) = 0
                     AND pos_group != '1_GK'                               THEN 'NO YOUTH'
                WHEN SUM(CASE WHEN age >= 30 THEN 1 ELSE 0 END) >= COUNT(*) / 2.0 THEN 'AGEING'
                ELSE 'Healthy'
            END AS verdict
        FROM squad
        GROUP BY pos_group
        ORDER BY pos_group
    """, (club_sk,))


def club_transfer_history(club_sk: int):
    """Incoming and outgoing transfers for a specific club (with fee > 0)."""
    return run_query("""
        SELECT
            dp.name                              AS player,
            dp.primary_position                  AS position,
            dc_from.name                         AS from_club,
            dc_to.name                           AS to_club,
            tpm.transfer_date,
            ROUND(tpm.fee_eur / 1e6, 1)          AS fee_m_eur,
            ROUND(tpm.market_value_eur / 1e6, 1) AS mv_m_eur,
            CASE WHEN tpm.to_club_sk = ? THEN 'Incoming' ELSE 'Outgoing' END AS direction,
            DATE_DIFF('year', dp.date_of_birth, tpm.transfer_date) AS age_at_transfer
        FROM Transfer_PlayerMove tpm
        JOIN Dim_Player dp         ON tpm.player_sk    = dp.player_sk
        LEFT JOIN Dim_Club dc_from ON tpm.from_club_sk = dc_from.club_sk
        LEFT JOIN Dim_Club dc_to   ON tpm.to_club_sk   = dc_to.club_sk
        WHERE (tpm.to_club_sk = ? OR tpm.from_club_sk = ?)
          AND tpm.fee_eur > 0
        ORDER BY tpm.transfer_date DESC
    """, (club_sk, club_sk, club_sk))


# ─── Agent dashboard — advanced queries ──────────────────────────────────

def player_percentile_peers(player_sk: int):
    """
    All players at the SAME primary position as the target, with per-90 stats
    from the 2024/25 season (≥500 fbref minutes). Used to compute percentile
    rankings in the page layer.
    """
    return run_query("""
        WITH target_pos AS (
            SELECT primary_position FROM Dim_Player WHERE player_sk = ?
        )
        SELECT
            dp.player_sk,
            dp.name,
            dp.primary_position                  AS position,
            dc.name                              AS club,
            dcomp.name                           AS league,
            DATE_DIFF('year', dp.date_of_birth, MAKE_DATE(2025, 7, 1)) AS age,
            ROUND(dp.market_value_in_eur / 1e6, 1)  AS value_m_eur,
            fps.appearances,
            fps.fbref_minutes                    AS minutes,
            fps.goals_per90,
            fps.assists_per90,
            fps.ga_per90,
            fps.fbref_goals                      AS goals,
            fps.fbref_assists                    AS assists,
            fps.yellow_cards,
            fps.red_cards
        FROM Fact_PlayerSeason fps
        JOIN Dim_Player      dp    ON fps.player_sk      = dp.player_sk
        JOIN Dim_Club        dc    ON fps.club_sk        = dc.club_sk
        JOIN Dim_Competition dcomp ON fps.competition_sk = dcomp.competition_sk
        JOIN Dim_Season      ds    ON fps.season_sk      = ds.season_sk
        WHERE ds.tm_season = '2024'
          AND fps.fbref_minutes >= 500
          AND fps.fbref_mp IS NOT NULL
          AND dp.primary_position = (SELECT primary_position FROM target_pos)
        ORDER BY fps.ga_per90 DESC
    """, (player_sk,))


def player_season_trajectory(player_sk: int):
    """
    Season-by-season stats for a single player across all available seasons.
    Used to chart performance evolution over time.
    """
    return run_query("""
        SELECT
            ds.season_label,
            ds.start_year,
            dc.name                              AS club,
            dcomp.name                           AS league,
            fps.appearances,
            fps.goals,
            fps.assists,
            fps.minutes_played,
            fps.fbref_minutes,
            fps.goals_per90,
            fps.assists_per90,
            fps.ga_per90,
            fps.fbref_goals,
            fps.fbref_assists,
            fps.yellow_cards,
            fps.red_cards
        FROM Fact_PlayerSeason fps
        JOIN Dim_Club        dc    ON fps.club_sk        = dc.club_sk
        JOIN Dim_Competition dcomp ON fps.competition_sk = dcomp.competition_sk
        JOIN Dim_Season      ds    ON fps.season_sk      = ds.season_sk
        WHERE fps.player_sk = ?
        ORDER BY ds.start_year
    """, (player_sk,))


def club_buying_patterns(start_year: int = 2018, end_year: int = 2024):
    """
    Aggregate transfer buying behaviour per club: volume, avg fee, avg age of
    signings, most-bought position. Used to identify the best buyer for a client.
    """
    return run_query("""
        SELECT
            dc.name                              AS club,
            dcomp.name                           AS league,
            COUNT(*)                             AS n_signings,
            ROUND(AVG(tpm.fee_eur) / 1e6, 2)    AS avg_fee_m_eur,
            ROUND(MEDIAN(tpm.fee_eur) / 1e6, 2) AS median_fee_m_eur,
            ROUND(SUM(tpm.fee_eur) / 1e6, 1)    AS total_spent_m_eur,
            ROUND(AVG(DATE_DIFF('year', dp.date_of_birth, tpm.transfer_date)), 1) AS avg_age_signed,
            ROUND(MIN(DATE_DIFF('year', dp.date_of_birth, tpm.transfer_date)), 0) AS youngest_signed,
            ROUND(MAX(DATE_DIFF('year', dp.date_of_birth, tpm.transfer_date)), 0) AS oldest_signed,
            MODE(dp.primary_position)            AS most_bought_position
        FROM Transfer_PlayerMove tpm
        JOIN Dim_Player dp         ON tpm.player_sk    = dp.player_sk
        JOIN Dim_Club dc           ON tpm.to_club_sk   = dc.club_sk
        JOIN Dim_Competition dcomp ON dc.domestic_competition_id = dcomp.competition_id
        WHERE tpm.fee_eur > 0
          AND tpm.transfer_date IS NOT NULL
          AND dp.date_of_birth IS NOT NULL
          AND EXTRACT(YEAR FROM tpm.transfer_date) BETWEEN ? AND ?
        GROUP BY dc.name, dcomp.name
        HAVING COUNT(*) >= 3
        ORDER BY total_spent_m_eur DESC
    """, (start_year, end_year))


def club_squad_by_position(club_sk: int, position: str):
    """
    All players at a given primary_position in a club for 2024/25 season.
    Used for the Transfer Fit Check comparison.
    """
    return run_query("""
        SELECT
            dp.player_sk,
            dp.name,
            dp.primary_position                  AS position,
            dp.sub_position,
            DATE_DIFF('year', dp.date_of_birth, MAKE_DATE(2025, 7, 1)) AS age,
            ROUND(dp.market_value_in_eur / 1e6, 1)  AS value_m_eur,
            fps.appearances,
            fps.goals,
            fps.assists,
            fps.minutes_played,
            fps.fbref_minutes                    AS minutes,
            fps.goals_per90,
            fps.assists_per90,
            fps.ga_per90,
            fps.fbref_goals,
            fps.fbref_assists,
            fps.yellow_cards
        FROM Fact_PlayerSeason fps
        JOIN Dim_Player dp  ON fps.player_sk = dp.player_sk
        JOIN Dim_Club   dc  ON fps.club_sk   = dc.club_sk
        JOIN Dim_Season ds  ON fps.season_sk  = ds.season_sk
        WHERE dc.club_sk = ?
          AND dp.primary_position = ?
          AND ds.tm_season = '2024'
          AND fps.minutes_played >= 200
        ORDER BY fps.minutes_played DESC
    """, (club_sk, position))


def player_full_profile(player_sk: int):
    """
    Full stat profile for a single player in 2024/25 season.
    Used for the Transfer Fit Check incoming player card.
    """
    return run_query("""
        SELECT
            dp.player_sk,
            dp.name,
            dp.primary_position                  AS position,
            dp.sub_position,
            dctry.country_name                   AS nationality,
            DATE_DIFF('year', dp.date_of_birth, MAKE_DATE(2025, 7, 1)) AS age,
            ROUND(dp.market_value_in_eur / 1e6, 1)  AS value_m_eur,
            dc.name                              AS club,
            dcomp.name                           AS league,
            fps.appearances,
            fps.goals,
            fps.assists,
            fps.minutes_played,
            fps.fbref_minutes                    AS minutes,
            fps.goals_per90,
            fps.assists_per90,
            fps.ga_per90,
            fps.fbref_goals,
            fps.fbref_assists,
            fps.yellow_cards
        FROM Fact_PlayerSeason fps
        JOIN Dim_Player      dp    ON fps.player_sk      = dp.player_sk
        JOIN Dim_Club        dc    ON fps.club_sk        = dc.club_sk
        JOIN Dim_Competition dcomp ON fps.competition_sk = dcomp.competition_sk
        JOIN Dim_Season      ds    ON fps.season_sk      = ds.season_sk
        LEFT JOIN Dim_Country dctry ON dp.country_sk     = dctry.country_sk
        WHERE dp.player_sk = ?
          AND ds.tm_season = '2024'
          AND fps.fbref_mp IS NOT NULL
        ORDER BY fps.fbref_minutes DESC
        LIMIT 1
    """, (player_sk,))
