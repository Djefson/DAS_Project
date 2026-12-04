
"""
Generate a basic multi-zone EnergyPlus IDF from an OpenStreetMap building.

Target:
    Fjällgatan 32, Borås, Sweden

Environment:
    EnergyPlus 26.1
    OSMnx 2.x
    GeoPandas
    Shapely
    PyProj

IMPORTANT:
    OSM normally provides geometry and selected descriptive tags.
    It does not reliably provide actual wall construction, insulation,
    window U-values, occupancy, ventilation, or heating-system details.

    Those properties must be established from building records,
    drawings, site information, or documented assumptions before
    the model is suitable for physical calibration.
"""

from __future__ import annotations

import json
import logging
import math
import os
import re
import sys
import time
from pathlib import Path
from typing import Any

import geopandas as gpd
import osmnx as ox
from pyproj import Transformer
from shapely.geometry import Polygon, MultiPolygon
from shapely.geometry.base import BaseGeometry
from shapely.ops import transform as shapely_transform

# ---------------------------------------------------------
# OSMnx Overpass API configuration
# ---------------------------------------------------------

ox.settings.overpass_url = (
    "https://overpass.private.coffee/api"
)

ox.settings.http_user_agent = (
    "DAS-Project/1.0 "
    "(+https://josephnishimwe.netlify.app/)"
)

ox.settings.http_referer = (
    "https://josephnishimwe.netlify.app/"
)

ox.settings.requests_timeout = 180
ox.settings.overpass_rate_limit = True
ox.settings.use_cache = True

# ============================================================
# 1. PROJECT CONFIGURATION
# ============================================================

PROJECT_ROOT = Path(__file__).resolve().parents[2]

OUTPUT_DIR = (
    PROJECT_ROOT
    / "skills"
    / "osm-building-modeler"
    / "output"
)

IDF_OUTPUT = OUTPUT_DIR / "Swedish_Apartment_Building.idf"
METADATA_OUTPUT = OUTPUT_DIR / "building_metadata.json"

BUILDING_ADDRESS = "Fjällgatan 32, Borås, Sweden"

ENERGYPLUS_VERSION = "26.1"

ENERGYPLUS_LOCATION = Path(
    "/Applications/EnergyPlus-26-1-0"
)

WEATHER_FILE = (
    PROJECT_ROOT
    / "skills"
    / "eppd-modeler"
    / "export"
    / "SWE_VG_Dalsjofors.025361_TMYx.2011-2025.epw"
)

# OSM search radius around the geocoded address.
SEARCH_RADIUS_METRES = 250

# Optional live OSMnx lookup around the address. The project normally uses
# its locally extracted Sweden/Borås OSM data because Overpass availability
# has been unreliable. Set DAS_USE_LIVE_OSM_QUERY=1 to try a 30 m live query
# first; the verified local OSM extract remains the fallback.
NEARBY_OSM_RADIUS_METRES = 30
USE_LIVE_OSM_QUERY = os.getenv("DAS_USE_LIVE_OSM_QUERY", "0").strip() == "1"
TARGET_OSM_BUILDING_ID = "87805362"

# Used only when OSM does not provide a usable height or floor count.
DEFAULT_FLOOR_HEIGHT = 3.0
DEFAULT_BUILDING_HEIGHT = 9.0

# Keep this as a conservative fallback.
# Do not interpret this estimate as verified building information.
MAX_ESTIMATED_FLOORS = 30

# EnergyPlus site information for Borås.
TIME_ZONE = 1.0
ELEVATION_METRES = 150.0

# Geometry settings.
GEOMETRY_TOLERANCE = 0.001

# ------------------------------------------------------------
# Explicitly provisional building-system assumptions.
# Replace these with measured/as-built information when available.
# ------------------------------------------------------------
HEATING_SUPPLY_TEMPERATURE_C = 70.0
HEATING_RETURN_TEMPERATURE_TARGET_C = 40.0  # reporting target, not forced hourly
HEATING_SETPOINT_C = 21.0
HEATING_SETBACK_C = 18.0
WINDOW_TO_WALL_RATIO = 0.20
WINDOW_SILL_HEIGHT_M = 0.90
WINDOW_HEAD_HEIGHT_M = 2.10
WINDOW_EDGE_MARGIN_FRACTION = 0.12
INFILTRATION_ACH = 0.30
OUTDOOR_AIR_LPS_PER_PERSON = 7.0
OUTDOOR_AIR_LPS_PER_M2 = 0.30
LIGHTING_POWER_DENSITY_W_M2 = 5.0
EQUIPMENT_POWER_DENSITY_W_M2 = 4.0
OCCUPANCY_PERSONS_PER_M2 = 0.03
RADIATOR_UA_W_K = 250.0
RADIATOR_MAX_WATER_FLOW_M3_S = 0.00012

# Logging.
LOG_LEVEL = logging.INFO


# ============================================================
# 2. LOGGING
# ============================================================

logging.basicConfig(
    level=LOG_LEVEL,
    format="%(asctime)s | %(levelname)s | %(message)s",
    datefmt="%H:%M:%S",
)

logger = logging.getLogger("osm_energyplus_generator")


# ============================================================
# 3. GENERAL UTILITIES
# ============================================================

def ensure_directories() -> None:
    """Create output directories."""

    OUTPUT_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )


def safe_float(
    value: Any,
    default: float | None = None,
) -> float | None:
    """Convert an OSM tag to float safely."""

    if value is None:
        return default

    try:
        text = str(value).strip().lower()

        text = (
            text
            .replace("metres", "")
            .replace("meters", "")
            .replace("metre", "")
            .replace("meter", "")
            .replace("m", "")
            .strip()
        )

        result = float(text)

        if not math.isfinite(result):
            return default

        return result

    except (TypeError, ValueError):
        return default


def safe_int(
    value: Any,
    default: int | None = None,
) -> int | None:
    """Convert an OSM tag to integer safely."""

    if value is None:
        return default

    try:
        return int(float(str(value).strip()))

    except (TypeError, ValueError):
        return default


def clean_name(value: str) -> str:
    """Create a simple IDF-compatible object name."""

    result = "".join(
        character if character.isalnum() else "_"
        for character in str(value)
    )

    while "__" in result:
        result = result.replace("__", "_")

    return result.strip("_") or "Unnamed"


def idf_value(value: Any) -> str:
    """Format a value for IDF output."""

    if value is None:
        return ""

    if isinstance(value, bool):
        return "Yes" if value else "No"

    if isinstance(value, float):
        return f"{value:.6f}".rstrip("0").rstrip(".")

    return str(value)


def idf_object(
    *fields: Any,
) -> str:
    """
    Format an IDF object.

    Every supplied field is retained, including empty strings.
    This is important for EnergyPlus fields that must remain blank
    to preserve the positions of subsequent fields.
    """

    lines = []

    for index, field in enumerate(fields):

        separator = (
            ";"
            if index == len(fields) - 1
            else ","
        )

        lines.append(
            f"  {idf_value(field)}{separator}"
        )

    return "\n".join(lines)


def add_object(
    objects: list[str],
    object_type: str,
    *fields: Any,
) -> None:
    """Append one complete IDF object."""

    objects.append(
        f"\n{object_type},\n"
        f"{idf_object(*fields)}\n"
    )


# ============================================================
# 4. GEOCODING
# ============================================================


def geocode_building(
    address: str,
) -> tuple[float, float]:
    """
    Geocode a street address using OSMnx.

    ox.geocode() returns a latitude/longitude point.
    Unlike geocode_to_gdf(), it does not require a polygon.
    """

    logger.info("Geocoding address: %s", address)

    queries = [
        address,
        "Fjällgatan 32, Borås, Västra Götaland, Sweden",
        "Fjallgatan 32, Boras, Sweden",
    ]

    last_error = None

    for query in queries:

        try:
            logger.info("Trying geocoding query: %s", query)

            latitude, longitude = ox.geocode(query)

            if latitude is None or longitude is None:
                raise ValueError(
                    "Geocoder returned empty coordinates."
                )

            latitude = float(latitude)
            longitude = float(longitude)

            if not (
                -90 <= latitude <= 90
                and -180 <= longitude <= 180
            ):
                raise ValueError(
                    "Geocoder returned invalid coordinates."
                )

            logger.info(
                "Address successfully geocoded."
            )

            logger.info(
                "Latitude: %.7f",
                latitude,
            )

            logger.info(
                "Longitude: %.7f",
                longitude,
            )

            return latitude, longitude

        except Exception as error:

            last_error = error

            logger.warning(
                "Geocoding failed for '%s': %s",
                query,
                error,
            )

            time.sleep(2)

    raise RuntimeError(
        f"Could not geocode address: {address}"
    ) from last_error

