import React, { useMemo } from "react";
import type { TeamPayload, VanguardAggregates } from "../types";
import { CrosshairIcon } from "./Icons";

interface OperatorProfilerViewProps {
  data: VanguardAggregates;
  selectedTeamId: string;
  onSelectTeam: (teamId: string) => void;
}

const ARCHETYPE_BADGE: Record<string, { label: string; cls: string }> = {
  ONE_AND_DONE_ANCHOR: {
    label: "One-and-Done Anchor (>15m)",
    cls: "border-[#00AEEF]/40 bg-[#00AEEF]/12 text-[#7AD8FF]",
  },
  HYBRID_REPOSITIONER: {
    label: "Hybrid Repositioner (6.5–15m)",
    cls: "border-amber-400/40 bg-amber-500/12 text-amber-200",
  },
  AGGRESSIVE_REPEEKER: {
    label: "Aggressive Re-Peeker (<6.5m)",
    cls: "border-rose-400/40 bg-rose-500/14 text-rose-200",
  },
  INSUFFICIENT_SAMPLE: {
    label: "Low Sample",
    cls: "border-white/10 bg-white/5 text-slate-400",
  },
};

export const OperatorProfilerView: React.FC<OperatorProfilerViewProps> = ({
  data,
  selectedTeamId,
  onSelectTeam,
}) => {
  const team: TeamPayload = useMemo(
    () => data.teams.find((t) => t.team_id === selectedTeamId) ?? data.teams[0],
    [data.teams, selectedTeamId]
  );

  const op = team.operator_profile;
  const defSide = op.side_summary.defender;
  const atkSide = op.side_summary.attacker;

  // Cross-league top AWPers for comparative benchmark bar chart
  const leagueAwpers = useMemo(() => {
    return data.teams
      .filter((t) => t.operator_profile.sniper_players.length > 0)
      .map((t) => {
        const p = t.operator_profile.sniper_players[0];
        return {
          team_id: t.team_id,
          team_name: t.team_name,
          circuit: t.circuit,
          player: p.player_name,
          agent: p.primary_agent,
          op_rounds: p.op_rounds,
          op_kills: p.op_kills,
          op_kd: p.op_kd,
          def_op_rate: t.operator_profile.side_summary.defender?.op_buy_rate_pct ?? 0,
          def_lift: t.operator_profile.side_summary.defender?.op_win_rate_lift_pp ?? 0,
          archetype: p.reposition_archetype,
        };
      })
      .filter((x) => x.op_rounds >= 35)
      .sort((a, b) => b.def_op_rate - a.def_op_rate)
      .slice(0, 10);
  }, [data.teams]);

  return (
    <div className="space-y-6 animate-enter">
      {/* Team Selector Strip */}
      <div className="bezel-shell">
        <div className="bezel-core p-4 flex flex-wrap items-center justify-between gap-3">
          <div>
            <span className="text-[10px] font-semibold uppercase tracking-[0.2em] text-[#00AEEF]">
              Sniper Economy &amp; Sightline Intelligence
            </span>
            <h2 className="font-display text-xl font-bold text-white mt-0.5">
              {team.team_name} — Operator &amp; Outlaw Tendency Profiler
            </h2>
          </div>
          <div className="flex flex-wrap gap-1.5">
            {data.teams.slice(0, 14).map((t) => (
              <button
                key={t.team_id}
                onClick={() => onSelectTeam(t.team_id)}
                className={`spring-transition rounded-full px-3 py-1 text-xs font-medium cursor-pointer border ${
                  t.team_id === team.team_id
                    ? "border-[#00AEEF] bg-[#00AEEF]/20 text-white"
                    : "border-white/8 bg-white/[0.025] text-slate-400 hover:text-white hover:border-white/20"
                }`}
              >
                {t.team_name}
              </button>
            ))}
          </div>
        </div>
      </div>

      {/* 4-Card Telemetry KPI Strip */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        {[
          {
            label: "Defender Op Buy Rate",
            value: `${defSide?.op_buy_rate_pct ?? 0}%`,
            sub: `${defSide?.op_rounds ?? 0} of ${defSide?.total_rounds ?? 0} DEF rounds`,
            accent: "text-[#00AEEF]",
          },
          {
            label: "DEF Op Round WR Lift",
            value:
              defSide?.op_win_rate_lift_pp != null
                ? `${defSide.op_win_rate_lift_pp >= 0 ? "+" : ""}${defSide.op_win_rate_lift_pp} pp`
                : "N/A",
            sub: `Op WR ${defSide?.op_round_win_rate_pct ?? "-"}% vs Full-Buy ${defSide?.fullbuy_noop_win_rate_pct ?? "-"}%`,
            accent:
              (defSide?.op_win_rate_lift_pp ?? 0) >= 0 ? "text-emerald-400" : "text-rose-400",
          },
          {
            label: "Op Economy Trigger (P25)",
            value: defSide?.op_buyer_net_worth_p25
              ? `${defSide.op_buyer_net_worth_p25.toLocaleString()} cr`
              : "—",
            sub: `Team Loadout Med: ${defSide?.op_trigger_team_loadout_med?.toLocaleString() ?? "—"} cr`,
            accent: "text-amber-300",
          },
          {
            label: "ATK Op / Outlaw Pressure",
            value: `${atkSide?.op_buy_rate_pct ?? 0}% / ${defSide?.outlaw_buy_rate_pct ?? 0}%`,
            sub: `ATK Op Rate • DEF Outlaw Anti-Eco`,
            accent: "text-rose-300",
          },
        ].map((kpi) => (
          <div key={kpi.label} className="bezel-shell">
            <div className="bezel-core p-5">
              <div className="text-[10.5px] font-semibold uppercase tracking-[0.15em] text-slate-400">
                {kpi.label}
              </div>
              <div className={`mt-2 font-mono-num text-2xl font-bold ${kpi.accent}`}>
                {kpi.value}
              </div>
              <div className="mt-1.5 font-mono-num text-[11px] text-slate-400">{kpi.sub}</div>
            </div>
          </div>
        ))}
      </div>

      {/* Asymmetrical Bento: AWPer Matrix (col-span-7) + Counter-Op Playbook (col-span-5) */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        {/* Left: Team Sniper Roster + Post-Pick Reposition Archetypes */}
        <div className="lg:col-span-7 bezel-shell">
          <div className="bezel-core p-5">
            <div className="flex items-center justify-between mb-4">
              <div>
                <h3 className="font-display text-base font-bold text-white">
                  Primary AWPer &amp; Post-Pick Reposition Matrix
                </h3>
                <p className="text-xs text-slate-400 mt-0.5">
                  Tracks Op/Outlaw/Chamber-Ult lethality, first-blood share, and post-kill movement distance.
                </p>
              </div>
              <CrosshairIcon className="w-5 h-5 text-[#00AEEF]" />
            </div>

            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse">
                <thead>
                  <tr className="border-b border-white/[0.08] text-[10px] font-semibold uppercase tracking-[0.14em] text-slate-400">
                    <th className="py-2.5 pr-3">Player</th>
                    <th className="py-2.5 px-2 text-right">Op Rds</th>
                    <th className="py-2.5 px-2 text-right">Op K / KD</th>
                    <th className="py-2.5 px-2 text-right">FB Share</th>
                    <th className="py-2.5 px-2 text-right">Avg Dist</th>
                    <th className="py-2.5 pl-3">Post-Pick Archetype</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-white/[0.05] text-xs">
                  {op.sniper_players.length === 0 ? (
                    <tr>
                      <td colSpan={6} className="py-8 text-center text-slate-400">
                        No dedicated Operator players recorded in sample.
                      </td>
                    </tr>
                  ) : (
                    op.sniper_players.map((p) => {
                      const badge = ARCHETYPE_BADGE[p.reposition_archetype] ?? ARCHETYPE_BADGE.INSUFFICIENT_SAMPLE;
                      return (
                        <tr key={p.player_id} className="hover:bg-white/[0.025]">
                          <td className="py-3 pr-3">
                            <div className="font-semibold text-white">{p.player_name}</div>
                            <div className="text-[11px] capitalize text-slate-400">{p.primary_agent}</div>
                          </td>
                          <td className="py-3 px-2 text-right font-mono-num text-slate-200">
                            {p.op_rounds}
                            <div className="text-[10px] text-slate-500">
                              {p.def_op_rounds}D / {p.atk_op_rounds}A
                            </div>
                          </td>
                          <td className="py-3 px-2 text-right font-mono-num">
                            <span className="font-semibold text-white">{p.op_kills}</span>
                            <span className="text-slate-400"> • </span>
                            <span className={p.op_kd >= 1.0 ? "text-emerald-400 font-semibold" : "text-slate-300"}>
                              {p.op_kd.toFixed(2)}
                            </span>
                          </td>
                          <td className="py-3 px-2 text-right font-mono-num text-amber-300 font-medium">
                            {p.sniper_first_blood_share_pct}%
                          </td>
                          <td className="py-3 px-2 text-right font-mono-num text-[#00AEEF]">
                            {p.avg_engagement_dist_m != null ? `${p.avg_engagement_dist_m}m` : "—"}
                          </td>
                          <td className="py-3 pl-3">
                            <span className={`inline-flex rounded-full border px-2.5 py-0.5 text-[10.5px] font-medium ${badge.cls}`}>
                              {badge.label}
                            </span>
                            {p.post_pick_reposition_m != null && (
                              <div className="mt-0.5 font-mono-num text-[10px] text-slate-500">
                                Med move: {p.post_pick_reposition_m}m in {p.post_pick_dt_s}s
                              </div>
                            )}
                          </td>
                        </tr>
                      );
                    })
                  )}
                </tbody>
              </table>
            </div>

            {/* Map Op Affinity Pills */}
            {op.map_affinity.length > 0 && (
              <div className="mt-5 pt-4 border-t border-white/[0.06]">
                <div className="text-[10px] font-semibold uppercase tracking-[0.16em] text-slate-400 mb-2.5">
                  Per-Map Operator &amp; Outlaw Density
                </div>
                <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
                  {op.map_affinity.slice(0, 8).map((m) => (
                    <div key={m.map_name} className="rounded-xl border border-white/[0.06] bg-white/[0.02] p-2.5">
                      <div className="flex items-center justify-between">
                        <span className="text-xs font-semibold capitalize text-white">{m.map_name}</span>
                        <span className="font-mono-num text-xs font-bold text-[#00AEEF]">{m.op_buy_rate_pct}%</span>
                      </div>
                      <div className="mt-1.5 h-1.5 w-full rounded-full bg-white/[0.07] overflow-hidden">
                        <div
                          className="h-full rounded-full bg-gradient-to-r from-[#00AEEF] to-[#FF4D6D]"
                          style={{ width: `${Math.min(100, m.op_buy_rate_pct * 2.5)}%` }}
                        />
                      </div>
                      <div className="mt-1 font-mono-num text-[10px] text-slate-500">
                        {m.op_rounds} Op • {m.outlaw_rounds} Outlaw
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        </div>

        {/* Right: Counter-Op Coaching Playbook */}
        <div className="lg:col-span-5 bezel-shell">
          <div className="bezel-core p-5 h-full flex flex-col justify-between gap-4">
            <div>
              <span className="text-[10px] font-semibold uppercase tracking-[0.18em] text-rose-400">
                Actionable Counter-Protocol
              </span>
              <h3 className="font-display text-base font-bold text-white mt-0.5">
                Counter-Op Playbook vs {team.team_name}
              </h3>

              <div className="mt-4 space-y-3">
                {op.counter_playbook.map((note, idx) => (
                  <div
                    key={idx}
                    className={`rounded-xl border p-3.5 ${
                      note.priority === "HIGH"
                        ? "border-rose-500/30 bg-rose-500/[0.06]"
                        : "border-[#00AEEF]/25 bg-[#00AEEF]/[0.05]"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2 mb-1.5">
                      <span className="font-display text-xs font-bold text-white">{note.title}</span>
                      <span
                        className={`rounded-full px-2 py-0.5 font-mono-num text-[9.5px] font-bold uppercase ${
                          note.priority === "HIGH"
                            ? "bg-rose-500/20 text-rose-300"
                            : "bg-[#00AEEF]/20 text-[#7AD8FF]"
                        }`}
                      >
                        {note.priority}
                      </span>
                    </div>
                    <p className="text-xs leading-relaxed text-slate-300">{note.detail}</p>
                  </div>
                ))}
              </div>
            </div>
          </div>
        </div>
      </div>

      {/* Cross-League AWPer & Defender Op Rate Benchmark */}
      <div className="bezel-shell">
        <div className="bezel-core p-5">
          <div className="flex flex-wrap items-center justify-between gap-2 mb-4">
            <div>
              <h3 className="font-display text-base font-bold text-white">
                VCT Americas &amp; Game Changers — Defender Operator Intensity Benchmark
              </h3>
              <p className="text-xs text-slate-400 mt-0.5">
                Click any contender row to pivot the profiler. Cloud9 &amp; Cloud9 GC highlighted in cyan.
              </p>
            </div>
            <span className="font-mono-num text-[11px] text-slate-400">
              Defender Op Buy Rate % + Round WR Lift
            </span>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            {leagueAwpers.map((row) => {
              const isC9 = row.team_name.startsWith("Cloud9");
              const isSelected = row.team_id === team.team_id;
              return (
                <button
                  key={row.team_id}
                  onClick={() => onSelectTeam(row.team_id)}
                  className={`spring-transition text-left rounded-xl border p-3 cursor-pointer ${
                    isSelected
                      ? "border-[#00AEEF] bg-[#00AEEF]/12"
                      : "border-white/[0.06] bg-white/[0.02] hover:border-white/20"
                  }`}
                >
                  <div className="flex items-center justify-between text-xs mb-1.5">
                    <div className="flex items-center gap-2">
                      <span className={`font-semibold ${isC9 ? "text-[#38C6FF]" : "text-white"}`}>
                        {row.team_name}
                      </span>
                      <span className="font-mono-num text-[11px] text-slate-400">
                        • {row.player} ({row.op_kills}k)
                      </span>
                    </div>
                    <div className="font-mono-num flex items-center gap-2">
                      <span className="font-bold text-white">{row.def_op_rate}%</span>
                      <span className={row.def_lift >= 0 ? "text-emerald-400 text-[11px]" : "text-rose-400 text-[11px]"}>
                        {row.def_lift >= 0 ? "+" : ""}
                        {row.def_lift}pp
                      </span>
                    </div>
                  </div>
                  <div className="h-2 w-full rounded-full bg-white/[0.07] overflow-hidden">
                    <div
                      className="h-full rounded-full spring-transition"
                      style={{
                        width: `${Math.min(100, (row.def_op_rate / 40) * 100)}%`,
                        background: isC9
                          ? "linear-gradient(90deg, #00AEEF, #38BDF8)"
                          : "linear-gradient(90deg, #475569, #FF4D6D)",
                      }}
                    />
                  </div>
                </button>
              );
            })}
          </div>
        </div>
      </div>
    </div>
  );
};
