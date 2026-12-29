import React, { useMemo, useState } from "react";
import type { MatchupBrief, TeamPayload, VanguardAggregates } from "../types";
import { CheckIcon, CopyIcon, DownloadIcon, PrintIcon, ShieldCheckIcon } from "./Icons";

interface MatchPrepDossierViewProps {
  data: VanguardAggregates;
  initialOpponent?: string | null;
}

function buildMarkdownDossier(brief: MatchupBrief, oppTeam: TeamPayload | undefined): string {
  const lines: string[] = [
    `# C9 VANGUARD — Pre-Match Anti-Strat Dossier`,
    `## ${brief.our_team} vs ${brief.opponent}`,
    ``,
    `> Generated from official GRID 2025–2026 event telemetry & empirically calibrated 3D utility physics (6.83m holdout median error, R²=0.805).`,
    ``,
    `### 1. Map Veto Recommendation`,
    `- **Recommended BAN:** ${brief.recommended_ban ? `${brief.recommended_ban.toUpperCase()} (${brief.recommended_ban_wr}% opponent WR)` : "N/A"}`,
    `- **Recommended PICK:** ${brief.recommended_pick ? `${brief.recommended_pick.toUpperCase()} (${brief.recommended_pick_wr}% opponent WR)` : "N/A"}`,
    ``,
    `### 2. Priority Coach Action Calls`,
  ];

  brief.action_items.forEach((a, i) => {
    lines.push(`${i + 1}. **[${a.category}] ${a.headline}**`);
    lines.push(`   - ${a.evidence}`);
  });

  if (brief.top_signature_lineups.length > 0) {
    lines.push(``, `### 3. Signature Repeatable Lineups to Disrupt`);
    lines.push(`| Map | Side | Player (Agent) | Ability | Cast Spread | 3D Throw | Timing | Coverage | Round WR (Lift) |`);
    lines.push(`|---|---|---|---|---:|---:|---:|---:|---:|`);
    for (const c of brief.top_signature_lineups) {
      const lift = `${c.win_rate_lift_pp >= 0 ? "+" : ""}${c.win_rate_lift_pp} pp`;
      lines.push(
        `| ${c.map_name} | ${c.side.toUpperCase()} | ${c.top_player} (${c.top_agent}) | ${c.ability} | ${c.cast_spread_m}m | ${c.throw_dist_m}m | ${c.avg_elapsed_s}s | ${c.round_coverage_pct}% (${c.unique_rounds}x) | ${c.win_rate_pct}% (${lift}) |`
      );
    }
  }

  if (oppTeam) {
    const defOp = oppTeam.operator_profile.side_summary.defender;
    lines.push(``, `### 4. Operator & Sniper Economy Profile`);
    lines.push(`- **Defender Op Buy Rate:** ${defOp?.op_buy_rate_pct ?? 0}% (${defOp?.op_rounds ?? 0} rounds, WR lift: ${defOp?.op_win_rate_lift_pp ?? "N/A"} pp)`);
    if (oppTeam.operator_profile.sniper_players[0]) {
      const lead = oppTeam.operator_profile.sniper_players[0];
      lines.push(
        `- **Lead AWPer:** ${lead.player_name} (${lead.primary_agent}) — ${lead.op_rounds} Op rds, ${lead.op_kills} Op kills (${lead.op_kd} K/D), ${lead.sniper_first_blood_share_pct}% first-blood share, archetype: \`${lead.reposition_archetype}\`.`
      );
    }
  }

  return lines.join("\n");
}

