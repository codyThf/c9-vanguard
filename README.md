# C9 VANGUARD — 3D Utility Physics & Operator Anti-Strat Engine (VAL / GC)

> **Cloud9 × JetBrains: Sky's The Limit Hackathon 2026** — Category 1 (*VALORANT & Game Changers Tactical Scouting, Utility Placement & Operator Profiler*) + Bonus (*Best AI-Powered Workflow Story*)
>
> **Live Web Demo (Zero-Leak Aggregate Mode):** https://codythf.github.io/c9-vanguard/

**C9 VANGUARD** is an open-source, pro-grade tactical scouting and anti-strat war-room engineered specifically for **Cloud9 (VCT Americas)** and **Cloud9 GC (Game Changers)** coaching staffs. Using official 2025–2026 **GRID** event feeds and **3D ability-cast supplements**, C9 VANGUARD solves the exact unsolved data-science challenge highlighted in the official starter repository — **reconstructing where thrown utility actually lands** — and fuses it with **Operator/Outlaw economy & sightline profiling** and **1-click anti-strat match-prep dossiers**.

---

## Core Engineering Innovations

### 1. Empirically Calibrated 3D-to-2D Utility Physics Engine
The official GRID `val-ability-supplements` dataset records 3D caster position `(x, y, z)`, unit aim direction `view`, and 3D `velocity` at cast time, but **landing locations are not provided**. C9 VANGUARD builds a quality-gated, sampling-rate-aware 3D kinematic projectile solver:
- Enforces every GRID supplement invariant (`quality == "ok"` uses interpolated kinematics; `quality == "gap_exceeded"` strictly ignores `interpolated` and selects the closest frame by `|offset_ms|`; detects **5 Hz** vs **1 Hz** VCT Americas 2025 series for confidence weighting).
- Joins `player-used-ability` casts against real observed `player-damaged-player` enemy impact coordinates (`8,486` matched impacts across `230` official pro series / `385,612` 3D casts) and calibrates a 4-parameter ballistic model `(v₀, g_eff, α_vel, Δθ_pop)` via Huber-robust nonlinear least-squares (`scipy.optimize.least_squares`).

#### Out-of-Sample Holdout Validation Results (230 Official Pro Series, 544 Valid Games, 11,356 Rounds)
| Evaluation Split / Ability | Matched Hits | Cast-Origin Baseline Err | **Calibrated 3D Physics Err** | **Error Reduction** | **Spatial R²** | Median Aim Err |
|---|---:|---:|---:|---:|---:|---:|
| **Global 5 Hz Holdout (n=677)** | 3,384 | 22.91 m | **6.83 m** | **-70.2%** | **0.805** | 7.8° |
| **1 Hz VCT Americas Transfer (n=2,441)** | 2,441 | 24.14 m | **8.06 m** | **-66.6%** | **0.794** | 8.9° |
| Phoenix `hot-hands` | 174 | 20.88 m | **5.16 m** | **-75.3%** | **0.902** | 6.7° |
| Gekko `mosh-pit` | 37 | 18.12 m | **5.08 m** | **-72.0%** | 0.775 | 9.1° |
| KAY/O `frag-ment` | 189 | 20.80 m | **5.79 m** | **-72.2%** | **0.856** | 6.3° |
| Viper `snake-bite` | 997 | 20.84 m | **6.07 m** | **-70.9%** | 0.790 | 7.7° |
| Sova `shock-bolt` | 703 | 22.55 m | **6.63 m** | **-70.6%** | **0.825** | 7.9° |
| Brimstone `incendiary` | 102 | 24.06 m | **6.69 m** | **-72.2%** | 0.787 | **4.1°** |
| Vyse `razorvine` | 143 | 29.41 m | **9.06 m** | **-69.2%** | **0.849** | 6.7° |
| Killjoy `nanoswarm` | 153 | 30.75 m | **9.25 m** | **-69.9%** | **0.824** | 5.5° |

> Standard VALORANT molly splash radius is ~5.0 m — our 6.83 m unseen holdout error lands within ~1.8 m of the impact radius and empirically quantifies a **+1.23 m precision advantage** for 5 Hz telemetry over 1 Hz VCT Americas 2025 feeds.

### 2. 4D DBSCAN Repeatable Lineup & Setup Discovery
Clusters every team's utility casts jointly in 4D `(cast_x, cast_y, land_x, land_y)` space per `(map, side, ability)` and separates buy-phase `PRE_ROUND_SETUP` (`0.0s`) from live-round executes (`EARLY_0_25s`, `MID_25_55s`, `LATE_55s+`):
- Automatically surfaces pixel-tight signature lineups (e.g., **Sentinels Zellsis** Split DEF Viper `poison-cloud`: `87.3%` coverage / `103x`, `0.36m` cast origin at `0.4s`; **FlyQuest Red melya** Split DEF: `0.02m` cast origin; **G2 leaf** Split ATK: `+5.1 pp` WR lift across `67` rounds).