# ============================================================
# 5. OSM BUILDING EXTRACTION
# ============================================================

def fetch_nearby_osm_buildings(
    latitude: float,
    longitude: float,
    radius_m: float = NEARBY_OSM_RADIUS_METRES,
) -> gpd.GeoDataFrame:
    """Fetch building footprints near an address using OSMnx 2.x.

    This is an optional live lookup. It is deliberately not the default,
    because Overpass endpoints have previously timed out/rate-limited this
    project. The local OSM extract is the reproducible fallback.
    """
    logger.info(
        "Trying live OSMnx building query within %.1f m...",
        radius_m,
    )

    nearby = ox.features_from_point(
        (latitude, longitude),
        tags={"building": True},
        dist=radius_m,
    )

    if nearby.empty:
        raise RuntimeError("OSMnx returned no nearby building features.")

    # OSMnx commonly returns element/osmid as a MultiIndex.
    nearby = nearby.reset_index()

    if "id" not in nearby.columns:
        if "osmid" in nearby.columns:
            nearby = nearby.rename(columns={"osmid": "id"})
        else:
            raise RuntimeError(
                "OSMnx result does not contain an OSM element ID."
            )

    nearby = gpd.GeoDataFrame(
        nearby,
        geometry="geometry",
        crs=nearby.crs,
    )

    nearby = nearby[
        nearby.geometry.notna()
        & nearby.geometry.geom_type.isin(["Polygon", "MultiPolygon"])
    ].copy()

    if nearby.empty:
        raise RuntimeError("OSMnx query returned no polygon building geometries.")

    logger.info("Live OSMnx query returned %s building polygons.", len(nearby))
    return nearby


def download_buildings(
    latitude: float,
    longitude: float,
) -> gpd.GeoDataFrame:
    """
    Load the verified Fjällgatan 32 building footprint from
    the locally extracted OSM GeoJSON.

    This avoids depending on the Overpass API.
    """

    from pathlib import Path

    target_osm_id = TARGET_OSM_BUILDING_ID

    data_file = (
        Path(__file__).resolve().parent
        / "data"
        / "boras-buildings.geojson"
    )

    logger.info(
        "Loading local OSM building footprints..."
    )

    logger.info(
        "Target address coordinates: %.7f, %.7f",
        latitude,
        longitude,
    )

    logger.info(
        "Target OSM building ID: %s",
        target_osm_id,
    )

    logger.info(
        "Local GeoJSON: %s",
        data_file,
    )

    # Optional live lookup. Keep the exact, already-verified OSM building ID
    # as the identity criterion; do not simply select the first returned row.
    if USE_LIVE_OSM_QUERY:
        try:
            live_buildings = fetch_nearby_osm_buildings(
                latitude,
                longitude,
                NEARBY_OSM_RADIUS_METRES,
            )
            live_ids = (
                live_buildings["id"].astype(str)
                .str.replace(r"\.0$", "", regex=True)
            )
            live_target = live_buildings[
                live_ids == target_osm_id
            ].copy()
            if len(live_target) == 1:
                logger.info("Using live OSMnx result for verified OSM ID %s.", target_osm_id)
                return live_target
            logger.warning(
                "Live 30 m query did not return target OSM ID %s; "
                "falling back to local OSM extract.",
                target_osm_id,
            )
        except Exception as error:
            logger.warning(
                "Live OSMnx query failed (%s); falling back to local OSM extract.",
                error,
            )

    if not data_file.exists():
        raise FileNotFoundError(
            "Local OSM building GeoJSON was not found:\n"
            f"{data_file}\n"
            "Run extract_boras_buildings.py first."
        )

    buildings = gpd.read_file(data_file)

    if buildings.empty:
        raise RuntimeError(
            "The local OSM GeoJSON contains no buildings."
        )

    if "id" not in buildings.columns:
        raise RuntimeError(
            "The local GeoJSON has no OSM 'id' column."
        )

    if buildings.crs is None:
        raise RuntimeError(
            "The local building data has no CRS."
        )

    # Normalize OSM IDs to strings for reliable matching.
    osm_ids = (
        buildings["id"]
        .astype(str)
        .str.replace(r"\.0$", "", regex=True)
    )

    target = buildings[
        osm_ids == target_osm_id
    ].copy()

    if len(target) != 1:
        raise RuntimeError(
            "Expected exactly one target building "
            f"with OSM ID {target_osm_id}, "
            f"but found {len(target)}."
        )

    target = target[
        target.geometry.notna()
    ].copy()

    target = target[
        target.geometry.geom_type.isin(
            ["Polygon", "MultiPolygon"]
        )
    ].copy()

    if target.empty:
        raise RuntimeError(
            "The target OSM building has no polygon geometry."
        )

    # Calculate area in square metres for logging.
    target_metric = target.to_crs("EPSG:3006")

    footprint_area = (
        target_metric.geometry.iloc[0].area
    )

    building_type = (
        target["building"].iloc[0]
        if "building" in target.columns
        else "unknown"
    )

    building_height = (
        target["height"].iloc[0]
        if "height" in target.columns
        else None
    )

    logger.info(
        "Verified target building loaded successfully."
    )

    logger.info(
        "OSM ID: %s",
        target_osm_id,
    )

    logger.info(
        "Building type: %s",
        building_type,
    )

    logger.info(
        "Footprint area: %.2f m²",
        footprint_area,
    )

    logger.info(
        "OSM height: %s",
        building_height,
    )

    logger.info(
        "Geometry type: %s",
        target.geometry.geom_type.iloc[0],
    )

    logger.info(
        "Returning %s target building footprint.",
        len(target),
    )

    return target

# ============================================================
# 6. BUILDING IDENTIFICATION
# ============================================================

def select_target_building(
    buildings: gpd.GeoDataFrame,
    latitude: float,
    longitude: float,
) -> tuple[gpd.GeoDataFrame, int]:
    """
    Select the building closest to the requested address.

    Selection is based on distance from the geocoded address
    to the footprint geometry.

    The selected feature should be checked against the actual
    property/building before using it for calibration.
    """

    logger.info("Identifying the target building...")

    if buildings.crs is None:
        buildings = buildings.set_crs(
            epsg=4326,
            allow_override=True,
        )

    # Determine a local UTM zone from the target longitude.
    epsg_code = (
        32600 + int((longitude + 180) / 6) + 1
        if latitude >= 0
        else 32700 + int((longitude + 180) / 6) + 1
    )

    # Correct GeoPandas CRS usage:
    projected = buildings.to_crs(
        epsg=epsg_code
    )

    transformer = Transformer.from_crs(
        "EPSG:4326",
        f"EPSG:{epsg_code}",
        always_xy=True,
    )

    x, y = transformer.transform(
        longitude,
        latitude,
    )

    from shapely.geometry import Point

    address_point = Point(x, y)

    projected = projected.copy()

    projected["_distance"] = (
        projected.geometry.distance(address_point)
    )

    projected["_area"] = (
        projected.geometry.area
    )

    # Prefer a footprint containing the address point.
    containing = projected[
        projected.geometry.apply(
            lambda geometry: geometry.covers(address_point)
        )
    ]

    if not containing.empty:

        candidates = containing

    else:

        candidates = projected.nsmallest(
            min(5, len(projected)),
            "_distance",
        )

    # Prefer the nearest reasonable building footprint.
    selected_index = candidates["_distance"].idxmin()

    selected = projected.loc[
        [selected_index]
    ].copy()

    distance = float(
        selected["_distance"].iloc[0]
    )

    logger.info(
        "Selected OSM feature: %s",
        selected_index,
    )

    logger.info(
        "Distance from address point: %.2f m",
        distance,
    )

    if distance > NEARBY_OSM_RADIUS_METRES:
        logger.warning(
            "Selected footprint is %.2f m from the geocoded address, "
            "outside the %.1f m nearby-search check. The exact OSM ID "
            "was retained, but verify the address-to-building match.",
            distance,
            NEARBY_OSM_RADIUS_METRES,
        )

    return selected, epsg_code


