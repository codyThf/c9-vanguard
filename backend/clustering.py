"""4D Utility Setup & Repeatable Lineup Discovery (DBSCAN over Cast Origin -> 3D Landing).

Discovers repeatable tactical setups for each (team, map, side, ability):
- Clusters casts jointly by (cast_x, cast_y, est_land_x, est_land_y) using DBSCAN
- Measures execution frequency (% of rounds on that map/side), round win-rate lift,
  average round clock timing, spatial tightness (meters), and top executing player/agent
- Synthesizes executive Anti-Strat Matchup Briefings comparing Cloud9 / Cloud9 GC vs rivals.
"""
from __future__ import annotations

import math
from typing import Any

import duckdb
import numpy as np
from sklearn.cluster import DBSCAN


def discover_utility_clusters(
    con: duckdb.DuckDBPyConnection,
    team_id: str,
    min_cluster_size: int = 3,
    eps_meters: float = 8.5,
) -> list[dict[str, Any]]:
    """Run 4D DBSCAN per (map, side, ability) to surface repeatable pro utility lineups & setups."""
    # Precompute baseline round counts and win rates per (map, side) for win-rate lift
    base_rows = con.execute(
        """
        WITH tr AS (
            SELECT DISTINCT
                r.game_id,
                r.round_num,
                g.map_name,
                CASE WHEN r.attacker_team_id = ? THEN 'attacker' ELSE 'defender' END AS side,
                CASE WHEN r.winner_team_id = ? THEN 1 ELSE 0 END AS won
            FROM rounds r
            JOIN games g ON g.game_id = r.game_id
            WHERE (r.attacker_team_id = ? OR r.defender_team_id = ?) AND g.session_valid = TRUE
        )
        SELECT map_name, side, COUNT(*) AS rounds, AVG(won) AS win_rate
        FROM tr
        GROUP BY map_name, side
        """,
        [team_id, team_id, team_id, team_id],
    ).fetchall()

    baseline_map_side: dict[tuple[str, str], tuple[int, float]] = {
        (m, s): (int(cnt), float(wr or 0.0)) for m, s, cnt, wr in base_rows
    }

    cast_rows = con.execute(
        """
        SELECT
            c.map_name, c.side, c.ability, c.tactical_role, c.physics_class,
            c.game_id, c.round_num, c.player_name, c.agent,
            c.cast_x, c.cast_y, c.est_land_x, c.est_land_y,
            c.est_dist_m, c.elapsed_s, c.landing_confidence,
            CASE WHEN r.winner_team_id = c.team_id THEN 1 ELSE 0 END AS won
        FROM ability_casts c
        JOIN rounds r ON r.game_id = c.game_id AND r.round_num = c.round_num
        WHERE c.team_id = ?
          AND c.tactical_role != 'MOBILITY_SELF'
          AND c.landing_confidence >= 0.45
        """,
        [team_id],
    ).fetchall()

    grouped: dict[tuple[str, str, str], list[tuple[Any, ...]]] = {}
    for row in cast_rows:
        grouped.setdefault((row[0], row[1], row[2]), []).append(row)

    clusters: list[dict[str, Any]] = []
    for (map_name, side, ability), items in grouped.items():
        if len(items) < min_cluster_size:
            continue
        base_rounds, base_wr = baseline_map_side.get((map_name, side), (1, 0.5))

        # 4D space in meters: cast origin (weight 0.85) + projected landing (weight 1.0)
        pts = np.array(
            [
                [
                    (it[9] / 100.0) * 0.85,
                    (it[10] / 100.0) * 0.85,
                    (it[11] / 100.0),
                    (it[12] / 100.0),
                ]
                for it in items
            ],
            dtype=np.float64,
        )
        labels = DBSCAN(eps=eps_meters, min_samples=min_cluster_size).fit_predict(pts)
        for lbl in set(labels):
            if lbl == -1:
                continue
            members = [items[i] for i in range(len(items)) if labels[i] == lbl]
            cx = float(np.mean([m[9] for m in members]))
            cy = float(np.mean([m[10] for m in members]))
            lx = float(np.mean([m[11] for m in members]))
            ly = float(np.mean([m[12] for m in members]))

            cast_spread_m = float(np.mean([math.hypot(m[9] - cx, m[10] - cy) / 100.0 for m in members]))
            land_spread_m = float(np.mean([math.hypot(m[11] - lx, m[12] - ly) / 100.0 for m in members]))
            dist_m = math.hypot(lx - cx, ly - cy) / 100.0
            avg_t = float(np.mean([m[14] for m in members]))
            avg_conf = float(np.mean([m[15] for m in members]))

            # Unique rounds where this setup fired (avoids double-counting multi-charge casts)
            round_outcomes: dict[tuple[str, int], int] = {}
            for m in members:
                round_outcomes[(m[5], int(m[6]))] = int(m[16])
            uniq_rounds = len(round_outcomes)
            if uniq_rounds < min_cluster_size:
                continue
            wr = sum(round_outcomes.values()) / max(uniq_rounds, 1)
            lift_pp = (wr - base_wr) * 100.0
            cov_pct = min(100.0, (uniq_rounds / max(base_rounds, 1)) * 100.0)

            top_player = max({m[7] for m in members}, key=lambda p: sum(1 for m in members if m[7] == p))
            top_agent = max({m[8] for m in members}, key=lambda a: sum(1 for m in members if m[8] == a))
            role = members[0][3]
            pclass = members[0][4]
            phase = (
                "PRE_ROUND_SETUP"
                if avg_t <= 0.5
                else ("EARLY_0_25s" if avg_t < 25.0 else ("MID_25_55s" if avg_t < 55.0 else "LATE_55s+"))
            )

            clusters.append({
                "map_name": map_name,
                "side": side,
                "ability": ability,
                "tactical_role": role,
                "physics_class": pclass,
                "top_player": top_player,
                "top_agent": top_agent,
                "occurrences": len(members),
                "unique_rounds": uniq_rounds,
                "round_coverage_pct": round(cov_pct, 1),
                "win_rate_pct": round(wr * 100.0, 1),
                "baseline_win_rate_pct": round(base_wr * 100.0, 1),
                "win_rate_lift_pp": round(lift_pp, 1),
                "cast_x": round(cx, 1),
                "cast_y": round(cy, 1),
                "land_x": round(lx, 1),
                "land_y": round(ly, 1),
                "throw_dist_m": round(dist_m, 1),
                "cast_spread_m": round(cast_spread_m, 2),
                "land_spread_m": round(land_spread_m, 2),
                "avg_elapsed_s": round(avg_t, 1),
                "phase": phase,
                "avg_confidence": round(avg_conf, 3),
                "is_signature_lineup": bool(pclass == "BALLISTIC_THROW" and dist_m >= 10.0 and cast_spread_m <= 3.5),
            })

    # Rank by tactical repeatability & win impact
    clusters.sort(key=lambda c: (-(c["unique_rounds"] * (1.0 + max(0.0, c["win_rate_lift_pp"]) / 50.0)), -c["occurrences"]))
    return clusters