### 3. Operator, Outlaw & Sniper Tendency Profiler
- Tracks exact buy-phase inventories (`round-ended-freezetime`) for **Operator**, **Outlaw**, **Marshal**, and **Chamber `tour-de-force`** alongside personal net-worth & team-loadout trigger thresholds.
- Quantifies **Defender Operator Round Win-Rate Lift** vs non-Op full buys (e.g., **Cloud9 GC `marceline`:** `31.7%` DEF Op rate driving **+9.8 pp WR lift**, `59` Op rds / `58` Op kills; **MIBR `aspas`:** `35.4%` DEF Op rate, `+4.4 pp` lift, `157` Op kills).
- Measures post-pick reposition distance between sniper kill #1 and next engagement/death to classify every pro AWPer as **`ONE_AND_DONE_ANCHOR`** (`>15m`, e.g. G2 `JAWGEMO`, NRG `mada`, SR Gold `dodonut`), **`HYBRID_REPOSITIONER`** (`6.5–15m`, e.g. C9 `OXY`, C9 GC `marceline`, SEN `zekken`), or **`AGGRESSIVE_REPEEKER`** (`<6.5m`).
- Clusters 4D `(killer_xy → victim_xy)` sniper kills into aggregated **Opening Sightline Lanes** rendered directly over map blueprints.

### 4. Architectural Zero-IP Map Blueprints + 1-Click Coach Dossier
- Renders clean, aspect-exact VALORANT map footprints (`72×72` aggregated occupancy grid + K-Means Bomb Site `A/B/C` centroids) directly from GRID `map.bounds` — **zero proprietary Riot PNG assets required**.
- Exports ready-to-share **Markdown / Printable PDF Anti-Strat Dossiers** for 10 VCT Americas & Game Changers matchups (`Cloud9 vs G2 / Sentinels / NRG / MIBR / 100T / KRÜ` and `Cloud9 GC vs FlyQuest Red / Shopify Rebellion Gold / SEN Otters / SwimTrek Blue`).

---

## Architecture

```text
[Sibling External Repo: STL_DATA_DIR]
  ├── meta/*.csv (session_valid gating)
  ├── val/events_{id}_grid.jsonl.zst (streaming zstd, ! rollback-safe)
  └── val-ability-supplements/{id}.jsonl.zst (5Hz/1Hz 3D pos/view/vel)
                 │
                 ▼  (8-worker streaming parser + COPY FROM CSV bulk load)
  [.local_cache/vanguard.duckdb]  <-- STRICTLY GIT-IGNORED
                 │
       ┌─────────┴──────────┐
       ▼                    ▼
[backend/physics.py]  [backend/operator_profiler.py + clustering.py]
 Huber 3D Ballistic    Op Buy Thresholds, WR Lift, Post-Pick Archetype,
 Calibration (R²=.805) 4D DBSCAN Lineups & Anti-Strat Dossiers
       │                    │
       └─────────┬──────────┘
                 ▼
   [backend/api.py (FastAPI)]  +  [frontend/public/demo-aggregates.json]
    Live Local DuckDB Mode         Strictly Aggregated Instant Demo (<1 MB)
                 │
                 ▼
  [frontend/ — Vite + React 19 + TypeScript + Tailwind v4 War-Room SPA]
```

---

## Strict GRID Data License Compliance

Per the official Sky's The Limit 2026 GRID Data License (`LICENSE.md` & `AGENTS.md`), **zero raw GRID files, `.zst` feeds, `.jsonl` dumps, `meta/*.csv` tables, or `.duckdb` caches are committed to this repository**.

Run our automated compliance guard before any commit:
```bash
make verify-leak
```

---

## Quick Start

### Option A — Instant Live Web Demo (Zero Data Download)
```bash
cd frontend
npm install
npm run dev
# Open http://localhost:5173 (loads strictly aggregated demo-aggregates.json automatically)
```

### Option B — Full Local Corpus Ingestion (Official GRID Starter Data)
```bash
# 1. Clone the official GRID starter dataset OUTSIDE this repository
git clone --depth 1 --filter=blob:none --sparse \
  https://github.com/cloud9esports/stl-hackathon-2026-grid-starter.git ../grid-data
cd ../grid-data && git sparse-checkout set meta val val-ability-supplements && cd ../c9-vanguard

# 2. Setup Python environment & run unit tests
python3 -m venv .venv
.venv/bin/pip install -r backend/requirements.txt
make test

# 3. Stream-ingest into ignored .local_cache/vanguard.duckdb, calibrate 3D physics & export aggregates
STL_DATA_DIR=../grid-data make ingest
make export
make verify-leak

# 4. Run FastAPI live backend + Vite frontend
make api           # Terminal 1 (http://localhost:8000)
make frontend-dev  # Terminal 2 (http://localhost:5173)
```

---

## Built With JetBrains Tooling
Engineered for **JetBrains PyCharm + WebStorm** alongside **JetBrains AI / Junie** (data-pipeline testing, DuckDB SQL validation, TypeScript Canvas architecture, and automated compliance verification). See `WORKFLOW_STORY.md` (Phase 3 submission artifact) for the full AI-powered workflow case study.

## License
MIT License — see [LICENSE](LICENSE).