# ============================================================
# 7. FOOTPRINT PREPARATION
# ============================================================

def get_largest_polygon(
    geometry: BaseGeometry,
) -> Polygon:
    """Extract the largest polygon from a geometry."""

    if isinstance(geometry, Polygon):
        return geometry

    if isinstance(geometry, MultiPolygon):

        if not geometry.geoms:
            raise ValueError(
                "Empty MultiPolygon."
            )

        return max(
            geometry.geoms,
            key=lambda polygon: polygon.area,
        )

    raise TypeError(
        f"Unsupported geometry type: {geometry.geom_type}"
    )


def prepare_footprint(
    selected: gpd.GeoDataFrame,
) -> tuple[list[tuple[float, float]], dict[str, Any]]:
    """
    Convert the selected footprint into local coordinates.

    Coordinates are translated so the lower-left bounding-box
    origin is close to (0, 0).
    """

    logger.info("Preparing building footprint...")

    geometry = selected.geometry.iloc[0]

    polygon = get_largest_polygon(
        geometry
    )

    if not polygon.is_valid:
        polygon = polygon.buffer(0)

    if polygon.is_empty:
        raise ValueError(
            "The selected footprint is empty."
        )

    # Remove holes from the external footprint representation.
    coordinates = list(
        polygon.exterior.coords
    )

    # Remove duplicated closing point.
    if coordinates[0] == coordinates[-1]:
        coordinates = coordinates[:-1]

    if len(coordinates) < 3:
        raise ValueError(
            "Footprint has fewer than three vertices."
        )

    min_x = min(point[0] for point in coordinates)
    min_y = min(point[1] for point in coordinates)

    local_coordinates = [
        (
            float(x - min_x),
            float(y - min_y),
        )
        for x, y in coordinates
    ]

    width = max(x for x, _ in local_coordinates)
    depth = max(y for _, y in local_coordinates)

    area = float(polygon.area)

    perimeter = float(polygon.length)

    metadata = {
        "footprint_area_m2": area,
        "footprint_perimeter_m": perimeter,
        "width_m": float(width),
        "depth_m": float(depth),
        "vertex_count": len(local_coordinates),
        "source_crs": str(selected.crs),
        "geometry_type": polygon.geom_type,
    }

    logger.info(
        "Footprint area: %.2f m²",
        area,
    )

    logger.info(
        "Approximate dimensions: %.2f m x %.2f m",
        width,
        depth,
    )

    logger.info(
        "Footprint vertices: %s",
        len(local_coordinates),
    )

    return local_coordinates, metadata


# ============================================================
# 8. BUILDING HEIGHT AND FLOOR ESTIMATION
# ============================================================

def estimate_building_properties(
    tags: dict[str, Any],
) -> dict[str, Any]:
    """
    Estimate building height and number of floors from OSM tags.

    Priority:
        1. building:levels
        2. height
        3. documented fallback assumptions

    Missing floor count is estimated from height.
    """

    logger.info(
        "Estimating building height and number of floors..."
    )

    osm_height = safe_float(
        tags.get("height")
    )

    osm_levels = safe_int(
        tags.get("building:levels")
    )

    roof_levels = safe_int(
        tags.get("roof:levels"),
        0,
    ) or 0

    if osm_levels is not None and osm_levels > 0:

        floors = min(
            osm_levels,
            MAX_ESTIMATED_FLOORS,
        )

        floor_height = (
            osm_height / floors
            if osm_height and osm_height > 0
            else DEFAULT_FLOOR_HEIGHT
        )

        height = (
            osm_height
            if osm_height and osm_height > 0
            else floors * floor_height
        )

        height_source = (
            "OSM height tag"
            if osm_height
            else "Estimated from OSM building:levels"
        )

        floor_source = "OSM building:levels"

    elif osm_height is not None and osm_height > 0:

        floors = max(
            1,
            min(
                round(osm_height / DEFAULT_FLOOR_HEIGHT),
                MAX_ESTIMATED_FLOORS,
            ),
        )

        floor_height = (
            osm_height / floors
        )

        height = osm_height

        height_source = "OSM height tag"

        floor_source = (
            "Estimated from OSM height / floor height"
        )

    else:

        height = DEFAULT_BUILDING_HEIGHT

        floor_height = DEFAULT_FLOOR_HEIGHT

        floors = max(
            1,
            round(height / floor_height),
        )

        height_source = (
            "Fallback assumption - not verified"
        )

        floor_source = (
            "Fallback estimate - not verified"
        )

    # Roof levels are recorded but not automatically added
    # to occupied thermal zones.
    metadata = {
        "osm_height_m": osm_height,
        "osm_building_levels": osm_levels,
        "osm_roof_levels": roof_levels,
        "estimated_total_height_m": float(height),
        "estimated_floor_count": int(floors),
        "estimated_floor_height_m": float(floor_height),
        "height_source": height_source,
        "floor_count_source": floor_source,
    }

    logger.info(
        "Estimated floors: %s",
        floors,
    )

    logger.info(
        "Estimated height: %.2f m",
        height,
    )

    logger.info(
        "Estimated floor height: %.2f m",
        floor_height,
    )

    return metadata


# ============================================================
# 9. MATERIALS AND CONSTRUCTIONS
# ============================================================

def add_materials_and_constructions(objects: list[str]) -> None:
    """Create layered, explicitly assumed envelope assemblies and glazing."""
    # Material fields: name, roughness, thickness, conductivity, density,
    # specific heat, thermal absorptance, solar absorptance, visible absorptance.
    materials = [
        ("Ext_Render", "MediumRough", 0.020, 0.700, 1600, 840, 0.90, 0.65, 0.65),
        ("Ext_Concrete", "MediumRough", 0.180, 1.700, 2300, 880, 0.90, 0.65, 0.65),
        ("Ext_Mineral_Wool", "MediumRough", 0.120, 0.040, 45, 840, 0.90, 0.50, 0.50),
        ("Ext_Gypsum", "Smooth", 0.013, 0.250, 800, 1090, 0.90, 0.50, 0.50),
        ("Roof_Membrane", "Smooth", 0.010, 0.200, 1100, 1000, 0.90, 0.65, 0.65),
        ("Roof_Insulation", "MediumRough", 0.250, 0.036, 35, 1400, 0.90, 0.50, 0.50),
        ("Roof_Concrete", "MediumRough", 0.180, 1.700, 2300, 880, 0.90, 0.65, 0.65),
        ("Floor_Concrete", "MediumRough", 0.120, 1.700, 2300, 880, 0.90, 0.65, 0.65),
        ("Floor_Insulation", "MediumRough", 0.100, 0.040, 35, 1400, 0.90, 0.50, 0.50),
        ("Floor_Screed", "MediumRough", 0.060, 1.400, 2000, 900, 0.90, 0.65, 0.65),
        ("Internal_Concrete", "MediumRough", 0.180, 1.400, 1800, 900, 0.90, 0.65, 0.65),
        ("Internal_Gypsum", "Smooth", 0.013, 0.250, 800, 1090, 0.90, 0.50, 0.50),
    ]
    for item in materials:
        add_object(objects, "Material", *item)

    add_object(objects, "Construction", "External_Wall_Construction",
               "Ext_Render", "Ext_Concrete", "Ext_Mineral_Wool", "Ext_Gypsum")
    add_object(objects, "Construction", "Roof_Construction",
               "Roof_Membrane", "Roof_Insulation", "Roof_Concrete", "Ext_Gypsum")
    add_object(objects, "Construction", "Ground_Floor_Construction",
               "Floor_Concrete", "Floor_Insulation", "Floor_Screed")
    add_object(objects, "Construction", "Internal_Floor_Construction",
               "Internal_Concrete", "Internal_Gypsum")

    # A single simplified glazing layer. Values are assumptions, not surveyed data.
    add_object(objects, "WindowMaterial:SimpleGlazingSystem",
               "Assumed_Double_Glazing", 1.60, 0.55, 0.70)
    add_object(objects, "Construction", "Window_Construction", "Assumed_Double_Glazing")


