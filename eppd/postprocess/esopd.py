
"""EnergyPlus ESO post-processing utilities."""

from __future__ import annotations

import logging
import re
from pathlib import Path

import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)


class ESOParser:
    """Read and parse EnergyPlus ESO output files."""

    def __init__(
        self,
        filepath: str | Path,
        year: int = 2012,
    ):
        self.filepath = Path(filepath)
        self.year = year

    def read(self) -> pd.DataFrame:
        """Read an ESO file and return its hourly data."""

        logger.debug("Reading ESO file: %s", self.filepath.name)

        try:
            content = self.filepath.read_text(encoding="utf-8")

            dictionary_marker = "End of Data Dictionary"
            data_marker = "End of Data"

            if dictionary_marker not in content:
                raise ValueError(
                    "Missing End of Data Dictionary marker"
                )

            if data_marker not in content:
                raise ValueError("Missing End of Data marker")

            header_section, remaining = content.split(
                dictionary_marker, 1
            )

            data_section = remaining.split(data_marker, 1)[0]

            columns = self._parse_header(header_section)

            dataframe = self._parse_data(
                data_section,
                columns,
                self.year,
            )

            logger.info(
                "Successfully parsed ESO: %d timesteps, %d variables",
                len(dataframe),
                len(dataframe.columns),
            )

            return dataframe

        except Exception as exc:
            raise ValueError(
                f"Failed to read ESO file {self.filepath}: {exc}"
            ) from exc

    def _parse_header(self, header: str) -> pd.DataFrame:
        """Parse ESO dictionary records and preserve EnergyPlus IDs."""

        records = []

        for line in header.splitlines():

            line = line.strip()

            if not line:
                continue

            parts = line.split(",", 3)

            if len(parts) < 3:
                continue

            try:
                record_id = int(parts[0].strip())
                field_count = int(parts[1].strip())
            except ValueError:
                continue

            if len(parts) == 4:
                zone = parts[2].strip()
                raw_value = parts[3].strip()
            else:
                zone = ""
                raw_value = parts[2].strip()

            # Remove comments such as !Hourly and !Monthly.
            raw_value = raw_value.split("!", 1)[0].strip()

            # Remove units such as [C], [J], [W].
            value = re.split(
                r"\s+\[[^\]]*\]",
                raw_value,
                maxsplit=1,
            )[0].strip()

            records.append(
                {
                    "n": record_id,
                    "fields": field_count,
                    "zone": zone,
                    "value": value,
                }
            )

        if not records:
            raise ValueError("No valid ESO dictionary records found")

        columns = pd.DataFrame(records)

        # Keep EnergyPlus dictionary IDs as the index.
        columns = columns.set_index("n", drop=False)

        logger.debug(
            "Parsed %d ESO dictionary records",
            len(columns),
        )

        return columns

    def _parse_data(
        self,
        data_section: str,
        columns: pd.DataFrame,
        year: int = 2012,
    ) -> pd.DataFrame:
        """Parse hourly ESO records and construct a datetime index."""

        # EnergyPlus hourly timestamp record:
        #
        # 2, day_of_simulation, month, day, DST,
        # hour, start_minute, end_minute, day_type
        #
        timestamp_pattern = (
            r"^2,\s*\d+,\s*(\d+),\s*(\d+),"
            r"\s*\d+,\s*(\d+),\s*([\d.]+),"
            r"\s*[\d.]+,\s*[A-Za-z]+"
        )

        timestamps = re.findall(
            timestamp_pattern,
            data_section,
            flags=re.MULTILINE,
        )

        if not timestamps:
            raise ValueError("No hourly timestamp data found")

        # Create timestamp DataFrame.
        ts_df = pd.DataFrame(
            timestamps,
            columns=[
                "month",
                "day",
                "hour",
                "minute",
            ],
        ).astype(float).astype(int)

        ts_df["year"] = year

        # EnergyPlus hour 1 represents the interval ending at 01:00.
        # Its interval start is 00:00.
        ts_df["hour"] = (ts_df["hour"] - 1) % 24

        datetimes = pd.to_datetime(
            ts_df[
                [
                    "year",
                    "month",
                    "day",
                    "hour",
                    "minute",
                ]
            ]
        )

        # Only single-value dictionary records are appropriate
        # for this hourly data parser.
        hourly_ids = set(
            columns.loc[
                columns["fields"] == 1,
                "n",
            ].astype(int)
        )

        records = []

        for line in data_section.splitlines():

            line = line.strip()

            if not line or line.startswith("2,"):
                continue

            parts = line.split(",")

            # Hourly single-value data records contain two fields.
            if len(parts) != 2:
                continue

            try:
                record_id = int(parts[0].strip())
                value = float(parts[1].strip())
            except ValueError:
                continue

            if record_id in hourly_ids:
                records.append((record_id, value))

        if not records:
            raise ValueError(
                "No hourly single-value records found"
            )

        eso_data = pd.DataFrame(
            records,
            columns=["record_id", "value"],
        )

        # Count occurrences of each variable.
        eso_data["hrs"] = (
            eso_data.groupby("record_id").cumcount()
        )

        # Reshape records into a wide DataFrame.
        eso_wide = eso_data.pivot(
            index="hrs",
            columns="record_id",
            values="value",
        )

        if len(eso_wide) != len(datetimes):
            raise ValueError(
                "Hourly timestamp/data mismatch: "
                f"{len(datetimes)} timestamps and "
                f"{len(eso_wide)} data rows. "
                "Check reporting frequencies and missing records."
            )

        eso_wide.index = datetimes
        eso_wide.index.name = "datetime"

        # Construct variable and zone column names.
        column_info = []

        for record_id in eso_wide.columns:

            if record_id not in columns.index:
                raise ValueError(
                    f"Missing dictionary definition for record "
                    f"{record_id}"
                )

            definition = columns.loc[record_id]

            column_info.append(
                (
                    definition["value"],
                    definition["zone"],
                )
            )

        eso_wide.columns = pd.MultiIndex.from_tuples(
            column_info,
            names=["variable", "zone"],
        )

        return eso_wide.sort_index(axis=1)


