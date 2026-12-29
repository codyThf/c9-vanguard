import React, { useMemo } from "react";
import type { MapMeta, SightlineLane, UtilityCluster } from "../types";

export const ROLE_COLORS: Record<string, { stroke: string; fill: string; label: string }> = {
  MOLLY_DENIAL: { stroke: "#FF4D6D", fill: "rgba(255, 77, 109, 0.22)", label: "Molly / Denial" },
  SMOKE_VISION: { stroke: "#00AEEF", fill: "rgba(0, 174, 239, 0.22)", label: "Smoke / Vision" },
  FLASH_INITIATE: { stroke: "#F59E0B", fill: "rgba(245, 158, 11, 0.22)", label: "Flash / Initiate" },
  RECON_INFO: { stroke: "#38BDF8", fill: "rgba(56, 189, 248, 0.22)", label: "Recon / Info" },
  SENTINEL_TRAP: { stroke: "#10B981", fill: "rgba(16, 185, 129, 0.22)", label: "Sentinel Trap" },
  WALL_CONTROL: { stroke: "#2DD4BF", fill: "rgba(45, 212, 191, 0.22)", label: "Wall Control" },
  ULTIMATE_IMPACT: { stroke: "#A78BFA", fill: "rgba(167, 139, 250, 0.22)", label: "Ultimate" },
};

export function getRolePalette(role: string) {
  return ROLE_COLORS[role] ?? { stroke: "#00AEEF", fill: "rgba(0, 174, 239, 0.2)", label: role };
}

interface TacticalMapCanvasProps {
  mapMeta: MapMeta;
  clusters: UtilityCluster[];
  sightlines: SightlineLane[];
  showUtilityArcs: boolean;
  showSignatureRings: boolean;
  showOpSightlines: boolean;
  showConfidenceHalos: boolean;
  selectedClusterIdx: number | null;
  selectedSightlineIdx: number | null;
  onSelectCluster: (idx: number) => void;
  onSelectSightline: (idx: number) => void;
}

const VIEW_SIZE = 760;
const PAD = 42;