# ============================================================
# 10. SIMULATION OBJECTS
# ============================================================

def add_simulation_objects(objects: list[str], latitude: float, longitude: float) -> None:
    """Add annual simulation controls, EPW site metadata, and hourly outputs."""
    add_object(objects, "Version", ENERGYPLUS_VERSION)
    add_object(objects, "Building", "OSM_Swedish_Building", 0, "Suburbs", 0.04, 0.4, "FullExterior", 25, 6)
    add_object(objects, "Timestep", 6)
    # These are the EPW station coordinates; building coordinates remain in JSON metadata.
    add_object(objects, "Site:Location", "Dalsjofors_VG_SWE", 57.71700, 13.08300, 1.0, 259.0)
    add_object(objects, "GlobalGeometryRules", "UpperLeftCorner", "CounterClockWise", "World", "World", "World")
    add_object(objects, "SimulationControl", "No", "No", "No", "No", "Yes")
    add_object(objects, "RunPeriod", "Annual_Simulation", 1, 1, "", 12, 31, "", "Monday", "Yes", "Yes", "No", "Yes", "Yes", "No", "Hour24")
    add_object(objects, "Output:SQLite", "SimpleAndTabular")
    add_object(objects, "Output:Table:SummaryReports", "AllSummary")
    for variable in [
        "Zone Mean Air Temperature",
        "Zone Air Relative Humidity",
        "Zone Mean Radiant Temperature",
        "Zone People Sensible Heating Rate",
        "Zone Lights Electricity Rate",
        "Zone Electric Equipment Electricity Rate",
        "Zone Infiltration Sensible Heat Gain Rate",
        "Zone Ventilation Sensible Heat Gain Rate",
        "Baseboard Total Heating Rate",
        "Baseboard Total Heating Energy",
        "District Heating Water Rate",
        "District Heating Water Energy",
        "District Heating Water Inlet Temperature",
        "District Heating Water Outlet Temperature",
        "District Heating Water Mass Flow Rate",
    ]:
        add_object(objects, "Output:Variable", "*", variable, "Hourly")
    add_object(objects, "Output:Meter", "DistrictHeatingWater:Facility", "Hourly")
    add_object(objects, "Output:Meter", "Heating:DistrictHeatingWater", "Hourly")
    add_object(objects, "Output:Meter", "DistrictHeatingWater:Plant", "Hourly")
    add_object(objects, "Output:Meter", "Electricity:Facility", "Hourly")
    add_object(objects, "Output:Diagnostics", "DisplayExtraWarnings")


# ============================================================
# 11. THERMAL ZONES
# ============================================================

def add_thermal_zones(
    objects: list[str],
    floors: int,
) -> None:
    """
    Create one thermal zone per floor.

    Correct EnergyPlus Zone field order:
        Name
        Direction of Relative North
        X Origin
        Y Origin
        Z Origin
        Type
        Multiplier
        Ceiling Height
        Volume
        Floor Area
        Zone Inside Convection Algorithm
        Zone Outside Convection Algorithm
        Part of Total Floor Area
    """

    for floor_number in range(floors):

        zone_name = (
            f"Thermal_Zone_Floor_{floor_number + 1}"
        )

        add_object(
            objects,
            "Zone",
            zone_name,
            0,                  # Direction of Relative North
            0,                  # X Origin
            0,                  # Y Origin
            0,                  # Z Origin
            1,                  # Type
            1,                  # Multiplier
            "Autocalculate",    # Ceiling Height
            "Autocalculate",    # Volume
            "Autocalculate",    # Floor Area
            "",                 # Inside Convection Algorithm
            "",                 # Outside Convection Algorithm
            "Yes",              # Part of Total Floor Area
        )


# ============================================================
# 12. BUILDING SURFACES
# ============================================================

def add_building_surface(
    objects: list[str],
    name: str,
    surface_type: str,
    construction: str,
    zone_name: str,
    boundary_condition: str,
    boundary_object: str,
    vertices: list[tuple[float, float, float]],
    sun_exposure: str,
    wind_exposure: str,
    ground_view_factor: float = 0.0,
) -> None:
    """
    Create a BuildingSurface:Detailed object.

    EnergyPlus 26.1 includes Space Name between Zone Name
    and Outside Boundary Condition.

    The blank Space Name field below is intentional.
    """

    fields: list[Any] = [
        name,                  # A1: Name
        surface_type,          # A2: Surface Type
        construction,          # A3: Construction Name
        zone_name,             # A4: Zone Name
        "",                    # A5: Space Name - blank
        boundary_condition,    # A6: Outside Boundary Condition
        boundary_object,       # A7: Outside Boundary Condition Object
        sun_exposure,          # A8: Sun Exposure
        wind_exposure,         # A9: Wind Exposure
        ground_view_factor,    # N1: View Factor to Ground
        len(vertices),         # N2: Number of Vertices
    ]

    for x, y, z in vertices:

        fields.extend([
            round(x, 4),
            round(y, 4),
            round(z, 4),
        ])

    add_object(
        objects,
        "BuildingSurface:Detailed",
        *fields,
    )


# ============================================================
# 13. GEOMETRY HELPERS
# ============================================================

def polygon_area_2d(
    vertices: list[tuple[float, float]],
) -> float:
    """Calculate signed polygon area."""

    area = 0.0

    for index, (x1, y1) in enumerate(vertices):

        x2, y2 = vertices[
            (index + 1) % len(vertices)
        ]

        area += (
            x1 * y2
            - x2 * y1
        )

    return area / 2.0


def normalize_polygon_orientation(
    coordinates: list[tuple[float, float]],
) -> list[tuple[float, float]]:
    """
    Ensure a consistent counter-clockwise footprint order.

    GlobalGeometryRules is set to CounterClockWise.
    """

    if polygon_area_2d(coordinates) < 0:

        return list(
            reversed(coordinates)
        )

    return coordinates


def wall_vertices(
    p1: tuple[float, float],
    p2: tuple[float, float],
    z_bottom: float,
    z_top: float,
) -> list[tuple[float, float, float]]:
    """Create a four-vertex wall polygon."""

    x1, y1 = p1
    x2, y2 = p2

    return [
        (x1, y1, z_bottom),
        (x2, y2, z_bottom),
        (x2, y2, z_top),
        (x1, y1, z_top),
    ]


# ============================================================
# 14. BUILDING GEOMETRY
# ============================================================

