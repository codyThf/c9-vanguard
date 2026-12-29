"""Comprehensive unit & integration tests for C9 VANGUARD core engine."""
from __future__ import annotations

import json
import math
import pathlib
import subprocess
import sys

import numpy as np
import pytest
import zstandard

from backend.config import get_ability_spec
from backend.ingest import classify_econ_tier, parse_series_file
from backend.physics import (
    BallisticParams,
    Kinematics,
    calibrate_ballistic_models,
    estimate_landing,
    select_cast_kinematics,
    solve_ballistic_xy,
)


def test_select_cast_kinematics_quality_ok_5hz() -> None:
    row = {
        "quality": "ok",
        "frame_before": {"offset_ms": -80, "position": {"x": 0, "y": 0, "z": 0}, "view": {"x": 1, "y": 0, "z": 0}},
        "frame_after": {"offset_ms": 120, "position": {"x": 100, "y": 0, "z": 0}, "view": {"x": 1, "y": 0, "z": 0}},
        "interpolated": {
            "position": {"x": 40.0, "y": 10.0, "z": 200.0},
            "view": {"x": 0.8, "y": 0.6, "z": 0.0},
            "velocity": {"x": 150.0, "y": 0.0, "z": 0.0},
        },
    }
    kin = select_cast_kinematics(row)
    assert kin is not None
    assert kin.sample_rate_hz == 5.0
    assert kin.pos_x == pytest.approx(40.0)
    assert kin.confidence >= 0.9


def test_select_cast_kinematics_gap_exceeded_ignores_interpolated() -> None:
    """CRITICAL GRID RULE: gap_exceeded MUST NOT use interpolated; must pick minimal |offset_ms|."""
    row = {
        "quality": "gap_exceeded",
        "frame_before": {
            "offset_ms": -65,
            "position": {"x": 500.0, "y": -300.0, "z": 100.0},
            "view": {"x": 0.0, "y": 1.0, "z": 0.1},
            "velocity": {"x": 0.0, "y": 0.0, "z": 0.0},
        },
        "frame_after": {
            "offset_ms": 4200,  # next round spawn!
            "position": {"x": -9999.0, "y": 9999.0, "z": 100.0},
            "view": {"x": 1.0, "y": 0.0, "z": 0.0},
            "velocity": {"x": 0.0, "y": 0.0, "z": 0.0},
        },
        "interpolated": {
            "position": {"x": -5000.0, "y": 5000.0, "z": 100.0},
            "view": {"x": 1.0, "y": 0.0, "z": 0.0},
        },
    }
    kin = select_cast_kinematics(row)
    assert kin is not None
    assert kin.pos_x == pytest.approx(500.0)
    assert kin.pos_y == pytest.approx(-300.0)
    assert kin.view_y > 0.98


def test_select_cast_kinematics_low_rate_1hz_detected() -> None:
    row = {
        "quality": "ok",
        "frame_before": {"offset_ms": -656, "position": {"x": 0, "y": 0, "z": 0}, "view": {"x": 1, "y": 0, "z": 0}},
        "frame_after": {"offset_ms": 344, "position": {"x": 100, "y": 0, "z": 0}, "view": {"x": 1, "y": 0, "z": 0}},
        "interpolated": {
            "position": {"x": 65.0, "y": 0.0, "z": 0.0},
            "view": {"x": 1.0, "y": 0.0, "z": 0.0},
            "velocity": {"x": 0.0, "y": 0.0, "z": 0.0},
        },
    }
    kin = select_cast_kinematics(row)
    assert kin is not None
    assert kin.sample_rate_hz == 1.0
    assert kin.confidence < 0.8


def test_ballistic_pitch_and_velocity_monotonicity() -> None:
    params = BallisticParams(v0_cm_s=2200.0, g_cm_s2=1100.0, vel_alpha=0.3, pitch_bias=0.08)
    # Upward 30 deg throw vs level throw vs downward -25 deg throw
    lx_up, _, t_up = solve_ballistic_xy(0, 0, math.cos(math.radians(30)), 0, math.sin(math.radians(30)), 0, 0, 0, params)
    lx_lvl, _, t_lvl = solve_ballistic_xy(0, 0, 1.0, 0, 0.0, 0, 0, 0, params)
    lx_dn, _, t_dn = solve_ballistic_xy(0, 0, math.cos(math.radians(-25)), 0, math.sin(math.radians(-25)), 0, 0, 0, params)

    assert lx_up > lx_lvl > lx_dn > 0
    assert t_up > t_lvl > t_dn > 0

    # Forward running velocity extends throw distance
    lx_run, _, _ = solve_ballistic_xy(0, 0, 1.0, 0, 0.0, 540.0, 0, 0, params)
    assert lx_run > lx_lvl


