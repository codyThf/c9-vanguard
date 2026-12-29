import React, { useEffect, useState } from "react";
import type { ActiveView, VanguardAggregates } from "./types";
import { CrosshairIcon, DossierIcon, PhysicsIcon, RadarIcon, ShieldCheckIcon } from "./components/Icons";
import { WarRoomView } from "./components/WarRoomView";
import { OperatorProfilerView } from "./components/OperatorProfilerView";
import { PhysicsLabView } from "./components/PhysicsLabView";
import { MatchPrepDossierView } from "./components/MatchPrepDossierView";

function getInitialView(): ActiveView {
  const params = new URLSearchParams(window.location.search);
  const v = params.get("view");
  if (v === "warroom" || v === "operator" || v === "physics" || v === "dossier") {
    return v;
  }
  return "warroom";
}

function getInitialTeam(): string {
  const params = new URLSearchParams(window.location.search);
  return params.get("team") || "96"; // Default G2 Esports (richest Cloud9 VCT Americas rival showcase!)
}

export const App: React.FC = () => {
  const [data, setData] = useState<VanguardAggregates | null>(null);
  const [dataSource, setDataSource] = useState<"live_api" | "aggregate_demo">("aggregate_demo");
  const [error, setError] = useState<string | null>(null);
  const [activeView, setActiveView] = useState<ActiveView>(getInitialView);
  const [selectedTeamId, setSelectedTeamId] = useState<string>(getInitialTeam);
  const [dossierOpponent, setDossierOpponent] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    async function load() {
      // Prefer live FastAPI backend when running locally; fall back instantly to static aggregate JSON
      try {
        const res = await fetch("/api/aggregates", { signal: AbortSignal.timeout(1200) });
        if (res.ok) {
          const json: VanguardAggregates = await res.json();
          if (!cancelled) {
            setData(json);
            setDataSource("live_api");
            return;
          }
        }
      } catch {
        // Live backend not running; silently use zero-backend static aggregate bundle
      }

      try {
        const res = await fetch("./demo-aggregates.json");
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const json: VanguardAggregates = await res.json();
        if (!cancelled) {
          setData(json);
          setDataSource("aggregate_demo");
        }
      } catch (err) {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : "Failed to load tactical aggregates");
        }
      }
    }
    load();
    return () => {
      cancelled = true;
    };
  }, []);

  const handleSelectView = (view: ActiveView) => {
    setActiveView(view);
    const url = new URL(window.location.href);
    url.searchParams.set("view", view);
    window.history.replaceState({}, "", url.toString());
  };

  const navItems: { id: ActiveView; label: string; icon: React.ReactNode }[] = [
    { id: "warroom", label: "Tactical War-Room", icon: <RadarIcon className="w-4 h-4" /> },
    { id: "operator", label: "Operator Profiler", icon: <CrosshairIcon className="w-4 h-4" /> },
    { id: "physics", label: "3D Physics Lab", icon: <PhysicsIcon className="w-4 h-4" /> },
    { id: "dossier", label: "Anti-Strat Dossier", icon: <DossierIcon className="w-4 h-4" /> },
  ];

  return (
    <div className="relative min-h-[100dvh] bg-[#05070B] text-[#EAF1F8]">
      <div className="vanguard-atmosphere" />
      <div className="vanguard-grain" />

      {/* Detached Floating Fluid-Island Navbar */}
      <header className="sticky top-4 z-30 px-4 no-print">
        <div className="mx-auto max-w-6xl flex flex-wrap items-center justify-between gap-3 rounded-full border border-white/12 bg-[#080D16]/85 px-4 py-2 backdrop-blur-2xl shadow-[0_12px_40px_rgba(0,0,0,0.45)]">
          {/* Brand */}
          <div className="flex items-center gap-3 pl-1">
            <div className="flex h-8 w-8 items-center justify-center rounded-full bg-gradient-to-br from-[#00AEEF] to-[#005F99] text-[#040911] font-display font-bold text-xs shadow-[0_0_20px_rgba(0,174,239,0.45)]">
              C9
            </div>
            <div className="leading-tight">
              <div className="font-display text-sm font-bold tracking-[0.06em] text-white">
                C9 VANGUARD
              </div>
              <div className="font-mono-num text-[9.5px] uppercase tracking-[0.14em] text-slate-400">
                3D Utility Physics • VAL / GC
              </div>
            </div>
          </div>

          {/* Fluid Pill Navigation */}
          <nav className="flex flex-wrap items-center gap-1" aria-label="Primary Views">
            {navItems.map((item) => {
              const active = activeView === item.id;
              return (
                <button
                  key={item.id}
                  onClick={() => handleSelectView(item.id)}
                  className={`spring-transition inline-flex items-center gap-2 rounded-full px-3.5 py-1.5 text-xs font-semibold cursor-pointer ${
                    active
                      ? "bg-[#00AEEF] text-[#05080F] shadow-[0_0_18px_rgba(0,174,239,0.35)]"
                      : "text-slate-300 hover:text-white hover:bg-white/[0.07]"
                  }`}
                >
                  {item.icon}
                  <span>{item.label}</span>
                </button>
              );
            })}
          </nav>

          {/* Status Telemetry Pill */}
          <div className="hidden xl:flex items-center gap-2 rounded-full border border-white/10 bg-white/[0.03] px-3 py-1 font-mono-num text-[10.5px] text-slate-300">
            <span
              className={`h-1.5 w-1.5 rounded-full ${
                dataSource === "live_api" ? "bg-emerald-400" : "bg-[#00AEEF]"
              }`}
            />
            <span>{dataSource === "live_api" ? "DuckDB Live" : "GRID Aggregates"}</span>
          </div>
        </div>
      </header>

      {/* Main Content Container */}
      <main className="relative z-10 mx-auto max-w-[1380px] px-4 sm:px-6 pt-5 pb-12">
        {/* Compact Executive Header Strip */}
        {data && (
          <section className="mb-4 flex flex-col lg:flex-row lg:items-end justify-between gap-3 no-print">
            <div>
              <div className="inline-flex items-center gap-2 rounded-full border border-[#00AEEF]/30 bg-[#00AEEF]/10 px-3 py-0.5 text-[10px] font-semibold uppercase tracking-[0.2em] text-[#7AD8FF]">
                Sky&apos;s The Limit 2026 • Cloud9 × JetBrains × GRID
              </div>
              <h1 className="mt-1.5 font-display text-2xl sm:text-[1.75rem] font-bold text-white">
                {activeView === "warroom" && "Tactical 3D Utility & Operator War-Room"}
                {activeView === "operator" && "Operator, Outlaw & Sniper Tendency Profiler"}
                {activeView === "physics" && "Empirical 3D Utility Physics Calibration Lab"}
                {activeView === "dossier" && "1-Click Coach Anti-Strat Match-Prep Dossier"}
              </h1>
            </div>

            {/* Verified Corpus Proof Strip */}
            <div className="flex flex-wrap items-center gap-3 font-mono-num text-xs">
              <div className="rounded-xl border border-white/[0.08] bg-[#0B1018]/90 px-3.5 py-2">
                <span className="text-slate-400">Corpus </span>
                <strong className="text-white">{data.corpus_overview.series_ingested}</strong>
                <span className="text-slate-500"> series / </span>
                <strong className="text-white">{data.corpus_overview.rounds_analyzed.toLocaleString()}</strong>
                <span className="text-slate-500"> rds</span>
              </div>
              <div className="rounded-xl border border-white/[0.08] bg-[#0B1018]/90 px-3.5 py-2">
                <span className="text-slate-400">3D Casts </span>
                <strong className="text-[#00AEEF]">
                  {data.corpus_overview.ability_casts_3d.toLocaleString()}
                </strong>
              </div>
              <div className="rounded-xl border border-emerald-500/25 bg-emerald-500/[0.07] px-3.5 py-2">
                <span className="text-emerald-300">Physics Err </span>
                <strong className="text-white">
                  {data.physics_calibration.holdout_5hz_metrics.physics_median_err_m}m
                </strong>
                <span className="text-emerald-300">
                  {" "}
                  (-{data.physics_calibration.holdout_5hz_metrics.error_reduction_pct}%)
                </span>
              </div>
            </div>
          </section>
        )}

        {error && (
          <div className="bezel-shell max-w-xl mx-auto mt-16">
            <div className="bezel-core p-8 text-center">
              <h2 className="font-display text-lg font-bold text-rose-300">Telemetry Load Error</h2>
              <p className="mt-2 text-sm text-slate-400">{error}</p>
            </div>
          </div>
        )}

        {!data && !error && (
          <div className="bezel-shell max-w-md mx-auto mt-20">
            <div className="bezel-core p-8 text-center space-y-3">
              <div className="mx-auto h-8 w-8 rounded-full border-2 border-[#00AEEF] border-t-transparent animate-spin" />
              <div className="font-display text-sm font-semibold text-white">
                Loading 3D GRID Tactical Blueprints…
              </div>
            </div>
          </div>
        )}

        {data && activeView === "warroom" && (
          <WarRoomView
            data={data}
            selectedTeamId={selectedTeamId}
            onSelectTeam={setSelectedTeamId}
            onJumpToDossier={(oppName) => {
              setDossierOpponent(oppName);
              handleSelectView("dossier");
            }}
          />
        )}

        {data && activeView === "operator" && (
          <OperatorProfilerView
            data={data}
            selectedTeamId={selectedTeamId}
            onSelectTeam={setSelectedTeamId}
          />
        )}

        {data && activeView === "physics" && <PhysicsLabView data={data} />}

        {data && activeView === "dossier" && (
          <MatchPrepDossierView data={data} initialOpponent={dossierOpponent} />
        )}

        {/* Strict License Compliance Footer */}
        <footer className="mt-12 pt-6 border-t border-white/[0.06] flex flex-col sm:flex-row items-start sm:items-center justify-between gap-3 text-[11px] text-slate-500 no-print">
          <div className="flex items-center gap-2">
            <ShieldCheckIcon className="w-4 h-4 text-emerald-400 shrink-0" />
            <span>
              Zero raw GRID redistribution — live preview runs on strictly aggregated statistical summaries; full local corpus streams via <code className="font-mono-num text-slate-300">STL_DATA_DIR</code>.
            </span>
          </div>
          <div className="font-mono-num text-slate-400 shrink-0">
            C9 VANGUARD • MIT License
          </div>
        </footer>
      </main>
    </div>
  );
};

export default App;