def add_building_geometry(objects: list[str], coordinates: list[tuple[float, float]], floors: int, floor_height: float) -> dict[str, int]:
    """Extrude the OSM footprint into EnergyPlus surfaces and windows.

    This project writes the EnergyPlus geometry directly. The explicit
    reciprocal Surface boundary references below perform the adjacency
    matching that a geomeppy intersect_match() workflow would otherwise
    help with. Do not also call IDF.add_block() on this same IDF: doing so
    would duplicate the geometry already generated here.
    """
    logger.info("Generating building geometry and windows...")
    coordinates = normalize_polygon_orientation(coordinates)
    n = len(coordinates)
    if n < 3:
        raise ValueError("Invalid footprint geometry.")
    surfaces_created = 0
    windows_created = 0
    for floor in range(floors):
        zb, zt = floor * floor_height, (floor + 1) * floor_height
        zone = f"Thermal_Zone_Floor_{floor + 1}"
        for i in range(n):
            p1, p2 = coordinates[i], coordinates[(i + 1) % n]
            wall_name = f"External_Wall_F{floor + 1}_E{i + 1}"
            wall = wall_vertices(p1, p2, zb, zt)
            add_building_surface(objects, wall_name, "Wall", "External_Wall_Construction", zone,
                                 "Outdoors", "", wall, "SunExposed", "WindExposed", 0.0)
            surfaces_created += 1
            # Centered rectangular window; omit on short edges or insufficient wall height.
            dx, dy = p2[0] - p1[0], p2[1] - p1[1]
            edge_len = math.hypot(dx, dy)
            sill = max(WINDOW_SILL_HEIGHT_M, floor_height * 0.25)
            head = min(WINDOW_HEAD_HEIGHT_M, floor_height - 0.35)
            if edge_len >= 1.8 and head > sill + 0.4:
                width_fraction = min(0.80, max(0.15, WINDOW_TO_WALL_RATIO * floor_height / (head - sill)))
                margin_fraction = 0.5 * (1.0 - width_fraction)
                t0 = margin_fraction
                t1 = 1.0 - margin_fraction
                q0 = (p1[0] + dx*t0, p1[1] + dy*t0)
                q1 = (p1[0] + dx*t1, p1[1] + dy*t1)
                win_vertices = [
                    (q0[0], q0[1], zb + sill),
                    (q1[0], q1[1], zb + sill),
                    (q1[0], q1[1], zb + head),
                    (q0[0], q0[1], zb + head),
                ]
                add_object(objects, "FenestrationSurface:Detailed",
                           f"Window_F{floor + 1}_E{i + 1}", "Window", "Window_Construction",
                           wall_name, "", 0.5, "", 1, len(win_vertices),
                           *[coord for vertex in win_vertices for coord in vertex])
                windows_created += 1

    # Ground floor normal points down: reverse the CCW footprint.
    ground_vertices = [(x, y, 0.0) for x, y in reversed(coordinates)]
    add_building_surface(objects, "Ground_Floor", "Floor", "Ground_Floor_Construction",
                         "Thermal_Zone_Floor_1", "Ground", "", ground_vertices,
                         "NoSun", "NoWind", 1.0)
    surfaces_created += 1

    for floor in range(floors - 1):
        lower_zone, upper_zone = f"Thermal_Zone_Floor_{floor + 1}", f"Thermal_Zone_Floor_{floor + 2}"
        lower_ceiling, upper_floor = f"Ceiling_Floor_{floor + 1}", f"Floor_Floor_{floor + 2}"
        z = (floor + 1) * floor_height
        ceiling_vertices = [(x, y, z) for x, y in reversed(coordinates)]
        floor_vertices = [(x, y, z) for x, y in coordinates]
        add_building_surface(objects, lower_ceiling, "Ceiling", "Internal_Floor_Construction", lower_zone,
                             "Surface", upper_floor, ceiling_vertices, "NoSun", "NoWind", 0.0)
        add_building_surface(objects, upper_floor, "Floor", "Internal_Floor_Construction", upper_zone,
                             "Surface", lower_ceiling, floor_vertices, "NoSun", "NoWind", 0.0)
        surfaces_created += 2

    roof_z = floors * floor_height
    roof_vertices = [(x, y, roof_z) for x, y in coordinates]
    add_building_surface(objects, "Building_Roof", "Roof", "Roof_Construction",
                         f"Thermal_Zone_Floor_{floors}", "Outdoors", "", roof_vertices,
                         "SunExposed", "WindExposed", 0.0)
    surfaces_created += 1
    expected = floors * n + 1 + 2 * (floors - 1) + 1
    if surfaces_created != expected:
        raise RuntimeError(f"Surface count mismatch: {surfaces_created} != {expected}")
    logger.info("Created %s surfaces and %s window subsurfaces.", surfaces_created, windows_created)
    return {"external_wall_count": floors*n, "ground_floor_count": 1,
            "inter_floor_surface_count": 2*(floors-1), "roof_count": 1,
            "window_count": windows_created, "total_surface_count": surfaces_created}


# ============================================================
# 15. SCHEDULES, INTERNAL GAINS, THERMOSTATS AND VENTILATION
# ============================================================

def add_schedules(objects: list[str]) -> None:
    """Create compact schedules for occupancy, gains, heating and availability."""
    add_object(objects, "ScheduleTypeLimits", "Fraction", 0, 1, "Continuous", "Dimensionless")
    add_object(objects, "ScheduleTypeLimits", "Temperature", -60, 200, "Continuous", "Temperature")
    add_object(objects, "ScheduleTypeLimits", "AnyNumber", "", "", "Continuous", "Dimensionless")
    add_object(objects, "Schedule:Compact", "Always_On", "Fraction", "Through: 12/31", "For: AllDays", "Until: 24:00", 1.0)
    add_object(objects, "Schedule:Compact", "Occupancy_Schedule", "Fraction",
               "Through: 12/31", "For: Weekdays", "Until: 06:00", 0.05,
               "Until: 08:00", 0.35, "Until: 17:00", 0.90, "Until: 22:00", 0.30, "Until: 24:00", 0.05,
               "For: Weekends", "Until: 08:00", 0.05, "Until: 22:00", 0.45, "Until: 24:00", 0.05,
               "For: Holidays", "Until: 24:00", 0.10,
               "For: SummerDesignDay", "Until: 24:00", 0.10,
               "For: WinterDesignDay", "Until: 24:00", 0.90,
               "For: CustomDay1", "Until: 24:00", 0.10,
               "For: CustomDay2", "Until: 24:00", 0.10)
    add_object(objects, "Schedule:Compact", "Lighting_Schedule", "Fraction",
               "Through: 12/31", "For: Weekdays", "Until: 06:00", 0.10, "Until: 08:00", 0.45,
               "Until: 17:00", 0.80, "Until: 23:00", 0.35, "Until: 24:00", 0.10,
               "For: Weekends", "Until: 08:00", 0.10, "Until: 23:00", 0.50, "Until: 24:00", 0.10,
               "For: Holidays", "Until: 24:00", 0.20,
               "For: SummerDesignDay", "Until: 24:00", 0.20,
               "For: WinterDesignDay", "Until: 24:00", 0.80,
               "For: CustomDay1", "Until: 24:00", 0.20,
               "For: CustomDay2", "Until: 24:00", 0.20)
    add_object(objects, "Schedule:Compact", "Equipment_Schedule", "Fraction",
               "Through: 12/31", "For: AllDays", "Until: 06:00", 0.20, "Until: 22:00", 0.65, "Until: 24:00", 0.20)
    add_object(objects, "Schedule:Compact", "Heating_Setpoint_Schedule", "Temperature",
               "Through: 12/31", "For: AllDays", "Until: 06:00", HEATING_SETBACK_C,
               "Until: 22:00", HEATING_SETPOINT_C, "Until: 24:00", HEATING_SETBACK_C)
    add_object(objects, "Schedule:Compact", "Cooling_Setpoint_Schedule", "Temperature",
               "Through: 12/31", "For: AllDays", "Until: 24:00", 26.0)
    add_object(objects, "Schedule:Compact", "Thermostat_Control_Type", "AnyNumber",
               "Through: 12/31", "For: AllDays", "Until: 24:00", 4)
    add_object(objects, "Schedule:Compact", "Activity_Level_Schedule", "AnyNumber",
               "Through: 12/31", "For: AllDays", "Until: 24:00", 120.0)
    add_object(objects, "Schedule:Compact", "Heating_Availability", "Fraction",
               "Through: 12/31", "For: AllDays", "Until: 24:00", 1.0)
    add_object(objects, "Schedule:Compact", "Hot_Water_Supply_Setpoint", "Temperature",
               "Through: 12/31", "For: AllDays", "Until: 24:00", HEATING_SUPPLY_TEMPERATURE_C)


def add_internal_gains_and_thermostats(objects: list[str], floors: int, floor_area: float) -> None:
    """Add People, Lights, ElectricEquipment and dual-setpoint thermostats per zone."""
    for i in range(1, floors + 1):
        zone = f"Thermal_Zone_Floor_{i}"
        area = floor_area
        people = max(1.0, area * OCCUPANCY_PERSONS_PER_M2)
        add_object(objects, "People", f"People_F{i}", zone, "Occupancy_Schedule",
                   "People", people, "", "", 0.30, "", "Activity_Level_Schedule",
                   3.82e-8, "No", "EnclosureAveraged")
        add_object(objects, "Lights", f"Lights_F{i}", zone, "Lighting_Schedule",
                   "Watts/Area", "", LIGHTING_POWER_DENSITY_W_M2, "", 0.0, 0.32,
                   0.20, 1.0, "General")
        add_object(objects, "ElectricEquipment", f"Equipment_F{i}", zone, "Equipment_Schedule",
                   "Watts/Area", "", EQUIPMENT_POWER_DENSITY_W_M2, "", 0.0, 0.20, 0.0, "Plug Loads")
        add_object(objects, "ThermostatSetpoint:DualSetpoint", f"Dual_Setpoint_F{i}",
                   "Heating_Setpoint_Schedule", "Cooling_Setpoint_Schedule")
        add_object(objects, "ZoneControl:Thermostat", f"Thermostat_F{i}", zone,
                   "Thermostat_Control_Type", "ThermostatSetpoint:DualSetpoint", f"Dual_Setpoint_F{i}")
        # AirChanges/Hour is applied to the estimated zone volume.
        add_object(objects, "ZoneInfiltration:DesignFlowRate", f"Infiltration_F{i}", zone,
                   "Always_On", "AirChanges/Hour", "", "", "", INFILTRATION_ACH,
                   1.0, 0.0, 0.0, 0.0)
        # Explicit natural outdoor-air design flow: m3/s per zone.
        oa_m3_s = area * OUTDOOR_AIR_LPS_PER_M2 / 1000.0 + people * OUTDOOR_AIR_LPS_PER_PERSON / 1000.0
        add_object(objects, "ZoneVentilation:DesignFlowRate", f"Outdoor_Air_F{i}", zone,
                   "Always_On", "Flow/Zone", oa_m3_s, "", "", "", "Natural")