def test_estimate_landing_respects_map_bounds() -> None:
    kin = Kinematics(0, 0, 100, 1.0, 0.0, 0.45, 0, 0, 0, "ok", 5.0, 0.95)
    bounds = (-1000.0, -1000.0, 1200.0, 1000.0)
    est = estimate_landing(kin, "snake-bite", bounds=bounds)
    assert est.land_x <= 1200.0
    assert est.land_x >= -1000.0


def test_calibrate_ballistic_models_recovers_synthetic_physics() -> None:
    """Synthetic ground-truth throw pairs should yield < 1.2m holdout error and > 90% reduction."""
    rng = np.random.default_rng(42)
    true_params = BallisticParams(v0_cm_s=2400.0, g_cm_s2=1100.0, vel_alpha=0.28, pitch_bias=0.10)
    matches = []
    for _ in range(120):
        yaw = rng.uniform(-math.pi, math.pi)
        pitch = rng.uniform(-0.15, 0.55)
        vx = math.cos(pitch) * math.cos(yaw)
        vy = math.cos(pitch) * math.sin(yaw)
        vz = math.sin(pitch)
        cx, cy = rng.uniform(-2000, 2000), rng.uniform(-2000, 2000)
        vel_x, vel_y = rng.uniform(-400, 400), rng.uniform(-400, 400)
        tx, ty, _ = solve_ballistic_xy(cx, cy, vx, vy, vz, vel_x, vel_y, 0.0, true_params)
        # Add realistic 0.5m Gaussian enemy hitbox jitter
        tx += rng.normal(0, 50.0)
        ty += rng.normal(0, 50.0)
        matches.append({
            "ability": "snake-bite",
            "quality": "ok",
            "sample_rate_hz": 5.0,
            "cast_x": cx, "cast_y": cy, "cast_z": 100.0,
            "view_x": vx, "view_y": vy, "view_z": vz,
            "vel_x": vel_x, "vel_y": vel_y, "vel_z": 0.0,
            "target_x": tx, "target_y": ty,
        })

    global_p, per_ab, report = calibrate_ballistic_models(matches)
    assert report["status"] == "calibrated"
    assert "snake-bite" in per_ab
    assert report["holdout_5hz_metrics"]["physics_median_err_m"] < 1.2
    assert report["holdout_5hz_metrics"]["error_reduction_pct"] > 90.0
    assert report["holdout_5hz_metrics"]["r2_spatial_vs_origin"] > 0.98


