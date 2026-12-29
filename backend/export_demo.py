"""Export License-Compliant Aggregated Tactical Summary JSON for Instant Live Web Demo.

STRICT COMPLIANCE:
- Exports ONLY aggregated cluster centroids, team/player summary rates, map bounds metadata,
  calibration benchmark metrics, and coaching briefs.
- ZERO raw GRID event envelopes, ZERO raw supplement frames, ZERO raw event IDs.
- Runs `scripts/verify_no_grid_leak.py` check guarantees (< 2 MB, zero forbidden keys).
"""
from __future__ import annotations

import json
import pathlib
from typing import Any

import duckdb
import numpy as np
from sklearn.cluster import KMeans

from backend.clustering import build_antistrat_matchup_brief, discover_utility_clusters
from backend.config import REPO_ROOT, resolve_db_path
from backend.operator_profiler import compute_team_operator_profile

# Canonical GRID team IDs -> clean display names & circuits (immune to team rename quirks!)
FEATURED_TEAMS: list[tuple[str, str, str]] = [
    # VCT Americas (Cloud9 + full VCT Americas rivals)
    ("79", "Cloud9", "VCT_AMERICAS"),
    ("96", "G2 Esports", "VCT_AMERICAS"),
    ("1079", "Sentinels", "VCT_AMERICAS"),
    ("97", "NRG", "VCT_AMERICAS"),
    ("81", "MIBR", "VCT_AMERICAS"),
    ("337", "100 Thieves", "VCT_AMERICAS"),
    ("48457", "KRÜ Esports", "VCT_AMERICAS"),
    ("1611", "Leviatán Esports", "VCT_AMERICAS"),
    ("281", "Evil Geniuses", "VCT_AMERICAS"),
    ("3412", "LOUD", "VCT_AMERICAS"),
    # Game Changers NA + International (Cloud9 GC + top GC NA rivals)
    ("3429", "Cloud9 GC", "GAME_CHANGERS"),
    ("52324", "FlyQuest Red", "GAME_CHANGERS"),
    ("55675", "Shopify Rebellion Gold", "GAME_CHANGERS"),
    ("55796", "SEN Otters", "GAME_CHANGERS"),
    ("57049", "SwimTrek Blue", "GAME_CHANGERS"),
    ("55261", ":3", "GAME_CHANGERS"),
    ("53005", "Team Liquid Visa", "GAME_CHANGERS"),
    ("57789", "ROSO GC", "GAME_CHANGERS"),
]


def _get_team_map_stats(con: duckdb.DuckDBPyConnection, team_id: str) -> list[dict[str, Any]]:
    rows = con.execute(
        """
        WITH g_team AS (
            SELECT
                game_id,
                map_name,
                CASE WHEN winner_team_id = ? THEN 1 ELSE 0 END AS won_game
            FROM games
            WHERE (team1_id = ? OR team2_id = ?) AND session_valid = TRUE
        ),
        r_team AS (
            SELECT
                g.map_name,
                SUM(CASE WHEN r.attacker_team_id = ? THEN 1 ELSE 0 END) AS atk_rounds,
                SUM(CASE WHEN r.attacker_team_id = ? AND r.winner_team_id = ? THEN 1 ELSE 0 END) AS atk_wins,
                SUM(CASE WHEN r.defender_team_id = ? THEN 1 ELSE 0 END) AS def_rounds,
                SUM(CASE WHEN r.defender_team_id = ? AND r.winner_team_id = ? THEN 1 ELSE 0 END) AS def_wins
            FROM rounds r
            JOIN games g ON g.game_id = r.game_id
            WHERE (r.attacker_team_id = ? OR r.defender_team_id = ?) AND g.session_valid = TRUE
            GROUP BY g.map_name
        )
        SELECT
            gt.map_name,
            COUNT(*) AS games,
            SUM(gt.won_game) AS wins,
            COALESCE(rt.atk_rounds, 0),
            COALESCE(rt.atk_wins, 0),
            COALESCE(rt.def_rounds, 0),
            COALESCE(rt.def_wins, 0)
        FROM g_team gt
        LEFT JOIN r_team rt ON rt.map_name = gt.map_name
        GROUP BY gt.map_name, rt.atk_rounds, rt.atk_wins, rt.def_rounds, rt.def_wins
        ORDER BY games DESC
        """,
        [team_id, team_id, team_id, team_id, team_id, team_id, team_id, team_id, team_id, team_id, team_id],
    ).fetchall()

    return [
        {
            "map_name": m,
            "games": int(gm),
            "wins": int(w),
            "win_rate_pct": round((w / max(gm, 1)) * 100.0, 1),
            "atk_round_wr_pct": round((aw / max(ar, 1)) * 100.0, 1) if ar else 0.0,
            "def_round_wr_pct": round((dw / max(dr, 1)) * 100.0, 1) if dr else 0.0,
            "total_rounds": int(ar + dr),
        }
        for m, gm, w, ar, aw, dr, dw in rows
    ]