export const TacticalMapCanvas: React.FC<TacticalMapCanvasProps> = ({
  mapMeta,
  clusters,
  sightlines,
  showUtilityArcs,
  showSignatureRings,
  showOpSightlines,
  showConfidenceHalos,
  selectedClusterIdx,
  selectedSightlineIdx,
  onSelectCluster,
  onSelectSightline,
}) => {
  // Exact aspect-preserving projection from GRID cm coordinates -> SVG pixels
  const proj = useMemo(() => {
    const spanX = Math.max(mapMeta.max_x - mapMeta.min_x, 100);
    const spanY = Math.max(mapMeta.max_y - mapMeta.min_y, 100);
    const maxSpan = Math.max(spanX, spanY);
    const usable = VIEW_SIZE - PAD * 2;
    const scale = usable / maxSpan;
    const offX = PAD + (usable - spanX * scale) / 2;
    const offY = PAD + (usable - spanY * scale) / 2;

    const toPx = (x: number, y: number): [number, number] => [
      offX + (x - mapMeta.min_x) * scale,
      VIEW_SIZE - (offY + (y - mapMeta.min_y) * scale),
    ];

    const cellW = (spanX / mapMeta.grid_res) * scale;
    const cellH = (spanY / mapMeta.grid_res) * scale;
    const pxPerMeter = 100 * scale;

    return { toPx, cellW, cellH, pxPerMeter, spanX, spanY, offX, offY, scale };
  }, [mapMeta]);

  const scaleBarMeters = 20;
  const scaleBarPx = Math.max(36, Math.min(140, scaleBarMeters * proj.pxPerMeter));

  return (
    <div className="relative w-full aspect-[1.08/1] max-h-[540px] mx-auto select-none overflow-hidden rounded-[calc(1.5rem-6px)] bg-[#060A11]">
      {/* Top-Left Architectural Telemetry Badge */}
      <div className="pointer-events-none absolute top-4 left-4 z-10 flex items-center gap-2.5 rounded-full border border-white/10 bg-[#080E18]/90 px-3.5 py-1.5 backdrop-blur-md">
        <span className="h-2 w-2 rounded-full bg-[#00AEEF] shadow-[0_0_8px_#00AEEF]" />
        <span className="font-display text-xs font-semibold uppercase tracking-[0.16em] text-white">
          {mapMeta.map_name}
        </span>
        <span className="text-white/25">|</span>
        <span className="font-mono-num text-[11px] text-slate-300">
          {Math.round(proj.spanX / 100)}m × {Math.round(proj.spanY / 100)}m
        </span>
        <span className="text-white/25">|</span>
        <span className="font-mono-num text-[11px] text-[#00AEEF]">
          {mapMeta.games_played} Pro Maps
        </span>
      </div>

      {/* Top-Right Active Layer Count Pill */}
      <div className="pointer-events-none absolute top-4 right-4 z-10 flex items-center gap-2 rounded-full border border-white/10 bg-[#080E18]/90 px-3 py-1.5 backdrop-blur-md">
        <span className="font-mono-num text-[11px] text-slate-300">
          <strong className="text-[#00AEEF]">{showUtilityArcs ? clusters.length : 0}</strong> Setups
        </span>
        <span className="text-white/20">•</span>
        <span className="font-mono-num text-[11px] text-slate-300">
          <strong className="text-[#FF4D6D]">{showOpSightlines ? sightlines.length : 0}</strong> Op Lanes
        </span>
      </div>

      <svg
        viewBox={`0 0 ${VIEW_SIZE} ${VIEW_SIZE}`}
        className="h-full w-full"
        role="img"
        aria-label={`Tactical 3D utility and Operator blueprint for ${mapMeta.map_name}`}
      >
        <defs>
          <radialGradient id="siteGlow" cx="50%" cy="50%" r="50%">
            <stop offset="0%" stopColor="#00AEEF" stopOpacity="0.24" />
            <stop offset="100%" stopColor="#00AEEF" stopOpacity="0" />
          </radialGradient>
          <filter id="glowCyan" x="-30%" y="-30%" width="160%" height="160%">
            <feGaussianBlur stdDeviation="2.5" result="blur" />
            <feMerge>
              <feMergeNode in="blur" />
              <feMergeNode in="SourceGraphic" />
            </feMerge>
          </filter>
          <marker id="arrowOp" viewBox="0 0 10 10" refX="7" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
            <path d="M0 1.5L9 5L0 8.5L2.2 5Z" fill="#FF4D6D" />
          </marker>
          <marker id="arrowOpActive" viewBox="0 0 10 10" refX="7" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
            <path d="M0 1.5L9 5L0 8.5L2.2 5Z" fill="#FFB703" />
          </marker>
        </defs>

        {/* Subtle Blueprint Coordinate Grid */}
        <g opacity="0.16">
          {Array.from({ length: 13 }).map((_, i) => {
            const p = PAD + ((VIEW_SIZE - PAD * 2) / 12) * i;
            return (
              <g key={i}>
                <line x1={p} y1={PAD} x2={p} y2={VIEW_SIZE - PAD} stroke="#476685" strokeWidth="0.6" strokeDasharray="2 6" />
                <line x1={PAD} y1={p} x2={VIEW_SIZE - PAD} y2={p} stroke="#476685" strokeWidth="0.6" strokeDasharray="2 6" />
              </g>
            );
          })}
        </g>

        {/* Architectural Playable Floor Silhouette (Derived 100% from Aggregated 72x72 Occupancy) */}
        <g>
          {mapMeta.walkable_cells.map(([gx, gy, lvl], idx) => {
            const wx = mapMeta.min_x + ((gx + 0.5) / mapMeta.grid_res) * proj.spanX;
            const wy = mapMeta.min_y + ((gy + 0.5) / mapMeta.grid_res) * proj.spanY;
            const [px, py] = proj.toPx(wx, wy);
            const opacity = 0.16 + lvl * 0.1;
            const fill = lvl >= 4 ? "#2A5A84" : lvl >= 2 ? "#1A3A58" : "#12273D";
            return (
              <rect
                key={idx}
                x={px - proj.cellW * 0.55}
                y={py - proj.cellH * 0.55}
                width={proj.cellW * 1.1}
                height={proj.cellH * 1.1}
                rx={1.5}
                fill={fill}
                fillOpacity={opacity}
              />
            );
          })}
        </g>

        {/* Bomb Plant Site Rings (K-Means Centroids A / B / C) */}
        <g>
          {mapMeta.plant_sites.map((site) => {
            const [sx, sy] = proj.toPx(site.x, site.y);
            const r = Math.max(20, Math.min(34, 4.8 * proj.pxPerMeter));
            return (
              <g key={site.label} className="pointer-events-none">
                <circle cx={sx} cy={sy} r={r * 1.45} fill="url(#siteGlow)" />
                <circle
                  cx={sx}
                  cy={sy}
                  r={r}
                  fill="rgba(0, 174, 239, 0.06)"
                  stroke="rgba(0, 174, 239, 0.42)"
                  strokeWidth="1.2"
                  strokeDasharray="4 4"
                />
                <text
                  x={sx}
                  y={sy + 5}
                  textAnchor="middle"
                  className="font-display font-bold"
                  fill="rgba(226, 244, 255, 0.85)"
                  fontSize="14"
                  letterSpacing="0.06em"
                >
                  {site.label}
                </text>
              </g>
            );
          })}
        </g>

        {/* LAYER 1: Operator / Sniper Opening Sightlines (killer hold -> victim lane) */}
        {showOpSightlines && (
          <g>
            {sightlines.map((lane, idx) => {
              const [hx, hy] = proj.toPx(lane.hold_x, lane.hold_y);
              const [tx, ty] = proj.toPx(lane.target_x, lane.target_y);
              const isSelected = selectedSightlineIdx === idx;
              const strokeW = isSelected ? 2.8 : Math.min(2.2, 1.1 + lane.count * 0.18);
              const strokeCol = isSelected ? "#FFB703" : "#FF4D6D";
              return (
                <g
                  key={`op-${idx}`}
                  onClick={() => onSelectSightline(idx)}
                  className="cursor-pointer"
                  opacity={selectedSightlineIdx !== null && !isSelected ? 0.32 : 0.92}
                >
                  {/* Hitbox */}
                  <line x1={hx} y1={hy} x2={tx} y2={ty} stroke="transparent" strokeWidth="12" />
                  <line
                    x1={hx}
                    y1={hy}
                    x2={tx}
                    y2={ty}
                    stroke={strokeCol}
                    strokeWidth={strokeW}
                    strokeDasharray={isSelected ? "6 3" : "5 5"}
                    className={isSelected ? "arc-animated" : ""}
                    markerEnd={isSelected ? "url(#arrowOpActive)" : "url(#arrowOp)"}
                  />
                  {/* Sniper Hold Anchor Square */}
                  <rect
                    x={hx - (isSelected ? 5 : 3.5)}
                    y={hy - (isSelected ? 5 : 3.5)}
                    width={isSelected ? 10 : 7}
                    height={isSelected ? 10 : 7}
                    rx={1.5}
                    fill="#080D16"
                    stroke={strokeCol}
                    strokeWidth={isSelected ? 2 : 1.5}
                  />
                  {isSelected && (
                    <g>
                      <circle cx={hx} cy={hy} r="12" fill="none" stroke="#FFB703" strokeWidth="1" opacity="0.7" />
                      <text
                        x={(hx + tx) / 2}
                        y={(hy + ty) / 2 - 8}
                        textAnchor="middle"
                        className="font-mono-num"
                        fill="#FFD166"
                        fontSize="10.5"
                        fontWeight="600"
                      >
                        {lane.top_player} • {lane.avg_dist_m}m ({lane.count}x)
                      </text>
                    </g>
                  )}
                </g>
              );
            })}
          </g>
        )}

        {/* LAYER 2: 3D Calibrated Cast -> Projected Landing Utility Arcs */}
        {showUtilityArcs && (
          <g>
            {clusters.map((c, idx) => {
              const [cx, cy] = proj.toPx(c.cast_x, c.cast_y);
              const [lx, ly] = proj.toPx(c.land_x, c.land_y);
              const isSelected = selectedClusterIdx === idx;
              const pal = getRolePalette(c.tactical_role);

              // Quadratic Bezier perpendicular lift proportional to throw distance (visualizes 3D parabolic arc!)
              const dx = lx - cx;
              const dy = ly - cy;
              const segLen = Math.hypot(dx, dy);
              const lift = Math.min(44, Math.max(10, segLen * 0.24));
              const nx = segLen > 1 ? -dy / segLen : 0;
              const ny = segLen > 1 ? dx / segLen : -1;
              const midX = (cx + lx) / 2 + nx * lift;
              const midY = (cy + ly) / 2 + ny * lift;
              const pathD = `M ${cx} ${cy} Q ${midX} ${midY} ${lx} ${ly}`;

              const spreadPx = Math.max(4, Math.min(22, c.cast_spread_m * proj.pxPerMeter));
              const landPx = Math.max(7, Math.min(28, Math.max(3.5, c.land_spread_m) * proj.pxPerMeter));
              const isDimmed = (selectedClusterIdx !== null && !isSelected) || selectedSightlineIdx !== null;

              return (
                <g
                  key={`cl-${idx}`}
                  onClick={() => onSelectCluster(idx)}
                  className="cursor-pointer"
                  opacity={isDimmed ? 0.28 : 0.96}
                >
                  {/* Confidence Halo around landing zone (wider/softer for 1Hz, crisp for 5Hz) */}
                  {showConfidenceHalos && (
                    <circle
                      cx={lx}
                      cy={ly}
                      r={landPx * (c.avg_confidence >= 0.85 ? 1.15 : 1.55)}
                      fill={pal.fill}
                      stroke={pal.stroke}
                      strokeOpacity={c.avg_confidence >= 0.85 ? 0.55 : 0.28}
                      strokeWidth={c.avg_confidence >= 0.85 ? 1.1 : 0.9}
                      strokeDasharray={c.avg_confidence >= 0.85 ? undefined : "2 3"}
                    />
                  )}

                  {/* Signature Tight Cast-Origin Ring */}
                  {showSignatureRings && c.is_signature_lineup && (
                    <circle
                      cx={cx}
                      cy={cy}
                      r={Math.max(5.5, spreadPx)}
                      fill="none"
                      stroke="#FFFFFF"
                      strokeOpacity={isSelected ? 0.95 : 0.45}
                      strokeWidth={isSelected ? 1.5 : 0.9}
                    />
                  )}

                  {/* Generous Invisible Hit Path */}
                  <path d={pathD} fill="none" stroke="transparent" strokeWidth="13" />

                  {/* Curved 3D Trajectory Arc */}
                  <path
                    d={pathD}
                    fill="none"
                    stroke={pal.stroke}
                    strokeWidth={isSelected ? 2.9 : c.is_signature_lineup ? 1.9 : 1.35}
                    strokeDasharray={isSelected ? "7 4" : c.physics_class === "BALLISTIC_THROW" ? "4 3" : undefined}
                    className={isSelected ? "arc-animated" : ""}
                    filter={isSelected ? "url(#glowCyan)" : undefined}
                  />

                  {/* Cast Origin Dot */}
                  <circle
                    cx={cx}
                    cy={cy}
                    r={isSelected ? 4.8 : 3.2}
                    fill="#05070B"
                    stroke={pal.stroke}
                    strokeWidth={isSelected ? 2 : 1.4}
                  />

                  {/* Projected Landing Impact Core */}
                  <circle
                    cx={lx}
                    cy={ly}
                    r={isSelected ? 6 : 4}
                    fill={pal.stroke}
                    stroke="#05070B"
                    strokeWidth="1.3"
                  />

                  {isSelected && (
                    <g className="pointer-events-none">
                      <rect
                        x={Math.max(16, Math.min(VIEW_SIZE - 186, lx - 85))}
                        y={Math.max(16, ly - 34)}
                        width="170"
                        height="22"
                        rx="6"
                        fill="rgba(5, 8, 14, 0.92)"
                        stroke={pal.stroke}
                        strokeWidth="0.9"
                      />
                      <text
                        x={Math.max(101, Math.min(VIEW_SIZE - 101, lx))}
                        y={Math.max(30, ly - 20)}
                        textAnchor="middle"
                        className="font-mono-num"
                        fill="#FFFFFF"
                        fontSize="10"
                        fontWeight="600"
                      >
                        {c.top_player} • {c.ability} ({c.throw_dist_m}m)
                      </text>
                    </g>
                  )}
                </g>
              );
            })}
          </g>
        )}
      </svg>

      {/* Bottom-Left Metric Scale Bar */}
      <div className="pointer-events-none absolute bottom-4 left-4 z-10 flex items-center gap-2.5 rounded-full border border-white/10 bg-[#080E18]/90 px-3 py-1.5 backdrop-blur-md">
        <div className="flex flex-col gap-0.5">
          <div className="h-[2px] bg-[#00AEEF]" style={{ width: `${scaleBarPx}px` }} />
          <div className="flex justify-between font-mono-num text-[9.5px] text-slate-400">
            <span>0m</span>
            <span>{scaleBarMeters}m</span>
          </div>
        </div>
        <span className="font-mono-num text-[10px] uppercase tracking-[0.12em] text-slate-400">
          GRID Blueprint
        </span>
      </div>

      {/* Bottom-Right Compact Role Legend */}
      <div className="pointer-events-none absolute bottom-4 right-4 z-10 hidden sm:flex items-center gap-3 rounded-full border border-white/10 bg-[#080E18]/90 px-3.5 py-1.5 backdrop-blur-md">
        {[
          { col: "#FF4D6D", lbl: "Molly / Op" },
          { col: "#00AEEF", lbl: "Smoke" },
          { col: "#F59E0B", lbl: "Flash" },
          { col: "#10B981", lbl: "Sentinel" },
          { col: "#38BDF8", lbl: "Recon" },
        ].map((item) => (
          <div key={item.lbl} className="flex items-center gap-1.5 text-[10.5px] text-slate-300">
            <span className="h-2 w-2 rounded-full" style={{ backgroundColor: item.col }} />
            <span>{item.lbl}</span>
          </div>
        ))}
      </div>
    </div>
  );
};