def build_antistrat_matchup_brief(
    our_team_name: str,
    opp_team_name: str,
    opp_clusters: list[dict[str, Any]],
    opp_op_profile: dict[str, Any],
    opp_map_stats: list[dict[str, Any]],
) -> dict[str, Any]:
    """Generate a coach-ready Anti-Strat Dossier for Cloud9 / Cloud9 GC vs a specific opponent."""
    signature_lineups = [c for c in opp_clusters if c["is_signature_lineup"]][:6]
    high_impact_setups = [
        c for c in opp_clusters if c["unique_rounds"] >= 4 and c["win_rate_lift_pp"] >= 5.0
    ][:6]

    bullet_actions: list[dict[str, str]] = []
    if signature_lineups:
        top_l = signature_lineups[0]
        bullet_actions.append({
            "category": "SIGNATURE_LINEUP_DENIAL",
            "map": top_l["map_name"],
            "side": top_l["side"],
            "headline": (
                f"Disrupt {opp_team_name}'s {top_l['top_player']} ({top_l['top_agent'].title()}) "
                f"{top_l['ability']} lineup on {top_l['map_name'].title()} ({top_l['side'].upper()})"
            ),
            "evidence": (
                f"Executed in {top_l['round_coverage_pct']}% of rounds ({top_l['unique_rounds']}x), "
                f"tight {top_l['cast_spread_m']}m cast origin, projected {top_l['throw_dist_m']}m throw "
                f"at avg {top_l['avg_elapsed_s']}s ({top_l['win_rate_pct']}% round WR, "
                f"{top_l['win_rate_lift_pp']:+.1f} pp lift)."
            ),
        })

    if high_impact_setups:
        hi = high_impact_setups[0]
        bullet_actions.append({
            "category": "WIN_CONDITION_BREAK",
            "map": hi["map_name"],
            "side": hi["side"],
            "headline": (
                f"Counter {hi['top_agent'].title()} {hi['ability']} timing spike "
                f"at {hi['avg_elapsed_s']}s on {hi['map_name'].title()}"
            ),
            "evidence": (
                f"When {opp_team_name} lands this {hi['tactical_role'].lower().replace('_', ' ')} setup, "
                f"their win rate jumps from {hi['baseline_win_rate_pct']}% to {hi['win_rate_pct']}% "
                f"({hi['win_rate_lift_pp']:+.1f} pp across {hi['unique_rounds']} rounds)."
            ),
        })

    for note in opp_op_profile.get("counter_playbook", [])[:2]:
        bullet_actions.append({
            "category": note["tag"],
            "map": opp_op_profile["map_affinity"][0]["map_name"] if opp_op_profile.get("map_affinity") else "all",
            "side": "defender",
            "headline": note["title"],
            "evidence": note["detail"],
        })

    sig_maps = [m for m in opp_map_stats if m["games"] >= 3] or opp_map_stats
    strongest_map = max(sig_maps, key=lambda m: (m["win_rate_pct"], m["games"]), default=None)
    weakest_map = min(sig_maps, key=lambda m: (m["win_rate_pct"], -m["games"]), default=None)

    return {
        "our_team": our_team_name,
        "opponent": opp_team_name,
        "recommended_ban": strongest_map["map_name"] if strongest_map else None,
        "recommended_ban_wr": strongest_map["win_rate_pct"] if strongest_map else None,
        "recommended_pick": weakest_map["map_name"] if weakest_map else None,
        "recommended_pick_wr": weakest_map["win_rate_pct"] if weakest_map else None,
        "signature_lineups_count": len(signature_lineups),
        "top_signature_lineups": signature_lineups[:4],
        "action_items": bullet_actions,
    }
