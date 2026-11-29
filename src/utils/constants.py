"""Application-wide constants for ChargeMap."""

APP_NAME = "CHARGEMAP"
APP_SUBTITLE = "Intelligent EV Charging Infrastructure Planning & Optimization System"
APP_TAGLINE = "Find the Demand. Measure the Distance. Place Chargers Smarter."

# Pilot Study Area Metadata
PILOT_AREA_NAME = "Tumakuru Municipal Urban Area, Karnataka, India"
# Verified OSM Nominatim city node 571400151 coordinates
PILOT_CENTER_LAT = 13.3400771
PILOT_CENTER_LON = 77.1006208

# Coordinate Reference Systems
CRS_GEOGRAPHIC = "EPSG:4326"   # WGS84 for storage & web mapping
CRS_PROJECTED = "EPSG:32643"   # UTM Zone 43N for metre-based calculations (Tumakuru, India)

# Grid Options (metres)
DEFAULT_GRID_SIZE_M = 500
SUPPORTED_GRID_SIZES_M = (250, 500, 1000)

# Earth radius in metres for Haversine calculations
EARTH_RADIUS_M = 6_371_000.0

# Synthetic Simulation Defaults (Milestone 3)
DEFAULT_RANDOM_SEED = 42
DEFAULT_SYNTHETIC_STATION_COUNT = 12
DEFAULT_CANDIDATE_COUNT = 40
SYNTHETIC_DATA_ORIGIN = "SYNTHETIC"
GENERATOR_VERSION = "0.3.0"

ZONE_TYPES = (
    "Residential",
    "Commercial",
    "Institutional",
    "Industrial",
    "Transport corridor",
    "Mixed use",
)

DEFAULT_DEMAND_WEIGHTS = {
    "ev_demand_proxy": 0.40,
    "population_proxy": 0.30,
    "commercial_activity": 0.20,
    "road_accessibility": 0.10,
}

DEFAULT_DEMAND_THRESHOLDS = {
    "low_max": 35.0,
    "medium_max": 65.0,
}

STATION_SCENARIOS = ("uneven_coverage", "balanced_coverage")

# Theme Colour Palette
COLORS = {
    "primary_bg": "#FFFFFF",
    "secondary_bg": "#F8FAFC",
    "card_bg": "#FFFFFF",
    "primary_blue": "#2563EB",
    "dark_slate": "#1E293B",
    "secondary_slate": "#64748B",
    "teal": "#0F766E",
    "success": "#16A34A",
    "warning": "#D97706",
    "danger": "#DC2626",
    "border": "#E2E8F0",
}