def add_radiators_and_district_heating(objects: list[str], floors: int) -> None:
    """Build one hot-water radiator/baseboard per zone and a DistrictHeating:Water plant loop."""
    add_object(objects, "SetpointManager:Scheduled", "District_Heating_Supply_Setpoint",
               "Temperature", "Hot_Water_Supply_Setpoint", "Plant_Supply_Outlet_Node")
    # Supply side components: pump, purchased district heat, bypass and outlet pipe.
    add_object(objects, "Pump:ConstantSpeed", "District_Heating_Pump", "District_Heating_Supply_Inlet_Node",
               "District_Heating_Pump_Outlet_Node", 0.0012, 150000, 250.0, 0.90, 0.0, "Intermittent")
    # Splitter outlet branches must start at distinct nodes. Mixer inlet branches
    # must end at distinct nodes; the mixer then feeds a separate outlet node.
    add_object(objects, "DistrictHeating:Water", "Purchased_District_Heating",
               "DISTRICT_HEATING_SOURCE_INLET_NODE", "DISTRICT_HEATING_SOURCE_OUTLET_NODE", 100000.0, "Always_On")
    add_object(objects, "Pipe:Adiabatic", "Supply_Bypass_Pipe", "SUPPLY_BYPASS_INLET_NODE", "SUPPLY_BYPASS_OUTLET_NODE")
    add_object(objects, "Pipe:Adiabatic", "Supply_Outlet_Pipe", "SUPPLY_MIXER_OUTLET_NODE", "Plant_Supply_Outlet_Node")
    add_object(objects, "Pipe:Adiabatic", "Supply_Inlet_Pipe", "Plant_Supply_Inlet_Node", "District_Heating_Supply_Inlet_Node")

    # Zone equipment and demand-side branches.
    for i in range(1, floors + 1):
        zone = f"Thermal_Zone_Floor_{i}"
        inlet, outlet = f"Radiator_F{i}_Inlet_Node", f"Radiator_F{i}_Outlet_Node"
        radiator = f"Hydronic_Radiator_F{i}"
        add_object(objects, "ZoneHVAC:Baseboard:Convective:Water", radiator,
                   "Heating_Availability", inlet, outlet, "HeatingDesignCapacity", 8000.0, "", 1.0,
                   250.0, 0.00012, 0.001)
        add_object(objects, "ZoneHVAC:EquipmentList", f"Zone_Equipment_List_F{i}", "SequentialLoad",
                   "ZoneHVAC:Baseboard:Convective:Water", radiator, 1, 1)
        add_object(objects, "ZoneHVAC:EquipmentConnections", zone, f"Zone_Equipment_List_F{i}",
                   "", "", f"{zone}_Air_Node", f"{zone}_Return_Node")
        add_object(objects, "Branch", f"Radiator_Branch_F{i}", "",
                   "ZoneHVAC:Baseboard:Convective:Water", radiator, inlet, outlet)

    # Supply-side branches and connector topology.
    add_object(objects, "Branch", "Supply_Pump_Branch", "",
               "Pipe:Adiabatic", "Supply_Inlet_Pipe", "Plant_Supply_Inlet_Node", "District_Heating_Supply_Inlet_Node",
               "Pump:ConstantSpeed", "District_Heating_Pump", "District_Heating_Supply_Inlet_Node", "District_Heating_Pump_Outlet_Node")
    add_object(objects, "Branch", "District_Heating_Branch", "", "DistrictHeating:Water", "Purchased_District_Heating",
               "DISTRICT_HEATING_SOURCE_INLET_NODE", "DISTRICT_HEATING_SOURCE_OUTLET_NODE")
    add_object(objects, "Branch", "Supply_Outlet_Branch", "", "Pipe:Adiabatic", "Supply_Outlet_Pipe",
               "SUPPLY_MIXER_OUTLET_NODE", "Plant_Supply_Outlet_Node")
    add_object(objects, "Branch", "Supply_Bypass_Branch", "", "Pipe:Adiabatic", "Supply_Bypass_Pipe",
               "SUPPLY_BYPASS_INLET_NODE", "SUPPLY_BYPASS_OUTLET_NODE")
    add_object(objects, "BranchList", "District_Heating_Supply_Branches", "Supply_Pump_Branch",
               "District_Heating_Branch", "Supply_Bypass_Branch", "Supply_Outlet_Branch")
    add_object(objects, "Connector:Splitter", "Supply_Splitter", "Supply_Pump_Branch",
               "District_Heating_Branch", "Supply_Bypass_Branch")
    add_object(objects, "Connector:Mixer", "Supply_Mixer", "Supply_Outlet_Branch",
               "District_Heating_Branch", "Supply_Bypass_Branch")
    add_object(objects, "ConnectorList", "District_Heating_Supply_Connectors",
               "Connector:Splitter", "Supply_Splitter", "Connector:Mixer", "Supply_Mixer")

    # Demand loop has one radiator branch per zone plus a bypass branch.
    demand_branches = ["Demand_Inlet_Branch"] + [f"Radiator_Branch_F{i}" for i in range(1, floors+1)] + ["Demand_Bypass_Branch", "Demand_Outlet_Branch"]
    add_object(objects, "Pipe:Adiabatic", "Demand_Inlet_Pipe", "Plant_Demand_Inlet_Node", "Demand_Splitter_Inlet_Node")
    add_object(objects, "Pipe:Adiabatic", "Demand_Outlet_Pipe", "Demand_Mixer_Outlet_Node", "Plant_Demand_Outlet_Node")
    add_object(objects, "Pipe:Adiabatic", "Demand_Bypass_Pipe", "Demand_Bypass_Inlet_Node", "Demand_Bypass_Outlet_Node")
    add_object(objects, "Branch", "Demand_Inlet_Branch", "", "Pipe:Adiabatic", "Demand_Inlet_Pipe", "Plant_Demand_Inlet_Node", "Demand_Splitter_Inlet_Node")
    add_object(objects, "Branch", "Demand_Bypass_Branch", "", "Pipe:Adiabatic", "Demand_Bypass_Pipe", "Demand_Bypass_Inlet_Node", "Demand_Bypass_Outlet_Node")
    add_object(objects, "Branch", "Demand_Outlet_Branch", "", "Pipe:Adiabatic", "Demand_Outlet_Pipe", "Demand_Mixer_Outlet_Node", "Plant_Demand_Outlet_Node")
    # Each radiator is a parallel branch between splitter and mixer; bypass is also parallel.
    add_object(objects, "BranchList", "District_Heating_Demand_Branches", *demand_branches)
    # Connector:Splitter expects the inlet BRANCH name, not its node name.
    splitter_fields = ["Demand_Splitter", "Demand_Inlet_Branch"] + [f"Radiator_Branch_F{i}" for i in range(1, floors+1)] + ["Demand_Bypass_Branch"]
    # Connector:Mixer expects the outlet BRANCH name, not its outlet node.
    mixer_fields = ["Demand_Mixer", "Demand_Outlet_Branch"] + [f"Radiator_Branch_F{i}" for i in range(1, floors+1)] + ["Demand_Bypass_Branch"]
    add_object(objects, "Connector:Splitter", *splitter_fields)
    add_object(objects, "Connector:Mixer", *mixer_fields)
    add_object(objects, "ConnectorList", "District_Heating_Demand_Connectors",
               "Connector:Splitter", "Demand_Splitter", "Connector:Mixer", "Demand_Mixer")

    # Plant equipment operation and plant loop.
    add_object(objects, "PlantEquipmentList", "District_Heating_Equipment_List",
               "DistrictHeating:Water", "Purchased_District_Heating")
    add_object(objects, "PlantEquipmentOperation:Uncontrolled", "District_Heating_Uncontrolled_Operation",
               "District_Heating_Equipment_List")
    add_object(objects, "PlantEquipmentOperationSchemes", "District_Heating_Operation_Schemes",
               "PlantEquipmentOperation:Uncontrolled", "District_Heating_Uncontrolled_Operation", "Always_On")
    add_object(objects, "PlantLoop", "District_Heating_Loop", "Water", "", "District_Heating_Operation_Schemes",
               "Plant_Supply_Outlet_Node", 80.0, 20.0, 0.0012, 0.0, "Autocalculate",
               "Plant_Supply_Inlet_Node", "Plant_Supply_Outlet_Node", "District_Heating_Supply_Branches",
               "District_Heating_Supply_Connectors", "Plant_Demand_Inlet_Node", "Plant_Demand_Outlet_Node",
               "District_Heating_Demand_Branches", "District_Heating_Demand_Connectors", "SequentialLoad")


