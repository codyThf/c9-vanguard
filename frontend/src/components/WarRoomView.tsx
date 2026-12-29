import React, { useEffect, useMemo, useState } from "react";
import type { MapMeta, SightlineLane, TeamPayload, UtilityCluster, VanguardAggregates } from "../types";
import { ArrowUpRightIcon, CrosshairIcon, RadarIcon } from "./Icons";
import { TacticalMapCanvas, getRolePalette } from "./TacticalMapCanvas";

interface WarRoomViewProps {
  data: VanguardAggregates;
  selectedTeamId: string;
  onSelectTeam: (teamId: string) => void;
  onJumpToDossier: (opponentName: string) => void;
}

const PHASE_LABELS: Record<string, string> = {
  PRE_ROUND_SETUP: "Pre-Round (0s)",
  EARLY_0_25s: "Early (0–25s)",
  MID_25_55s: "Mid (25–55s)",
  "LATE_55s+": "Late / Post-Plant",
};

function formatCounterCall(c: UtilityCluster, teamName: string): string {
  if (c.is_signature_lineup && c.cast_spread_m <= 1.5) {
    return `Pixel-tight standing lineup (${c.cast_spread_m}m cast origin). Pre-aim / counter-nade ${c.top_player}'s cast spot at ${Math.max(0, Math.round(c.avg_elapsed_s - 1))}s before throw completes.`;
  }
  if (c.phase === "PRE_ROUND_SETUP") {
    return `Default buy-phase ${c.ability} setup (${c.round_coverage_pct}% of rounds). Budget early util-break (shock/nade/satchel) before executing this lane.`;
  }
  if (c.win_rate_lift_pp >= 5.0) {
    return `High-impact win condition (+${c.win_rate_lift_pp} pp WR lift for ${teamName}). Contest this zone early or bait out ${c.top_player}'s ${c.ability} on default.`;
  }
  return `Repeatable ${c.top_agent} ${c.ability} pattern (${c.unique_rounds} rounds, avg ${c.avg_elapsed_s}s). Track ${c.top_player}'s rotation timing to punish with counter-flash.`;
}