def test_parse_series_file_handles_rollbacks_op_inventory_and_damage_join(tmp_path: pathlib.Path) -> None:
    """End-to-end synthetic zstd GRID feed verifying rollback (!), Op buy detection, and damage matching."""
    val_dir = tmp_path / "val"
    supp_dir = tmp_path / "val-ability-supplements"
    val_dir.mkdir()
    supp_dir.mkdir()

    envelopes = [
        {
            "occurredAt": "2026-07-13T21:00:00.000Z",
            "events": [{"id": "e0", "type": "grid-started-feed", "action": "started-feed"}],
        },
        # Game that gets rolled back via series-!started-game
        {
            "occurredAt": "2026-07-13T21:00:01.000Z",
            "events": [{
                "id": "e1",
                "type": "series-started-game",
                "action": "started",
                "includesFullState": True,
                "seriesState": {
                    "games": [{
                        "id": "bad-game",
                        "started": True, "finished": False,
                        "map": {"name": "ascent", "bounds": {"min": {"x": -5000, "y": -5000}, "max": {"x": 5000, "y": 5000}}},
                        "teams": [
                            {"id": "79", "name": "Cloud9", "side": "defender", "score": 0, "players": []},
                            {"id": "99", "name": "G2 Esports", "side": "attacker", "score": 0, "players": []},
                        ],
                    }]
                },
            }],
        },
        {
            "occurredAt": "2026-07-13T21:00:02.000Z",
            "events": [{"id": "e2", "type": "series-!started-game", "action": "!started", "target": {"id": "bad-game"}}],
        },
        # Valid game + round-ended-freezetime with Operator inventory
        {
            "occurredAt": "2026-07-13T21:01:00.000Z",
            "events": [{
                "id": "e3",
                "type": "round-ended-freezetime",
                "action": "ended",
                "includesFullState": True,
                "seriesState": {
                    "games": [{
                        "id": "good-game",
                        "started": True, "finished": False,
                        "map": {"name": "ascent", "bounds": {"min": {"x": -5000, "y": -5000}, "max": {"x": 5000, "y": 5000}}},
                        "segments": [{"id": "round-4", "sequenceNumber": 4}],
                        "teams": [
                            {
                                "id": "79", "name": "Cloud9", "side": "defender", "score": 2,
                                "players": [{
                                    "id": "p1", "name": "OXY", "character": {"id": "jett"},
                                    "money": 400, "loadoutValue": 5700, "netWorth": 6100,
                                    "position": {"x": 100.0, "y": 200.0},
                                    "inventory": {"items": [{"id": "operator"}, {"id": "heavyshield"}]},
                                }],
                            },
                            {
                                "id": "99", "name": "G2 Esports", "side": "attacker", "score": 1,
                                "players": [{
                                    "id": "p2", "name": "jawgemo", "character": {"id": "viper"},
                                    "money": 1000, "loadoutValue": 3900, "netWorth": 4900,
                                    "position": {"x": -1000.0, "y": -1000.0},
                                    "inventory": {"items": [{"id": "vandal"}]},
                                }],
                            },
                        ],
                    }]
                },
            }],
        },
        # Ability cast + damage hit 1.5s later
        {
            "occurredAt": "2026-07-13T21:01:10.000Z",
            "events": [{
                "id": "cast-1",
                "type": "player-used-ability",
                "action": "used",
                "actor": {"id": "p2", "state": {"name": "jawgemo", "teamId": "99", "side": "attacker"}},
                "target": {"id": "snake-bite"},
            }],
        },
        {
            "occurredAt": "2026-07-13T21:01:11.500Z",
            "events": [{
                "id": "dmg-1",
                "type": "player-damaged-player",
                "action": "damaged",
                "actor": {
                    "id": "p2",
                    "stateDelta": {"game": {"damageDealtSources": [{"source": {"name": "snake-bite"}, "damageAmount": 12}]}},
                },
                "target": {"id": "p1", "state": {"game": {"position": {"x": 850.0, "y": -1000.0}}}},
            }],
        },
        # Operator first kill
        {
            "occurredAt": "2026-07-13T21:01:15.000Z",
            "events": [{
                "id": "kill-1",
                "type": "player-killed-player",
                "action": "killed",
                "actor": {
                    "id": "p1",
                    "state": {"name": "OXY", "teamId": "79", "side": "defender", "game": {"position": {"x": 200.0, "y": 200.0}}},
                    "stateDelta": {"game": {"weaponKills": {"operator": 1}}, "round": {"firstKill": True}},
                },
                "target": {
                    "id": "p2",
                    "state": {"name": "jawgemo", "teamId": "99", "game": {"position": {"x": -1200.0, "y": 200.0}}},
                },
            }],
        },
    ]

    feed_path = val_dir / "events_9999999_grid.jsonl.zst"
    with zstandard.open(feed_path, "wt", encoding="utf-8") as f:
        for e in envelopes:
            f.write(json.dumps(e) + "\n")

    supp_path = supp_dir / "9999999.jsonl.zst"
    supp_row = {
        "series_id": "9999999",
        "game_id": "good-game",
        "grid_event_id": "cast-1",
        "in_grid": True,
        "slot": "ABILITY_1",
        "ability": "snake-bite",
        "quality": "ok",
        "frame_before": {"offset_ms": -60},
        "frame_after": {"offset_ms": 140},
        "interpolated": {
            "position": {"x": -1000.0, "y": -1000.0, "z": 100.0},
            "view": {"x": 0.96, "y": 0.0, "z": 0.28},
            "velocity": {"x": 0.0, "y": 0.0, "z": 0.0},
        },
    }
    with zstandard.open(supp_path, "wt", encoding="utf-8") as f:
        f.write(json.dumps(supp_row) + "\n")

    res = parse_series_file(
        {
            "series_id": "9999999",
            "event": "Test Event",
            "stage": "Playoffs",
            "scheduled_start": "2026-07-13T21:00:00Z",
            "teams": "Cloud9 vs G2 Esports",
            "file": "val/events_9999999_grid.jsonl.zst",
            "ability_supplement": "val-ability-supplements/9999999.jsonl.zst",
        },
        tmp_path,
        valid_games_idx={("9999999", 1, "good-game"): {"game_number": 1, "map": "ascent", "winner_team_id": "79", "session_valid": True, "finished": True}},
    )

    assert len(res["games"]) == 1
    assert res["games"][0]["game_id"] == "good-game"  # bad-game rolled back!
    assert any(inv[10] is True and inv[5] == "OXY" for inv in res["inventories"])  # Operator detected!
    assert len(res["casts"]) == 1
    assert len(res["damage_matches"]) == 1
    assert res["damage_matches"][0]["ability"] == "snake-bite"
    assert len(res["kills"]) == 1
    assert res["kills"][0][17] == "operator"
    assert res["kills"][0][18] is True  # is_sniper_kill
    assert res["kills"][0][19] is True  # is_first_kill


