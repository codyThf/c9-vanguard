"""Configuration, paths, and VALORANT ability physics/tactical taxonomy."""
from __future__ import annotations

import os
import pathlib
from dataclasses import dataclass

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent


def resolve_grid_data_dir() -> pathlib.Path:
    """Resolve the external GRID starter repository path (NEVER inside this git repo)."""
    env_dir = os.environ.get("STL_DATA_DIR")
    if env_dir:
        return pathlib.Path(env_dir).expanduser().resolve()
    candidates = [
        REPO_ROOT.parent / "grid-data",
        REPO_ROOT.parent / "stl-hackathon-2026-grid-starter",
    ]
    for c in candidates:
        if c.exists():
            return c.resolve()
    return candidates[0].resolve()


def resolve_db_path() -> pathlib.Path:
    """Resolve the ignored local DuckDB cache file path."""
    env_db = os.environ.get("VANGUARD_DB_PATH")
    if env_db:
        return pathlib.Path(env_db).expanduser().resolve()
    cache_dir = REPO_ROOT / ".local_cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    return cache_dir / "vanguard.duckdb"


# Standard gun weapon IDs (excluded when scanning for ability damage sources)
GUN_WEAPONS = frozenset({
    "classic", "shorty", "frenzy", "ghost", "sheriff", "bandit",
    "stinger", "spectre", "bucky", "judge",
    "bulldog", "guardian", "phantom", "vandal",
    "marshal", "outlaw", "operator",
    "ares", "odin", "melee", "knife",
})

SNIPER_WEAPONS = frozenset({"operator", "outlaw", "marshal", "tour-de-force"})


@dataclass(frozen=True)
class AbilitySpec:
    physics_class: str  # BALLISTIC_THROW | RAY_LINEAR | PLACED_SENTINEL | MOBILITY_SELF
    tactical_role: str  # MOLLY_DENIAL | SMOKE_VISION | FLASH_INITIATE | RECON_INFO | SENTINEL_TRAP | WALL_CONTROL | MOBILITY_SELF | ULTIMATE_IMPACT
    default_range_m: float  # Fallback/nominal projection distance in meters
    speed_cm_s: float = 2100.0  # Nominal ballistic launch speed (cm/s)
    gravity_cm_s2: float = 1150.0  # Nominal effective gravity (cm/s^2)
    roll_factor: float = 0.14  # Extra bounce/slide horizontal fraction