export const MatchPrepDossierView: React.FC<MatchPrepDossierViewProps> = ({
  data,
  initialOpponent,
}) => {
  const defaultIdx = useMemo(() => {
    if (!initialOpponent) return 0;
    const found = data.matchup_briefs.findIndex((b) => b.opponent === initialOpponent);
    return found >= 0 ? found : 0;
  }, [data.matchup_briefs, initialOpponent]);

  const [selectedIdx, setSelectedIdx] = useState<number>(defaultIdx);
  const [copied, setCopied] = useState<boolean>(false);

  const brief = data.matchup_briefs[selectedIdx] ?? data.matchup_briefs[0];
  const oppTeam = data.teams.find((t) => t.team_name === brief?.opponent);
  const markdown = useMemo(() => (brief ? buildMarkdownDossier(brief, oppTeam) : ""), [brief, oppTeam]);

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(markdown);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      setCopied(false);
    }
  };

  const handleDownload = () => {
    const blob = new Blob([markdown], { type: "text/markdown;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `c9-vanguard-${brief.our_team.toLowerCase().replace(/\s+/g, "-")}-vs-${brief.opponent
      .toLowerCase()
      .replace(/\s+/g, "-")}.md`;
    a.click();
    URL.revokeObjectURL(url);
  };

  if (!brief) return null;

  return (
    <div className="space-y-6 animate-enter">
      {/* Matchup Switcher + Export CTA Bar */}
      <div className="bezel-shell no-print">
        <div className="bezel-core p-4 sm:p-5 flex flex-col lg:flex-row lg:items-center justify-between gap-4">
          <div className="flex flex-wrap items-center gap-1.5">
            {data.matchup_briefs.map((b, idx) => {
              const active = idx === selectedIdx;
              const isGC = b.our_team.includes("GC");
              return (
                <button
                  key={`${b.our_team}-${b.opponent}`}
                  onClick={() => setSelectedIdx(idx)}
                  className={`spring-transition rounded-full px-3.5 py-1.5 text-xs font-medium cursor-pointer border ${
                    active
                      ? "border-[#00AEEF] bg-[#00AEEF]/20 text-white"
                      : "border-white/8 bg-white/[0.025] text-slate-300 hover:border-white/20 hover:text-white"
                  }`}
                >
                  <span className={isGC ? "text-amber-300 mr-1" : "text-[#38C6FF] mr-1"}>
                    {isGC ? "C9 GC" : "C9"}
                  </span>
                  vs {b.opponent}
                </button>
              );
            })}
          </div>

          <div className="flex flex-wrap items-center gap-2 shrink-0">
            <button
              onClick={handleCopy}
              className="group spring-transition inline-flex items-center gap-2 rounded-full border border-white/15 bg-white/[0.05] pl-4 pr-1.5 py-1.5 text-xs font-semibold text-white hover:border-[#00AEEF]/50 active:scale-[0.98] cursor-pointer"
            >
              <span>{copied ? "Copied Markdown" : "Copy Brief"}</span>
              <span className="flex h-6 w-6 items-center justify-center rounded-full bg-white/10 text-white">
                {copied ? <CheckIcon className="w-3.5 h-3.5 text-emerald-400" /> : <CopyIcon className="w-3.5 h-3.5" />}
              </span>
            </button>

            <button
              onClick={handleDownload}
              className="group spring-transition inline-flex items-center gap-2 rounded-full border border-[#00AEEF]/50 bg-[#00AEEF] pl-4 pr-1.5 py-1.5 text-xs font-bold text-[#05080F] hover:bg-[#38C6FF] active:scale-[0.98] cursor-pointer"
            >
              <span>Download .md</span>
              <span className="flex h-6 w-6 items-center justify-center rounded-full bg-[#05080F]/15 text-[#05080F]">
                <DownloadIcon className="w-3.5 h-3.5" />
              </span>
            </button>

            <button
              onClick={() => window.print()}
              className="spring-transition inline-flex items-center gap-2 rounded-full border border-white/12 bg-white/[0.04] px-3.5 py-2 text-xs font-medium text-slate-300 hover:text-white hover:border-white/25 cursor-pointer"
            >
              <PrintIcon className="w-3.5 h-3.5" />
              <span>Print / PDF</span>
            </button>
          </div>
        </div>
      </div>

      {/* Printable Executive Dossier Document */}
      <div className="bezel-shell">
        <div className="bezel-core p-6 sm:p-8 space-y-7">
          {/* Header */}
          <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-4 pb-6 border-b border-white/[0.08]">
            <div>
              <div className="inline-flex items-center gap-2 rounded-full border border-[#00AEEF]/35 bg-[#00AEEF]/10 px-3 py-1 text-[10px] font-semibold uppercase tracking-[0.2em] text-[#7AD8FF]">
                <ShieldCheckIcon className="w-3.5 h-3.5" />
                Cloud9 Coaching Intelligence Dossier
              </div>
              <h2 className="mt-3 font-display text-2xl sm:text-3xl font-bold text-white">
                {brief.our_team} <span className="text-slate-500 font-normal">vs</span> {brief.opponent}
              </h2>
              <p className="mt-1 text-xs text-slate-400">
                Synthesized from {oppTeam?.games_played ?? 0} official GRID pro maps • 3D calibrated utility physics (6.83m median error)
              </p>
            </div>

            {/* Map Veto Pills */}
            <div className="flex items-center gap-3">
              <div className="rounded-xl border border-rose-500/30 bg-rose-500/10 px-4 py-2.5 text-center">
                <div className="text-[9.5px] font-semibold uppercase tracking-[0.16em] text-rose-300">
                  Priority Ban
                </div>
                <div className="mt-0.5 font-display text-base font-bold capitalize text-white">
                  {brief.recommended_ban ?? "—"}
                </div>
                <div className="font-mono-num text-[10.5px] text-rose-300">
                  {brief.recommended_ban_wr != null ? `${brief.recommended_ban_wr}% Opp WR` : ""}
                </div>
              </div>

              <div className="rounded-xl border border-emerald-500/30 bg-emerald-500/10 px-4 py-2.5 text-center">
                <div className="text-[9.5px] font-semibold uppercase tracking-[0.16em] text-emerald-300">
                  Target Pick
                </div>
                <div className="mt-0.5 font-display text-base font-bold capitalize text-white">
                  {brief.recommended_pick ?? "—"}
                </div>
                <div className="font-mono-num text-[10.5px] text-emerald-300">
                  {brief.recommended_pick_wr != null ? `${brief.recommended_pick_wr}% Opp WR` : ""}
                </div>
              </div>
            </div>
          </div>

          {/* Priority Action Calls */}
          <div>
            <h3 className="text-[11px] font-semibold uppercase tracking-[0.18em] text-slate-400 mb-3.5">
              Top Exploitable Opponent Habits &amp; Counter-Calls
            </h3>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              {brief.action_items.map((a, idx) => (
                <div key={idx} className="bezel-shell-sm">
                  <div className="bezel-core-sm p-4 h-full">
                    <div className="flex items-center justify-between gap-2 mb-2">
                      <span className="font-mono-num text-[10px] font-semibold uppercase tracking-[0.14em] text-[#38C6FF]">
                        0{idx + 1} • {a.category.replace(/_/g, " ")}
                      </span>
                      <span className="rounded bg-white/[0.06] px-2 py-0.5 font-mono-num text-[10px] uppercase text-slate-300">
                        {a.map} / {a.side}
                      </span>
                    </div>
                    <h4 className="font-display text-sm font-bold text-white leading-snug">
                      {a.headline}
                    </h4>
                    <p className="mt-2 text-xs leading-relaxed text-slate-300">{a.evidence}</p>
                  </div>
                </div>
              ))}
            </div>
          </div>

          {/* Signature Lineups Evidence Table */}
          {brief.top_signature_lineups.length > 0 && (
            <div>
              <h3 className="text-[11px] font-semibold uppercase tracking-[0.18em] text-slate-400 mb-3">
                Verified Signature Lineups (Tight Cast Spread + 3D Calibrated Throw)
              </h3>
              <div className="overflow-x-auto rounded-xl border border-white/[0.08] bg-[#070C14]">
                <table className="w-full text-left border-collapse text-xs">
                  <thead>
                    <tr className="border-b border-white/[0.08] text-[10px] font-semibold uppercase tracking-[0.14em] text-slate-400">
                      <th className="py-3 px-4">Map / Side</th>
                      <th className="py-3 px-3">Player (Agent)</th>
                      <th className="py-3 px-3">Ability</th>
                      <th className="py-3 px-3 text-right">Cast Spread</th>
                      <th className="py-3 px-3 text-right">3D Throw</th>
                      <th className="py-3 px-3 text-right">Avg Clock</th>
                      <th className="py-3 px-4 text-right">Coverage &amp; WR Lift</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-white/[0.05]">
                    {brief.top_signature_lineups.map((c, idx) => (
                      <tr key={idx} className="hover:bg-white/[0.02]">
                        <td className="py-3 px-4 capitalize font-semibold text-white">
                          {c.map_name}{" "}
                          <span className="font-mono-num text-[10px] uppercase text-slate-400">
                            ({c.side === "defender" ? "DEF" : "ATK"})
                          </span>
                        </td>
                        <td className="py-3 px-3 text-slate-200">
                          {c.top_player} <span className="capitalize text-slate-400">({c.top_agent})</span>
                        </td>
                        <td className="py-3 px-3 font-mono-num text-[#7AD8FF]">{c.ability}</td>
                        <td className="py-3 px-3 text-right font-mono-num text-emerald-300 font-semibold">
                          ±{c.cast_spread_m}m
                        </td>
                        <td className="py-3 px-3 text-right font-mono-num text-white">{c.throw_dist_m}m</td>
                        <td className="py-3 px-3 text-right font-mono-num text-slate-300">{c.avg_elapsed_s}s</td>
                        <td className="py-3 px-4 text-right font-mono-num">
                          <span className="font-semibold text-white">{c.round_coverage_pct}%</span>
                          <span className="text-slate-500"> ({c.unique_rounds}x) • </span>
                          <span className={c.win_rate_lift_pp >= 0 ? "text-emerald-400" : "text-rose-400"}>
                            {c.win_rate_lift_pp >= 0 ? "+" : ""}
                            {c.win_rate_lift_pp}pp
                          </span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
