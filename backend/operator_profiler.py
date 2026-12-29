"""Operator, Outlaw & Sniper Tendency Profiler for VALORANT & Game Changers.

Computes per-team and per-player sniper intelligence directly from DuckDB:
- Operator / Outlaw / Marshal / Chamber Tour-de-Force buy rates (DEF vs ATK)
- Economy trigger thresholds (median/p25 net worth & team loadout when pulling Op)
- Round Win-Rate Lift when fielding an Operator vs non-Op Full Buys
- Opening-duel dominance (first bloods, avg engagement distance, timing buckets)
- Post-pick reposition behavior (Aggressive Re-Peeker vs One-and-Done Anchor)
- Clustered Op Sightline Lanes per (team, map, side) — aggregated & license-safe
- Actionable Counter-Op Playbook recommendations for Cloud9 / Cloud9 GC coaches.
"""
from __future__ import annotations

import math
from typing import Any

import duckdb
import numpy as np
from sklearn.cluster import DBSCAN

from backend.config import resolve_db_path


def _timing_bucket(elapsed_s: float) -> str:
    if elapsed_s < 25.0:
        return "EARLY_0_25s"
    if elapsed_s < 55.0:
        return "MID_25_55s"
    return "LATE_55s+"


def compute_team_operator_profile(
    con: duckdb.DuckDBPyConnection,
    team_id: str,
    team_name: str,
) -> dict[str, Any]:
    """Build complete Operator/Outlaw/Sniper scouting profile for a team."""
    # 1. Round-level Operator & Outlaw buy rates + Win-Rate Lift (DEF vs ATK)
    buy_rows = con.execute(
        """
        WITH team_rounds AS (
            SELECT
                ri.game_id,
                ri.round_num,
                ri.side,
                g.map_name,
                BOOL_OR(ri.has_operator) AS team_has_op,
                BOOL_OR(ri.has_outlaw) AS team_has_outlaw,
                BOOL_OR(ri.has_marshal) AS team_has_marshal,
                SUM(ri.loadout_value) AS team_loadout,
                MAX(CASE WHEN ri.has_operator THEN ri.net_worth ELSE NULL END) AS op_buyer_net_worth,
                CASE WHEN r.winner_team_id = ? THEN 1 ELSE 0 END AS won,
                CASE WHEN ri.side = 'attacker' THEN r.atk_econ_tier ELSE r.def_econ_tier END AS econ_tier
            FROM round_inventories ri
            JOIN rounds r ON r.game_id = ri.game_id AND r.round_num = ri.round_num
            JOIN games g ON g.game_id = ri.game_id
            WHERE ri.team_id = ? AND g.session_valid = TRUE
            GROUP BY ri.game_id, ri.round_num, ri.side, g.map_name, r.winner_team_id, r.atk_econ_tier, r.def_econ_tier
        )
        SELECT
            side,
            COUNT(*) AS total_rounds,
            SUM(CASE WHEN team_has_op THEN 1 ELSE 0 END) AS op_rounds,
            SUM(CASE WHEN team_has_outlaw THEN 1 ELSE 0 END) AS outlaw_rounds,
            SUM(CASE WHEN team_has_marshal THEN 1 ELSE 0 END) AS marshal_rounds,
            AVG(CASE WHEN team_has_op THEN won ELSE NULL END) AS op_win_rate,
            AVG(CASE WHEN NOT team_has_op AND econ_tier = 'FULL_BUY' THEN won ELSE NULL END) AS fullbuy_noop_win_rate,
            QUANTILE_CONT(CASE WHEN team_has_op THEN team_loadout ELSE NULL END, 0.25) AS op_team_loadout_p25,
            QUANTILE_CONT(CASE WHEN team_has_op THEN team_loadout ELSE NULL END, 0.50) AS op_team_loadout_med,
            QUANTILE_CONT(op_buyer_net_worth, 0.25) AS op_buyer_nw_p25,
            QUANTILE_CONT(op_buyer_net_worth, 0.50) AS op_buyer_nw_med
        FROM team_rounds
        GROUP BY side
        """,
        [team_id, team_id],
    ).fetchall()

    side_summary: dict[str, dict[str, Any]] = {}
    tot_rounds, tot_op_rounds, tot_outlaw_rounds = 0, 0, 0
    for row in buy_rows:
        side, tr, opr, outr, marr, op_wr, fb_wr, tl_p25, tl_med, nw_p25, nw_med = row
        tot_rounds += int(tr or 0)
        tot_op_rounds += int(opr or 0)
        tot_outlaw_rounds += int(outr or 0)
        op_wr_f = round(float(op_wr) * 100.0, 1) if op_wr is not None else None
        fb_wr_f = round(float(fb_wr) * 100.0, 1) if fb_wr is not None else None
        lift = round(op_wr_f - fb_wr_f, 1) if (op_wr_f is not None and fb_wr_f is not None) else None
        side_summary[side] = {
            "total_rounds": int(tr),
            "op_rounds": int(opr),
            "op_buy_rate_pct": round((opr / max(tr, 1)) * 100.0, 1),
            "outlaw_rounds": int(outr),
            "outlaw_buy_rate_pct": round((outr / max(tr, 1)) * 100.0, 1),
            "marshal_rounds": int(marr),
            "op_round_win_rate_pct": op_wr_f,
            "fullbuy_noop_win_rate_pct": fb_wr_f,
            "op_win_rate_lift_pp": lift,
            "op_trigger_team_loadout_p25": int(tl_p25) if tl_p25 is not None else None,
            "op_trigger_team_loadout_med": int(tl_med) if tl_med is not None else None,
            "op_buyer_net_worth_p25": int(nw_p25) if nw_p25 is not None else None,
            "op_buyer_net_worth_med": int(nw_med) if nw_med is not None else None,
        }

    # 2. Primary Sniper / AWPer Player Leaderboard for this team
    player_rows = con.execute(
        """
        WITH buys AS (
            SELECT
                ri.player_id,
                ANY_VALUE(ri.player_name) AS player_name,
                MODE(ri.agent) AS primary_agent,
                COUNT(*) AS rounds_played,
                SUM(CASE WHEN ri.has_operator THEN 1 ELSE 0 END) AS op_rounds,
                SUM(CASE WHEN ri.has_operator AND ri.side = 'defender' THEN 1 ELSE 0 END) AS def_op_rounds,
                SUM(CASE WHEN ri.has_operator AND ri.side = 'attacker' THEN 1 ELSE 0 END) AS atk_op_rounds,
                SUM(CASE WHEN ri.has_outlaw THEN 1 ELSE 0 END) AS outlaw_rounds,
                AVG(CASE WHEN ri.has_operator THEN ri.net_worth ELSE NULL END) AS avg_op_net_worth
            FROM round_inventories ri
            JOIN games g ON g.game_id = ri.game_id
            WHERE ri.team_id = ? AND g.session_valid = TRUE
            GROUP BY ri.player_id
        ),
        sniper_k AS (
            SELECT
                killer_id AS player_id,
                COUNT(*) AS sniper_kills,
                SUM(CASE WHEN weapon = 'operator' THEN 1 ELSE 0 END) AS op_kills,
                SUM(CASE WHEN weapon = 'outlaw' THEN 1 ELSE 0 END) AS outlaw_kills,
                SUM(CASE WHEN weapon = 'tour-de-force' THEN 1 ELSE 0 END) AS chamber_ult_kills,
                SUM(CASE WHEN is_first_kill THEN 1 ELSE 0 END) AS sniper_first_bloods,
                AVG(distance_m) AS avg_kill_dist_m,
                AVG(elapsed_s) AS avg_kill_elapsed_s,
                SUM(CASE WHEN elapsed_s < 25.0 THEN 1 ELSE 0 END) AS early_kills
            FROM kills
            WHERE killer_team_id = ? AND is_sniper_kill = TRUE
            GROUP BY killer_id
        ),
        op_deaths AS (
            SELECT
                ri.player_id,
                COUNT(*) AS op_round_deaths
            FROM round_inventories ri
            JOIN kills k ON k.game_id = ri.game_id AND k.round_num = ri.round_num AND k.victim_id = ri.player_id
            WHERE ri.team_id = ? AND ri.has_operator = TRUE
            GROUP BY ri.player_id
        )
        SELECT
            b.player_id,
            b.player_name,
            b.primary_agent,
            b.rounds_played,
            b.op_rounds,
            b.def_op_rounds,
            b.atk_op_rounds,
            b.outlaw_rounds,
            b.avg_op_net_worth,
            COALESCE(sk.sniper_kills, 0) AS sniper_kills,
            COALESCE(sk.op_kills, 0) AS op_kills,
            COALESCE(sk.outlaw_kills, 0) AS outlaw_kills,
            COALESCE(sk.chamber_ult_kills, 0) AS chamber_ult_kills,
            COALESCE(sk.sniper_first_bloods, 0) AS sniper_first_bloods,
            sk.avg_kill_dist_m,
            sk.avg_kill_elapsed_s,
            COALESCE(sk.early_kills, 0) AS early_kills,
            COALESCE(od.op_round_deaths, 0) AS op_round_deaths
        FROM buys b
        LEFT JOIN sniper_k sk ON sk.player_id = b.player_id
        LEFT JOIN op_deaths od ON od.player_id = b.player_id
        WHERE b.op_rounds >= 2 OR COALESCE(sk.sniper_kills, 0) >= 3
        ORDER BY b.op_rounds DESC, COALESCE(sk.sniper_kills, 0) DESC
        LIMIT 8
        """,
        [team_id, team_id, team_id],
    ).fetchall()

    # 3. Compute Post-Pick Reposition Behavior per Sniper Player
    reposition_stats = _compute_post_pick_reposition(con, team_id)

    players: list[dict[str, Any]] = []
    for r in player_rows:
        (
            pid, pname, agent, rp, opr, def_op, atk_op, outr, avg_nw,
            sk, opk, outk, ch_ult, sfb, avg_d, avg_t, early_k, op_d,
        ) = r
        rep = reposition_stats.get(pid, {})
        op_kpr = round(opk / max(opr, 1), 2) if opr else 0.0
        op_kd = round(opk / max(op_d, 1), 2) if opr else 0.0
        fb_share = round((sfb / max(sk, 1)) * 100.0, 1) if sk else 0.0
        early_share = round((early_k / max(sk, 1)) * 100.0, 1) if sk else 0.0
        players.append({
            "player_id": pid,
            "player_name": pname,
            "primary_agent": agent,
            "rounds_played": int(rp),
            "op_rounds": int(opr),
            "op_buy_rate_pct": round((opr / max(rp, 1)) * 100.0, 1),
            "def_op_rounds": int(def_op),
            "atk_op_rounds": int(atk_op),
            "outlaw_rounds": int(outr),
            "avg_op_net_worth": int(avg_nw) if avg_nw is not None else None,
            "sniper_kills": int(sk),
            "op_kills": int(opk),
            "outlaw_kills": int(outk),
            "chamber_ult_kills": int(ch_ult),
            "op_kills_per_op_round": op_kpr,
            "op_kd": op_kd,
            "sniper_first_bloods": int(sfb),
            "sniper_first_blood_share_pct": fb_share,
            "early_pick_share_pct": early_share,
            "avg_engagement_dist_m": round(float(avg_d), 1) if avg_d is not None else None,
            "avg_kill_elapsed_s": round(float(avg_t), 1) if avg_t is not None else None,
            "post_pick_reposition_m": rep.get("median_reposition_m"),
            "post_pick_dt_s": rep.get("median_dt_s"),
            "reposition_archetype": rep.get("archetype", "INSUFFICIENT_SAMPLE"),
        })

    # 4. Clustered Aggregated Op Sightline Lanes per (map, side)
    sightline_lanes = _cluster_sniper_sightlines(con, team_id)

    # 5. Per-Map Operator Affinity
    map_rows = con.execute(
        """
        SELECT
            g.map_name,
            COUNT(DISTINCT (ri.game_id, ri.round_num)) AS rounds,
            COUNT(DISTINCT CASE WHEN ri.has_operator THEN (ri.game_id, ri.round_num) END) AS op_rounds,
            COUNT(DISTINCT CASE WHEN ri.has_outlaw THEN (ri.game_id, ri.round_num) END) AS outlaw_rounds
        FROM round_inventories ri
        JOIN games g ON g.game_id = ri.game_id
        WHERE ri.team_id = ? AND g.session_valid = TRUE
        GROUP BY g.map_name
        HAVING COUNT(DISTINCT (ri.game_id, ri.round_num)) >= 12
        ORDER BY (COUNT(DISTINCT CASE WHEN ri.has_operator THEN (ri.game_id, ri.round_num) END) * 1.0
                  / COUNT(DISTINCT (ri.game_id, ri.round_num))) DESC
        """,
        [team_id],
    ).fetchall()

    map_affinity = [
        {
            "map_name": m,
            "rounds": int(rd),
            "op_rounds": int(opr),
            "op_buy_rate_pct": round((opr / max(rd, 1)) * 100.0, 1),
            "outlaw_rounds": int(outr),
            "outlaw_buy_rate_pct": round((outr / max(rd, 1)) * 100.0, 1),
        }
        for m, rd, opr, outr in map_rows
    ]

    # 6. Auto-generated Counter-Op Coaching Playbook
    counter_playbook = _build_counter_op_playbook(team_name, side_summary, players, map_affinity, sightline_lanes)

    return {
        "team_id": team_id,
        "team_name": team_name,
        "total_rounds": tot_rounds,
        "total_op_rounds": tot_op_rounds,
        "overall_op_buy_rate_pct": round((tot_op_rounds / max(tot_rounds, 1)) * 100.0, 1),
        "overall_outlaw_buy_rate_pct": round((tot_outlaw_rounds / max(tot_rounds, 1)) * 100.0, 1),
        "side_summary": side_summary,
        "sniper_players": players,
        "map_affinity": map_affinity,
        "sightline_lanes": sightline_lanes,
        "counter_playbook": counter_playbook,
    }


