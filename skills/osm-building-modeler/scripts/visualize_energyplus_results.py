#!/usr/bin/env python3
"""Generate interactive 3D building and reference-style plots from DAS_Project EnergyPlus outputs."""
from __future__ import annotations
import argparse, json, sqlite3
from pathlib import Path
import numpy as np
import pandas as pd
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import seaborn as sns
from scipy import stats
import plotly.graph_objects as go

ROOT = Path(__file__).resolve().parents[3]
DEFAULT_SQL = ROOT / "skills/osm-building-modeler/output/energyplus_validation_complete/eplusout.sql"
DEFAULT_META = ROOT / "skills/osm-building-modeler/output/building_metadata.json"
DEFAULT_OUT = ROOT / "visualizations/energyplus_results"

PALETTE = {
    "Electricity": "#1f77b4", "District heating": "#ff7f0e",
    "Fans": "#1f77b4", "Lights": "#2ca02c", "Equipment": "#8c564b",
    "Cooling": "#ff7f0e", "Heating": "#d62728", "Gas": "#1f77b4",
}
sns.set_theme(style="whitegrid", context="notebook")
plt.rcParams.update({"figure.dpi": 130, "savefig.dpi": 190,
                     "axes.spines.top": False, "axes.spines.right": False,
                     "axes.titleweight": "regular"})