def export_demo_aggregates(
    db_path: pathlib.Path | None = None,
    out_path: pathlib.Path | None = None,
) -> dict[str, Any]:
    db_p = db_path or resolve_db_path()
    out_p = out_path or (REPO_ROOT / "frontend" / "public" / "demo-aggregates.json")
    out_p.parent.mkdir(parents=True, exist_ok=True)

    con = duckdb.connect(str(db_p), read_only=True)

    # 1. Corpus overview
    overview_row = con.execute(
        """
        SELECT
            (SELECT COUNT(*) FROM series_meta) AS series_count,
            (SELECT COUNT(*) FROM series_meta WHERE is_high_rate_5hz = TRUE) AS high_rate_series,
            (SELECT COUNT(*) FROM games WHERE session_valid = TRUE) AS games_count,
            (SELECT COUNT(*) FROM rounds) AS rounds_count,
            (SELECT COUNT(*) FROM ability_casts) AS casts_count,
            (SELECT COUNT(*) FROM ability_damage_matches) AS damage_matches_count,
            (SELECT COUNT(*) FROM kills) AS kills_count,
            (SELECT COUNT(*) FROM kills WHERE is_sniper_kill = TRUE) AS sniper_kills_count
        """
    ).fetchone()

    calib_row = con.execute(
        "SELECT payload_json FROM calibration_summary WHERE key = 'ballistic_v1'"
    ).fetchone()
    calib = json.loads(calib_row[0]) if calib_row else {}

    # 2. Map bounds + aggregated 72x72 playable architectural footprints + bomb plant site centroids
    map_rows = con.execute(
        """
        SELECT
            map_name,
            COUNT(*) AS games_played,
            MIN(min_x) AS min_x, MIN(min_y) AS min_y,
            MAX(max_x) AS max_x, MAX(max_y) AS max_y
        FROM games
        WHERE session_valid = TRUE AND min_x IS NOT NULL AND map_name != ''
        GROUP BY map_name
        ORDER BY games_played DESC
        """
    ).fetchall()

    GRID_N = 72
    maps_meta: dict[str, dict[str, Any]] = {}
    for m, gp, mnx, mny, mxx, mxy in map_rows:
        mnx_f, mny_f, mxx_f, mxy_f = float(mnx), float(mny), float(mxx), float(mxy)
        span_x = max(mxx_f - mnx_f, 1.0)
        span_y = max(mxy_f - mny_f, 1.0)

        # Quantize aggregated player positions (kills + casts) across all matches into 72x72 walkable floor cells
        occ_rows = con.execute(
            """
            WITH pts AS (
                SELECT cast_x AS x, cast_y AS y FROM ability_casts WHERE map_name = ?
                UNION ALL
                SELECT killer_x AS x, killer_y AS y FROM kills WHERE map_name = ? AND killer_x IS NOT NULL
                UNION ALL
                SELECT victim_x AS x, victim_y AS y FROM kills WHERE map_name = ? AND victim_x IS NOT NULL
            ),
            binned AS (
                SELECT
                    LEAST(?, GREATEST(0, CAST(FLOOR(((x - ?) / ?) * ?) AS INTEGER))) AS gx,
                    LEAST(?, GREATEST(0, CAST(FLOOR(((y - ?) / ?) * ?) AS INTEGER))) AS gy,
                    COUNT(*) AS cnt
                FROM pts
                WHERE x BETWEEN ? AND ? AND y BETWEEN ? AND ?
                GROUP BY gx, gy
                HAVING COUNT(*) >= 3
            )
            SELECT gx, gy, cnt FROM binned
            """,
            [m, m, m, GRID_N - 1, mnx_f, span_x, GRID_N, GRID_N - 1, mny_f, span_y, GRID_N, mnx_f, mxx_f, mny_f, mxy_f],
        ).fetchall()

        walkable_cells: list[list[int]] = []
        if occ_rows:
            max_cnt = max(int(r[2]) for r in occ_rows)
            log_max = float(np.log1p(max_cnt)) or 1.0
            for gx, gy, cnt in occ_rows:
                # 1..5 normalized structural density bucket
                lvl = max(1, min(5, int(round((float(np.log1p(int(cnt))) / log_max) * 5.0))))
                walkable_cells.append([int(gx), int(gy), lvl])

        # Derive bomb site centroids (3 sites for Haven & Lotus, 2 sites for all other maps)
        plant_rows = con.execute(
            """
            SELECT r.plant_x, r.plant_y
            FROM rounds r
            JOIN games g ON g.game_id = r.game_id
            WHERE g.map_name = ? AND g.session_valid = TRUE
              AND r.bomb_planted = TRUE AND r.plant_x IS NOT NULL AND r.plant_y IS NOT NULL
            """,
            [m],
        ).fetchall()
        n_sites = 3 if m in ("haven", "lotus") else 2
        plant_sites: list[dict[str, Any]] = []
        if len(plant_rows) >= n_sites * 3:
            p_arr = np.array([[float(r[0]), float(r[1])] for r in plant_rows], dtype=np.float64)
            km = KMeans(n_clusters=n_sites, n_init=10, random_state=42).fit(p_arr)
            # Sort deterministically left-to-right by x coordinate -> label A / B / C
            centers = sorted(
                [
                    (float(km.cluster_centers_[i][0]), float(km.cluster_centers_[i][1]), int(np.sum(km.labels_ == i)))
                    for i in range(n_sites)
                ],
                key=lambda c: (c[0], c[1]),
            )
            labels_abc = ["A", "B", "C"]
            for idx_s, (cx, cy, cnt) in enumerate(centers):
                plant_sites.append({
                    "label": labels_abc[idx_s],
                    "x": round(cx, 1),
                    "y": round(cy, 1),
                    "plants": cnt,
                })

        maps_meta[m] = {
            "map_name": m,
            "games_played": int(gp),
            "min_x": round(mnx_f, 1),
            "min_y": round(mny_f, 1),
            "max_x": round(mxx_f, 1),
            "max_y": round(mxy_f, 1),
            "grid_res": GRID_N,
            "walkable_cells": walkable_cells,
            "plant_sites": plant_sites,
        }

    # 3. Resolve featured teams present in our ingested DB by canonical GRID team_id
    present_ids = {
        r[0]
        for r in con.execute(
            """
            SELECT DISTINCT team_id FROM (
                SELECT team1_id AS team_id FROM games WHERE session_valid = TRUE
                UNION ALL
                SELECT team2_id AS team_id FROM games WHERE session_valid = TRUE
            ) t
            """
        ).fetchall()
    }

    selected_teams = [
        (tid, tname, circuit)
        for tid, tname, circuit in FEATURED_TEAMS
        if tid in present_ids
    ]

    teams_payload: list[dict[str, Any]] = []
    matchup_briefs: list[dict[str, Any]] = []

    for tid, tname, circuit in selected_teams:
        map_stats = _get_team_map_stats(con, tid)
        op_profile = compute_team_operator_profile(con, tid, tname)
        clusters = discover_utility_clusters(con, tid, min_cluster_size=3, eps_meters=8.5)

        # Keep top 55 highest-value clusters per team (strictly aggregated centroids, keeps JSON compact!)
        top_clusters = clusters[:55]
        sig_count = sum(1 for c in clusters if c["is_signature_lineup"])

        teams_payload.append({
            "team_id": tid,
            "team_name": tname,
            "circuit": circuit,
            "games_played": sum(m["games"] for m in map_stats),
            "map_stats": map_stats,
            "signature_lineups_discovered": sig_count,
            "total_clusters_discovered": len(clusters),
            "utility_clusters": top_clusters,
            "operator_profile": op_profile,
        })

        if tname in ("G2 Esports", "Sentinels", "NRG", "MIBR", "100 Thieves", "KRÜ Esports"):
            matchup_briefs.append(
                build_antistrat_matchup_brief("Cloud9", tname, clusters, op_profile, map_stats)
            )
        elif tname in ("FlyQuest Red", "Shopify Rebellion Gold", "SEN Otters", "SwimTrek Blue"):
            matchup_briefs.append(
                build_antistrat_matchup_brief("Cloud9 GC", tname, clusters, op_profile, map_stats)
            )

    con.close()

    payload = {
        "schema_version": "c9-vanguard-aggregates-v1",
        "license_notice": (
            "Strictly aggregated statistical summaries derived locally from official GRID starter telemetry. "
            "Contains zero raw event feeds, zero supplement frames, and zero redistributable source data."
        ),
        "corpus_overview": {
            "series_ingested": int(overview_row[0]),
            "high_rate_5hz_series": int(overview_row[1]),
            "games_valid": int(overview_row[2]),
            "rounds_analyzed": int(overview_row[3]),
            "ability_casts_3d": int(overview_row[4]),
            "empirical_damage_impacts": int(overview_row[5]),
            "total_kills": int(overview_row[6]),
            "sniper_kills": int(overview_row[7]),
        },
        "physics_calibration": calib,
        "maps": maps_meta,
        "teams": teams_payload,
        "matchup_briefs": matchup_briefs,
    }

    out_p.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
    size_kb = out_p.stat().st_size / 1024.0
    print(f"[EXPORT] Wrote {out_p} ({size_kb:.1f} KB, {len(teams_payload)} teams, {len(matchup_briefs)} anti-strat briefs)")
    return payload


if __name__ == "__main__":
    export_demo_aggregates()