def _compute_post_pick_reposition(
    con: duckdb.DuckDBPyConnection,
    team_id: str,
) -> dict[str, dict[str, Any]]:
    """Measure how far a sniper moves after scoring kill #1 before their next engagement/death."""
    rows = con.execute(
        """
        SELECT game_id, round_num, elapsed_s, killer_id, killer_x, killer_y, victim_id, victim_x, victim_y, is_sniper_kill
        FROM kills
        WHERE (killer_team_id = ? OR victim_team_id = ?)
          AND killer_x IS NOT NULL AND victim_x IS NOT NULL
        ORDER BY game_id, round_num, elapsed_s
        """,
        [team_id, team_id],
    ).fetchall()

    by_round: dict[tuple[str, int], list[tuple[Any, ...]]] = {}
    for r in rows:
        by_round.setdefault((r[0], int(r[1])), []).append(r)

    player_moves: dict[str, list[tuple[float, float]]] = {}
    for evs in by_round.values():
        for i, ev in enumerate(evs):
            _, _, t1, kid, kx1, ky1, _, _, _, is_snip = ev
            if not is_snip:
                continue
            # Find next kill or death involving this same player in the same round
            for nxt in evs[i + 1 :]:
                _, _, t2, n_kid, n_kx, n_ky, n_vid, n_vx, n_vy, _ = nxt
                if n_kid == kid:
                    dist_m = math.hypot(n_kx - kx1, n_ky - ky1) / 100.0
                    player_moves.setdefault(kid, []).append((dist_m, max(0.0, t2 - t1)))
                    break
                if n_vid == kid:
                    dist_m = math.hypot(n_vx - kx1, n_vy - ky1) / 100.0
                    player_moves.setdefault(kid, []).append((dist_m, max(0.0, t2 - t1)))
                    break

    out: dict[str, dict[str, Any]] = {}
    for pid, pairs in player_moves.items():
        if len(pairs) < 3:
            continue
        dists = np.array([p[0] for p in pairs])
        dts = np.array([p[1] for p in pairs])
        med_d = float(np.median(dists))
        med_t = float(np.median(dts))
        if med_d < 6.5:
            arch = "AGGRESSIVE_REPEEKER"
        elif med_d < 15.0:
            arch = "HYBRID_REPOSITIONER"
        else:
            arch = "ONE_AND_DONE_ANCHOR"
        out[pid] = {
            "n_followups": len(pairs),
            "median_reposition_m": round(med_d, 1),
            "median_dt_s": round(med_t, 1),
            "archetype": arch,
        }
    return out