def test_econ_tier_and_ability_spec() -> None:
    assert classify_econ_tier(3500, 1) == "PISTOL"
    assert classify_econ_tier(3500, 13) == "PISTOL"
    assert classify_econ_tier(6000, 2) == "ECO"
    assert classify_econ_tier(12500, 3) == "FORCE_HALF"
    assert classify_econ_tier(21000, 4) == "FULL_BUY"
    assert get_ability_spec("snake-bite").physics_class == "BALLISTIC_THROW"
    assert get_ability_spec("trapwire").physics_class == "PLACED_SENTINEL"


def test_freezetime_ability_cast_gets_zero_elapsed_s(tmp_path: pathlib.Path) -> None:
    """Buy-phase sentinel traps cast after round-started-freezetime must record elapsed_s=0.0, not prior round elapsed."""
    val_dir = tmp_path / "val"
    supp_dir = tmp_path / "val-ability-supplements"
    val_dir.mkdir()
    supp_dir.mkdir()

    def mk_game(rnum: int) -> dict:
        return {
            "id": "g1", "started": True, "finished": False,
            "map": {"name": "haven", "bounds": {"min": {"x": -5000, "y": -5000}, "max": {"x": 5000, "y": 5000}}},
            "segments": [{"id": f"round-{rnum}", "sequenceNumber": rnum}],
            "teams": [
                {"id": "79", "name": "Cloud9", "side": "defender", "score": 0, "players": [{"id": "p1", "name": "v1c", "character": {"id": "vyse"}, "money": 500, "loadoutValue": 3900, "netWorth": 4400, "inventory": {"items": [{"id": "phantom"}]}}]},
                {"id": "96", "name": "G2 Esports", "side": "attacker", "score": 0, "players": [{"id": "p2", "name": "leaf", "character": {"id": "viper"}, "money": 500, "loadoutValue": 3900, "netWorth": 4400, "inventory": {"items": [{"id": "vandal"}]}}]},
            ],
        }

    envelopes = [
        {"occurredAt": "2026-07-13T21:00:00.000Z", "events": [{"id": "e0", "type": "grid-started-feed", "action": "started-feed"}]},
        {"occurredAt": "2026-07-13T21:00:30.000Z", "events": [{"id": "e1", "type": "round-ended-freezetime", "action": "ended", "includesFullState": True, "seriesState": {"games": [mk_game(1)]}}]},
        {"occurredAt": "2026-07-13T21:02:30.000Z", "events": [{"id": "e2", "type": "round-started-freezetime", "action": "started", "includesFullState": True, "seriesState": {"games": [mk_game(2)]}}]},
        {"occurredAt": "2026-07-13T21:02:45.000Z", "events": [{"id": "buy-trap", "type": "player-used-ability", "action": "used", "actor": {"id": "p1", "state": {"name": "v1c", "teamId": "79", "side": "defender"}}, "target": {"id": "shear"}}]},
    ]
    with zstandard.open(val_dir / "events_8888888_grid.jsonl.zst", "wt", encoding="utf-8") as f:
        for e in envelopes:
            f.write(json.dumps(e) + "\n")
    with zstandard.open(supp_dir / "8888888.jsonl.zst", "wt", encoding="utf-8") as f:
        f.write(json.dumps({
            "series_id": "8888888", "game_id": "g1", "grid_event_id": "buy-trap", "in_grid": True,
            "slot": "ABILITY_1", "ability": "shear", "quality": "ok",
            "frame_before": {"offset_ms": -50}, "frame_after": {"offset_ms": 150},
            "interpolated": {"position": {"x": 100.0, "y": 200.0, "z": 50.0}, "view": {"x": 1.0, "y": 0.0, "z": 0.0}, "velocity": {"x": 0.0, "y": 0.0, "z": 0.0}},
        }) + "\n")

    res = parse_series_file(
        {"series_id": "8888888", "event": "T", "stage": "S", "scheduled_start": "", "teams": "", "file": "val/events_8888888_grid.jsonl.zst", "ability_supplement": "val-ability-supplements/8888888.jsonl.zst"},
        tmp_path,
        valid_games_idx={("8888888", 1, "g1"): {"game_number": 1, "map": "haven", "winner_team_id": "79", "session_valid": True, "finished": True}},
    )
    assert len(res["casts"]) == 1
    assert res["casts"][0]["elapsed_s"] == 0.0


def test_anti_leak_guard_passes_on_repo() -> None:
    repo_root = pathlib.Path(__file__).resolve().parents[2]
    guard = repo_root / "scripts" / "verify_no_grid_leak.py"
    res = subprocess.run([sys.executable, str(guard)], capture_output=True, text=True, check=False)
    assert res.returncode == 0, f"Leak guard failed: {res.stdout}\n{res.stderr}"
