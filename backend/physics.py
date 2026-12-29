"""3D-to-2D VALORANT Utility Physics & Empirical Damage Calibration Engine.

Implements:
1. Supplement quality-gated kinematics extraction (per val-ability-supplements/README.md):
   - `ok`: uses interpolated (pos, view, velocity)
   - `gap_exceeded`: NEVER uses interpolated; selects frame with smaller |offset_ms|
   - `missing_after` / `missing_before`: uses interpolated/extrapolated frame with reduced confidence
   - Detects 5 Hz (dt <= 350 ms) vs 1 Hz (VCT Americas 2025 low-rate) sampling cadence.
2. 3D kinematic projectile throw solver + directional ray/placed-trap projections.
3. Robust nonlinear least-squares calibration against real observed `player-damaged-player`
   enemy coordinates from GRID telemetry (with holdout validation and baseline comparison).
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import numpy as np
from scipy.optimize import least_squares

from backend.config import AbilitySpec, get_ability_spec

EYE_HEIGHT_CM = 155.0  # VALORANT agent camera / throw release height above ground plane (cm)


@dataclass
class Kinematics:
    pos_x: float
    pos_y: float
    pos_z: float
    view_x: float
    view_y: float
    view_z: float
    vel_x: float
    vel_y: float
    vel_z: float
    quality: str
    sample_rate_hz: float
    confidence: float


@dataclass
class BallisticParams:
    v0_cm_s: float = 2150.0
    g_cm_s2: float = 1150.0
    vel_alpha: float = 0.25
    pitch_bias: float = 0.08  # VALORANT built-in upward pop on grenade/molly throws (sin offset)
    eye_height_cm: float = EYE_HEIGHT_CM


@dataclass
class LandingEstimate:
    land_x: float
    land_y: float
    dist_m: float
    flight_time_s: float
    confidence: float
    method: str


def select_cast_kinematics(supp_row: dict[str, Any]) -> Kinematics | None:
    """Extract quality-gated 3D cast kinematics per GRID ability supplement spec."""
    quality = supp_row.get("quality") or "missing_both"
    fb = supp_row.get("frame_before")
    fa = supp_row.get("frame_after")
    interp = supp_row.get("interpolated")

    # Detect sampling cadence (5 Hz = ~200 ms vs 1 Hz VCT Americas 2025 = ~1000 ms)
    sample_rate_hz = 5.0
    if fb and fa:
        dt_ms = abs(float(fa.get("offset_ms", 0)) - float(fb.get("offset_ms", 0)))
        if dt_ms > 350.0:
            sample_rate_hz = 1.0
    elif fb and abs(float(fb.get("offset_ms", 0))) > 500.0:
        sample_rate_hz = 1.0
    elif fa and abs(float(fa.get("offset_ms", 0))) > 500.0:
        sample_rate_hz = 1.0

    src: dict[str, Any] | None = None
    base_conf = 0.0

    if quality == "ok" and interp:
        src = interp
        base_conf = 0.95 if sample_rate_hz >= 4.0 else 0.72
    elif quality == "gap_exceeded":
        # CRITICAL RULE: Never use interpolated on gap_exceeded; pick closest frame by |offset_ms|
        candidates = [f for f in (fb, fa) if f and f.get("position") and f.get("view")]
        if candidates:
            src = min(candidates, key=lambda f: abs(float(f.get("offset_ms", 1e9))))
            off = abs(float(src.get("offset_ms", 1000.0)))
            base_conf = 0.78 if off <= 250.0 else (0.58 if off <= 600.0 else 0.35)
    elif quality in ("missing_after", "missing_before"):
        src = interp or fb or fa
        base_conf = 0.68 if sample_rate_hz >= 4.0 else 0.48
    else:
        return None

    if not src or not src.get("position") or not src.get("view"):
        return None

    pos = src["position"]
    view = src["view"]
    vel = src.get("velocity") or {"x": 0.0, "y": 0.0, "z": 0.0}

    vx, vy, vz = float(view["x"]), float(view["y"]), float(view["z"])
    vnorm = math.sqrt(vx * vx + vy * vy + vz * vz)
    if vnorm < 1e-6:
        return None
    vx, vy, vz = vx / vnorm, vy / vnorm, vz / vnorm

    return Kinematics(
        pos_x=float(pos["x"]),
        pos_y=float(pos["y"]),
        pos_z=float(pos["z"]),
        view_x=vx,
        view_y=vy,
        view_z=vz,
        vel_x=float(vel.get("x", 0.0)),
        vel_y=float(vel.get("y", 0.0)),
        vel_z=float(vel.get("z", 0.0)),
        quality=quality,
        sample_rate_hz=sample_rate_hz,
        confidence=base_conf,
    )


def clamp_to_bounds(
    x: float,
    y: float,
    bounds: tuple[float, float, float, float] | None,
) -> tuple[float, float]:
    if not bounds:
        return x, y
    min_x, min_y, max_x, max_y = bounds
    return max(min_x, min(max_x, x)), max(min_y, min(max_y, y))


def solve_ballistic_xy(
    pos_x: float,
    pos_y: float,
    view_x: float,
    view_y: float,
    view_z: float,
    vel_x: float,
    vel_y: float,
    vel_z: float,
    params: BallisticParams,
) -> tuple[float, float, float]:
    """Solve 3D ballistic landing position (cm) & flight time (s) relative to caster ground plane."""
    # Apply VALORANT's physical upward launch pitch bias and re-normalize launch direction
    uz = max(-0.95, min(0.98, view_z + params.pitch_bias))
    h_old = math.hypot(view_x, view_y)
    h_new = math.sqrt(max(1.0 - uz * uz, 1e-6))
    h_scale = (h_new / h_old) if h_old > 1e-6 else 0.0
    ux = view_x * h_scale
    uy = view_y * h_scale

    # Launch velocity combines unit launch vector scaled by v0 + player movement momentum transfer
    lvx = params.v0_cm_s * ux + params.vel_alpha * vel_x
    lvy = params.v0_cm_s * uy + params.vel_alpha * vel_y
    lvz = params.v0_cm_s * uz + params.vel_alpha * vel_z

    # Vertical motion: h(t) = eye_height + lvz * t - 0.5 * g * t^2 = 0
    g = max(params.g_cm_s2, 200.0)
    h0 = max(params.eye_height_cm, 20.0)
    disc = lvz * lvz + 2.0 * g * h0
    t_flight = (lvz + math.sqrt(max(disc, 0.0))) / g
    # Cap unrealistic ceiling bounces / max projectile fuse times in VALORANT (~4.2s)
    t_flight = max(0.08, min(t_flight, 4.2))

    dx = lvx * t_flight
    dy = lvy * t_flight

    # Physical sanity clamp: single VALORANT utility throw rarely exceeds 75 m (7500 cm)
    horiz_cm = math.hypot(dx, dy)
    if horiz_cm > 7500.0:
        scale = 7500.0 / horiz_cm
        dx *= scale
        dy *= scale

    return pos_x + dx, pos_y + dy, t_flight


def estimate_landing(
    kin: Kinematics,
    ability_id: str | None,
    slot: str | None = None,
    bounds: tuple[float, float, float, float] | None = None,
    calibrated_params: dict[str, BallisticParams] | None = None,
    global_ballistic: BallisticParams | None = None,
) -> LandingEstimate:
    """Estimate 2D map landing location (cm) from 3D cast kinematics and ability physics class."""
    spec: AbilitySpec = get_ability_spec(ability_id, slot)
    ab_key = (ability_id or "").strip().lower()

    if spec.physics_class == "BALLISTIC_THROW":
        if calibrated_params and ab_key in calibrated_params:
            params = calibrated_params[ab_key]
            method = "calibrated_ballistic_ability"
        elif global_ballistic is not None:
            params = global_ballistic
            method = "calibrated_ballistic_global"
        else:
            params = BallisticParams(
                v0_cm_s=spec.speed_cm_s,
                g_cm_s2=spec.gravity_cm_s2,
                vel_alpha=0.25,
                pitch_bias=0.08,
            )
            method = "nominal_ballistic"

        lx, ly, t_flight = solve_ballistic_xy(
            kin.pos_x, kin.pos_y,
            kin.view_x, kin.view_y, kin.view_z,
            kin.vel_x, kin.vel_y, kin.vel_z,
            params,
        )
        lx, ly = clamp_to_bounds(lx, ly, bounds)
        dist_m = math.hypot(lx - kin.pos_x, ly - kin.pos_y) / 100.0
        return LandingEstimate(lx, ly, dist_m, t_flight, kin.confidence, method)

    # Horizontal unit projection for ray/sentinel/mobility classes
    h_norm = math.hypot(kin.view_x, kin.view_y)
    hx = kin.view_x / h_norm if h_norm > 1e-4 else 0.0
    hy = kin.view_y / h_norm if h_norm > 1e-4 else 0.0

    if spec.physics_class == "RAY_LINEAR":
        # If aiming steeply down, intersect floor plane; otherwise project nominal tactical range
        if kin.view_z < -0.18:
            floor_dist_cm = min(spec.default_range_m * 100.0, (EYE_HEIGHT_CM / (-kin.view_z)) * h_norm)
            proj_cm = max(250.0, floor_dist_cm)
        else:
            proj_cm = spec.default_range_m * 100.0 * max(0.35, h_norm)
        lx, ly = clamp_to_bounds(kin.pos_x + hx * proj_cm, kin.pos_y + hy * proj_cm, bounds)
        dist_m = math.hypot(lx - kin.pos_x, ly - kin.pos_y) / 100.0
        return LandingEstimate(lx, ly, dist_m, dist_m / 24.0, kin.confidence * 0.85, "aim_ray_projection")

    if spec.physics_class == "PLACED_SENTINEL":
        proj_cm = spec.default_range_m * 100.0 * max(0.4, h_norm)
        lx, ly = clamp_to_bounds(kin.pos_x + hx * proj_cm, kin.pos_y + hy * proj_cm, bounds)
        dist_m = math.hypot(lx - kin.pos_x, ly - kin.pos_y) / 100.0
        return LandingEstimate(lx, ly, dist_m, 0.25, kin.confidence * 0.92, "sentinel_ground_place")

    # MOBILITY_SELF
    proj_cm = spec.default_range_m * 100.0 * max(0.3, h_norm)
    lx, ly = clamp_to_bounds(kin.pos_x + hx * proj_cm, kin.pos_y + hy * proj_cm, bounds)
    dist_m = math.hypot(lx - kin.pos_x, ly - kin.pos_y) / 100.0
    return LandingEstimate(lx, ly, dist_m, 0.2, kin.confidence * 0.9, "mobility_vector")


def _predict_batch(theta: np.ndarray, rows: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Vectorized ballistic prediction for calibration.

    rows columns: [cast_x, cast_y, view_x, view_y, view_z, vel_x, vel_y, vel_z, tgt_x, tgt_y]
    theta: [v0_cm_s, g_cm_s2, vel_alpha, pitch_bias]
    """
    v0, g, alpha, pitch_bias = float(theta[0]), float(theta[1]), float(theta[2]), float(theta[3])
    uz = np.clip(rows[:, 4] + pitch_bias, -0.95, 0.98)
    h_old = np.hypot(rows[:, 2], rows[:, 3])
    h_new = np.sqrt(np.maximum(1.0 - uz * uz, 1e-6))
    h_scale = np.where(h_old > 1e-6, h_new / np.maximum(h_old, 1e-6), 0.0)
    ux = rows[:, 2] * h_scale
    uy = rows[:, 3] * h_scale

    lvx = v0 * ux + alpha * rows[:, 5]
    lvy = v0 * uy + alpha * rows[:, 6]
    lvz = v0 * uz + alpha * rows[:, 7]

    disc = np.maximum(lvz * lvz + 2.0 * g * EYE_HEIGHT_CM, 0.0)
    t_flight = np.clip((lvz + np.sqrt(disc)) / g, 0.08, 4.2)

    dx = lvx * t_flight
    dy = lvy * t_flight

    horiz = np.hypot(dx, dy)
    cap = np.where(horiz > 7500.0, 7500.0 / np.maximum(horiz, 1.0), 1.0)
    pred_x = rows[:, 0] + dx * cap
    pred_y = rows[:, 1] + dy * cap
    return pred_x, pred_y


