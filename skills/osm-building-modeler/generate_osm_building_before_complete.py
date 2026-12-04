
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
# 5. LOCAL OSM BUILDING EXTRACTION
# ============================================================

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

    target_osm_id = "87805362"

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

    if distance > 50:
        logger.warning(
            "Selected footprint is more than 50 m from "
            "the geocoded address. Verify the building identity."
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

def add_materials_and_constructions(
    objects: list[str],
) -> None:
    """
    Add placeholder materials and constructions.

    These are simulation placeholders, not verified properties
    of Fjällgatan 32.
    """

    # --------------------------------------------------------
    # External wall placeholder
    # --------------------------------------------------------

    add_object(
        objects,
        "Material",
        "Placeholder_External_Wall",
        "MediumRough",
        0.20,
        0.70,
        1600,
        840,
        0.90,
        0.65,
        0.65,
    )

    # --------------------------------------------------------
    # Roof placeholder
    # --------------------------------------------------------

    add_object(
        objects,
        "Material",
        "Placeholder_Roof",
        "MediumRough",
        0.25,
        0.70,
        800,
        900,
        0.90,
        0.65,
        0.65,
    )

    # --------------------------------------------------------
    # Ground floor placeholder
    # --------------------------------------------------------

    add_object(
        objects,
        "Material",
        "Placeholder_Ground_Floor",
        "MediumRough",
        0.25,
        1.40,
        2000,
        1000,
        0.90,
        0.65,
        0.65,
    )

    # --------------------------------------------------------
    # Internal floor placeholder
    # --------------------------------------------------------

    add_object(
        objects,
        "Material",
        "Placeholder_Internal_Floor",
        "MediumRough",
        0.20,
        1.40,
        1800,
        900,
        0.90,
        0.65,
        0.65,
    )

    # --------------------------------------------------------
    # External wall construction
    # --------------------------------------------------------

    add_object(
        objects,
        "Construction",
        "External_Wall_Construction",
        "Placeholder_External_Wall",
    )

    # --------------------------------------------------------
    # Roof construction
    # --------------------------------------------------------

    add_object(
        objects,
        "Construction",
        "Roof_Construction",
        "Placeholder_Roof",
    )

    # --------------------------------------------------------
    # Ground floor construction
    # --------------------------------------------------------

    add_object(
        objects,
        "Construction",
        "Ground_Floor_Construction",
        "Placeholder_Ground_Floor",
    )

    # --------------------------------------------------------
    # Internal floor construction
    # --------------------------------------------------------

    add_object(
        objects,
        "Construction",
        "Internal_Floor_Construction",
        "Placeholder_Internal_Floor",
    )


# ============================================================
# 10. SIMULATION OBJECTS
# ============================================================

def add_simulation_objects(
    objects: list[str],
    latitude: float,
    longitude: float,
) -> None:
    """
    Add EnergyPlus building and simulation objects.

    RunPeriod field sequence follows EnergyPlus 26.1 IDD:
        Name
        Begin Month
        Begin Day
        Begin Year
        End Month
        End Day
        End Year
        Day of Week for Start Day
        Weather File Holidays
        Weather File Daylight Saving
        Weekend Holiday Rule
        Rain Indicators
        Snow Indicators
        Treat Weather as Actual
        First Hour Interpolation Starting Values
    """

    add_object(
        objects,
        "Version",
        ENERGYPLUS_VERSION,
    )

    add_object(
        objects,
        "Building",
        "OSM_Swedish_Building",
        0,
        "Suburbs",
        0.04,
        0.4,
        "FullExterior",
        25,
        6,
    )

    add_object(
        objects,
        "Timestep",
        6,
    )

    add_object(
        objects,
        "Site:Location",
        "Dalsjofors_VG_SWE",
        57.71700,
        13.08300,
        1.0,
        259.0,
    )

    add_object(
        objects,
        "GlobalGeometryRules",
        "UpperLeftCorner",
        "CounterClockWise",
        "World",
        "World",
        "World",
    )

    add_object(
        objects,
        "SimulationControl",
        "No",
        "No",
        "No",
        "No",
        "Yes",
    )

    # --------------------------------------------------------
    # Corrected RunPeriod
    # --------------------------------------------------------

    add_object(
        objects,
        "RunPeriod",
        "Annual_Simulation",
        1,          # Begin Month
        1,          # Begin Day of Month
        "",         # Begin Year - intentionally blank
        12,         # End Month
        31,         # End Day of Month
        "",         # End Year - intentionally blank
        "Monday",   # Day of Week for Start Day
        "Yes",      # Weather File Holidays and Special Days
        "Yes",      # Weather File Daylight Saving
        "No",       # Apply Weekend Holiday Rule
        "Yes",      # Weather File Rain Indicators
        "Yes",      # Weather File Snow Indicators
        "No",       # Treat Weather as Actual
        "Hour24",   # First Hour Interpolation Starting Values
    )

    add_object(
        objects,
        "Output:SQLite",
        "SimpleAndTabular",
    )

    add_object(
        objects,
        "Output:Variable",
        "*",
        "Zone Mean Air Temperature",
        "Hourly",
    )

    add_object(
        objects,
        "Output:Variable",
        "*",
        "Zone Air Relative Humidity",
        "Hourly",
    )

    add_object(
        objects,
        "Output:Variable",
        "*",
        "Zone Ideal Loads Supply Air Total Heating Energy",
        "Hourly",
    )

    add_object(
        objects,
        "Output:Meter",
        "DistrictHeatingWater:Facility",
        "Hourly",
    )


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

def add_building_geometry(
    objects: list[str],
    coordinates: list[tuple[float, float]],
    floors: int,
    floor_height: float,
) -> dict[str, int]:
    """
    Generate external walls, ground floor, internal floors,
    ceilings, and roof.

    Adjacent floors use reciprocal Surface references.

    This creates a simplified thermal-zone geometry.
    It does not create actual windows or doors.
    """

    logger.info("Generating building geometry...")

    coordinates = normalize_polygon_orientation(
        coordinates
    )

    vertex_count = len(coordinates)

    if vertex_count < 3:
        raise ValueError(
            "Invalid footprint geometry."
        )

    surfaces_created = 0

    # --------------------------------------------------------
    # External walls
    # --------------------------------------------------------

    for floor in range(floors):

        z_bottom = floor * floor_height
        z_top = (floor + 1) * floor_height

        zone_name = (
            f"Thermal_Zone_Floor_{floor + 1}"
        )

        for index in range(vertex_count):

            p1 = coordinates[index]

            p2 = coordinates[
                (index + 1) % vertex_count
            ]

            vertices = wall_vertices(
                p1,
                p2,
                z_bottom,
                z_top,
            )

            add_building_surface(
                objects=objects,
                name=(
                    f"External_Wall_F{floor + 1}_"
                    f"E{index + 1}"
                ),
                surface_type="Wall",
                construction="External_Wall_Construction",
                zone_name=zone_name,
                boundary_condition="Outdoors",
                boundary_object="",
                vertices=vertices,
                sun_exposure="SunExposed",
                wind_exposure="WindExposed",
                ground_view_factor=0.0,
            )

            surfaces_created += 1

    # --------------------------------------------------------
    # Ground floor
    # --------------------------------------------------------

    ground_vertices = [
        (x, y, 0.0)
        for x, y in coordinates
    ]

    add_building_surface(
        objects=objects,
        name="Ground_Floor",
        surface_type="Floor",
        construction="Ground_Floor_Construction",
        zone_name="Thermal_Zone_Floor_1",
        boundary_condition="Ground",
        boundary_object="",
        vertices=ground_vertices,
        sun_exposure="NoSun",
        wind_exposure="NoWind",
        ground_view_factor=1.0,
    )

    surfaces_created += 1

    # --------------------------------------------------------
    # Inter-floor surfaces
    # --------------------------------------------------------

    for floor in range(floors - 1):

        lower_zone = (
            f"Thermal_Zone_Floor_{floor + 1}"
        )

        upper_zone = (
            f"Thermal_Zone_Floor_{floor + 2}"
        )

        lower_ceiling_name = (
            f"Ceiling_Floor_{floor + 1}"
        )

        upper_floor_name = (
            f"Floor_Floor_{floor + 2}"
        )

        z = (floor + 1) * floor_height

        # Same footprint, at the same elevation.
        ceiling_vertices = [
            (x, y, z)
            for x, y in coordinates
        ]

        floor_vertices = [
            (x, y, z)
            for x, y in reversed(coordinates)
        ]

        # Ceiling of lower zone.
        add_building_surface(
            objects=objects,
            name=lower_ceiling_name,
            surface_type="Ceiling",
            construction="Internal_Floor_Construction",
            zone_name=lower_zone,
            boundary_condition="Surface",
            boundary_object=upper_floor_name,
            vertices=ceiling_vertices,
            sun_exposure="NoSun",
            wind_exposure="NoWind",
            ground_view_factor=0.0,
        )

        # Floor of upper zone.
        add_building_surface(
            objects=objects,
            name=upper_floor_name,
            surface_type="Floor",
            construction="Internal_Floor_Construction",
            zone_name=upper_zone,
            boundary_condition="Surface",
            boundary_object=lower_ceiling_name,
            vertices=floor_vertices,
            sun_exposure="NoSun",
            wind_exposure="NoWind",
            ground_view_factor=0.0,
        )

        surfaces_created += 2

    # --------------------------------------------------------
    # Roof
    # --------------------------------------------------------

    roof_z = floors * floor_height

    roof_vertices = [
        (x, y, roof_z)
        for x, y in reversed(coordinates)
    ]

    add_building_surface(
        objects=objects,
        name="Building_Roof",
        surface_type="Roof",
        construction="Roof_Construction",
        zone_name=f"Thermal_Zone_Floor_{floors}",
        boundary_condition="Outdoors",
        boundary_object="",
        vertices=roof_vertices,
        sun_exposure="SunExposed",
        wind_exposure="WindExposed",
        ground_view_factor=0.0,
    )

    surfaces_created += 1

    expected_surfaces = (
        floors * vertex_count
        + 1
        + 2 * (floors - 1)
        + 1
    )

    logger.info(
        "Generated %s building surfaces.",
        surfaces_created,
    )

    if surfaces_created != expected_surfaces:
        raise RuntimeError(
            "Surface count check failed: "
            f"expected {expected_surfaces}, "
            f"created {surfaces_created}"
        )

    return {
        "external_wall_count": floors * vertex_count,
        "ground_floor_count": 1,
        "inter_floor_surface_count": 2 * (floors - 1),
        "roof_count": 1,
        "total_surface_count": surfaces_created,
    }


# ============================================================
# 15. IDF GENERATION
# ============================================================

def generate_idf(
    latitude: float,
    longitude: float,
    coordinates: list[tuple[float, float]],
    floors: int,
    floor_height: float,
) -> dict[str, int]:
    """
    Assemble all IDF objects and write the final IDF.
    """

    logger.info("Building EnergyPlus IDF objects...")

    objects: list[str] = []

    add_simulation_objects(
        objects,
        latitude,
        longitude,
    )

    add_materials_and_constructions(
        objects
    )

    add_thermal_zones(
        objects,
        floors,
    )

    geometry_summary = add_building_geometry(
        objects,
        coordinates,
        floors,
        floor_height,
    )

    header = (
        "! =====================================================\n"
        "! OSM GENERATED BUILDING MODEL\n"
        "! Target: Fjällgatan 32, Borås, Sweden\n"
        "! EnergyPlus version: 26.1\n"
        "! Geometry source: OpenStreetMap\n"
        "! Construction properties: PLACEHOLDERS\n"
        "! HVAC systems: NOT YET MODELLED\n"
        "! Occupancy/internal gains: NOT YET MODELLED\n"
        "! Windows: NOT YET MODELLED\n"
        "! =====================================================\n"
    )

    idf_text = (
        header
        + "\n".join(objects)
    )

    IDF_OUTPUT.write_text(
        idf_text,
        encoding="utf-8",
    )

    logger.info(
        "IDF written: %s",
        IDF_OUTPUT,
    )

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


def write_metadata(
    latitude: float,
    longitude: float,
    tags: dict[str, Any],
    footprint_metadata: dict[str, Any],
    building_metadata: dict[str, Any],
    geometry_summary: dict[str, int],
) -> None:
    """Write a JSON record of the generated model."""

    metadata = {
        "project": "OSM to EnergyPlus Building Model",
        "target_address": BUILDING_ADDRESS,
        "energyplus_version": ENERGYPLUS_VERSION,
        "coordinates": {
            "latitude": latitude,
            "longitude": longitude,
        },
        "osm_tags": tags,
        "footprint": footprint_metadata,
        "building_estimates": building_metadata,
        "geometry": geometry_summary,
        "model_status": {
            "osm_building_identification": "Completed",
            "footprint_extraction": "Completed",
            "initial_idf_generation": "Completed",
            "energyplus_validation": "Pending",
            "actual_construction_properties": "Pending",
            "windows_and_glazing": "Pending",
            "occupancy_and_internal_gains": "Pending",
            "heating_system": "Pending",
            "ventilation_system": "Pending",
            "district_heating_calibration": "Pending",
        },
        "limitations": [
            "Building height and floor count may be estimated.",
            "OSM footprint identity must be verified.",
            "Construction materials are placeholders.",
            "No windows are generated.",
            "No occupancy schedules are generated.",
            "No internal gains are generated.",
            "No ventilation system is generated.",
            "No heating system is generated.",
            "No district-heating calibration is performed.",
        ],
    }

    METADATA_OUTPUT.write_text(
        json.dumps(
            metadata,
            indent=4,
            ensure_ascii=False,
            default=str,
        ),
        encoding="utf-8",
    )

    logger.info(
        "Metadata written: %s",
        METADATA_OUTPUT,
    )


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
        raise FileNotFoundError(
            "Metadata JSON was not created."
        )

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

    ensure_directories()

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
        "The generated model is a geometry/input starting point. "
        "It is not yet a physically complete or calibrated building model."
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
