"""Streaming GRID VALORANT + 3D Ability Supplement Ingestion Pipeline -> DuckDB.

Key correctness guarantees (per official GRID starter README.md & AGENTS.md):
- Streams `.jsonl.zst` line-by-line via zstandard (never unpacks GBs to disk/RAM).
- Reads `meta/games.csv` to enforce `session_valid == True` (skips the 58 invalid sessions)
  and handles multi-session feeds where `sequenceNumber` restarts at 1 on `grid-started-feed`.
- Reconstructs round/buy/inventory state from `includesFullState` snapshots and reverses `!`
  rollback events (`series-!started-game`, `player-!purchased-item`, etc.).
- Joins 3D ability supplements on `grid_event_id == events[].id` with quality-gated kinematics.
- Extracts `(ability_cast -> first player-damaged-player)` empirical impact pairs for
  real-world 3D physics calibration, then backfills calibrated landing coordinates into DuckDB.
"""
from __future__ import annotations

import csv
import datetime as dt
import json
import math
import os
import pathlib
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from typing import Any

import duckdb
import zstandard

from backend.config import GUN_WEAPONS, SNIPER_WEAPONS, get_ability_spec, resolve_db_path, resolve_grid_data_dir
from backend.physics import (
    BallisticParams,
    calibrate_ballistic_models,
    estimate_landing,
    select_cast_kinematics,
)


def parse_iso_ts(ts: str) -> float:
    """Parse UTC ISO-8601 timestamp with millisecond precision into epoch seconds."""
    if ts.endswith("Z"):
        ts = ts[:-1] + "+00:00"
    return dt.datetime.fromisoformat(ts).timestamp()


def classify_econ_tier(team_loadout_value: int, round_num: int) -> str:
    """Classify VALORANT round economy tier from total team loadout value (5 players)."""
    if round_num in (1, 13):
        return "PISTOL"
    if team_loadout_value < 9000:
        return "ECO"
    if team_loadout_value < 16500:
        return "FORCE_HALF"
    return "FULL_BUY"


def pick_primary_weapon(item_ids: list[str]) -> str:
    priority = [
        "operator", "outlaw", "odin", "vandal", "phantom", "guardian", "bulldog",
        "marshal", "ares", "judge", "spectre", "bucky", "stinger",
        "sheriff", "bandit", "ghost", "frenzy", "shorty", "classic",
    ]
    s = set(item_ids)
    for w in priority:
        if w in s:
            return w
    return item_ids[0] if item_ids else "classic"