def add_all_zone_systems(objects: list[str], floors: int, floor_area: float) -> None:
    add_schedules(objects)
    add_internal_gains_and_thermostats(objects, floors, floor_area)
    add_radiators_and_district_heating(objects, floors)



# ============================================================
# 16. IDF GENERATION
# ============================================================


def validate_generated_objects(objects: list[str], floors: int) -> None:
    """Perform structural checks before writing the IDF; EnergyPlus validation remains mandatory."""
    joined = "\n".join(objects)
    required_counts = {
        "Zone": floors,
        "People": floors,
        "Lights": floors,
        "ElectricEquipment": floors,
        "ZoneHVAC:Baseboard:Convective:Water": floors,
        "ZoneHVAC:EquipmentConnections": floors,
        "ZoneVentilation:DesignFlowRate": floors,
        "ZoneInfiltration:DesignFlowRate": floors,
        "DistrictHeating:Water": 1,
        "PlantLoop": 1,
        "FenestrationSurface:Detailed": 1,
    }
    for object_type, minimum in required_counts.items():
        count = len(re.findall(rf"(?m)^{re.escape(object_type)},$", joined))
        if count < minimum:
            raise RuntimeError(
                f"Generated IDF is missing {object_type} objects: "
                f"expected at least {minimum}, found {count}."
            )


def generate_idf(latitude: float, longitude: float, coordinates: list[tuple[float, float]], floors: int,
                floor_height: float, floor_area: float) -> dict[str, int]:
    """Assemble the complete assumed envelope, internal gains and district-heating system."""
    logger.info("Building complete EnergyPlus IDF objects...")
    objects: list[str] = []
    add_simulation_objects(objects, latitude, longitude)
    add_materials_and_constructions(objects)
    add_thermal_zones(objects, floors)
    geometry_summary = add_building_geometry(objects, coordinates, floors, floor_height)
    add_all_zone_systems(objects, floors, floor_area)
    validate_generated_objects(objects, floors)
    header = (
        "! =====================================================\n"
        "! OSM-GENERATED MULTI-ZONE ENERGYPLUS MODEL\n"
        "! Target: Fjällgatan 32, Borås, Sweden\n"
        "! EnergyPlus: 26.1\n"
        "! OSM footprint and floor count: source/estimate documented in metadata\n"
        "! Envelope, glazing, occupancy, gains, ventilation and HVAC: provisional assumptions\n"
        "! District heating: hydronic convective baseboards + DistrictHeating:Water plant loop\n"
        "! Supply setpoint assumption: 70 C; nominal return target: 40 C (not forced)\n"
        "! This model is not calibrated and assumptions require as-built verification.\n"
        "! =====================================================\n"
    )
    IDF_OUTPUT.write_text(header + "\n".join(objects), encoding="utf-8")
    logger.info("IDF written: %s", IDF_OUTPUT)
    return geometry_summary


# ============================================================
# 16. BUILDING METADATA
# ============================================================

def get_osm_tags(
    selected: gpd.GeoDataFrame,
) -> dict[str, Any]:
    """Extract OSM tags from the selected feature."""

    row = selected.iloc[0]

    tags = {}

    for key, value in row.items():

        if key == "geometry":
            continue

        if value is None:
            continue

        try:
            if value != value:
                continue
        except (TypeError, ValueError):
            pass

        if isinstance(value, (str, int, float, bool)):
            tags[str(key)] = value

    return tags


def write_metadata(latitude: float, longitude: float, tags: dict[str, Any], footprint_metadata: dict[str, Any],
                   building_metadata: dict[str, Any], geometry_summary: dict[str, int]) -> None:
    """Write provenance and all provisional model assumptions."""
    metadata = {
        "project": "OSM to EnergyPlus Building Model",
        "target_address": BUILDING_ADDRESS,
        "energyplus_version": ENERGYPLUS_VERSION,
        "coordinates": {"latitude": latitude, "longitude": longitude},
        "weather_station": {"name": "Dalsjöfors", "latitude": 57.717, "longitude": 13.083,
                            "timezone": 1.0, "elevation_m": 259.0, "source": str(WEATHER_FILE)},
        "osm_tags": tags,
        "footprint": footprint_metadata,
        "building_estimates": building_metadata,
        "osm_geometry_workflow": {
            "address_geocoding": "Implemented with OSMnx geocode",
            "nearby_building_query_radius_m": NEARBY_OSM_RADIUS_METRES,
            "live_osmnx_query_enabled": USE_LIVE_OSM_QUERY,
            "building_selection": "Verified OSM ID 87805362; projected-distance check to geocoded address",
            "metric_projection": "Local UTM CRS selected from target longitude",
            "height_and_floor_estimation": "OSM building:levels and height tags with documented fallback",
            "footprint_extrusion": "Native IDF surface generation; one thermal zone per estimated floor",
            "surface_matching": "Explicit reciprocal Surface boundary references for inter-floor pairs",
            "geomeppy": "Not used; native IDF generation already creates the building surfaces and adjacency references",
            "idf_output": str(IDF_OUTPUT),
        },
        "geometry": geometry_summary,
        "confirmed_system_information": {
            "heating_emitters": "Water-based radiators",
            "heat_source": "District heating",
            "source": "User-provided information"
        },
        "provisional_assumptions": {
            "district_heating_supply_temperature_C": HEATING_SUPPLY_TEMPERATURE_C,
            "district_heating_return_temperature_target_C": HEATING_RETURN_TEMPERATURE_TARGET_C,
            "return_temperature_note": "Target only; actual return is calculated by EnergyPlus and is not fixed at 40 C",
            "zone_heating_setpoint_C": HEATING_SETPOINT_C,
            "zone_heating_setback_C": HEATING_SETBACK_C,
            "window_to_wall_ratio_target": WINDOW_TO_WALL_RATIO,
            "glazing_U_value_W_m2K": 1.60,
            "glazing_SHGC": 0.55,
            "infiltration_ACH": INFILTRATION_ACH,
            "outdoor_air_L_s_person": OUTDOOR_AIR_LPS_PER_PERSON,
            "outdoor_air_L_s_m2": OUTDOOR_AIR_LPS_PER_M2,
            "lighting_power_density_W_m2": LIGHTING_POWER_DENSITY_W_M2,
            "equipment_power_density_W_m2": EQUIPMENT_POWER_DENSITY_W_M2,
            "occupancy_density_persons_m2": OCCUPANCY_PERSONS_PER_M2,
            "radiator_UA_W_K": RADIATOR_UA_W_K,
            "radiator_design_capacity_W_per_zone": 8000.0,
            "radiator_maximum_water_flow_m3_s_per_zone": RADIATOR_MAX_WATER_FLOW_M3_S,
            "district_heating_nominal_capacity_W": 100000.0,
            "district_heating_pump_design_flow_m3_s": 0.0012,
            "construction_layers": "Generic assumed assemblies; not verified as-built construction",
            "window_geometry": "One centered window per sufficiently long exterior wall segment and floor; not surveyed"
        },
        "model_status": {
            "osm_building_identification": "Implemented - OSM ID 87805362; address/footprint distance is checked",
            "nearby_osm_building_query": "Optional OSMnx 30 m live query; disabled by default, local OSM extract is fallback",
            "metric_projection": "Implemented - local UTM CRS",
            "footprint_extraction": "Implemented from local OSM GeoJSON",
            "footprint_extrusion": "Implemented by native IDF surface generation; geomeppy is not required",
            "interior_surface_matching": "Implemented using reciprocal EnergyPlus Surface boundary references",
            "10_thermal_zones": "Implemented when OSM-derived floor estimate is 10",
            "exterior_walls": "Implemented with layered assumed construction",
            "roof_and_ground_floor": "Implemented with layered assumed constructions",
            "windows": "Generated as FenestrationSurface:Detailed assumptions",
            "occupancy": "People objects and schedules generated",
            "lighting": "Lights objects and schedules generated",
            "equipment": "ElectricEquipment objects and schedules generated",
            "heating": "Hydronic convective water baseboards generated per zone",
            "ventilation": "Zone ventilation outdoor-air design flow generated",
            "infiltration": "Zone infiltration design flow generated",
            "district_heating": "DistrictHeating:Water source and PlantLoop topology generated; EnergyPlus validation required",
            "hourly_outputs": "Zone, baseboard, district-heating and facility meters requested",
            "calibration": "Pending measured-data calibration"
        },
        "limitations": [
            "OSM does not establish actual construction, glazing, occupancy, ventilation or radiator sizing.",
            "Floor count is estimated from OSM height where building:levels is absent.",
            "The building is simplified to one thermal zone per floor.",
            "Window geometry is algorithmic and must be replaced by measured window geometry.",
            "The 70/40 C temperatures are provisional design assumptions, not measured operating data.",
            "The plant loop and all IDF objects must be validated with the installed EnergyPlus 26.1 executable.",
            "No claim of ASHRAE Guideline 14 compliance or calibration is made by this generator."
        ]
    }
    METADATA_OUTPUT.write_text(json.dumps(metadata, indent=4, ensure_ascii=False, default=str), encoding="utf-8")
    logger.info("Metadata written: %s", METADATA_OUTPUT)