def _cluster_sniper_sightlines(
    con: duckdb.DuckDBPyConnection,
    team_id: str,
) -> list[dict[str, Any]]:
    """Cluster 4D sniper kill sightlines (killer_xy -> victim_xy) into aggregated pro Op lanes."""
    rows = con.execute(
        """
        SELECT
            map_name, killer_side, weapon, killer_name,
            killer_x, killer_y, victim_x, victim_y,
            elapsed_s, distance_m, is_first_kill
        FROM kills
        WHERE killer_team_id = ?
          AND is_sniper_kill = TRUE
          AND killer_x IS NOT NULL AND victim_x IS NOT NULL
        """,
        [team_id],
    ).fetchall()

    grouped: dict[tuple[str, str], list[tuple[Any, ...]]] = {}
    for r in rows:
        grouped.setdefault((r[0], r[1]), []).append(r)

    lanes: list[dict[str, Any]] = []
    for (map_name, side), items in grouped.items():
        if len(items) < 2:
            continue
        # 4D vector in meters: [killer_x_m, killer_y_m, victim_x_m * 0.65, victim_y_m * 0.65]
        pts = np.array(
            [[it[4] / 100.0, it[5] / 100.0, (it[6] / 100.0) * 0.65, (it[7] / 100.0) * 0.65] for it in items],
            dtype=np.float64,
        )
        labels = DBSCAN(eps=9.5, min_samples=2).fit_predict(pts)
        for lbl in set(labels):
            if lbl == -1:
                continue
            members = [items[i] for i in range(len(items)) if labels[i] == lbl]
            kx = float(np.mean([m[4] for m in members]))
            ky = float(np.mean([m[5] for m in members]))
            vx = float(np.mean([m[6] for m in members]))
            vy = float(np.mean([m[7] for m in members]))
            avg_t = float(np.mean([m[8] for m in members]))
            avg_d = float(np.mean([m[9] for m in members if m[9] is not None]))
            fb_cnt = sum(1 for m in members if m[10])
            top_player = max({m[3] for m in members}, key=lambda p: sum(1 for m in members if m[3] == p))
            top_weapon = max({m[2] for m in members}, key=lambda w: sum(1 for m in members if m[2] == w))
            lanes.append({
                "map_name": map_name,
                "side": side,
                "count": len(members),
                "first_blood_count": fb_cnt,
                "top_player": top_player,
                "top_weapon": top_weapon,
                "hold_x": round(kx, 1),
                "hold_y": round(ky, 1),
                "target_x": round(vx, 1),
                "target_y": round(vy, 1),
                "avg_dist_m": round(avg_d, 1),
                "avg_elapsed_s": round(avg_t, 1),
                "timing_window": _timing_bucket(avg_t),
            })

    lanes.sort(key=lambda x: (-x["count"], -x["first_blood_count"]))
    return lanes[:40]