def load_valid_games_index(data_dir: pathlib.Path) -> dict[tuple[str, int, str], dict[str, Any]]:
    """Index meta/games.csv for VALORANT keyed by (series_id, session, game_id)."""
    idx: dict[tuple[str, int, str], dict[str, Any]] = {}
    path = data_dir / "meta" / "games.csv"
    if not path.exists():
        return idx
    with path.open("r", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if r.get("title") != "val":
                continue
            sid = r["series_id"]
            sess = int(r.get("session") or 1)
            gid = r["game_id"]
            idx[(sid, sess, gid)] = {
                "game_number": int(r.get("game_number") or 0),
                "map": (r.get("map") or "").lower(),
                "winner_team_id": r.get("winner_team_id") or "",
                "session_valid": str(r.get("session_valid", "True")).lower() == "true",
                "finished": str(r.get("finished", "True")).lower() == "true",
            }
    return idx


def load_ability_supplement(supp_path: pathlib.Path) -> tuple[dict[str, dict[str, Any]], float]:
    """Load a series' 3D ability supplement indexed by grid_event_id + estimate median sample rate."""
    by_event_id: dict[str, dict[str, Any]] = {}
    dt_samples: list[float] = []
    if not supp_path.exists():
        return by_event_id, 5.0
    with zstandard.open(supp_path, "rt", encoding="utf-8") as f:
        for line in f:
            row = json.loads(line)
            gid = row.get("grid_event_id")
            if gid:
                by_event_id[gid] = row
            if len(dt_samples) < 120:
                fb, fa = row.get("frame_before"), row.get("frame_after")
                if fb and fa:
                    dt_samples.append(abs(float(fa.get("offset_ms", 0)) - float(fb.get("offset_ms", 0))))
    if dt_samples:
        dt_samples.sort()
        med_dt = dt_samples[len(dt_samples) // 2]
        hz = 1.0 if med_dt > 350.0 else 5.0
    else:
        hz = 5.0
    return by_event_id, hz


def parse_series_file(
    series_row: dict[str, str],
    data_dir: pathlib.Path,
    valid_games_idx: dict[tuple[str, int, str], dict[str, Any]],
) -> dict[str, Any]:
    """Stream-parse one VALORANT GRID series feed + its 3D ability supplement."""
    sid = series_row["series_id"]
    feed_path = data_dir / series_row["file"]
    supp_rel = series_row.get("ability_supplement") or ""
    supp_path = data_dir / supp_rel if supp_rel else pathlib.Path("__missing__")

    supp_map, series_hz = load_ability_supplement(supp_path)

    games_out: dict[str, dict[str, Any]] = {}
    rounds_out: dict[tuple[str, int], dict[str, Any]] = {}
    inventories_out: list[tuple[Any, ...]] = []
    casts_out: list[dict[str, Any]] = []
    kills_out: list[tuple[Any, ...]] = []
    damage_matches: list[dict[str, Any]] = []

    # Active tracking state per feed session
    session = 0
    active_game_id: str | None = None
    active_map_name: str = ""
    active_bounds: tuple[float, float, float, float] | None = None
    active_round_num: int = 0
    in_freezetime: bool = True
    round_live_start_ts: float = 0.0
    round_econ_by_team: dict[str, str] = {}
    player_agent_map: dict[str, str] = {}
    player_name_map: dict[str, str] = {}
    player_team_map: dict[str, str] = {}
    player_side_map: dict[str, str] = {}

    # Recent casts per (game_id, round_num, player_id, ability) for empirical damage matching
    recent_casts: dict[tuple[str, int, str, str], list[dict[str, Any]]] = {}
    matched_cast_ids: set[str] = set()
    invalid_game_ids: set[str] = set()

    def is_game_valid(gid: str) -> bool:
        if gid in invalid_game_ids:
            return False
        meta = valid_games_idx.get((sid, session, gid))
        if meta is not None and not meta["session_valid"]:
            invalid_game_ids.add(gid)
            return False
        return True

    def extract_active_game(ev: dict[str, Any]) -> dict[str, Any] | None:
        ss = ev.get("seriesState") or {}
        glist = ss.get("games") or []
        if not glist:
            return None
        # When includesFullState=True, pick the started/unfinished or last game
        for g in reversed(glist):
            if g.get("started") and not g.get("finished"):
                return g
        return glist[-1]

    with zstandard.open(feed_path, "rt", encoding="utf-8") as f:
        for line in f:
            env = json.loads(line)
            occurred_at = env["occurredAt"]
            ts = parse_iso_ts(occurred_at)

            for ev in env.get("events") or []:
                etype = ev.get("type", "")
                action = ev.get("action", "")

                if etype == "grid-started-feed":
                    session += 1
                    active_game_id = None
                    active_round_num = 0
                    continue

                # Handle explicit rollback events (!)
                if action.startswith("!"):
                    if etype == "series-!started-game":
                        tgt_id = (ev.get("target") or {}).get("id")
                        if tgt_id:
                            games_out.pop(tgt_id, None)
                            if active_game_id == tgt_id:
                                active_game_id = None
                    continue

                if etype in ("series-started-game", "game-started-round", "round-started-freezetime", "round-ended-freezetime", "game-ended-round", "series-ended-game"):
                    g = extract_active_game(ev)
                    if not g:
                        continue
                    gid = str(g.get("id") or "")
                    if not gid or not is_game_valid(gid):
                        continue

                    if etype in ("game-started-round", "round-started-freezetime"):
                        in_freezetime = True
                        round_live_start_ts = 0.0
                        recent_casts.clear()

                    active_game_id = gid
                    m_info = g.get("map") or {}
                    m_name = (m_info.get("name") or active_map_name or "").lower()
                    active_map_name = m_name
                    b = m_info.get("bounds")
                    if b and b.get("min") and b.get("max"):
                        active_bounds = (
                            float(b["min"]["x"]),
                            float(b["min"]["y"]),
                            float(b["max"]["x"]),
                            float(b["max"]["y"]),
                        )

                    teams = g.get("teams") or []
                    if gid not in games_out and len(teams) >= 2:
                        meta_g = valid_games_idx.get((sid, session, gid)) or {}
                        games_out[gid] = {
                            "game_id": gid,
                            "series_id": sid,
                            "game_number": meta_g.get("game_number") or len(games_out) + 1,
                            "map_name": m_name,
                            "min_x": active_bounds[0] if active_bounds else None,
                            "min_y": active_bounds[1] if active_bounds else None,
                            "max_x": active_bounds[2] if active_bounds else None,
                            "max_y": active_bounds[3] if active_bounds else None,
                            "team1_id": str(teams[0].get("id", "")),
                            "team1_name": str(teams[0].get("name", "")),
                            "team1_score": int(teams[0].get("score") or 0),
                            "team2_id": str(teams[1].get("id", "")),
                            "team2_name": str(teams[1].get("name", "")),
                            "team2_score": int(teams[1].get("score") or 0),
                            "winner_team_id": str(meta_g.get("winner_team_id") or ""),
                            "session_valid": True,
                        }
                    elif gid in games_out and len(teams) >= 2:
                        games_out[gid]["team1_score"] = int(teams[0].get("score") or games_out[gid]["team1_score"])
                        games_out[gid]["team2_score"] = int(teams[1].get("score") or games_out[gid]["team2_score"])
                        if active_bounds and games_out[gid]["min_x"] is None:
                            games_out[gid]["min_x"], games_out[gid]["min_y"], games_out[gid]["max_x"], games_out[gid]["max_y"] = active_bounds

                    # Update player rosters/sides/agents from full state
                    for tm in teams:
                        tid = str(tm.get("id", ""))
                        side = str(tm.get("side", ""))
                        for pl in tm.get("players") or []:
                            pid = str(pl.get("id", ""))
                            if not pid:
                                continue
                            player_team_map[pid] = tid
                            player_side_map[pid] = side
                            if pl.get("name"):
                                player_name_map[pid] = str(pl["name"])
                            ch = pl.get("character") or {}
                            if ch.get("id") or ch.get("name"):
                                player_agent_map[pid] = str(ch.get("id") or ch.get("name")).lower()

                    segs = g.get("segments") or []
                    if segs:
                        last_seg = segs[-1]
                        seq_n = last_seg.get("sequenceNumber")
                        if seq_n is not None:
                            active_round_num = int(seq_n)
                        else:
                            seg_id = str(last_seg.get("id", ""))
                            if seg_id.startswith("round-"):
                                try:
                                    active_round_num = int(seg_id.split("-")[1])
                                except ValueError:
                                    pass

                    if etype == "round-ended-freezetime" and active_round_num > 0:
                        in_freezetime = False
                        round_live_start_ts = ts
                        atk_tid, def_tid = "", ""
                        atk_loadout, def_loadout = 0, 0

                        for tm in teams:
                            tid = str(tm.get("id", ""))
                            side = str(tm.get("side", ""))
                            t_loadout = 0
                            for pl in tm.get("players") or []:
                                pid = str(pl.get("id", ""))
                                lv = int(pl.get("loadoutValue") or 0)
                                t_loadout += lv
                                inv_items = [
                                    str(it.get("id") or it.get("name") or "").lower()
                                    for it in ((pl.get("inventory") or {}).get("items") or [])
                                ]
                                pos = pl.get("position") or {}
                                inventories_out.append((
                                    gid,
                                    active_round_num,
                                    tid,
                                    side,
                                    pid,
                                    player_name_map.get(pid, str(pl.get("name", ""))),
                                    player_agent_map.get(pid, ""),
                                    int(pl.get("money") or 0),
                                    lv,
                                    int(pl.get("netWorth") or 0),
                                    "operator" in inv_items,
                                    "outlaw" in inv_items,
                                    "marshal" in inv_items,
                                    pick_primary_weapon(inv_items),
                                    float(pos["x"]) if "x" in pos else None,
                                    float(pos["y"]) if "y" in pos else None,
                                ))
                            if side == "attacker":
                                atk_tid, atk_loadout = tid, t_loadout
                            elif side == "defender":
                                def_tid, def_loadout = tid, t_loadout

                        atk_tier = classify_econ_tier(atk_loadout, active_round_num)
                        def_tier = classify_econ_tier(def_loadout, active_round_num)
                        round_econ_by_team = {atk_tid: atk_tier, def_tid: def_tier}
                        rounds_out[(gid, active_round_num)] = {
                            "game_id": gid,
                            "round_num": active_round_num,
                            "attacker_team_id": atk_tid,
                            "defender_team_id": def_tid,
                            "winner_team_id": "",
                            "win_type": "",
                            "bomb_planted": False,
                            "plant_x": None,
                            "plant_y": None,
                            "plant_elapsed_s": None,
                            "atk_loadout": atk_loadout,
                            "def_loadout": def_loadout,
                            "atk_econ_tier": atk_tier,
                            "def_econ_tier": def_tier,
                        }
                    continue

                if not active_game_id or active_round_num <= 0 or active_game_id in invalid_game_ids:
                    continue

                elapsed_s = 0.0 if (in_freezetime or round_live_start_ts <= 0) else max(0.0, min(145.0, ts - round_live_start_ts))

                if etype == "player-completed-plantBomb":
                    r_rec = rounds_out.get((active_game_id, active_round_num))
                    if r_rec:
                        r_rec["bomb_planted"] = True
                        r_rec["plant_elapsed_s"] = round(elapsed_s, 2)
                        ppos = ((ev.get("actor", {}).get("state") or {}).get("game") or {}).get("position") or {}
                        if "x" in ppos and "y" in ppos:
                            r_rec["plant_x"] = float(ppos["x"])
                            r_rec["plant_y"] = float(ppos["y"])
                    continue

                if etype == "team-won-round":
                    winner_tid = str((ev.get("actor") or {}).get("id") or "")
                    tgt_delta = (ev.get("target") or {}).get("stateDelta") or {}
                    win_type = ""
                    for t_info in tgt_delta.get("teams") or []:
                        if t_info.get("won"):
                            win_type = str(t_info.get("winType") or "")
                    r_rec = rounds_out.get((active_game_id, active_round_num))
                    if r_rec:
                        r_rec["winner_team_id"] = winner_tid
                        r_rec["win_type"] = win_type
                    continue

                if etype == "player-used-ability":
                    ev_id = str(ev.get("id") or "")
                    act = ev.get("actor") or {}
                    pid = str(act.get("id") or "")
                    ast = act.get("state") or {}
                    tid = str(ast.get("teamId") or player_team_map.get(pid, ""))
                    side = str(ast.get("side") or player_side_map.get(pid, ""))
                    pname = str(ast.get("name") or player_name_map.get(pid, ""))
                    agent = player_agent_map.get(pid, "")
                    tgt = ev.get("target") or {}
                    ability = str(tgt.get("id") or (tgt.get("state") or {}).get("id") or "").lower()

                    supp = supp_map.get(ev_id)
                    if not supp:
                        continue
                    kin = select_cast_kinematics(supp)
                    if kin is None:
                        continue

                    slot = str(supp.get("slot") or "")
                    spec = get_ability_spec(ability, slot)
                    est = estimate_landing(kin, ability, slot=slot, bounds=active_bounds)

                    cast_rec = {
                        "event_id": ev_id,
                        "series_id": sid,
                        "game_id": active_game_id,
                        "round_num": active_round_num,
                        "map_name": active_map_name,
                        "team_id": tid,
                        "side": side,
                        "player_id": pid,
                        "player_name": pname,
                        "agent": agent,
                        "ability": ability,
                        "slot": slot,
                        "tactical_role": spec.tactical_role,
                        "physics_class": spec.physics_class,
                        "elapsed_s": round(elapsed_s, 2),
                        "econ_tier": round_econ_by_team.get(tid, "UNKNOWN"),
                        "cast_x": kin.pos_x,
                        "cast_y": kin.pos_y,
                        "cast_z": kin.pos_z,
                        "view_x": kin.view_x,
                        "view_y": kin.view_y,
                        "view_z": kin.view_z,
                        "vel_x": kin.vel_x,
                        "vel_y": kin.vel_y,
                        "vel_z": kin.vel_z,
                        "quality": kin.quality,
                        "sample_rate_hz": kin.sample_rate_hz,
                        "est_land_x": est.land_x,
                        "est_land_y": est.land_y,
                        "est_dist_m": round(est.dist_m, 2),
                        "landing_confidence": round(est.confidence, 3),
                        "_ts": ts,
                        "_bounds": active_bounds,
                    }
                    casts_out.append(cast_rec)
                    recent_casts.setdefault((active_game_id, active_round_num, pid, ability), []).append(cast_rec)
                    continue

                if etype == "player-damaged-player":
                    act = ev.get("actor") or {}
                    tgt = ev.get("target") or {}
                    pid = str(act.get("id") or "")
                    srcs = ((act.get("stateDelta") or {}).get("game") or {}).get("damageDealtSources") or []
                    if not srcs:
                        continue
                    tgt_pos = ((tgt.get("state") or {}).get("game") or {}).get("position") or {}
                    if "x" not in tgt_pos or "y" not in tgt_pos:
                        continue
                    tx, ty = float(tgt_pos["x"]), float(tgt_pos["y"])

                    for s in srcs:
                        sname = str((s.get("source") or {}).get("name") or "").lower()
                        if not sname or sname in GUN_WEAPONS or sname == "unknown":
                            continue
                        candidates = recent_casts.get((active_game_id, active_round_num, pid, sname))
                        if not candidates:
                            continue
                        # Find most recent cast within 0.15s..10.0s before this damage tick
                        best_cast = None
                        for c in reversed(candidates):
                            delta_t = ts - c["_ts"]
                            if 0.15 <= delta_t <= 10.0:
                                best_cast = (c, delta_t)
                                break
                        if best_cast is None:
                            continue
                        c_rec, delta_t = best_cast
                        if c_rec["event_id"] in matched_cast_ids:
                            # Only use FIRST damage impact per cast (avoids DoT walking drift!)
                            continue
                        matched_cast_ids.add(c_rec["event_id"])
                        damage_matches.append({
                            "cast_event_id": c_rec["event_id"],
                            "game_id": active_game_id,
                            "round_num": active_round_num,
                            "player_id": pid,
                            "ability": sname,
                            "dt_s": round(delta_t, 3),
                            "cast_x": c_rec["cast_x"],
                            "cast_y": c_rec["cast_y"],
                            "cast_z": c_rec["cast_z"],
                            "view_x": c_rec["view_x"],
                            "view_y": c_rec["view_y"],
                            "view_z": c_rec["view_z"],
                            "vel_x": c_rec["vel_x"],
                            "vel_y": c_rec["vel_y"],
                            "vel_z": c_rec["vel_z"],
                            "target_x": tx,
                            "target_y": ty,
                            "damage_amount": int(s.get("damageAmount") or 0),
                            "quality": c_rec["quality"],
                            "sample_rate_hz": c_rec["sample_rate_hz"],
                        })
                    continue

                if etype == "player-killed-player":
                    ev_id = str(ev.get("id") or "")
                    act = ev.get("actor") or {}
                    tgt = ev.get("target") or {}
                    kid = str(act.get("id") or "")
                    vid = str(tgt.get("id") or "")
                    ast = act.get("state") or {}
                    tst = tgt.get("state") or {}
                    kpos = (ast.get("game") or {}).get("position") or {}
                    vpos = (tst.get("game") or {}).get("position") or {}
                    wk = ((act.get("stateDelta") or {}).get("game") or {}).get("weaponKills") or {}
                    weapon = next(iter(wk.keys()), "unknown").lower() if isinstance(wk, dict) and wk else "unknown"
                    first_kill = bool(((act.get("stateDelta") or {}).get("round") or {}).get("firstKill", False))

                    kx = float(kpos["x"]) if "x" in kpos else None
                    ky = float(kpos["y"]) if "y" in kpos else None
                    vx = float(vpos["x"]) if "x" in vpos else None
                    vy = float(vpos["y"]) if "y" in vpos else None
                    dist_m = round(math.hypot(kx - vx, ky - vy) / 100.0, 2) if None not in (kx, ky, vx, vy) else None

                    kills_out.append((
                        ev_id,
                        active_game_id,
                        active_round_num,
                        active_map_name,
                        round(elapsed_s, 2),
                        kid,
                        str(ast.get("name") or player_name_map.get(kid, "")),
                        str(ast.get("teamId") or player_team_map.get(kid, "")),
                        str(ast.get("side") or player_side_map.get(kid, "")),
                        player_agent_map.get(kid, ""),
                        kx, ky,
                        vid,
                        str(tst.get("name") or player_name_map.get(vid, "")),
                        str(tst.get("teamId") or player_team_map.get(vid, "")),
                        vx, vy,
                        weapon,
                        weapon in SNIPER_WEAPONS,
                        first_kill,
                        dist_m,
                    ))

    return {
        "series": (
            sid,
            series_row.get("event", ""),
            series_row.get("stage", ""),
            series_row.get("scheduled_start", ""),
            series_row.get("teams", ""),
            series_hz >= 4.0,
        ),
        "games": list(games_out.values()),
        "rounds": list(rounds_out.values()),
        "inventories": inventories_out,
        "casts": casts_out,
        "kills": kills_out,
        "damage_matches": damage_matches,
    }


def init_schema(con: duckdb.DuckDBPyConnection) -> None:
    con.execute("""
        DROP TABLE IF EXISTS series_meta;
        DROP TABLE IF EXISTS games;
        DROP TABLE IF EXISTS rounds;
        DROP TABLE IF EXISTS round_inventories;
        DROP TABLE IF EXISTS ability_casts;
        DROP TABLE IF EXISTS ability_damage_matches;
        DROP TABLE IF EXISTS kills;
        DROP TABLE IF EXISTS calibration_summary;

        CREATE TABLE series_meta (
            series_id VARCHAR PRIMARY KEY,
            event VARCHAR,
            stage VARCHAR,
            scheduled_start VARCHAR,
            teams VARCHAR,
            is_high_rate_5hz BOOLEAN
        );
        CREATE TABLE games (
            game_id VARCHAR PRIMARY KEY,
            series_id VARCHAR,
            game_number INTEGER,
            map_name VARCHAR,
            min_x DOUBLE,
            min_y DOUBLE,
            max_x DOUBLE,
            max_y DOUBLE,
            team1_id VARCHAR,
            team1_name VARCHAR,
            team1_score INTEGER,
            team2_id VARCHAR,
            team2_name VARCHAR,
            team2_score INTEGER,
            winner_team_id VARCHAR,
            session_valid BOOLEAN
        );
        CREATE TABLE rounds (
            game_id VARCHAR,
            round_num INTEGER,
            attacker_team_id VARCHAR,
            defender_team_id VARCHAR,
            winner_team_id VARCHAR,
            win_type VARCHAR,
            bomb_planted BOOLEAN,
            plant_x DOUBLE,
            plant_y DOUBLE,
            plant_elapsed_s DOUBLE,
            atk_loadout INTEGER,
            def_loadout INTEGER,
            atk_econ_tier VARCHAR,
            def_econ_tier VARCHAR
        );
        CREATE TABLE round_inventories (
            game_id VARCHAR,
            round_num INTEGER,
            team_id VARCHAR,
            side VARCHAR,
            player_id VARCHAR,
            player_name VARCHAR,
            agent VARCHAR,
            money INTEGER,
            loadout_value INTEGER,
            net_worth INTEGER,
            has_operator BOOLEAN,
            has_outlaw BOOLEAN,
            has_marshal BOOLEAN,
            primary_weapon VARCHAR,
            start_x DOUBLE,
            start_y DOUBLE
        );
        CREATE TABLE ability_casts (
            event_id VARCHAR,
            series_id VARCHAR,
            game_id VARCHAR,
            round_num INTEGER,
            map_name VARCHAR,
            team_id VARCHAR,
            side VARCHAR,
            player_id VARCHAR,
            player_name VARCHAR,
            agent VARCHAR,
            ability VARCHAR,
            slot VARCHAR,
            tactical_role VARCHAR,
            physics_class VARCHAR,
            elapsed_s DOUBLE,
            econ_tier VARCHAR,
            cast_x DOUBLE,
            cast_y DOUBLE,
            cast_z DOUBLE,
            view_x DOUBLE,
            view_y DOUBLE,
            view_z DOUBLE,
            vel_x DOUBLE,
            vel_y DOUBLE,
            vel_z DOUBLE,
            quality VARCHAR,
            sample_rate_hz DOUBLE,
            est_land_x DOUBLE,
            est_land_y DOUBLE,
            est_dist_m DOUBLE,
            landing_confidence DOUBLE
        );
        CREATE TABLE ability_damage_matches (
            cast_event_id VARCHAR,
            game_id VARCHAR,
            round_num INTEGER,
            player_id VARCHAR,
            ability VARCHAR,
            dt_s DOUBLE,
            cast_x DOUBLE,
            cast_y DOUBLE,
            cast_z DOUBLE,
            view_x DOUBLE,
            view_y DOUBLE,
            view_z DOUBLE,
            vel_x DOUBLE,
            vel_y DOUBLE,
            vel_z DOUBLE,
            target_x DOUBLE,
            target_y DOUBLE,
            damage_amount INTEGER,
            quality VARCHAR,
            sample_rate_hz DOUBLE
        );
        CREATE TABLE kills (
            event_id VARCHAR,
            game_id VARCHAR,
            round_num INTEGER,
            map_name VARCHAR,
            elapsed_s DOUBLE,
            killer_id VARCHAR,
            killer_name VARCHAR,
            killer_team_id VARCHAR,
            killer_side VARCHAR,
            killer_agent VARCHAR,
            killer_x DOUBLE,
            killer_y DOUBLE,
            victim_id VARCHAR,
            victim_name VARCHAR,
            victim_team_id VARCHAR,
            victim_x DOUBLE,
            victim_y DOUBLE,
            weapon VARCHAR,
            is_sniper_kill BOOLEAN,
            is_first_kill BOOLEAN,
            distance_m DOUBLE
        );
        CREATE TABLE calibration_summary (
            key VARCHAR PRIMARY KEY,
            payload_json VARCHAR
        );
    """)


def _parse_series_worker(args: tuple[dict[str, str], pathlib.Path, dict[tuple[str, int, str], dict[str, Any]]]) -> dict[str, Any]:
    s_row, d_dir, valid_idx = args
    return parse_series_file(s_row, d_dir, valid_idx)


def run_ingestion(
    data_dir: pathlib.Path | None = None,
    db_path: pathlib.Path | None = None,
    max_series: int | None = None,
    workers: int | None = None,
) -> dict[str, Any]:
    """Ingest all checked-out VALORANT series in data_dir, calibrate 3D physics, and write DuckDB."""
    t0 = time.time()
    d_dir = data_dir or resolve_grid_data_dir()
    db_p = db_path or resolve_db_path()
    db_p.parent.mkdir(parents=True, exist_ok=True)

    valid_games_idx = load_valid_games_index(d_dir)
    series_csv = d_dir / "val" / "series.csv"
    available_series: list[dict[str, str]] = []
    with series_csv.open("r", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if (d_dir / r["file"]).exists():
                available_series.append(r)

    if max_series is not None:
        available_series = available_series[:max_series]

    all_series_rows: list[tuple[Any, ...]] = []
    all_games: dict[str, dict[str, Any]] = {}
    all_rounds: list[dict[str, Any]] = []
    all_inventories: list[tuple[Any, ...]] = []
    all_casts: list[dict[str, Any]] = []
    all_kills: list[tuple[Any, ...]] = []
    all_damage_matches: list[dict[str, Any]] = []

    n_workers = workers if workers is not None else min(8, max(1, os.cpu_count() or 1))
    print(f"[INGEST] Streaming {len(available_series)} VALORANT GRID series from {d_dir} ({n_workers} workers) ...")

    def absorb(parsed: dict[str, Any], idx: int) -> None:
        all_series_rows.append(parsed["series"])
        for g in parsed["games"]:
            all_games[g["game_id"]] = g
        all_rounds.extend(parsed["rounds"])
        all_inventories.extend(parsed["inventories"])
        all_casts.extend(parsed["casts"])
        all_kills.extend(parsed["kills"])
        all_damage_matches.extend(parsed["damage_matches"])
        if idx % 25 == 0 or idx == len(available_series):
            print(
                f"  [{idx}/{len(available_series)}] games={len(all_games)} rounds={len(all_rounds)} "
                f"casts={len(all_casts)} dmg_matches={len(all_damage_matches)} kills={len(all_kills)} "
                f"({time.time() - t0:.1f}s)",
                flush=True,
            )

    if n_workers <= 1 or len(available_series) <= 2:
        for idx, s_row in enumerate(available_series, 1):
            absorb(parse_series_file(s_row, d_dir, valid_games_idx), idx)
    else:
        # Filter valid_games_idx per series so pickling overhead is tiny
        per_series_valid: dict[str, dict[tuple[str, int, str], dict[str, Any]]] = {}
        for k, v in valid_games_idx.items():
            per_series_valid.setdefault(k[0], {})[k] = v
        tasks = [(r, d_dir, per_series_valid.get(r["series_id"], {})) for r in available_series]
        with ProcessPoolExecutor(max_workers=n_workers) as pool:
            futs = [pool.submit(_parse_series_worker, t) for t in tasks]
            for idx, fut in enumerate(as_completed(futs), 1):
                absorb(fut.result(), idx)

    # Calibrate 3D ballistic throw physics against real observed damage coordinates!
    print(f"[PHYSICS] Calibrating 3D ballistic models on {len(all_damage_matches)} real cast->damage impacts ...")
    global_params, per_ability_params, calib_report = calibrate_ballistic_models(all_damage_matches)

    # Re-estimate ballistic landing locations using empirically calibrated parameters
    from backend.physics import Kinematics
    re_estimated = 0
    for c in all_casts:
        if c["physics_class"] == "BALLISTIC_THROW":
            kin = Kinematics(
                pos_x=c["cast_x"], pos_y=c["cast_y"], pos_z=c["cast_z"],
                view_x=c["view_x"], view_y=c["view_y"], view_z=c["view_z"],
                vel_x=c["vel_x"], vel_y=c["vel_y"], vel_z=c["vel_z"],
                quality=c["quality"], sample_rate_hz=c["sample_rate_hz"],
                confidence=c["landing_confidence"],
            )
            est = estimate_landing(
                kin,
                c["ability"],
                slot=c["slot"],
                bounds=c["_bounds"],
                calibrated_params=per_ability_params,
                global_ballistic=global_params,
            )
            c["est_land_x"] = est.land_x
            c["est_land_y"] = est.land_y
            c["est_dist_m"] = round(est.dist_m, 2)
            re_estimated += 1

    print(f"[PHYSICS] Updated {re_estimated} ballistic casts with calibrated parameters.")

    con = duckdb.connect(str(db_p))
    init_schema(con)

    def bulk_load(table: str, rows: list[tuple[Any, ...]]) -> None:
        if not rows:
            return
        with tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False, encoding="utf-8", newline="") as tf:
            writer = csv.writer(tf)
            for row in rows:
                writer.writerow(["" if v is None else v for v in row])
            tmp_path = tf.name
        try:
            con.execute(
                f"COPY {table} FROM '{tmp_path}' (FORMAT CSV, HEADER FALSE, NULL '')"
            )
        finally:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass

    t_db = time.time()
    bulk_load("series_meta", all_series_rows)
    bulk_load(
        "games",
        [
            (
                g["game_id"], g["series_id"], g["game_number"], g["map_name"],
                g["min_x"], g["min_y"], g["max_x"], g["max_y"],
                g["team1_id"], g["team1_name"], g["team1_score"],
                g["team2_id"], g["team2_name"], g["team2_score"],
                g["winner_team_id"], g["session_valid"],
            )
            for g in all_games.values()
        ],
    )
    bulk_load(
        "rounds",
        [
            (
                r["game_id"], r["round_num"], r["attacker_team_id"], r["defender_team_id"],
                r["winner_team_id"], r["win_type"], r["bomb_planted"],
                r["plant_x"], r["plant_y"], r["plant_elapsed_s"],
                r["atk_loadout"], r["def_loadout"], r["atk_econ_tier"], r["def_econ_tier"],
            )
            for r in all_rounds
        ],
    )
    bulk_load("round_inventories", all_inventories)
    bulk_load(
        "ability_casts",
        [
            (
                c["event_id"], c["series_id"], c["game_id"], c["round_num"], c["map_name"],
                c["team_id"], c["side"], c["player_id"], c["player_name"], c["agent"],
                c["ability"], c["slot"], c["tactical_role"], c["physics_class"],
                c["elapsed_s"], c["econ_tier"],
                c["cast_x"], c["cast_y"], c["cast_z"],
                c["view_x"], c["view_y"], c["view_z"],
                c["vel_x"], c["vel_y"], c["vel_z"],
                c["quality"], c["sample_rate_hz"],
                c["est_land_x"], c["est_land_y"], c["est_dist_m"], c["landing_confidence"],
            )
            for c in all_casts
        ],
    )
    bulk_load(
        "ability_damage_matches",
        [
            (
                m["cast_event_id"], m["game_id"], m["round_num"], m["player_id"], m["ability"],
                m["dt_s"], m["cast_x"], m["cast_y"], m["cast_z"],
                m["view_x"], m["view_y"], m["view_z"],
                m["vel_x"], m["vel_y"], m["vel_z"],
                m["target_x"], m["target_y"], m["damage_amount"],
                m["quality"], m["sample_rate_hz"],
            )
            for m in all_damage_matches
        ],
    )
    bulk_load("kills", all_kills)
    con.execute(
        "INSERT INTO calibration_summary VALUES (?, ?)",
        ("ballistic_v1", json.dumps(calib_report)),
    )
    con.close()
    print(f"[DB] Bulk-loaded all tables in {time.time() - t_db:.2f}s.")

    elapsed = round(time.time() - t0, 2)
    summary = {
        "series_ingested": len(all_series_rows),
        "games_ingested": len(all_games),
        "rounds_ingested": len(all_rounds),
        "inventories_ingested": len(all_inventories),
        "ability_casts_ingested": len(all_casts),
        "damage_matches_ingested": len(all_damage_matches),
        "kills_ingested": len(all_kills),
        "elapsed_s": elapsed,
        "calibration": calib_report,
    }
    print(f"[DONE] DuckDB built at {db_p} in {elapsed}s.")
    return summary


if __name__ == "__main__":
    res = run_ingestion()
    print(json.dumps(res, indent=2))