# ============================================================
# 17. MODEL CHECKS
# ============================================================

def check_generated_files() -> None:
    """Check that the generated files exist and are non-empty."""

    if not IDF_OUTPUT.exists():
        raise FileNotFoundError(
            f"IDF was not created: {IDF_OUTPUT}"
        )

    if IDF_OUTPUT.stat().st_size == 0:
        raise RuntimeError(
            "Generated IDF file is empty."
        )

    if not METADATA_OUTPUT.exists():
        raise FileNotFoundError("Metadata JSON was not created.")
    try:
        json.loads(METADATA_OUTPUT.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"Metadata JSON is invalid: {exc}") from exc

    logger.info(
        "IDF size: %.2f KB",
        IDF_OUTPUT.stat().st_size / 1024,
    )


# ============================================================
# 18. MAIN WORKFLOW
# ============================================================

def main() -> None:
    """Execute the complete OSM-to-IDF workflow."""

    logger.info("=" * 65)
    logger.info("OSM TO ENERGYPLUS BUILDING MODEL GENERATOR")
    logger.info("=" * 65)

    logger.info(
        "Project root: %s",
        PROJECT_ROOT,
    )

    logger.info(
        "Output directory: %s",
        OUTPUT_DIR,
    )
    logger.info(
        "Live OSMnx nearby query: %s (radius %.1f m)",
        USE_LIVE_OSM_QUERY,
        NEARBY_OSM_RADIUS_METRES,
    )

    ensure_directories()
    if not WEATHER_FILE.exists():
        raise FileNotFoundError(f"Weather file not found: {WEATHER_FILE}")

    # --------------------------------------------------------
    # Step 1: Geocode address
    # --------------------------------------------------------

    latitude, longitude = geocode_building(
        BUILDING_ADDRESS
    )

    # --------------------------------------------------------
    # Step 2: Download OSM buildings
    # --------------------------------------------------------

    buildings = download_buildings(
        latitude,
        longitude,
    )

    # --------------------------------------------------------
    # Step 3: Identify target building
    # --------------------------------------------------------

    selected, epsg_code = select_target_building(
        buildings,
        latitude,
        longitude,
    )

    logger.info(
        "Projected CRS: EPSG:%s",
        epsg_code,
    )

    # --------------------------------------------------------
    # Step 4: Prepare footprint
    # --------------------------------------------------------

    projected = selected.to_crs(
        epsg=epsg_code
    )

    coordinates, footprint_metadata = prepare_footprint(
        projected
    )

    # Persist the local metric footprint vertices for reproducible 3D visualization.
    # Coordinates are translated to a local origin by prepare_footprint().
    footprint_metadata["local_coordinates_m"] = [
        [float(x), float(y)] for x, y in coordinates
    ]

    # --------------------------------------------------------
    # Step 5: Read OSM tags
    # --------------------------------------------------------

    tags = get_osm_tags(
        selected
    )

    logger.info(
        "OSM building type: %s",
        tags.get("building", "unknown"),
    )

    # --------------------------------------------------------
    # Step 6: Estimate height and floors
    # --------------------------------------------------------

    building_metadata = estimate_building_properties(
        tags
    )

    floors = building_metadata[
        "estimated_floor_count"
    ]

    floor_height = building_metadata[
        "estimated_floor_height_m"
    ]

    # --------------------------------------------------------
    # Step 7: Generate IDF
    # --------------------------------------------------------

    geometry_summary = generate_idf(
        latitude=latitude,
        longitude=longitude,
        coordinates=coordinates,
        floors=floors,
        floor_height=floor_height,
        floor_area=footprint_metadata["footprint_area_m2"],
    )

    # --------------------------------------------------------
    # Step 8: Write metadata
    # --------------------------------------------------------

    write_metadata(
        latitude=latitude,
        longitude=longitude,
        tags=tags,
        footprint_metadata=footprint_metadata,
        building_metadata=building_metadata,
        geometry_summary=geometry_summary,
    )

    # --------------------------------------------------------
    # Step 9: Verify output files
    # --------------------------------------------------------

    check_generated_files()

    # --------------------------------------------------------
    # Completion summary
    # --------------------------------------------------------

    logger.info("=" * 65)
    logger.info("MODEL GENERATION COMPLETED")
    logger.info("=" * 65)

    logger.info(
        "Building: %s",
        BUILDING_ADDRESS,
    )

    logger.info(
        "Floors: %s",
        floors,
    )

    logger.info(
        "Floor height: %.2f m",
        floor_height,
    )

    logger.info(
        "Total estimated height: %.2f m",
        building_metadata["estimated_total_height_m"],
    )

    logger.info(
        "Footprint area: %.2f m²",
        footprint_metadata["footprint_area_m2"],
    )

    logger.info(
        "Thermal zones: %s",
        floors,
    )

    logger.info(
        "Building surfaces: %s",
        geometry_summary["total_surface_count"],
    )

    logger.info(
        "IDF: %s",
        IDF_OUTPUT,
    )

    logger.info(
        "Metadata: %s",
        METADATA_OUTPUT,
    )

    logger.info("=" * 65)

    logger.warning(
        "The IDF now includes provisional envelope, glazing, internal gains, "
        "ventilation, hydronic radiators and district-heating plant objects. "
        "Run EnergyPlus 26.1 validation and review eplusout.err before analysis; "
        "the model is not calibrated and assumptions are not verified as-built data."
    )


# ============================================================
# 19. ENTRY POINT
# ============================================================

if __name__ == "__main__":

    try:
        main()

    except KeyboardInterrupt:

        logger.error(
            "Generation interrupted by user."
        )

        sys.exit(130)

    except Exception as error:

        logger.exception(
            "Building model generation failed: %s",
            error,
        )

        sys.exit(1)
