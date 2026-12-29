export interface PlantSite {
  label: string;
  x: number;
  y: number;
  plants: number;
}

export interface MapMeta {
  map_name: string;
  games_played: number;
  min_x: number;
  min_y: number;
  max_x: number;
  max_y: number;
  grid_res: number;
  walkable_cells: [number, number, number][];
  plant_sites: PlantSite[];
}

export interface TeamMapStat {
  map_name: string;
  games: number;
  wins: number;
  win_rate_pct: number;
  atk_round_wr_pct: number;
  def_round_wr_pct: number;
  total_rounds: number;
}

export interface UtilityCluster {
  map_name: string;
  side: "attacker" | "defender";
  ability: string;
  tactical_role: string;
  physics_class: string;
  top_player: string;
  top_agent: string;
  occurrences: number;
  unique_rounds: number;
  round_coverage_pct: number;
  win_rate_pct: number;
  baseline_win_rate_pct: number;
  win_rate_lift_pp: number;
  cast_x: number;
  cast_y: number;
  land_x: number;
  land_y: number;
  throw_dist_m: number;
  cast_spread_m: number;
  land_spread_m: number;
  avg_elapsed_s: number;
  phase: "PRE_ROUND_SETUP" | "EARLY_0_25s" | "MID_25_55s" | "LATE_55s+";
  avg_confidence: number;
  is_signature_lineup: boolean;
}

export interface SideOpSummary {
  total_rounds: number;
  op_rounds: number;
  op_buy_rate_pct: number;
  outlaw_rounds: number;
  outlaw_buy_rate_pct: number;
  marshal_rounds: number;
  op_round_win_rate_pct: number | null;
  fullbuy_noop_win_rate_pct: number | null;
  op_win_rate_lift_pp: number | null;
  op_trigger_team_loadout_p25: number | null;
  op_trigger_team_loadout_med: number | null;
  op_buyer_net_worth_p25: number | null;
  op_buyer_net_worth_med: number | null;
}

export interface SniperPlayer {
  player_id: string;
  player_name: string;
  primary_agent: string;
  rounds_played: number;
  op_rounds: number;
  op_buy_rate_pct: number;
  def_op_rounds: number;
  atk_op_rounds: number;
  outlaw_rounds: number;
  avg_op_net_worth: number | null;
  sniper_kills: number;
  op_kills: number;
  outlaw_kills: number;
  chamber_ult_kills: number;
  op_kills_per_op_round: number;
  op_kd: number;
  sniper_first_bloods: number;
  sniper_first_blood_share_pct: number;
  early_pick_share_pct: number;
  avg_engagement_dist_m: number | null;
  avg_kill_elapsed_s: number | null;
  post_pick_reposition_m: number | null;
  post_pick_dt_s: number | null;
  reposition_archetype: string;
}

export interface MapOpAffinity {
  map_name: string;
  rounds: number;
  op_rounds: number;
  op_buy_rate_pct: number;
  outlaw_rounds: number;
  outlaw_buy_rate_pct: number;
}

export interface SightlineLane {
  map_name: string;
  side: "attacker" | "defender";
  count: number;
  first_blood_count: number;
  top_player: string;
  top_weapon: string;
  hold_x: number;
  hold_y: number;
  target_x: number;
  target_y: number;
  avg_dist_m: number;
  avg_elapsed_s: number;
  timing_window: string;
}

export interface CounterPlaybookNote {
  priority: "HIGH" | "MEDIUM" | "LOW";
  tag: string;
  title: string;
  detail: string;
}

export interface OperatorProfile {
  team_id: string;
  team_name: string;
  total_rounds: number;
  total_op_rounds: number;
  overall_op_buy_rate_pct: number;
  overall_outlaw_buy_rate_pct: number;
  side_summary: Record<string, SideOpSummary>;
  sniper_players: SniperPlayer[];
  map_affinity: MapOpAffinity[];
  sightline_lanes: SightlineLane[];
  counter_playbook: CounterPlaybookNote[];
}

export interface TeamPayload {
  team_id: string;
  team_name: string;
  circuit: "VCT_AMERICAS" | "GAME_CHANGERS";
  games_played: number;
  map_stats: TeamMapStat[];
  signature_lineups_discovered: number;
  total_clusters_discovered: number;
  utility_clusters: UtilityCluster[];
  operator_profile: OperatorProfile;
}

export interface MatchupBriefAction {
  category: string;
  map: string;
  side: string;
  headline: string;
  evidence: string;
}

export interface MatchupBrief {
  our_team: string;
  opponent: string;
  recommended_ban: string | null;
  recommended_ban_wr: number | null;
  recommended_pick: string | null;
  recommended_pick_wr: number | null;
  signature_lineups_count: number;
  top_signature_lineups: UtilityCluster[];
  action_items: MatchupBriefAction[];
}

export interface PhysicsMetrics {
  n_samples: number;
  baseline_cast_origin_median_err_m: number;
  physics_median_err_m: number;
  physics_mean_err_m: number;
  physics_p75_err_m: number;
  error_reduction_pct: number;
  r2_spatial_vs_origin: number;
  throw_distance_pearson_r: number;
  median_aim_angle_err_deg: number;
  total_matched_hits?: number;
  fitted_v0_m_s?: number;
  fitted_g_m_s2?: number;
  fitted_vel_alpha?: number;
  fitted_pitch_bias_deg?: number;
}

export interface PhysicsCalibration {
  status: string;
  calibration_corpus: {
    high_rate_5hz_pairs: number;
    low_rate_1hz_pairs: number;
  };
  global_ballistic_params: {
    v0_m_s: number;
    g_m_s2: number;
    vel_alpha: number;
    pitch_bias_deg: number;
  };
  holdout_5hz_metrics: PhysicsMetrics;
  transfer_1hz_metrics: PhysicsMetrics;
  per_ability_models: Record<string, PhysicsMetrics>;
}

export interface VanguardAggregates {
  schema_version: string;
  license_notice: string;
  corpus_overview: {
    series_ingested: number;
    high_rate_5hz_series: number;
    games_valid: number;
    rounds_analyzed: number;
    ability_casts_3d: number;
    empirical_damage_impacts: number;
    total_kills: number;
    sniper_kills: number;
  };
  physics_calibration: PhysicsCalibration;
  maps: Record<string, MapMeta>;
  teams: TeamPayload[];
  matchup_briefs: MatchupBrief[];
}

export type ActiveView = "warroom" | "operator" | "physics" | "dossier";