export const WarRoomView: React.FC<WarRoomViewProps> = ({
  data,
  selectedTeamId,
  onSelectTeam,
  onJumpToDossier,
}) => {
  const [circuitFilter, setCircuitFilter] = useState<"VCT_AMERICAS" | "GAME_CHANGERS">("VCT_AMERICAS");
  const [selectedMap, setSelectedMap] = useState<string>("split");
  const [sideFilter, setSideFilter] = useState<"all" | "defender" | "attacker">("all");
  const [maxClockS, setMaxClockS] = useState<number>(100);
  const [showUtilityArcs, setShowUtilityArcs] = useState<boolean>(true);
  const [signatureOnly, setSignatureOnly] = useState<boolean>(false);
  const [showOpSightlines, setShowOpSightlines] = useState<boolean>(true);
  const [showConfidenceHalos, setShowConfidenceHalos] = useState<boolean>(true);
  const [selectedClusterIdx, setSelectedClusterIdx] = useState<number | null>(0);
  const [selectedSightlineIdx, setSelectedSightlineIdx] = useState<number | null>(null);

  const selectedTeam: TeamPayload = useMemo(
    () => data.teams.find((t) => t.team_id === selectedTeamId) ?? data.teams[0],
    [data.teams, selectedTeamId]
  );

  // Sync circuit pill when team changes externally
  useEffect(() => {
    if (selectedTeam && selectedTeam.circuit !== circuitFilter) {
      setCircuitFilter(selectedTeam.circuit);
    }
  }, [selectedTeam]);

  // Pick richest map when switching teams if current map has no clusters
  const teamMaps = useMemo(() => {
    const withData = selectedTeam.map_stats.filter((m) => data.maps[m.map_name]);
    return withData.length ? withData : Object.values(data.maps).map((m) => ({
      map_name: m.map_name, games: m.games_played, wins: 0, win_rate_pct: 50, atk_round_wr_pct: 50, def_round_wr_pct: 50, total_rounds: 0,
    }));
  }, [selectedTeam, data.maps]);

  useEffect(() => {
    const hasCurrent = selectedTeam.utility_clusters.some((c) => c.map_name === selectedMap);
    if (!hasCurrent && teamMaps.length > 0) {
      // Choose map with the most discovered clusters
      const counts = new Map<string, number>();
      for (const c of selectedTeam.utility_clusters) {
        counts.set(c.map_name, (counts.get(c.map_name) ?? 0) + 1);
      }
      const best = [...teamMaps].sort((a, b) => (counts.get(b.map_name) ?? 0) - (counts.get(a.map_name) ?? 0))[0];
      if (best) setSelectedMap(best.map_name);
    }
    setSelectedClusterIdx(0);
    setSelectedSightlineIdx(null);
  }, [selectedTeam.team_id]);

  const filteredClusters = useMemo(() => {
    return selectedTeam.utility_clusters
      .filter((c) => c.map_name === selectedMap)
      .filter((c) => sideFilter === "all" || c.side === sideFilter)
      .filter((c) => c.avg_elapsed_s <= maxClockS)
      .filter((c) => !signatureOnly || c.is_signature_lineup)
      .slice(0, 22);
  }, [selectedTeam, selectedMap, sideFilter, maxClockS, signatureOnly]);

  const filteredSightlines = useMemo(() => {
    return selectedTeam.operator_profile.sightline_lanes
      .filter((s) => s.map_name === selectedMap)
      .filter((s) => sideFilter === "all" || s.side === sideFilter)
      .filter((s) => s.avg_elapsed_s <= maxClockS)
      .slice(0, 14);
  }, [selectedTeam, selectedMap, sideFilter, maxClockS]);

  const activeCluster: UtilityCluster | null =
    selectedClusterIdx !== null ? filteredClusters[selectedClusterIdx] ?? filteredClusters[0] ?? null : null;
  const activeSightline: SightlineLane | null =
    selectedSightlineIdx !== null ? filteredSightlines[selectedSightlineIdx] ?? null : null;

  const mapMeta: MapMeta | undefined = data.maps[selectedMap] ?? Object.values(data.maps)[0];
  const circuitTeams = data.teams.filter((t) => t.circuit === circuitFilter);

  const hasDossier = data.matchup_briefs.some((b) => b.opponent === selectedTeam.team_name);

  return (
    <div className="space-y-4 animate-enter">
      {/* Top Machined Control Strip */}
      <div className="bezel-shell">
        <div className="bezel-core p-3.5 sm:px-4 sm:py-3 space-y-2.5">
          {/* Row 1: Circuit & Team Selector */}
          <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4">
            <div className="flex flex-wrap items-center gap-2">
              <div className="inline-flex rounded-full border border-white/10 bg-[#05080F] p-1">
                {(
                  [
                    { id: "VCT_AMERICAS", label: "VCT Americas" },
                    { id: "GAME_CHANGERS", label: "Game Changers" },
                  ] as const
                ).map((c) => (
                  <button
                    key={c.id}
                    onClick={() => {
                      setCircuitFilter(c.id);
                      const first = data.teams.find((t) => t.circuit === c.id);
                      if (first) onSelectTeam(first.team_id);
                    }}
                    className={`spring-transition rounded-full px-3.5 py-1 text-[11px] font-semibold uppercase tracking-[0.12em] cursor-pointer ${
                      circuitFilter === c.id
                        ? "bg-[#00AEEF] text-[#040911]"
                        : "text-slate-400 hover:text-white"
                    }`}
                  >
                    {c.label}
                  </button>
                ))}
              </div>

              <div className="h-5 w-px bg-white/10 hidden sm:block" />

              <div className="flex flex-wrap items-center gap-1.5">
                {circuitTeams.map((t) => {
                  const active = t.team_id === selectedTeam.team_id;
                  const isC9 = t.team_name.startsWith("Cloud9");
                  return (
                    <button
                      key={t.team_id}
                      onClick={() => onSelectTeam(t.team_id)}
                      className={`spring-transition rounded-full px-3 py-1 text-xs font-medium cursor-pointer border ${
                        active
                          ? "border-[#00AEEF] bg-[#00AEEF]/18 text-white shadow-[0_0_16px_rgba(0,174,239,0.22)]"
                          : isC9
                          ? "border-[#00AEEF]/35 bg-[#00AEEF]/8 text-[#7AD8FF] hover:border-[#00AEEF]/70"
                          : "border-white/8 bg-white/[0.025] text-slate-300 hover:border-white/20 hover:text-white"
                      }`}
                    >
                      {t.team_name}
                    </button>
                  );
                })}
              </div>
            </div>

            {hasDossier && (
              <button
                onClick={() => onJumpToDossier(selectedTeam.team_name)}
                className="group spring-transition inline-flex items-center gap-2.5 self-start lg:self-auto rounded-full border border-[#00AEEF]/40 bg-[#00AEEF]/12 pl-4 pr-1.5 py-1.5 text-xs font-semibold text-white hover:bg-[#00AEEF]/22 active:scale-[0.98] cursor-pointer shrink-0"
              >
                <span>Open Anti-Strat Brief</span>
                <span className="spring-transition flex h-6 w-6 items-center justify-center rounded-full bg-[#00AEEF] text-[#05080F] group-hover:translate-x-0.5 group-hover:-translate-y-0.5">
                  <ArrowUpRightIcon className="w-3.5 h-3.5" />
                </span>
              </button>
            )}
          </div>

          {/* Row 2: Map Pills + Side + Clock Scrubber + Layer Toggles */}
          <div className="flex flex-col xl:flex-row xl:items-center justify-between gap-2.5 pt-2.5 border-t border-white/[0.06]">
            {/* Maps */}
            <div className="flex flex-wrap items-center gap-1">
              <span className="text-[10px] font-semibold uppercase tracking-[0.18em] text-slate-500 mr-1">
                Map
              </span>
              {teamMaps.slice(0, 6).map((m) => {
                const active = m.map_name === selectedMap;
                return (
                  <button
                    key={m.map_name}
                    onClick={() => {
                      setSelectedMap(m.map_name);
                      setSelectedClusterIdx(0);
                      setSelectedSightlineIdx(null);
                    }}
                    className={`spring-transition rounded-lg px-2.5 py-1 text-xs cursor-pointer border flex items-center gap-1.5 ${
                      active
                        ? "border-white/30 bg-white/12 text-white font-semibold"
                        : "border-white/[0.06] bg-white/[0.02] text-slate-400 hover:text-slate-200 hover:border-white/15"
                    }`}
                  >
                    <span className="capitalize">{m.map_name}</span>
                    <span
                      className={`font-mono-num text-[10px] ${
                        m.win_rate_pct >= 55 ? "text-emerald-400" : m.win_rate_pct <= 40 ? "text-rose-400" : "text-slate-400"
                      }`}
                    >
                      {Math.round(m.win_rate_pct)}%
                    </span>
                  </button>
                );
              })}
            </div>

            {/* Side + Round Clock + Layer Toggles */}
            <div className="flex flex-wrap items-center gap-3">
              {/* Side */}
              <div className="inline-flex rounded-lg border border-white/10 bg-[#05080F] p-0.5">
                {(["all", "defender", "attacker"] as const).map((s) => (
                  <button
                    key={s}
                    onClick={() => {
                      setSideFilter(s);
                      setSelectedClusterIdx(0);
                      setSelectedSightlineIdx(null);
                    }}
                    className={`spring-transition rounded-md px-2.5 py-1 text-[11px] font-medium uppercase tracking-[0.08em] cursor-pointer ${
                      sideFilter === s ? "bg-white/14 text-white" : "text-slate-400 hover:text-white"
                    }`}
                  >
                    {s === "all" ? "Both" : s === "defender" ? "DEF" : "ATK"}
                  </button>
                ))}
              </div>

              {/* Clock Scrubber */}
              <div className="flex items-center gap-2.5 rounded-lg border border-white/10 bg-[#05080F] px-3 py-1.5">
                <span className="text-[10px] font-semibold uppercase tracking-[0.14em] text-slate-400">
                  Clock ≤
                </span>
                <input
                  type="range"
                  min={5}
                  max={100}
                  step={5}
                  value={maxClockS}
                  onChange={(e) => setMaxClockS(Number(e.target.value))}
                  className="vanguard-slider w-24"
                  aria-label="Max round elapsed clock in seconds"
                />
                <span className="font-mono-num text-xs font-semibold text-[#00AEEF] w-10 text-right">
                  {maxClockS}s
                </span>
              </div>

              {/* Layers */}
              <div className="flex flex-wrap items-center gap-1.5">
                {[
                  { label: "3D Arcs", on: showUtilityArcs, toggle: () => setShowUtilityArcs((v) => !v), accent: "#00AEEF" },
                  { label: "Signature", on: signatureOnly, toggle: () => setSignatureOnly((v) => !v), accent: "#38BDF8" },
                  { label: "Op Lanes", on: showOpSightlines, toggle: () => setShowOpSightlines((v) => !v), accent: "#FF4D6D" },
                  { label: "5Hz/1Hz Halo", on: showConfidenceHalos, toggle: () => setShowConfidenceHalos((v) => !v), accent: "#10B981" },
                ].map((t) => (
                  <button
                    key={t.label}
                    onClick={t.toggle}
                    className={`spring-transition inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-[11px] font-medium cursor-pointer ${
                      t.on
                        ? "border-white/25 bg-white/10 text-white"
                        : "border-white/[0.06] bg-transparent text-slate-500 hover:text-slate-300"
                    }`}
                  >
                    <span
                      className="h-1.5 w-1.5 rounded-full"
                      style={{ backgroundColor: t.on ? t.accent : "#475569" }}
                    />
                    {t.label}
                  </button>
                ))}
              </div>
            </div>
          </div>
        </div>
      </div>

      {/* Asymmetrical Bento War-Room: col-span-8 Tactical Map + col-span-4 Telemetry Inspector Rail */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
        {/* Left: Interactive 3D Tactical Blueprint */}
        <div className="lg:col-span-8 bezel-shell">
          <div className="bezel-core p-1.5">
            {mapMeta ? (
              <TacticalMapCanvas
                mapMeta={mapMeta}
                clusters={filteredClusters}
                sightlines={filteredSightlines}
                showUtilityArcs={showUtilityArcs}
                showSignatureRings={true}
                showOpSightlines={showOpSightlines}
                showConfidenceHalos={showConfidenceHalos}
                selectedClusterIdx={selectedClusterIdx}
                selectedSightlineIdx={selectedSightlineIdx}
                onSelectCluster={(idx) => {
                  setSelectedClusterIdx(idx);
                  setSelectedSightlineIdx(null);
                }}
                onSelectSightline={(idx) => {
                  setSelectedSightlineIdx(idx);
                  setSelectedClusterIdx(null);
                }}
              />
            ) : (
              <div className="p-12 text-center text-slate-400">No map bounds available.</div>
            )}
          </div>
        </div>

        {/* Right: Stacked Inspector & Ranked Setups Rail */}
        <div className="lg:col-span-4 flex flex-col gap-5">
          {/* Active Telemetry Inspection Card */}
          <div className="bezel-shell">
            <div className="bezel-core p-5">
              {activeSightline ? (
                <div className="space-y-4">
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <span className="inline-flex items-center gap-1.5 rounded-full bg-rose-500/15 border border-rose-500/30 px-2.5 py-0.5 text-[10px] font-semibold uppercase tracking-[0.16em] text-rose-300">
                        <CrosshairIcon className="w-3 h-3" />
                        Operator Sightline Lane
                      </span>
                      <h3 className="mt-2 font-display text-lg font-bold text-white">
                        {activeSightline.top_player}{" "}
                        <span className="text-slate-400 font-normal text-sm uppercase">
                          • {activeSightline.top_weapon}
                        </span>
                      </h3>
                    </div>
                    <span className="font-mono-num text-xs font-semibold uppercase px-2.5 py-1 rounded-lg bg-white/[0.06] text-slate-200">
                      {activeSightline.side === "defender" ? "DEF" : "ATK"}
                    </span>
                  </div>

                  <div className="grid grid-cols-2 gap-2.5">
                    <div className="bezel-shell-sm">
                      <div className="bezel-core-sm p-3">
                        <div className="text-[10px] uppercase tracking-[0.14em] text-slate-400">Kills on Lane</div>
                        <div className="mt-1 font-mono-num text-xl font-bold text-white">
                          {activeSightline.count}x
                          <span className="ml-1.5 text-xs font-medium text-rose-400">
                            ({activeSightline.first_blood_count} FB)
                          </span>
                        </div>
                      </div>
                    </div>
                    <div className="bezel-shell-sm">
                      <div className="bezel-core-sm p-3">
                        <div className="text-[10px] uppercase tracking-[0.14em] text-slate-400">Engagement Range</div>
                        <div className="mt-1 font-mono-num text-xl font-bold text-[#00AEEF]">
                          {activeSightline.avg_dist_m}m
                        </div>
                      </div>
                    </div>
                    <div className="bezel-shell-sm">
                      <div className="bezel-core-sm p-3">
                        <div className="text-[10px] uppercase tracking-[0.14em] text-slate-400">Avg Timing</div>
                        <div className="mt-1 font-mono-num text-base font-semibold text-white">
                          {activeSightline.avg_elapsed_s}s
                        </div>
                      </div>
                    </div>
                    <div className="bezel-shell-sm">
                      <div className="bezel-core-sm p-3">
                        <div className="text-[10px] uppercase tracking-[0.14em] text-slate-400">Window</div>
                        <div className="mt-1 font-mono-num text-xs font-semibold text-amber-300">
                          {activeSightline.timing_window.replace(/_/g, " ")}
                        </div>
                      </div>
                    </div>
                  </div>

                  <div className="rounded-xl border border-rose-500/25 bg-rose-500/[0.07] p-3.5 text-xs leading-relaxed text-slate-200">
                    <div className="text-[10px] font-semibold uppercase tracking-[0.16em] text-rose-300 mb-1">
                      Coach Counter-Call
                    </div>
                    Deny this {activeSightline.avg_dist_m}m sightline with jump-spot or initiator drone at{" "}
                    <span className="font-mono-num text-white font-semibold">
                      {Math.max(0, Math.round(activeSightline.avg_elapsed_s - 4))}s
                    </span>{" "}
                    before committing dry peeks against {activeSightline.top_player}.
                  </div>
                </div>
              ) : activeCluster ? (
                <div className="space-y-4">
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <span
                        className="inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-[10px] font-semibold uppercase tracking-[0.15em]"
                        style={{
                          borderColor: `${getRolePalette(activeCluster.tactical_role).stroke}55`,
                          backgroundColor: getRolePalette(activeCluster.tactical_role).fill,
                          color: "#F8FAFC",
                        }}
                      >
                        <RadarIcon className="w-3 h-3" />
                        {activeCluster.is_signature_lineup ? "Signature Lineup" : getRolePalette(activeCluster.tactical_role).label}
                      </span>
                      <h3 className="mt-2 font-display text-lg font-bold text-white">
                        {activeCluster.top_player}{" "}
                        <span className="text-slate-400 font-normal text-sm capitalize">
                          ({activeCluster.top_agent}) • {activeCluster.ability}
                        </span>
                      </h3>
                    </div>
                    <span className="font-mono-num text-xs font-semibold uppercase px-2.5 py-1 rounded-lg bg-white/[0.06] text-slate-200">
                      {activeCluster.side === "defender" ? "DEF" : "ATK"}
                    </span>
                  </div>

                  <div className="grid grid-cols-2 gap-2.5">
                    <div className="bezel-shell-sm">
                      <div className="bezel-core-sm p-3">
                        <div className="text-[10px] uppercase tracking-[0.14em] text-slate-400">Round Coverage</div>
                        <div className="mt-1 font-mono-num text-xl font-bold text-[#00AEEF]">
                          {activeCluster.round_coverage_pct}%
                          <span className="ml-1 text-xs font-normal text-slate-400">
                            ({activeCluster.unique_rounds}x)
                          </span>
                        </div>
                      </div>
                    </div>
                    <div className="bezel-shell-sm">
                      <div className="bezel-core-sm p-3">
                        <div className="text-[10px] uppercase tracking-[0.14em] text-slate-400">Round WR &amp; Lift</div>
                        <div className="mt-1 font-mono-num text-xl font-bold text-white">
                          {activeCluster.win_rate_pct}%
                          <span
                            className={`ml-1.5 text-xs font-semibold ${
                              activeCluster.win_rate_lift_pp >= 0 ? "text-emerald-400" : "text-rose-400"
                            }`}
                          >
                            {activeCluster.win_rate_lift_pp >= 0 ? "+" : ""}
                            {activeCluster.win_rate_lift_pp}pp
                          </span>
                        </div>
                      </div>
                    </div>
                    <div className="bezel-shell-sm">
                      <div className="bezel-core-sm p-3">
                        <div className="text-[10px] uppercase tracking-[0.14em] text-slate-400">3D Projected Throw</div>
                        <div className="mt-1 font-mono-num text-base font-semibold text-white">
                          {activeCluster.throw_dist_m}m
                          <span className="ml-1.5 text-[11px] text-slate-400">
                            ±{activeCluster.cast_spread_m}m cast
                          </span>
                        </div>
                      </div>
                    </div>
                    <div className="bezel-shell-sm">
                      <div className="bezel-core-sm p-3">
                        <div className="text-[10px] uppercase tracking-[0.14em] text-slate-400">Timing / Telemetry</div>
                        <div className="mt-1 font-mono-num text-xs font-semibold text-slate-200">
                          {activeCluster.avg_elapsed_s}s •{" "}
                          <span className={activeCluster.avg_confidence >= 0.85 ? "text-emerald-400" : "text-amber-300"}>
                            {activeCluster.avg_confidence >= 0.85 ? "5Hz Hi-Res" : "1Hz Conf"}
                          </span>
                        </div>
                      </div>
                    </div>
                  </div>

                  <div className="rounded-xl border border-[#00AEEF]/25 bg-[#00AEEF]/[0.07] p-3.5 text-xs leading-relaxed text-slate-200">
                    <div className="flex items-center justify-between mb-1">
                      <span className="text-[10px] font-semibold uppercase tracking-[0.16em] text-[#38C6FF]">
                        Anti-Strat Counter-Call
                      </span>
                      <span className="font-mono-num text-[10px] text-slate-400">
                        {PHASE_LABELS[activeCluster.phase] ?? activeCluster.phase}
                      </span>
                    </div>
                    {formatCounterCall(activeCluster, selectedTeam.team_name)}
                  </div>
                </div>
              ) : (
                <div className="py-8 text-center text-sm text-slate-400">
                  Adjust Side or Clock filters to inspect setups on <span className="capitalize text-white">{selectedMap}</span>.
                </div>
              )}
            </div>
          </div>

          {/* Clickable Ranked Setups & Op Sightlines Directory */}
          <div className="bezel-shell">
            <div className="bezel-core p-4">
              <div className="flex items-center justify-between mb-3 px-1">
                <span className="text-[11px] font-semibold uppercase tracking-[0.16em] text-slate-400">
                  Discovered Setups ({selectedMap})
                </span>
                <span className="font-mono-num text-[11px] text-slate-500">
                  Click to isolate vector
                </span>
              </div>

              <div className="space-y-1.5 max-h-[210px] overflow-y-auto pr-1">
                {filteredClusters.map((c, idx) => {
                  const active = selectedClusterIdx === idx;
                  const pal = getRolePalette(c.tactical_role);
                  return (
                    <button
                      key={`item-${idx}`}
                      onClick={() => {
                        setSelectedClusterIdx(idx);
                        setSelectedSightlineIdx(null);
                      }}
                      className={`spring-transition w-full text-left rounded-xl px-3 py-2.5 border cursor-pointer flex items-center justify-between gap-2 ${
                        active
                          ? "border-[#00AEEF]/60 bg-[#00AEEF]/12"
                          : "border-white/[0.05] bg-white/[0.015] hover:border-white/15 hover:bg-white/[0.04]"
                      }`}
                    >
                      <div className="min-w-0">
                        <div className="flex items-center gap-2">
                          <span className="h-2 w-2 rounded-full shrink-0" style={{ backgroundColor: pal.stroke }} />
                          <span className="text-xs font-semibold text-white truncate">
                            {c.top_player} • {c.ability}
                          </span>
                          {c.is_signature_lineup && (
                            <span className="rounded bg-white/10 px-1.5 py-0.5 font-mono-num text-[9px] uppercase text-[#7AD8FF]">
                              SIG
                            </span>
                          )}
                        </div>
                        <div className="mt-0.5 pl-4 font-mono-num text-[10.5px] text-slate-400">
                          {c.side === "defender" ? "DEF" : "ATK"} • {c.throw_dist_m}m • {c.avg_elapsed_s}s •{" "}
                          {c.unique_rounds} rds
                        </div>
                      </div>
                      <div className="text-right shrink-0 font-mono-num">
                        <div className="text-xs font-semibold text-white">{c.round_coverage_pct}%</div>
                        <div
                          className={`text-[10px] ${
                            c.win_rate_lift_pp >= 0 ? "text-emerald-400" : "text-rose-400"
                          }`}
                        >
                          {c.win_rate_lift_pp >= 0 ? "+" : ""}
                          {c.win_rate_lift_pp}pp
                        </div>
                      </div>
                    </button>
                  );
                })}

                {filteredSightlines.slice(0, 6).map((s, idx) => {
                  const active = selectedSightlineIdx === idx;
                  return (
                    <button
                      key={`op-item-${idx}`}
                      onClick={() => {
                        setSelectedSightlineIdx(idx);
                        setSelectedClusterIdx(null);
                      }}
                      className={`spring-transition w-full text-left rounded-xl px-3 py-2.5 border cursor-pointer flex items-center justify-between gap-2 ${
                        active
                          ? "border-rose-400/70 bg-rose-500/15"
                          : "border-rose-500/15 bg-rose-500/[0.03] hover:border-rose-400/40"
                      }`}
                    >
                      <div className="min-w-0">
                        <div className="flex items-center gap-2">
                          <span className="h-2 w-2 rounded-sm bg-[#FF4D6D] shrink-0" />
                          <span className="text-xs font-semibold text-rose-100 truncate">
                            OP LANE • {s.top_player} ({s.top_weapon})
                          </span>
                        </div>
                        <div className="mt-0.5 pl-4 font-mono-num text-[10.5px] text-slate-400">
                          {s.side === "defender" ? "DEF" : "ATK"} • {s.avg_dist_m}m • {s.avg_elapsed_s}s
                        </div>
                      </div>
                      <div className="text-right shrink-0 font-mono-num">
                        <div className="text-xs font-semibold text-rose-300">{s.count}k</div>
                        <div className="text-[10px] text-amber-300">{s.first_blood_count} FB</div>
                      </div>
                    </button>
                  );
                })}
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};