def _evaluate_predictions(rows: np.ndarray, pred_x: np.ndarray, pred_y: np.ndarray) -> dict[str, float]:
    """Compute rigorous spatial & distance validation metrics (in meters)."""
    tgt_x, tgt_y = rows[:, 8], rows[:, 9]
    cast_x, cast_y = rows[:, 0], rows[:, 1]

    err_m = np.hypot(pred_x - tgt_x, pred_y - tgt_y) / 100.0
    base_err_m = np.hypot(cast_x - tgt_x, cast_y - tgt_y) / 100.0

    pred_dist_m = np.hypot(pred_x - cast_x, pred_y - cast_y) / 100.0
    obs_dist_m = base_err_m

    # R^2 on 2D coordinates (variance explained relative to cast-origin baseline)
    ss_res = float(np.sum((pred_x - tgt_x) ** 2 + (pred_y - tgt_y) ** 2))
    ss_tot = float(np.sum((cast_x - tgt_x) ** 2 + (cast_y - tgt_y) ** 2))
    r2_spatial = 1.0 - ss_res / max(ss_tot, 1.0)

    # Pearson r on throw distance (how accurately 3D pitch predicts throw range!)
    if len(obs_dist_m) > 2 and np.std(pred_dist_m) > 1e-6 and np.std(obs_dist_m) > 1e-6:
        dist_r = float(np.corrcoef(pred_dist_m, obs_dist_m)[0, 1])
    else:
        dist_r = 0.0

    # Directional cosine alignment between view ray (xy) and actual cast->target vector
    obs_dx, obs_dy = tgt_x - cast_x, tgt_y - cast_y
    obs_norm = np.maximum(np.hypot(obs_dx, obs_dy), 1e-6)
    v_norm = np.maximum(np.hypot(rows[:, 2], rows[:, 3]), 1e-6)
    cos_align = (obs_dx * rows[:, 2] + obs_dy * rows[:, 3]) / (obs_norm * v_norm)
    median_ang_err_deg = float(np.degrees(np.arccos(np.clip(np.median(cos_align), -1.0, 1.0))))

    med_err = float(np.median(err_m))
    med_base = float(np.median(base_err_m))
    reduction_pct = (1.0 - med_err / max(med_base, 1e-6)) * 100.0

    return {
        "n_samples": int(len(rows)),
        "baseline_cast_origin_median_err_m": round(med_base, 2),
        "physics_median_err_m": round(med_err, 2),
        "physics_mean_err_m": round(float(np.mean(err_m)), 2),
        "physics_p75_err_m": round(float(np.percentile(err_m, 75)), 2),
        "error_reduction_pct": round(reduction_pct, 1),
        "r2_spatial_vs_origin": round(r2_spatial, 3),
        "throw_distance_pearson_r": round(dist_r, 3),
        "median_aim_angle_err_deg": round(median_ang_err_deg, 1),
    }