def _build_counter_op_playbook(
    team_name: str,
    side_summary: dict[str, dict[str, Any]],
    players: list[dict[str, Any]],
    map_affinity: list[dict[str, Any]],
    lanes: list[dict[str, Any]],
) -> list[dict[str, str]]:
    notes: list[dict[str, str]] = []
    def_s = side_summary.get("defender", {})
    atk_s = side_summary.get("attacker", {})

    if def_s.get("op_buy_rate_pct", 0) >= 12.0:
        lift = def_s.get("op_win_rate_lift_pp")
        lift_txt = f" (+{lift} pp win-rate lift vs non-Op full buys)" if lift and lift > 0 else ""
        nw = def_s.get("op_buyer_net_worth_p25")
        nw_txt = f" starting as early as {nw:,} personal net worth" if nw else ""
        notes.append({
            "priority": "HIGH",
            "tag": "DEFENSE_OP_ECONOMY",
            "title": f"Deny {team_name}'s Defender Operator Economy",
            "detail": (
                f"{team_name} fields an Operator in {def_s['op_buy_rate_pct']}% of Defender rounds"
                f"{lift_txt}{nw_txt}. Force utility-heavy jump-spots or double-swing early peeks "
                f"whenever their AWPer crosses the 5,200+ credit threshold."
            ),
        })

    if players:
        lead = players[0]
        arch = lead.get("reposition_archetype")
        if arch == "AGGRESSIVE_REPEEKER":
            counter = "Double-peek / immediate flash-trade after first shot — they stay within ~6m and re-challenge."
        elif arch == "ONE_AND_DONE_ANCHOR":
            counter = "Do not burn post-pick dry-swings on the first angle — they immediately fall off >15m; flood-take the vacated space with initiator util."
        else:
            counter = "Pair smoke + flash off-angle clears to punish their mid-range reposition."
        notes.append({
            "priority": "HIGH",
            "tag": "AWPER_PROFILE",
            "title": f"Primary Sniper Threat: {lead['player_name']} ({lead['primary_agent'].title()})",
            "detail": (
                f"{lead['op_rounds']} Op rounds ({lead['op_kills']} Op kills, {lead['op_kd']} Op K/D, "
                f"{lead['sniper_first_blood_share_pct']}% first-blood share, avg {lead['avg_engagement_dist_m']}m). "
                f"Archetype: {arch}. Counter: {counter}"
            ),
        })

    if map_affinity and map_affinity[0]["op_buy_rate_pct"] >= 15.0:
        top_m = map_affinity[0]
        notes.append({
            "priority": "MEDIUM",
            "tag": "MAP_OP_SPIKE",
            "title": f"Peak Op Exposure on {top_m['map_name'].title()}",
            "detail": (
                f"{team_name}'s highest Operator density is on {top_m['map_name'].title()} "
                f"({top_m['op_buy_rate_pct']}% of rounds, plus {top_m['outlaw_buy_rate_pct']}% Outlaw). "
                f"Prioritize info-drone / recon-dart clears before committing main chokepoints."
            ),
        })

    if atk_s.get("outlaw_buy_rate_pct", 0) >= 6.0 or def_s.get("outlaw_buy_rate_pct", 0) >= 8.0:
        notes.append({
            "priority": "MEDIUM",
            "tag": "OUTLAW_ANTI_ECO",
            "title": "Outlaw Light-Shield Punish Risk",
            "detail": (
                f"{team_name} leverages the Outlaw in {def_s.get('outlaw_buy_rate_pct', 0)}% DEF / "
                f"{atk_s.get('outlaw_buy_rate_pct', 0)}% ATK rounds. Upgrade key entry players to Heavy Shields "
                f"(150 HP) on bonus/anti-force rounds to prevent 140-damage one-shots."
            ),
        })

    return notes[:4]