def save(fig, out: Path, name: str):
    out.mkdir(parents=True, exist_ok=True)
    p = out / f"{name}.png"
    fig.savefig(p, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    print(f"[saved] {p}")


def table_columns(con, table):
    return {r[1] for r in con.execute(f'PRAGMA table_info("{table}")')}


def read_energyplus_sql(sql_path: Path) -> pd.DataFrame:
    if not sql_path.exists():
        raise FileNotFoundError(f"EnergyPlus SQL file not found: {sql_path}")
    con = sqlite3.connect(sql_path)
    try:
        tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not {"ReportDataDictionary", "ReportData", "Time"}.issubset(tables):
            raise RuntimeError("Not a recognized EnergyPlus SQL database")

        dcols, tcols = table_columns(con, "ReportDataDictionary"), table_columns(con, "Time")
        warmup = " AND (t.WarmupFlag = 0 OR t.WarmupFlag IS NULL)" if "WarmupFlag" in tcols else ""

        # We remove the IsMeter restriction to capture *both* meters and variables (e.g. zone temperatures)
        sql = f'''SELECT t.Year,t.Month,t.Day,t.Hour,t.Minute,
                         d.KeyValue,d.Name,d.Units,d.IsMeter,d.ReportingFrequency,
                         rd.Value
                  FROM ReportData rd
                  JOIN ReportDataDictionary d USING (ReportDataDictionaryIndex)
                  JOIN Time t USING (TimeIndex)
                  WHERE d.ReportingFrequency='Hourly' {warmup}'''
        df = pd.read_sql_query(sql, con)
    finally:
        con.close()

    if df.empty:
        raise RuntimeError("No hourly records found.")

    base = pd.to_datetime(dict(year=df.Year, month=df.Month, day=df.Day), errors="coerce")
    hour = pd.to_numeric(df.Hour, errors="coerce").fillna(1).astype(int)
    minute = pd.to_numeric(df.Minute, errors="coerce").fillna(60).astype(int)
    df["datetime"] = base + pd.to_timedelta(hour - 1, unit="h") + pd.to_timedelta(minute, unit="m")
    df["value"] = pd.to_numeric(df.Value, errors="coerce")

    # Clean KeyValue: If it's a facility meter, key is usually 'Electricity:Facility'
    df["series"] = df.KeyValue.fillna("Facility") + " | " + df.Name
    df["kind"] = np.where(df.IsMeter.astype(str).isin(["1", "True", "true"]), "Meter", "Variable")
    df = df.dropna(subset=["datetime", "value"])
    return df[["datetime", "KeyValue", "Name", "Units", "kind", "ReportingFrequency", "value", "series"]]


def plot_3d_building(meta_path: Path, out: Path):
    """Generates an interactive OpenStudio-style Plotly 3D model."""
    if not meta_path.exists():
        print(f"[skip] 3D building: metadata missing: {meta_path}");
        return
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    coords = meta.get("footprint", {}).get("local_coordinates_m")
    floors = int(meta.get("building_estimates", {}).get("estimated_floor_count", 10))
    fh = float(meta.get("building_estimates", {}).get("estimated_floor_height_m", 3.15))

    if not coords or len(coords) < 3:
        print("[skip] 3D building: footprint missing.");
        return

    poly = np.asarray(coords, dtype=float)
    ztop = floors * fh

    fig = go.Figure()

    # 1. Ground footprint
    fig.add_trace(go.Scatter3d(
        x=np.append(poly[:, 0], poly[0, 0]), y=np.append(poly[:, 1], poly[0, 1]), z=np.zeros(len(poly) + 1),
        mode='lines', line=dict(color='black', width=4), name='Footprint'
    ))

    # 2. Floors and Walls
    for level in range(floors):
        z0, z1 = level * fh, (level + 1) * fh

        # Wall vertices
        x_vals, y_vals, z_vals = [], [], []
        for i in range(len(poly)):
            x1, y1 = poly[i]
            x2, y2 = poly[(i + 1) % len(poly)]
            x_vals.extend([x1, x2, x2, x1, x1, None])
            y_vals.extend([y1, y2, y2, y1, y1, None])
            z_vals.extend([z0, z0, z1, z1, z0, None])

        fig.add_trace(go.Scatter3d(
            x=x_vals, y=y_vals, z=z_vals,
            mode='lines', line=dict(color='#8c564b', width=2), name=f'Floor {level + 1}', showlegend=False
        ))

        # Roof / Floor plates
        fig.add_trace(go.Mesh3d(
            x=poly[:, 0], y=poly[:, 1], z=[z1] * len(poly),
            color='#d9d9d9', opacity=0.5, alphahull=-1, showlegend=False
        ))

        # Schematic Window bands
        for i in range(len(poly)):
            x1, y1 = poly[i]
            x2, y2 = poly[(i + 1) % len(poly)]
            dx, dy = x2 - x1, y2 - y1
            length = np.hypot(dx, dy)
            if length < 1: continue

            t0, t1 = .22, .78
            zz0 = z0 + .85
            zz1 = min(z1 - .45, z0 + 2.05)

            wx = [x1 + dx * t0, x1 + dx * t1, x1 + dx * t1, x1 + dx * t0, x1 + dx * t0]
            wy = [y1 + dy * t0, y1 + dy * t1, y1 + dy * t1, y1 + dy * t0, y1 + dy * t0]
            wz = [zz0, zz0, zz1, zz1, zz0]

            fig.add_trace(go.Scatter3d(
                x=wx, y=wy, z=wz,
                mode='lines', line=dict(color='#56b4e9', width=3), showlegend=False
            ))

    fig.update_layout(
        title=f"Fjällgatan 32, Borås — Interactive 3D Model<br><sup>{floors} floors × {fh:.2f} m (schematic windows)</sup>",
        scene=dict(
            xaxis_title="Local X (m)",
            yaxis_title="Local Y (m)",
            zaxis_title="Height (m)",
            aspectmode='data'
        ),
        margin=dict(l=0, r=0, b=0, t=50),
        showlegend=False
    )

    # Save as Interactive HTML
    out.mkdir(parents=True, exist_ok=True)
    html_path = out / "Building_3D_Model.html"
    fig.write_html(html_path)
    print(f"[saved] {html_path} (Open this in a browser to rotate/zoom!)")

    # Save as static PNG fallback
    fig.write_image(out / "Building_3D_Model.png")


def plot_energy_heatmap(df, out):
    # Prefer Facility meters (Electricity, DistrictHeating, etc.)
    meter_df = df[df.kind == "Meter"]
    if meter_df.empty:
        print("[skip] Energy_HeatMap: no meters.")
        return

    # Get top unique meters (Ignoring aliases like Plant/End-uses)
    unique_meters = [m for m in meter_df.Name.unique() if ":" in m and "Facility" in m]
    if not unique_meters:
        unique_meters = meter_df.Name.unique()[:2]

    fig, axes = plt.subplots(len(unique_meters), 1, figsize=(15, 4 * len(unique_meters)), squeeze=False)

    for ax, meter in zip(axes.flatten(), unique_meters):
        subset = meter_df[meter_df.Name == meter]
        # Pivot to matrix: Y=hour, X=day
        subset = subset.copy()
        subset["day"] = subset.datetime.dt.strftime("%Y-%m-%d")
        subset["hour"] = subset.datetime.dt.hour

        piv = subset.pivot_table(index="hour", columns="day", values="value", aggfunc="mean")
        piv = piv.reindex(range(24))

        # Sort columns chronologically
        piv = piv.reindex(sorted(piv.columns), axis=1)

        im = ax.imshow(piv.values, aspect="auto", origin="lower", cmap="Spectral_r", interpolation="nearest")
        ax.set_yticks(range(0, 24, 2))
        ax.set_yticklabels([f"{h:02d}:00" for h in range(0, 24, 2)])

        step = max(1, len(piv.columns) // 12)
        ax.set_xticks(range(0, len(piv.columns), step))
        ax.set_xticklabels(piv.columns[::step], rotation=45, ha="right")

        ax.set_title(f"Hourly Heatmap — {meter}")
        fig.colorbar(im, ax=ax, label=f"Energy ({subset.Units.iloc[0]})", pad=.01)

    fig.tight_layout()
    save(fig, out, "Energy_HeatMap")


def plot_monthly_meter_energy(df, out):
    d = df[df.kind == "Meter"].copy()
    if d.empty:
        print("[skip] MonthlyEnergyByMeter: no meters.")
        return

    # Only keep primary facility meters to avoid double counting
    d = d[d.Name.str.contains("Facility", na=False)]

    d["month"] = d.datetime.dt.strftime("%Y-%m")

    # Pivot WITHOUT filtering by common unit. This preserves Electricity and Heating.
    monthly = d.pivot_table(index="month", columns="Name", values="value", aggfunc="sum").fillna(0)

    # Sort chronologically
    monthly = monthly.sort_index()

    fig, ax = plt.subplots(figsize=(13, 6))
    monthly.plot(kind="bar", stacked=False, ax=ax, edgecolor="black", linewidth=.3)

    ax.set_title("Monthly Facility Meter Consumption (Electricity vs Heating)")
    ax.set_xlabel("Month")
    ax.set_ylabel("Energy (J)")
    ax.tick_params(axis="x", rotation=45)
    ax.legend(title="Facility Meter", bbox_to_anchor=(1.02, 1), loc="upper left")

    save(fig, out, "MonthlyEnergyByMeter")


def plot_boxplot(df, out):
    # Only use facility meters and variables (e.g. Zone Temp) for a richer distribution
    d = df[df.kind == "Meter"].copy()
    if d.empty: return

    # Filter to unique facility meters
    d = d[d.Name.str.contains("Facility", na=False)]
    if d.empty: return

    d["system"] = d.Name.astype(str)

    fig, ax = plt.subplots(figsize=(10, 5))
    sns.boxplot(data=d, x="system", y="value", color="white", showfliers=False, ax=ax,
                boxprops={"edgecolor": "#1f77b4"}, whiskerprops={"color": "#1f77b4"})

    sns.stripplot(data=d, x="system", y="value", color="#d62728", alpha=.30, size=2.3, jitter=.2, ax=ax)

    ax.set_title("Energy distribution by Facility Meter")
    ax.set_xlabel("")
    ax.set_ylabel("Energy (J)")
    ax.tick_params(axis="x", rotation=25)
    save(fig, out, "BoxPlot")


def plot_weekday_area(df, out):
    d = df[df.kind == "Meter"].copy()
    d = d[d.Name.str.contains("Facility", na=False)]

    if d.empty: return

    d["hour"] = d.datetime.dt.hour
    d["day_type"] = np.where(d.datetime.dt.dayofweek >= 5, "Weekend", "Weekday")

    p = d.pivot_table(index=["day_type", "hour"], columns="Name", values="value", aggfunc="mean")

    fig, axes = plt.subplots(1, 2, figsize=(13, 6), sharey=True)

    for ax, typ in zip(axes, ["Weekday", "Weekend"]):
        try:
            block = p.xs(typ, level=0).reindex(range(24)).interpolate().fillna(0)
        except KeyError:
            continue

        cols = list(block.columns)
        colors = [PALETTE.get(c, plt.get_cmap("tab10")(i % 10)) for i, c in enumerate(cols)]

        ax.stackplot(block.index, *[block[c].values for c in cols], labels=cols, colors=colors, alpha=.98)
        ax.set_title(typ)
        ax.set_xlabel("Hour")
        ax.set_xlim(0, 23)

    axes[0].set_ylabel("EnergyPlus Meter Value (Joules)")
    fig.legend(loc="center right", bbox_to_anchor=(1.02, .5))
    fig.suptitle("Facility Hourly Profile (Electricity + Heating)")
    fig.tight_layout(rect=[0, 0, .86, .95])
    save(fig, out, "WeekdayAreaPlot")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sql", type=Path, default=DEFAULT_SQL)
    ap.add_argument("--metadata", type=Path, default=DEFAULT_META)
    ap.add_argument("--output-dir", type=Path, default=DEFAULT_OUT)
    args = ap.parse_args()

    out = args.output_dir.resolve()
    out.mkdir(parents=True, exist_ok=True)

    print(f"[read] Reading SQL: {args.sql}")
    df = read_energyplus_sql(args.sql)

    # Save long format
    df.to_csv(out / "energyplus_hourly_long.csv", index=False)

    # Plot generation
    plot_3d_building(args.metadata, out)
    plot_monthly_meter_energy(df, out)
    plot_boxplot(df, out)
    plot_energy_heatmap(df, out)
    plot_weekday_area(df, out)

    print(f"\nDone! Outputs saved to: {out}")


if __name__ == "__main__":
    main()