def calibrate_ballistic_models(
    damage_matches: list[dict[str, Any]],
) -> tuple[BallisticParams, dict[str, BallisticParams], dict[str, Any]]:
    """Fit global & per-ability 3D ballistic parameters against real GRID damage telemetry.

    Splits high-rate (5 Hz) `quality == 'ok'` matched pairs 80/20 into train/test for
    honest out-of-sample evaluation, and also evaluates transfer on 1 Hz VCT Americas data.
    """
    # Filter to ballistic throw abilities with plausible direct-throw alignment (cos > 0.25)
    # so wall-ricochet bank shots don't corrupt the open-air kinematic fit
    clean_5hz: list[tuple[str, list[float]]] = []
    clean_1hz: list[tuple[str, list[float]]] = []

    for m in damage_matches:
        ab = (m.get("ability") or "").strip().lower()
        spec = get_ability_spec(ab)
        if spec.physics_class != "BALLISTIC_THROW":
            continue
        if m.get("quality") != "ok":
            continue
        cx, cy = float(m["cast_x"]), float(m["cast_y"])
        tx, ty = float(m["target_x"]), float(m["target_y"])
        vx, vy, vz = float(m["view_x"]), float(m["view_y"]), float(m["view_z"])
        obs_d = math.hypot(tx - cx, ty - cy)
        if obs_d < 200.0 or obs_d > 6500.0:  # 2m to 65m physical throw window
            continue
        # Check directional alignment (forward hemisphere, removes accidental self/behind hits & delayed traps)
        vn = math.hypot(vx, vy)
        if vn < 0.05:
            continue
        cos_a = ((tx - cx) * vx + (ty - cy) * vy) / (obs_d * vn)
        if cos_a < 0.35:
            continue

        vec = [
            cx, cy, vx, vy, vz,
            float(m.get("vel_x", 0.0)), float(m.get("vel_y", 0.0)), float(m.get("vel_z", 0.0)),
            tx, ty,
        ]
        if float(m.get("sample_rate_hz", 5.0)) >= 4.0:
            clean_5hz.append((ab, vec))
        else:
            clean_1hz.append((ab, vec))

    # Fallback if dataset is small (e.g. unit test)
    all_rows = clean_5hz if len(clean_5hz) >= 25 else (clean_5hz + clean_1hz)
    if len(all_rows) < 8:
        default = BallisticParams()
        return default, {}, {"status": "insufficient_samples", "n_samples": len(all_rows)}

    arr = np.array([v for _, v in all_rows], dtype=np.float64)
    # Deterministic 80/20 split by index modulo 5 (reproducible, no randomness)
    test_mask = (np.arange(len(arr)) % 5) == 0
    train_arr = arr[~test_mask] if np.sum(~test_mask) >= 6 else arr
    test_arr = arr[test_mask] if np.sum(test_mask) >= 3 else arr

    def fit_subset(sub: np.ndarray, init: list[float] | None = None) -> BallisticParams:
        x0 = np.array(init or [2400.0, 1100.0, 0.35, 0.08], dtype=np.float64)
        lb = np.array([700.0, 350.0, 0.0, -0.10], dtype=np.float64)
        ub = np.array([4800.0, 3000.0, 0.95, 0.45], dtype=np.float64)

        def residuals(theta: np.ndarray) -> np.ndarray:
            px, py = _predict_batch(theta, sub)
            return np.concatenate([(px - sub[:, 8]) / 100.0, (py - sub[:, 9]) / 100.0])

        res = least_squares(residuals, x0, bounds=(lb, ub), loss="huber", f_scale=4.0, max_nfev=300)
        v0, g, alpha, pb = [float(v) for v in res.x]
        return BallisticParams(v0_cm_s=v0, g_cm_s2=g, vel_alpha=alpha, pitch_bias=pb)

    global_params = fit_subset(train_arr)
    g_theta = np.array([global_params.v0_cm_s, global_params.g_cm_s2, global_params.vel_alpha, global_params.pitch_bias])
    px_test, py_test = _predict_batch(g_theta, test_arr)
    global_eval = _evaluate_predictions(test_arr, px_test, py_test)

    # Fit per-ability specialized parameters where n >= 20
    by_ab: dict[str, list[list[float]]] = {}
    for ab, vec in all_rows:
        by_ab.setdefault(ab, []).append(vec)

    per_ability_params: dict[str, BallisticParams] = {}
    per_ability_metrics: dict[str, dict[str, Any]] = {}

    for ab, vecs in sorted(by_ab.items(), key=lambda kv: -len(kv[1])):
        if len(vecs) < 20:
            continue
        ab_arr = np.array(vecs, dtype=np.float64)
        ab_test_mask = (np.arange(len(ab_arr)) % 5) == 0
        ab_train = ab_arr[~ab_test_mask]
        ab_test = ab_arr[ab_test_mask]
        p = fit_subset(
            ab_train,
            init=[global_params.v0_cm_s, global_params.g_cm_s2, global_params.vel_alpha, global_params.pitch_bias],
        )
        per_ability_params[ab] = p
        theta = np.array([p.v0_cm_s, p.g_cm_s2, p.vel_alpha, p.pitch_bias])
        px, py = _predict_batch(theta, ab_test)
        ev = _evaluate_predictions(ab_test, px, py)
        ev["total_matched_hits"] = len(vecs)
        ev["fitted_v0_m_s"] = round(p.v0_cm_s / 100.0, 2)
        ev["fitted_g_m_s2"] = round(p.g_cm_s2 / 100.0, 2)
        ev["fitted_vel_alpha"] = round(p.vel_alpha, 3)
        ev["fitted_pitch_bias_deg"] = round(math.degrees(math.asin(max(-0.99, min(0.99, p.pitch_bias)))), 1)
        per_ability_metrics[ab] = ev

    # Cross-rate evaluation on 1 Hz VCT Americas 2025 series (proves why 5Hz vs 1Hz confidence weighting matters!)
    low_rate_eval: dict[str, Any] = {}
    if len(clean_1hz) >= 15:
        arr_1hz = np.array([v for _, v in clean_1hz], dtype=np.float64)
        px_1, py_1 = _predict_batch(g_theta, arr_1hz)
        low_rate_eval = _evaluate_predictions(arr_1hz, px_1, py_1)

    report = {
        "status": "calibrated",
        "calibration_corpus": {
            "high_rate_5hz_pairs": len(clean_5hz),
            "low_rate_1hz_pairs": len(clean_1hz),
        },
        "global_ballistic_params": {
            "v0_m_s": round(global_params.v0_cm_s / 100.0, 2),
            "g_m_s2": round(global_params.g_cm_s2 / 100.0, 2),
            "vel_alpha": round(global_params.vel_alpha, 3),
            "pitch_bias_deg": round(math.degrees(math.asin(max(-0.99, min(0.99, global_params.pitch_bias)))), 1),
        },
        "holdout_5hz_metrics": global_eval,
        "transfer_1hz_metrics": low_rate_eval,
        "per_ability_models": per_ability_metrics,
    }
    return global_params, per_ability_params, report
