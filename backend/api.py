"""FastAPI Analytical API for C9 VANGUARD (Dual-Mode: Live Local DuckDB + Aggregate Fallback).

When `.local_cache/vanguard.duckdb` is present (local developer/judge mode with STL_DATA_DIR),
supports live interactive filtering by team, map, side, round-clock window, economy tier,
and tactical role. When deployed serverless/cloud without licensed raw DB, seamlessly serves
the strictly aggregated `frontend/public/demo-aggregates.json`.
"""
from __future__ import annotations

import json
import pathlib
from typing import Any

import duckdb
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware

from backend.clustering import discover_utility_clusters
from backend.config import REPO_ROOT, resolve_db_path
from backend.operator_profiler import compute_team_operator_profile

app = FastAPI(
    title="C9 VANGUARD API",
    version="1.0.0",
    description="3D Utility Physics & Operator Anti-Strat Engine for Cloud9 & Cloud9 GC",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

DEMO_JSON_PATH = REPO_ROOT / "frontend" / "public" / "demo-aggregates.json"
_DEMO_CACHE: dict[str, Any] | None = None


def _load_demo() -> dict[str, Any]:
    global _DEMO_CACHE
    if _DEMO_CACHE is None:
        if not DEMO_JSON_PATH.exists():
            raise HTTPException(status_code=503, detail="Aggregate demo JSON not generated yet.")
        _DEMO_CACHE = json.loads(DEMO_JSON_PATH.read_text(encoding="utf-8"))
    return _DEMO_CACHE


def _has_local_db() -> bool:
    return resolve_db_path().exists()


@app.get("/api/health")
def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "mode": "local_duckdb" if _has_local_db() else "aggregate_demo",
        "demo_ready": DEMO_JSON_PATH.exists(),
    }


@app.get("/api/aggregates")
def get_aggregates() -> dict[str, Any]:
    """Return full aggregated dashboard payload (instant load for War-Room UI)."""
    return _load_demo()


@app.get("/api/teams/{team_id}/utility-live")
def get_live_utility_clusters(
    team_id: str,
    map_name: str | None = Query(default=None),
    side: str | None = Query(default=None),
    role: str | None = Query(default=None),
    min_elapsed_s: float = Query(default=0.0, ge=0.0, le=180.0),
    max_elapsed_s: float = Query(default=140.0, ge=0.0, le=180.0),
    econ_tier: str | None = Query(default=None),
) -> dict[str, Any]:
    """Filter utility clusters interactively by map/side/role/clock/economy."""
    if not _has_local_db():
        demo = _load_demo()
        team = next((t for t in demo["teams"] if t["team_id"] == team_id), None)
        if not team:
            raise HTTPException(status_code=404, detail="Team not found")
        clusters = [
            c for c in team["utility_clusters"]
            if (not map_name or c["map_name"] == map_name.lower())
            and (not side or c["side"] == side.lower())
            and (not role or c["tactical_role"] == role.upper())
            and (min_elapsed_s <= c["avg_elapsed_s"] <= max_elapsed_s)
        ]
        return {"mode": "aggregate_demo", "team_id": team_id, "clusters": clusters}

    con = duckdb.connect(str(resolve_db_path()), read_only=True)
    try:
        where = ["team_id = ?", "tactical_role != 'MOBILITY_SELF'", "elapsed_s BETWEEN ? AND ?"]
        params: list[Any] = [team_id, min_elapsed_s, max_elapsed_s]
        if map_name:
            where.append("map_name = ?")
            params.append(map_name.lower())
        if side:
            where.append("side = ?")
            params.append(side.lower())
        if role:
            where.append("tactical_role = ?")
            params.append(role.upper())
        if econ_tier:
            where.append("econ_tier = ?")
            params.append(econ_tier.upper())

        summary = con.execute(
            f"""
            SELECT
                ability,
                ANY_VALUE(tactical_role) AS role,
                ANY_VALUE(physics_class) AS pclass,
                COUNT(*) AS casts,
                ROUND(AVG(est_dist_m), 1) AS avg_dist_m,
                ROUND(AVG(elapsed_s), 1) AS avg_elapsed_s,
                ROUND(AVG(landing_confidence), 2) AS avg_conf
            FROM ability_casts
            WHERE {' AND '.join(where)}
            GROUP BY ability
            ORDER BY casts DESC
            LIMIT 25
            """,
            params,
        ).fetchall()

        clusters = discover_utility_clusters(con, team_id, min_cluster_size=3)
        clusters = [
            c for c in clusters
            if (not map_name or c["map_name"] == map_name.lower())
            and (not side or c["side"] == side.lower())
            and (not role or c["tactical_role"] == role.upper())
            and (min_elapsed_s <= c["avg_elapsed_s"] <= max_elapsed_s)
        ]
        return {
            "mode": "local_duckdb",
            "team_id": team_id,
            "ability_breakdown": [
                {
                    "ability": r[0], "tactical_role": r[1], "physics_class": r[2],
                    "casts": int(r[3]), "avg_dist_m": r[4], "avg_elapsed_s": r[5], "avg_confidence": r[6],
                }
                for r in summary
            ],
            "clusters": clusters[:60],
        }
    finally:
        con.close()


@app.get("/api/teams/{team_id}/operator-live")
def get_live_operator_profile(team_id: str, team_name: str = Query(default="Team")) -> dict[str, Any]:
    if not _has_local_db():
        demo = _load_demo()
        team = next((t for t in demo["teams"] if t["team_id"] == team_id), None)
        if not team:
            raise HTTPException(status_code=404, detail="Team not found")
        return {"mode": "aggregate_demo", "operator_profile": team["operator_profile"]}

    con = duckdb.connect(str(resolve_db_path()), read_only=True)
    try:
        return {"mode": "local_duckdb", "operator_profile": compute_team_operator_profile(con, team_id, team_name)}
    finally:
        con.close()
