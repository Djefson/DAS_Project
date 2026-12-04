
from pathlib import Path
import logging
import sys

import geopandas as gpd
from pyrosm import OSM


# ---------------------------------------------------------
# CONFIGURATION
# ---------------------------------------------------------

PROJECT_ROOT = Path(__file__).resolve().parents[2]

DATA_DIR = PROJECT_ROOT / "skills" / "osm-building-modeler" / "data"

PBF_FILE = DATA_DIR / "sweden-latest.osm.pbf"

OUTPUT_FILE = DATA_DIR / "boras-buildings.geojson"

# Fjällgatan 32, Borås
LATITUDE = 57.7215884
LONGITUDE = 12.9050223

# Approximately 500 metres around the target building.
# Order: min longitude, min latitude, max longitude, max latitude.
BBOX = [
    12.9005,
    57.7193,
    12.9095,
    57.7239,
]

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
)

logger = logging.getLogger("boras_osm_extractor")


def main():

    logger.info("=" * 65)
    logger.info("BORÅS OSM BUILDING FOOTPRINT EXTRACTOR")
    logger.info("=" * 65)

    # -----------------------------------------------------
    # 1. Validate input
    # -----------------------------------------------------

    if not PBF_FILE.exists():
        raise FileNotFoundError(
            f"OSM PBF file not found: {PBF_FILE}"
        )

    file_size_gb = PBF_FILE.stat().st_size / (1024 ** 3)

    logger.info("Input PBF: %s", PBF_FILE)
    logger.info("PBF size: %.2f GB", file_size_gb)
    logger.info("Target latitude: %s", LATITUDE)
    logger.info("Target longitude: %s", LONGITUDE)

    # -----------------------------------------------------
    # 2. Initialize local OSM reader
    # -----------------------------------------------------

    logger.info("Initializing Pyrosm...")

    osm = OSM(
        str(PBF_FILE),
        bounding_box=BBOX,
        engine="out_of_core",
        workers=2,
    )

    # -----------------------------------------------------
    # 3. Extract building footprints
    # -----------------------------------------------------

    logger.info(
        "Extracting buildings within the Borås bounding box..."
    )

    buildings = osm.get_buildings(
        keep_nodes=False
    )

    if buildings is None or buildings.empty:
        raise RuntimeError(
            "No building footprints found in the selected area."
        )

    logger.info(
        "Features returned by Pyrosm: %s",
        len(buildings),
    )

    # -----------------------------------------------------
    # 4. Keep polygon geometries only
    # -----------------------------------------------------

    buildings = buildings[
        buildings.geometry.notna()
    ].copy()

    buildings = buildings[
        buildings.geometry.geom_type.isin(
            ["Polygon", "MultiPolygon"]
        )
    ].copy()

    if buildings.empty:
        raise RuntimeError(
            "No polygon building footprints were found."
        )

    # -----------------------------------------------------
    # 5. Validate coordinate reference system
    # -----------------------------------------------------

    if buildings.crs is None:
        raise RuntimeError(
            "Building data has no CRS. Cannot safely export."
        )

    logger.info("Source CRS: %s", buildings.crs)

    # -----------------------------------------------------
    # 6. Calculate footprint areas in square metres
    # -----------------------------------------------------

    metric_buildings = buildings.to_crs(
        "EPSG:3006"
    )

    buildings["footprint_area_m2"] = (
        metric_buildings.geometry.area.values
    )

    # -----------------------------------------------------
    # 7. Export local GeoJSON
    # -----------------------------------------------------

    OUTPUT_FILE.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    buildings.to_file(
        OUTPUT_FILE,
        driver="GeoJSON",
        index=False,
    )

    logger.info("GeoJSON successfully exported.")
    logger.info("Output: %s", OUTPUT_FILE)

    # -----------------------------------------------------
    # 8. Summary
    # -----------------------------------------------------

    logger.info("=" * 65)
    logger.info("EXTRACTION SUMMARY")
    logger.info("=" * 65)

    logger.info(
        "Total polygon buildings: %s",
        len(buildings),
    )

    logger.info(
        "Building columns: %s",
        list(buildings.columns),
    )

    logger.info(
        "Geometry types:\n%s",
        buildings.geometry.geom_type.value_counts(),
    )

    logger.info(
        "Largest buildings:\n%s",
        buildings.nlargest(
            10,
            "footprint_area_m2"
        )[
            [
                "id",
                "building",
                "footprint_area_m2",
            ]
        ].to_string(index=False),
    )

    logger.info("Extraction completed successfully.")


if __name__ == "__main__":

    try:
        main()

    except Exception:

        logger.exception(
            "Building footprint extraction failed."
        )

        sys.exit(1)