def read_eso(filepath, year=2012):
    """Compatibility function used by eppd.postprocess."""

    parser = ESOParser(filepath, year=year)

    return parser.read()


def changepoint_fit(X: np.ndarray, Y: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    r"""Fit a changepoint model to energy data for calibrated simulation.

    Fits a 5-parameter piecewise linear model with heating and cooling slopes:

        (xht_top,yht_top)                (xcl_top,ycl_top)
                        \              /
                         \            /
                          \__________/
          (xht_base,y_base)          (xcl_base,y_base)

    Inspired by: https://stackoverflow.com/a/70712007
    Retrieved 2026-02-08, License - CC BY-SA 4.0

    Args:
        X: Outdoor air drybulb temperatures (numpy array)
        Y: Energy usage values (numpy array)

    Returns:
        Tuple of (x_points, y_points) arrays defining the changepoint model:
            - x_points: [xht_top, xht_base, xcl_base, xcl_top]
            - y_points: [yht_top, y_base, y_base, ycl_top]

    Raises:
        ImportError: If scipy is not installed

    Example:
        >>> temps = np.array([0, 10, 20, 30, 40])
        >>> energy = np.array([100, 80, 50, 60, 90])
        >>> x_pts, y_pts = changepoint_fit(temps, energy)
        >>> # Use np.interp(temps, x_pts, y_pts) for predictions
    """
    # Lazy import - only required if using this function
    try:
        from scipy import optimize
    except ImportError as e:
        raise ImportError(
            "scipy is required for changepoint_fit. Install it with: pip install scipy"
        ) from e

    # Find initial guesses from extreme points
    xmin_ht_i = X.argmin()
    xmax_cl_i = X.argmax()

    xht_top = X[xmin_ht_i]
    yht_top = Y[xmin_ht_i]

    xcl_top = X[xmax_cl_i]
    ycl_top = Y[xmax_cl_i]

    # Initial guesses for base points (deadband region)
    xht_base, xcl_base = np.quantile([xht_top, xcl_top], [0.3, 0.6])
    y_base = np.quantile(Y, 0.5)

    def xyfunc(p):
        """Convert parameter vector to x,y point arrays."""
        xht_top, xht_base, xcl_base, xcl_top, y_base = p
        px = [xht_top, xht_base, xcl_base, xcl_top]
        py = [yht_top, y_base, y_base, ycl_top]
        return px, py

    def err(p):
        """Mean squared error between model and data."""
        px, py = xyfunc(p)
        Y2 = np.interp(X, px, py)
        return np.mean((Y - Y2) ** 2)

    # Optimize changepoint parameters
    r = optimize.minimize(
        err, x0=[xht_top, xht_base, xcl_base, xcl_top, y_base], method="Nelder-Mead"
    )

    return xyfunc(r.x)