# Comprehensive VALORANT ability catalog (covering 2025–2026 VCT & GC agent pool)
ABILITY_SPECS: dict[str, AbilitySpec] = {
    # --- BALLISTIC THROWS (Mollies, grenades, recon/shock darts, thrown orbs/cages) ---
    "snake-bite": AbilitySpec("BALLISTIC_THROW", "MOLLY_DENIAL", 26.0, 2350.0, 1080.0, 0.16),
    "paint-shells": AbilitySpec("BALLISTIC_THROW", "MOLLY_DENIAL", 22.0, 2050.0, 1180.0, 0.22),
    "hot-hands": AbilitySpec("BALLISTIC_THROW", "MOLLY_DENIAL", 19.0, 1950.0, 1280.0, 0.12),
    "incendiary": AbilitySpec("BALLISTIC_THROW", "MOLLY_DENIAL", 27.0, 2400.0, 1050.0, 0.18),
    "nanoswarm": AbilitySpec("BALLISTIC_THROW", "MOLLY_DENIAL", 21.0, 2000.0, 1200.0, 0.10),
    "frag-ment": AbilitySpec("BALLISTIC_THROW", "MOLLY_DENIAL", 22.0, 2100.0, 1180.0, 0.15),
    "fragment": AbilitySpec("BALLISTIC_THROW", "MOLLY_DENIAL", 22.0, 2100.0, 1180.0, 0.15),
    "mosh-pit": AbilitySpec("BALLISTIC_THROW", "MOLLY_DENIAL", 21.0, 2050.0, 1200.0, 0.12),
    "razorvine": AbilitySpec("BALLISTIC_THROW", "MOLLY_DENIAL", 21.0, 2050.0, 1200.0, 0.08),
    "seize": AbilitySpec("BALLISTIC_THROW", "MOLLY_DENIAL", 22.0, 2150.0, 1180.0, 0.10),
    "gravnet": AbilitySpec("BALLISTIC_THROW", "MOLLY_DENIAL", 21.0, 2100.0, 1180.0, 0.10),
    "meddle": AbilitySpec("BALLISTIC_THROW", "MOLLY_DENIAL", 20.0, 2050.0, 1200.0, 0.10),
    "haunt": AbilitySpec("BALLISTIC_THROW", "RECON_INFO", 24.0, 2250.0, 1150.0, 0.08),
    "recon-bolt": AbilitySpec("BALLISTIC_THROW", "RECON_INFO", 32.0, 2750.0, 950.0, 0.05),
    "shock-bolt": AbilitySpec("BALLISTIC_THROW", "MOLLY_DENIAL", 28.0, 2600.0, 980.0, 0.08),
    "zero-point": AbilitySpec("BALLISTIC_THROW", "RECON_INFO", 28.0, 2550.0, 1020.0, 0.04),
    "poison-cloud": AbilitySpec("BALLISTIC_THROW", "SMOKE_VISION", 16.0, 1750.0, 1250.0, 0.10),
    "cyber-cage": AbilitySpec("BALLISTIC_THROW", "SMOKE_VISION", 16.0, 1800.0, 1250.0, 0.12),
    "slow-orb": AbilitySpec("BALLISTIC_THROW", "MOLLY_DENIAL", 23.0, 2200.0, 1150.0, 0.12),
    "cove": AbilitySpec("BALLISTIC_THROW", "SMOKE_VISION", 22.0, 2100.0, 1180.0, 0.10),
    "flash-drive": AbilitySpec("BALLISTIC_THROW", "FLASH_INITIATE", 19.0, 2150.0, 1150.0, 0.15),
    "flashpoint": AbilitySpec("BALLISTIC_THROW", "FLASH_INITIATE", 18.0, 2100.0, 1100.0, 0.05),
    "blindside": AbilitySpec("BALLISTIC_THROW", "FLASH_INITIATE", 18.0, 2150.0, 1100.0, 0.20),
    "curveball": AbilitySpec("BALLISTIC_THROW", "FLASH_INITIATE", 12.0, 1700.0, 1100.0, 0.05),
    "dizzy": AbilitySpec("BALLISTIC_THROW", "FLASH_INITIATE", 20.0, 2100.0, 1100.0, 0.05),
    "cloudburst": AbilitySpec("BALLISTIC_THROW", "SMOKE_VISION", 17.0, 1950.0, 1100.0, 0.05),
    "relay-bolt": AbilitySpec("BALLISTIC_THROW", "FLASH_INITIATE", 22.0, 2350.0, 1000.0, 0.18),
    "saturate": AbilitySpec("BALLISTIC_THROW", "FLASH_INITIATE", 20.0, 2100.0, 1150.0, 0.10),
    "special-delivery": AbilitySpec("BALLISTIC_THROW", "FLASH_INITIATE", 20.0, 2100.0, 1150.0, 0.15),

    # --- RAY / LINEAR / TARGETED (Smokes, walls, flashes, drones, beams, strikes) ---
    "toxic-screen": AbilitySpec("RAY_LINEAR", "WALL_CONTROL", 28.0),
    "high-tide": AbilitySpec("RAY_LINEAR", "WALL_CONTROL", 26.0),
    "cascade": AbilitySpec("RAY_LINEAR", "SMOKE_VISION", 22.0),
    "blaze": AbilitySpec("RAY_LINEAR", "WALL_CONTROL", 16.0),
    "fast-lane": AbilitySpec("RAY_LINEAR", "WALL_CONTROL", 20.0),
    "dark-cover": AbilitySpec("RAY_LINEAR", "SMOKE_VISION", 26.0),
    "sky-smoke": AbilitySpec("RAY_LINEAR", "SMOKE_VISION", 26.0),
    "nebula": AbilitySpec("RAY_LINEAR", "SMOKE_VISION", 25.0),
    "ruse": AbilitySpec("RAY_LINEAR", "SMOKE_VISION", 25.0),
    "paranoia": AbilitySpec("RAY_LINEAR", "FLASH_INITIATE", 22.0),
    "fault-line": AbilitySpec("RAY_LINEAR", "FLASH_INITIATE", 24.0),
    "aftershock": AbilitySpec("RAY_LINEAR", "MOLLY_DENIAL", 14.0),
    "rolling-thunder": AbilitySpec("RAY_LINEAR", "ULTIMATE_IMPACT", 28.0),
    "guided-light": AbilitySpec("RAY_LINEAR", "FLASH_INITIATE", 22.0),
    "leer": AbilitySpec("RAY_LINEAR", "FLASH_INITIATE", 16.0),
    "prowler": AbilitySpec("RAY_LINEAR", "RECON_INFO", 20.0),
    "boom-bot": AbilitySpec("RAY_LINEAR", "RECON_INFO", 19.0),
    "wingman": AbilitySpec("RAY_LINEAR", "RECON_INFO", 18.0),
    "owl-drone": AbilitySpec("RAY_LINEAR", "RECON_INFO", 22.0),
    "trailblazer": AbilitySpec("RAY_LINEAR", "RECON_INFO", 20.0),
    "stealth-drone": AbilitySpec("RAY_LINEAR", "RECON_INFO", 22.0),
    "guided-salvo": AbilitySpec("RAY_LINEAR", "MOLLY_DENIAL", 26.0),
    "armageddon": AbilitySpec("RAY_LINEAR", "ULTIMATE_IMPACT", 28.0),
    "orbital-strike": AbilitySpec("RAY_LINEAR", "ULTIMATE_IMPACT", 26.0),
    "hunters-fury": AbilitySpec("RAY_LINEAR", "ULTIMATE_IMPACT", 34.0),
    "showstopper": AbilitySpec("RAY_LINEAR", "ULTIMATE_IMPACT", 20.0),
    "nightfall": AbilitySpec("RAY_LINEAR", "ULTIMATE_IMPACT", 26.0),
    "lockdown": AbilitySpec("PLACED_SENTINEL", "ULTIMATE_IMPACT", 2.5),
    "vipers-pit": AbilitySpec("PLACED_SENTINEL", "ULTIMATE_IMPACT", 3.5),
    "steel-garden": AbilitySpec("PLACED_SENTINEL", "ULTIMATE_IMPACT", 2.0),
    "annihilation": AbilitySpec("RAY_LINEAR", "ULTIMATE_IMPACT", 22.0),
    "cosmic-divide": AbilitySpec("RAY_LINEAR", "ULTIMATE_IMPACT", 26.0),
    "undercut": AbilitySpec("RAY_LINEAR", "FLASH_INITIATE", 22.0),
    "contingency": AbilitySpec("RAY_LINEAR", "WALL_CONTROL", 18.0),

    # --- PLACED SENTINEL / TRAP / WALLS ---
    "trapwire": AbilitySpec("PLACED_SENTINEL", "SENTINEL_TRAP", 3.5),
    "spycam": AbilitySpec("PLACED_SENTINEL", "RECON_INFO", 5.0),
    "turret": AbilitySpec("PLACED_SENTINEL", "SENTINEL_TRAP", 3.5),
    "alarmbot": AbilitySpec("PLACED_SENTINEL", "SENTINEL_TRAP", 4.0),
    "trademark": AbilitySpec("PLACED_SENTINEL", "SENTINEL_TRAP", 3.5),
    "rendezvous": AbilitySpec("PLACED_SENTINEL", "MOBILITY_SELF", 2.5),
    "shear": AbilitySpec("PLACED_SENTINEL", "SENTINEL_TRAP", 6.0),
    "arc-rose": AbilitySpec("PLACED_SENTINEL", "FLASH_INITIATE", 7.0),
    "sonic-sensor": AbilitySpec("PLACED_SENTINEL", "SENTINEL_TRAP", 4.5),
    "barrier-mesh": AbilitySpec("BALLISTIC_THROW", "WALL_CONTROL", 16.0, 1800.0, 1200.0, 0.06),
    "barrier-orb": AbilitySpec("PLACED_SENTINEL", "WALL_CONTROL", 5.5),
    "nova-pulse": AbilitySpec("RAY_LINEAR", "FLASH_INITIATE", 24.0),
    "gravity-well": AbilitySpec("RAY_LINEAR", "MOLLY_DENIAL", 24.0),
    "stim-beacon": AbilitySpec("BALLISTIC_THROW", "MOBILITY_SELF", 7.0, 1200.0, 1300.0, 0.05),

    # --- MOBILITY / SELF / WEAPON ULTS ---
    "tailwind": AbilitySpec("MOBILITY_SELF", "MOBILITY_SELF", 7.0),
    "updraft": AbilitySpec("MOBILITY_SELF", "MOBILITY_SELF", 3.0),
    "blast-pack": AbilitySpec("BALLISTIC_THROW", "MOBILITY_SELF", 8.0, 1400.0, 1250.0, 0.05),
    "shrouded-step": AbilitySpec("RAY_LINEAR", "MOBILITY_SELF", 12.0),
    "gatecrash": AbilitySpec("RAY_LINEAR", "MOBILITY_SELF", 22.0),
    "fakeout": AbilitySpec("RAY_LINEAR", "RECON_INFO", 18.0),
    "dimensional-drift": AbilitySpec("MOBILITY_SELF", "ULTIMATE_IMPACT", 2.0),
    "from-the-shadows": AbilitySpec("MOBILITY_SELF", "ULTIMATE_IMPACT", 2.0),
    "high-gear": AbilitySpec("MOBILITY_SELF", "MOBILITY_SELF", 4.0),
    "overdrive": AbilitySpec("MOBILITY_SELF", "ULTIMATE_IMPACT", 2.0),
    "tour-de-force": AbilitySpec("MOBILITY_SELF", "ULTIMATE_IMPACT", 0.5),
    "headhunter": AbilitySpec("MOBILITY_SELF", "MOBILITY_SELF", 0.5),
    "blade-storm": AbilitySpec("MOBILITY_SELF", "ULTIMATE_IMPACT", 0.5),
    "dismiss": AbilitySpec("MOBILITY_SELF", "MOBILITY_SELF", 3.0),
    "devour": AbilitySpec("MOBILITY_SELF", "MOBILITY_SELF", 1.0),
    "pick-me-up": AbilitySpec("MOBILITY_SELF", "MOBILITY_SELF", 1.0),
    "not-dead-yet": AbilitySpec("MOBILITY_SELF", "ULTIMATE_IMPACT", 1.0),
    "lightspeed": AbilitySpec("MOBILITY_SELF", "MOBILITY_SELF", 8.0),
    "refract": AbilitySpec("MOBILITY_SELF", "MOBILITY_SELF", 2.0),
    "convergent-paths": AbilitySpec("RAY_LINEAR", "ULTIMATE_IMPACT", 22.0),
    "run-it-back": AbilitySpec("MOBILITY_SELF", "ULTIMATE_IMPACT", 1.0),
    "null-cmd": AbilitySpec("MOBILITY_SELF", "ULTIMATE_IMPACT", 1.0),
    "empress": AbilitySpec("MOBILITY_SELF", "ULTIMATE_IMPACT", 1.0),
    "seekers": AbilitySpec("RAY_LINEAR", "ULTIMATE_IMPACT", 24.0),
    "neural-theft": AbilitySpec("MOBILITY_SELF", "RECON_INFO", 2.0),
    "thrash": AbilitySpec("RAY_LINEAR", "ULTIMATE_IMPACT", 22.0),
    "resurrection": AbilitySpec("PLACED_SENTINEL", "ULTIMATE_IMPACT", 3.0),
    "healing-orb": AbilitySpec("PLACED_SENTINEL", "MOBILITY_SELF", 4.0),
    "regrowth": AbilitySpec("MOBILITY_SELF", "MOBILITY_SELF", 2.0),
}


def get_ability_spec(ability_id: str | None, slot: str | None = None) -> AbilitySpec:
    """Return the AbilitySpec for a GRID ability ID, with sensible slot fallback."""
    if ability_id:
        key = ability_id.strip().lower()
        if key in ABILITY_SPECS:
            return ABILITY_SPECS[key]
    if slot == "ULTIMATE":
        return AbilitySpec("RAY_LINEAR", "ULTIMATE_IMPACT", 20.0)
    if slot == "GRENADE":
        return AbilitySpec("BALLISTIC_THROW", "MOLLY_DENIAL", 20.0)
    return AbilitySpec("RAY_LINEAR", "RECON_INFO", 16.0)
