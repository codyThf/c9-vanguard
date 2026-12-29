import React, { useMemo, useState } from "react";
import type { VanguardAggregates } from "../types";
import { PhysicsIcon } from "./Icons";

interface PhysicsLabViewProps {
  data: VanguardAggregates;
}

const EYE_H_M = 1.55;

export const PhysicsLabView: React.FC<PhysicsLabViewProps> = ({ data }) => {
  const cal = data.physics_calibration;
  const h5 = cal.holdout_5hz_metrics;
  const t1 = cal.transfer_1hz_metrics;
  const g = cal.global_ballistic_params;

  const abilityEntries = useMemo(
    () =>
      Object.entries(cal.per_ability_models)
        .sort((a, b) => a[1].physics_median_err_m - b[1].physics_median_err_m),
    [cal.per_ability_models]
  );

  const [simAbility, setSimAbility] = useState<string>("snake-bite");
  const [pitchDeg, setPitchDeg] = useState<number>(18);
  const [runSpeedMs, setRunSpeedMs] = useState<number>(4.5);

  const activeModel = cal.per_ability_models[simAbility] ?? abilityEntries[0]?.[1];

  // Real-time 3D kinematic parabola simulation using the empirically fitted ability parameters!
  const simArc = useMemo(() => {
    const v0 = activeModel?.fitted_v0_m_s ?? g.v0_m_s;
    const grav = activeModel?.fitted_g_m_s2 ?? g.g_m_s2;
    const alpha = activeModel?.fitted_vel_alpha ?? g.vel_alpha;
    const biasDeg = activeModel?.fitted_pitch_bias_deg ?? g.pitch_bias_deg;

    const effRad = ((pitchDeg + biasDeg) * Math.PI) / 180;
    const clampedSin = Math.max(-0.92, Math.min(0.96, Math.sin(effRad)));
    const clampedCos = Math.sqrt(Math.max(1 - clampedSin * clampedSin, 1e-4));

    const vHoriz = v0 * clampedCos + alpha * runSpeedMs;
    const vVert = v0 * clampedSin;
    const disc = Math.max(vVert * vVert + 2 * grav * EYE_H_M, 0);
    const tFlight = Math.max(0.1, Math.min(4.2, (vVert + Math.sqrt(disc)) / grav));
    const rangeM = Math.min(72, vHoriz * tFlight);
    const apexM = EYE_H_M + (vVert > 0 ? (vVert * vVert) / (2 * grav) : 0);

    const pts: [number, number][] = [];
    const steps = 40;
    for (let i = 0; i <= steps; i++) {
      const t = (tFlight * i) / steps;
      const x = vHoriz * t;
      const z = Math.max(0, EYE_H_M + vVert * t - 0.5 * grav * t * t);
      pts.push([x, z]);
    }
    return { pts, rangeM, apexM, tFlight, v0, grav, alpha, biasDeg };
  }, [activeModel, g, pitchDeg, runSpeedMs]);

  const maxErrScale = 32;

  return (
    <div className="space-y-6 animate-enter">
      {/* Hero Calibration Verification Trio */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-5">
        <div className="bezel-shell">
          <div className="bezel-core p-6">
            <span className="text-[10px] font-semibold uppercase tracking-[0.2em] text-[#00AEEF]">
              5 Hz Holdout Validation (n={h5.n_samples})
            </span>
            <div className="mt-3 flex items-baseline gap-2.5 font-mono-num">
              <span className="text-lg text-slate-500 line-through">
                {h5.baseline_cast_origin_median_err_m}m
              </span>
              <span className="text-slate-500">→</span>
              <span className="text-3xl font-bold text-white">{h5.physics_median_err_m}m</span>
            </div>
            <div className="mt-2 inline-flex items-center rounded-full bg-emerald-500/15 border border-emerald-500/30 px-2.5 py-0.5 font-mono-num text-xs font-semibold text-emerald-300">
              -{h5.error_reduction_pct}% Median Error Reduction
            </div>
            <p className="mt-2.5 text-xs text-slate-400 leading-relaxed">
              Calibrated against <strong className="text-slate-200">{data.corpus_overview.empirical_damage_impacts.toLocaleString()}</strong> real enemy damage impacts across 230 pro series.
            </p>
          </div>
        </div>

        <div className="bezel-shell">
          <div className="bezel-core p-6">
            <span className="text-[10px] font-semibold uppercase tracking-[0.2em] text-emerald-400">
              Spatial Variance Explained
            </span>
            <div className="mt-3 font-mono-num text-3xl font-bold text-white">
              R² = {h5.r2_spatial_vs_origin.toFixed(3)}
            </div>
            <div className="mt-2 inline-flex items-center rounded-full bg-[#00AEEF]/15 border border-[#00AEEF]/30 px-2.5 py-0.5 font-mono-num text-xs font-semibold text-[#7AD8FF]">
              Median Aim Ray Error: {h5.median_aim_angle_err_deg}°
            </div>
            <p className="mt-2.5 text-xs text-slate-400 leading-relaxed">
              Standard VALORANT molly radius is ~5.0m — our unseen 5 Hz holdout lands within ~1.8m of the splash zone.
            </p>
          </div>
        </div>

        <div className="bezel-shell">
          <div className="bezel-core p-6">
            <span className="text-[10px] font-semibold uppercase tracking-[0.2em] text-amber-300">
              5 Hz vs 1 Hz Sampling Audit
            </span>
            <div className="mt-3 flex items-baseline gap-3 font-mono-num">
              <span className="text-2xl font-bold text-emerald-400">{h5.physics_median_err_m}m</span>
              <span className="text-xs text-slate-500">vs</span>
              <span className="text-2xl font-bold text-amber-300">{t1.physics_median_err_m}m</span>
            </div>
            <div className="mt-2 inline-flex items-center rounded-full bg-amber-500/15 border border-amber-500/30 px-2.5 py-0.5 font-mono-num text-xs font-semibold text-amber-200">
              +{(t1.physics_median_err_m - h5.physics_median_err_m).toFixed(2)}m Precision Gain at 5 Hz
            </div>
            <p className="mt-2.5 text-xs text-slate-400 leading-relaxed">
              Proves empirically why VCT Americas 2025 (1 Hz, n={t1.n_samples}) receives lower confidence weight than 2026 GC / Masters (5 Hz).
            </p>
          </div>
        </div>
      </div>

      {/* Asymmetrical Bento: Per-Ability Holdout Chart (col-span-7) + Live Kinematic Sandbox (col-span-5) */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        {/* Left: Per-Ability Holdout Error Reduction Chart */}
        <div className="lg:col-span-7 bezel-shell">
          <div className="bezel-core p-6">
            <div className="flex flex-wrap items-center justify-between gap-2 mb-5">
              <div>
                <h3 className="font-display text-base font-bold text-white">
                  Per-Ability Holdout Landing Error: Cast-Origin vs 3D Physics
                </h3>
                <p className="text-xs text-slate-400 mt-0.5">
                  Click any ability row to inspect its fitted kinematic trajectory on the right.
                </p>
              </div>
              <div className="flex items-center gap-3 text-[11px]">
                <span className="inline-flex items-center gap-1.5 text-slate-400">
                  <span className="h-2 w-4 rounded bg-slate-600" /> Cast-Origin
                </span>
                <span className="inline-flex items-center gap-1.5 text-[#7AD8FF]">
                  <span className="h-2 w-4 rounded bg-[#00AEEF]" /> 3D Physics
                </span>
              </div>
            </div>

            <div className="space-y-3">
              {abilityEntries.map(([ab, m]) => {
                const active = simAbility === ab;
                const basePct = Math.min(100, (m.baseline_cast_origin_median_err_m / maxErrScale) * 100);
                const physPct = Math.min(100, (m.physics_median_err_m / maxErrScale) * 100);
                return (
                  <button
                    key={ab}
                    onClick={() => setSimAbility(ab)}
                    className={`spring-transition w-full text-left rounded-xl border p-3 cursor-pointer ${
                      active
                        ? "border-[#00AEEF]/60 bg-[#00AEEF]/10"
                        : "border-white/[0.05] bg-white/[0.015] hover:border-white/15"
                    }`}
                  >
                    <div className="flex items-center justify-between text-xs mb-2">
                      <div className="flex items-center gap-2">
                        <span className="font-mono-num font-semibold text-white">{ab}</span>
                        <span className="font-mono-num text-[10.5px] text-slate-500">
                          n={m.total_matched_hits ?? m.n_samples} hits
                        </span>
                      </div>
                      <div className="font-mono-num flex items-center gap-3">
                        <span className="text-slate-400">{m.baseline_cast_origin_median_err_m.toFixed(2)}m →</span>
                        <span className="font-bold text-[#38C6FF]">{m.physics_median_err_m.toFixed(2)}m</span>
                        <span className="rounded bg-emerald-500/15 px-1.5 py-0.5 text-[10px] font-semibold text-emerald-300">
                          -{m.error_reduction_pct.toFixed(1)}%
                        </span>
                        <span className="hidden sm:inline text-[10.5px] text-slate-400">
                          R² {m.r2_spatial_vs_origin.toFixed(2)}
                        </span>
                      </div>
                    </div>

                    <div className="space-y-1">
                      <div className="h-1.5 w-full rounded-full bg-white/[0.05] overflow-hidden">
                        <div className="h-full rounded-full bg-slate-600/75" style={{ width: `${basePct}%` }} />
                      </div>
                      <div className="h-2 w-full rounded-full bg-white/[0.05] overflow-hidden">
                        <div
                          className="h-full rounded-full bg-gradient-to-r from-[#00AEEF] to-[#10B981]"
                          style={{ width: `${physPct}%` }}
                        />
                      </div>
                    </div>
                  </button>
                );
              })}
            </div>
          </div>
        </div>

        {/* Right: Interactive Fitted 3D Ballistic Trajectory Sandbox */}
        <div className="lg:col-span-5 bezel-shell">
          <div className="bezel-core p-6 space-y-5">
            <div className="flex items-start justify-between">
              <div>
                <span className="text-[10px] font-semibold uppercase tracking-[0.18em] text-[#00AEEF]">
                  Live Kinematic Solver
                </span>
                <h3 className="font-display text-base font-bold text-white mt-0.5">
                  Calibrated Model: <span className="font-mono-num text-[#38C6FF]">{simAbility}</span>
                </h3>
              </div>
              <PhysicsIcon className="w-5 h-5 text-[#00AEEF]" />
            </div>

            {/* Side-Profile SVG Ballistic Curve */}
            <div className="rounded-2xl border border-white/[0.08] bg-[#060A11] p-4">
              <svg viewBox="0 0 420 190" className="w-full h-44">
                {/* Ground line + vertical grid */}
                {[0, 15, 30, 45, 60].map((m) => {
                  const x = 28 + (m / 65) * 370;
                  return (
                    <g key={m}>
                      <line x1={x} y1={18} x2={x} y2={162} stroke="#1E293B" strokeDasharray="2 4" strokeWidth="0.8" />
                      <text x={x} y={178} textAnchor="middle" fill="#64748B" fontSize="9.5" className="font-mono-num">
                        {m}m
                      </text>
                    </g>
                  );
                })}
                <line x1={28} y1={162} x2={402} y2={162} stroke="#334155" strokeWidth="1.2" />

                {/* Ballistic Arc Path */}
                <path
                  d={simArc.pts
                    .map(([x, z], i) => {
                      const px = 28 + (Math.min(65, x) / 65) * 370;
                      const py = 162 - (Math.min(26, z) / 26) * 140;
                      return `${i === 0 ? "M" : "L"} ${px.toFixed(1)} ${py.toFixed(1)}`;
                    })
                    .join(" ")}
                  fill="none"
                  stroke="#00AEEF"
                  strokeWidth="2.5"
                  strokeLinecap="round"
                />

                {/* Caster Eye Point */}
                <circle cx={28} cy={162 - (EYE_H_M / 26) * 140} r="4.5" fill="#05070B" stroke="#FFFFFF" strokeWidth="1.8" />

                {/* Predicted Impact Point + 5m Molly Splash Zone */}
                {(() => {
                  const ix = 28 + (Math.min(65, simArc.rangeM) / 65) * 370;
                  const splashRx = (5.0 / 65) * 370;
                  const pillX = Math.min(340, Math.max(82, ix));
                  const apexY = Math.max(24, 162 - (Math.min(26, simArc.apexM) / 26) * 140 - 26);
                  return (
                    <g>
                      <ellipse cx={ix} cy={162} rx={splashRx} ry={4.5} fill="rgba(255, 77, 109, 0.28)" stroke="#FF4D6D" strokeWidth="1" />
                      <circle cx={ix} cy={162} r="4.5" fill="#FF4D6D" stroke="#05070B" strokeWidth="1.5" />
                      <line x1={ix} y1={156} x2={ix} y2={apexY + 22} stroke="#FF4D6D" strokeOpacity="0.45" strokeDasharray="2 3" strokeWidth="1" />
                      <rect
                        x={pillX - 62}
                        y={apexY}
                        width="124"
                        height="21"
                        rx="6"
                        fill="rgba(6, 10, 17, 0.94)"
                        stroke="rgba(255, 77, 109, 0.55)"
                        strokeWidth="0.9"
                      />
                      <text
                        x={pillX}
                        y={apexY + 14}
                        textAnchor="middle"
                        fill="#FF8FA3"
                        fontSize="10.5"
                        fontWeight="700"
                        className="font-mono-num"
                      >
                        {simArc.rangeM.toFixed(1)}m • {simArc.tFlight.toFixed(2)}s
                      </text>
                    </g>
                  );
                })()}
              </svg>
            </div>

            {/* Interactive Controls */}
            <div className="space-y-3.5">
              <div>
                <div className="flex justify-between text-xs mb-1.5">
                  <span className="text-slate-400">Aim Pitch Angle (view.z)</span>
                  <span className="font-mono-num font-semibold text-white">
                    {pitchDeg > 0 ? `+${pitchDeg}°` : `${pitchDeg}°`}
                  </span>
                </div>
                <input
                  type="range"
                  min={-20}
                  max={55}
                  value={pitchDeg}
                  onChange={(e) => setPitchDeg(Number(e.target.value))}
                  className="vanguard-slider w-full"
                />
              </div>
              <div>
                <div className="flex justify-between text-xs mb-1.5">
                  <span className="text-slate-400">Forward Run Velocity (velocity.xy)</span>
                  <span className="font-mono-num font-semibold text-[#00AEEF]">
                    {runSpeedMs.toFixed(1)} m/s
                  </span>
                </div>
                <input
                  type="range"
                  min={0}
                  max={5.4}
                  step={0.3}
                  value={runSpeedMs}
                  onChange={(e) => setRunSpeedMs(Number(e.target.value))}
                  className="vanguard-slider w-full"
                />
              </div>
            </div>

            {/* Fitted Equation Telemetry Box */}
            <div className="rounded-xl border border-white/[0.08] bg-[#060A11] p-4 space-y-2.5">
              <div className="text-[10px] font-semibold uppercase tracking-[0.16em] text-slate-400">
                Fitted Huber-Robust Parameters ({simAbility})
              </div>
              <div className="grid grid-cols-2 gap-2 font-mono-num text-xs">
                <div className="flex justify-between rounded-lg bg-white/[0.03] px-2.5 py-1.5">
                  <span className="text-slate-400">v₀</span>
                  <span className="text-white font-semibold">{simArc.v0} m/s</span>
                </div>
                <div className="flex justify-between rounded-lg bg-white/[0.03] px-2.5 py-1.5">
                  <span className="text-slate-400">g_eff</span>
                  <span className="text-white font-semibold">{simArc.grav} m/s²</span>
                </div>
                <div className="flex justify-between rounded-lg bg-white/[0.03] px-2.5 py-1.5">
                  <span className="text-slate-400">α_vel</span>
                  <span className="text-white font-semibold">{simArc.alpha}</span>
                </div>
                <div className="flex justify-between rounded-lg bg-white/[0.03] px-2.5 py-1.5">
                  <span className="text-slate-400">Δθ_pop</span>
                  <span className="text-white font-semibold">+{simArc.biasDeg}°</span>
                </div>
              </div>
              <div className="pt-1 font-mono-num text-[10.5px] text-slate-400 border-t border-white/[0.06]">
                p_land = p₀ + (v₀·û(θ+Δθ) + α·v_player) · t_flight
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};
