"""ChargeMap Real-World Data Acquisition, Normalization & Mode Adapter Package."""

from src.data_acquisition.bee_ev_yatra_importer import (
    import_manual_station_export,
    parse_bee_ev_pcs_pdf,
    parse_bee_state_nodal_agency_xlsx,
    parse_mhi_pib_2246042_html,
)
from src.data_acquisition.bescom_importer import (
    get_electricity_grid_feasibility_status,
    get_public_utilization_status,
)
from src.data_acquisition.data_gov_connector import (
    discover_karnataka_vehicle_resources,
    parse_karnataka_ogd_vehicle_csv,
)
from src.data_acquisition.data_mode_service import (
    build_real_vs_synthetic_comparison,
    get_mode_metadata,
    load_real_world_bundle,
    prepare_coverage_inputs_for_mode,
    render_mode_banner_st,
)
from src.data_acquisition.data_normalizer import (
    assemble_master_cell_table,
    build_modelled_potential_demand_proxy,
    compute_station_cell_summary,
)
from src.data_acquisition.download_manager import (
    DownloadResult,
    fetch_permitted_file,
    read_tabular_or_spatial_upload,
    read_xlsx_clean,
)
from src.data_acquisition.osm_ev_importer import (
    extract_road_accessibility_per_cell,
    fetch_or_load_osm_pois,
)
from src.data_acquisition.population_importer import (
    CENSUS_2011_TUMKUR_CMC,
    GriddedPopulationResult,
    compute_worldpop_zonal_population,
)
from src.data_acquisition.real_world_master import build_real_world_master_dataset
from src.data_acquisition.source_registry import (
    SOURCE_REGISTER_COLUMNS,
    build_source_register_df,
    save_source_register_csv,
)
from src.data_acquisition.vahan_importer import (
    normalize_vahan_export,
    write_vahan_import_template,
)

__all__ = [
    "CENSUS_2011_TUMKUR_CMC",
    "DownloadResult",
    "GriddedPopulationResult",
    "SOURCE_REGISTER_COLUMNS",
    "assemble_master_cell_table",
    "build_modelled_potential_demand_proxy",
    "build_real_vs_synthetic_comparison",
    "build_real_world_master_dataset",
    "build_source_register_df",
    "compute_station_cell_summary",
    "compute_worldpop_zonal_population",
    "discover_karnataka_vehicle_resources",
    "extract_road_accessibility_per_cell",
    "fetch_or_load_osm_pois",
    "fetch_permitted_file",
    "get_electricity_grid_feasibility_status",
    "get_mode_metadata",
    "get_public_utilization_status",
    "import_manual_station_export",
    "load_real_world_bundle",
    "normalize_vahan_export",
    "parse_bee_ev_pcs_pdf",
    "parse_bee_state_nodal_agency_xlsx",
    "parse_karnataka_ogd_vehicle_csv",
    "parse_mhi_pib_2246042_html",
    "prepare_coverage_inputs_for_mode",
    "read_tabular_or_spatial_upload",
    "read_xlsx_clean",
    "render_mode_banner_st",
    "save_source_register_csv",
    "write_vahan_import_template",
]
