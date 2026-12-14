 <div align="center">

# 🏙️ Data Analytics for Peak Load Stabilization in District Heating Networks (DAS)

### Intelligent Building Energy Simulation · Data Analytics · Energy Optimization

**An open-source, Python-powered research project combining EnergyPlus, EPPD, OpenStreetMap (OSM), and data-driven analysis to investigate building energy performance and district heating systems.**

<br/>

[![Python](https://img.shields.io/badge/Python-3.x-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://www.python.org/)
[![EnergyPlus](https://img.shields.io/badge/EnergyPlus-26.1-FF6F00?style=for-the-badge)](https://energyplus.net/)
[![Pandas](https://img.shields.io/badge/Pandas-Data%20Analysis-150458?style=for-the-badge&logo=pandas&logoColor=white)](https://pandas.pydata.org/)
[![OpenStreetMap](https://img.shields.io/badge/OpenStreetMap-Geospatial-7EBC6F?style=for-the-badge&logo=openstreetmap&logoColor=white)](https://www.openstreetmap.org/)
[![License](https://img.shields.io/badge/License-See%20Repository-blue?style=for-the-badge)](LICENSE)

<br/>

**🔬 Research · 🐍 Python Automation · ⚡ Energy Simulation · 🏢 Building Analytics · 🌍 Geospatial Modeling**

</div>

---

## 📑 Table of Contents

<details open>
<summary><b>Explore the project documentation</b></summary>

- [🌍 About the Project](#-about-the-project)
- [🚀 Key Features](#-key-features)
- [🛠️ Technology Stack](#️-technology-stack)
- [📦 Installation](#-installation)
- [⚙️ EPPD: EnergyPlus Post-Processing and Data Analysis](#️-eppd-energyplus-post-processing-and-data-analysis)
  - [Overview](#overview)
  - [Core API](#core-api)
  - [Terminology](#eppd-terminology)
  - [IDF Manipulation](#1-idf-manipulation)
  - [HVAC System Creation](#2-hvac-system-creation)
  - [Simulation Scenarios](#-simulation-scenarios)
  - [Batch Simulation](#3-batch-simulation)
  - [Post-processing](#4-post-processing)
  - [Parametric Studies](#5-parametric-study)
- [🤖 AI-Assisted Development](#-ai-assisted-development)
- [▶️ Running EnergyPlus Simulations](#️-running-energyplus-simulations)
- [🗺️ OpenStreetMap Building Modeler](#️-openstreetmap-building-modeler)
- [📊 Results and Visualizations](#-results-and-visualizations)
- [🏢 Interactive 3D Building Model](#-interactive-3d-building-model)
- [📁 Project Structure](#-project-structure)
- [🎯 Research and Development](#-research-and-development)

</details>

---

# 🌍 About the Project

<div align="justify">

**Data Analytics for Peak Load Stabilization in District Heating Networks (DAS)** is a research-oriented project focused on building energy simulation, district heating analysis, and data-driven investigation of building energy consumption.

The project integrates **EnergyPlus (E+)** with Python-based automation to support building model manipulation, HVAC system generation, batch simulation, parametric analysis, and visualization of simulation results.

It also incorporates **OpenStreetMap (OSM)** and Python geospatial tools to generate building models from real-world geographical data, enabling the investigation of building characteristics and energy performance using geographically informed models.

The overall workflow combines building simulation, geospatial modeling, data processing, and visualization into a reproducible research environment.

</div>

<div align="center">

**From real-world building footprints to energy simulation and data-driven insights.**

</div>

---

# 🚀 Key Features

| Feature | Description |
|:---|:---|
| 🏢 **Building Modeling** | Generate EnergyPlus building models using OpenStreetMap building footprints. |
| ⚡ **Energy Simulation** | Execute EnergyPlus simulations programmatically through Python. |
| 🐍 **EPPD Library** | Manipulate IDF files and process EnergyPlus outputs using Pandas. |
| 🔧 **HVAC Automation** | Generate HVAC systems and central plant configurations programmatically. |
| 🔄 **Batch Processing** | Run multiple simulation scenarios concurrently. |
| 📈 **Parametric Analysis** | Investigate the effects of building parameters and weather conditions. |
| 📊 **Data Visualization** | Generate energy consumption plots, heatmaps, and comparative analyses. |
| 🌍 **Geospatial Integration** | Use OSM building footprints and geocoding for geographically informed modeling. |
| 🤖 **AI-Assisted Workflows** | Generate EPPD scripts from natural-language descriptions using Claude skills. |
| 🔬 **Reproducible Research** | Support transparent, repeatable, and data-centric simulation workflows. |

---

# 🛠️ Technology Stack

<div align="center">

| Category | Technologies |
|:---|:---|
| Programming | Python |
| Building Simulation | EnergyPlus 26.1 |
| Data Processing | Pandas, NumPy |
| Data Storage | SQLite, Parquet |
| Geospatial Data | OpenStreetMap, Python geocoding tools |
| Building Models | IDF, EPW, ESO, SQL, XML |
| Visualization | Matplotlib, interactive 3D visualization |
| AI Integration | Claude Skills |
| Development | Git, GitHub, Virtual Environments |

</div>

---

# 📦 Installation

## 1. Install EPPD

EPPD is an open-source Python library for programmatic manipulation of EnergyPlus IDF files, concurrent execution of simulations, and processing simulation outputs.

```bash
pip install eppd
```

## 2. Install EnergyPlus

EnergyPlus must be installed separately.

Download it from the official website:

🔗 [EnergyPlus – Official Download](https://energyplus.net/)

## 3. Configure EnergyPlus

Copy `eppd/eppd.toml` into your working project directory.

Update the `energyplus_location` setting to point to your EnergyPlus executable.

**Example configuration:**

```toml
[energyplus]

# Linux
energyplus_location = "/usr/local/EnergyPlus-26-1-0/energyplus"

# macOS
# energyplus_location = "/Applications/EnergyPlus-26-1-0/energyplus"

# Windows
# energyplus_location = "C:/EnergyPlusV26-1-0/energyplus.exe"
```

---

# ⚙️ EPPD: EnergyPlus Post-Processing and Data Analysis

## Overview

**EPPD** stands for **EnergyPlus Post-Processing and Data Analysis**.

It is an open-source Python library designed to simplify EnergyPlus simulation workflows through programmatic IDF manipulation, HVAC generation, parallel simulations, and structured post-processing.

The library loads EnergyPlus IDF models into a Pandas MultiIndex Series and returns simulation outputs as Pandas DataFrames.

### Core capabilities

- Vectorized parameter manipulation.
- Queryable IDF data using Pandas indexing.
- Template-driven HVAC system generation.
- Parallel batch simulations.
- Data-centric post-processing workflows.
- Transparent and repeatable analysis.
- LLM-assisted workflow generation.

## Core API

A single import exposes the functionality needed for a complete simulation workflow.

```python
from eppd import *
```

| Category | Functions |
|:---|:---|
| 🧩 Core | `read_idf`, `Eidx`, `Sobj`, `apnd` |
| 🔧 Systems | `createsys`, `PlantConfig`, `pltsys`, `dhwsys` |
| ⚡ Simulation | `run_batch`, `setup_param_db`, `run_parametric`, `runs_to_parquet` |
| 📊 Post-processing | `read_xml`, `read_eso`, `get_batch_xml`, `get_batch_eso` |

## EPPD Terminology

| Name | Full Meaning | Purpose |
|:---|:---|:---|
| `Eidx` | Energy Index | Identifies and accesses EnergyPlus model parameters, such as Lighting Power Density (LPD) and Equipment Power Density (EPD). |
| `Sobj` | Simulation Object | Represents simulation data or settings. |
| `read_eso` | Read EnergyPlus Simulation Output | Reads and parses EnergyPlus ESO output files into Pandas DataFrames. |

---

## 1. IDF Manipulation

Load an EnergyPlus IDF file and modify building parameters programmatically.

```python
model = read_idf('building.idf')

# Modify parameters, including conversion from IP to SI units
model[Eidx.lpd.get()] = Eidx.lpd.ip(1.0)

model[Eidx.economizer.get()] = 'differentialenthalpy'

model[Eidx.blddir.get()] = 90

# Regex-based search of IDF objects
model[Eidx.fanstatic.get('supply.*')] = Eidx.fanstatic.ip(3.5)

# Write updated IDF and append desired output objects
model.write_idf(
    'modified.idf',
    apnd([Sobj.allsummary, Sobj.sysoa])
)
```

**What this enables:**

- Change lighting and equipment power densities.
- Modify economizer configurations.
- Rotate building orientation.
- Update multiple matching IDF objects using regular expressions.
- Export modified building models with selected output objects.

---

## 2. HVAC System Creation

HVAC systems are defined through a zone-assignment DataFrame, allowing entire system layouts to be generated programmatically.

```python
model = read_idf('building.idf')

# Build zone-system assignment table
sysdf = pd.DataFrame(
    index=model[Eidx.znames.get()].index
)

sysdf['sname'] = 'vav_ahu'
sysdf['airloop'] = 'chw_hw_vav'
sysdf['zonesys'] = 'vavhw'
sysdf['fan'] = 'hvacoperationschd'

# Create system with central plant
cp = PlantConfig(
    hw=pltsys.boiler,
    chw=pltsys.aircooledchiller
)

new_model = createsys(model, sysdf, cp=cp)

new_model.write_idf(
    'modified_hvac.idf',
    apnd([Sobj.allsummary, Sobj.sysoa])
)
```

### Air Loop Configuration

The air loop is defined using a simple string format:

```text
[cooling coil]_[heating coil]_[system type]
```

| Cooling | Heating | System Type |
|:---|:---|:---|
| `chw` – Chilled Water | `hw` – Hot Water | `vav` – Variable Air Volume |
| `dx` – Direct Expansion | `ng` – Natural Gas | `cv` – Constant Volume |
| | `el` – Electric | `doas` – Dedicated Outdoor Air System |
| | `hp` – Heat Pump | `vrfdoas` – VRF with DOAS |

### Zone System Configuration

Zone systems use a separate string format:

```text
[Air distribution type]_[Optional baseboard type]
```

**Available air distribution options:**

`cv`, `vavhw`, `vavel`, `fcu`, `cb`, `ahp`, `whp`, `vrf`, `ptac`, `pthp`, `uhel`, `uhhw`

**Optional baseboard configurations:**

- `_bhw` – Hot water baseboard.
- `_bel` – Electric baseboard.

---

# 🔬 Simulation Scenarios

The DAS_Project includes three EnergyPlus simulation scenarios for comparative building energy analysis.

<details open>
<summary><b>📌 Scenario 1 – Baseline</b></summary>

**Reference Building Scenario**

The original building model with its standard lighting and electrical equipment settings.

This scenario provides the reference against which alternative simulation configurations can be compared.

</details>

<details>
<summary><b>💡 Scenario 2 – LPD_reduced</b></summary>

**Lighting Power Density Reduced by 20%**

The original lighting power density is multiplied by 0.8.

```python
LPD_new = LPD_original * 0.8
```

This represents an 80% remaining lighting power density level.

</details>

<details>
<summary><b>⚡ Scenario 3 – EPD_1WSF</b></summary>

**Equipment Power Density Set to 1 Watt per Square Foot**

```text
EPD = 1 W/ft²
```

Approximately equivalent to:

```text
10.764 W/m²
```

</details>

### Abbreviations

| Abbreviation | Meaning |
|:---|:---|
| LPD | Lighting Power Density |
| EPD | Equipment Power Density |
| WSF | Watt per Square Foot (W/ft²) |

---

## 3. Batch Simulation

Define multiple simulation cases using a dictionary containing IDF models and weather files.

```python
cases = {
    'baseline': ('baseline.idf', 'Chicago.epw'),
    'eem1':     ('eem1.idf', 'Chicago.epw'),
    'eem2':     ('eem2.idf', 'Chicago.epw')
}

# Execute batch simulations
run_batch(cases)
```

**Why batch simulation?**

Instead of running individual simulations manually, multiple building configurations can be executed through a single Python workflow.

---

## 4. Post-processing

### XML Output Analysis

Parse EnergyPlus XML outputs and retrieve energy performance indicators as Pandas DataFrames.

```python
# Read simulation XML output
xml = read_xml('baseline.xml')

# Extract energy performance indicators
eui = xml.get_eui()
energy = xml.get_end_use_energy()
unmet = xml.get_unmet_hours()

# Compare all batch simulation results
res = get_batch_xml(cases)

print(res.eui)
print(res.eui_dist)
print(res.unmet_hours)
```

**Available analysis:**

| Function | Description |
|:---|:---|
| `get_eui()` | Site Energy Use Intensity (kBtu/ft²) |
| `get_end_use_energy()` | Energy consumption by end use and fuel |
| `get_unmet_hours()` | Unmet heating and cooling hours |
| `get_batch_xml()` | Comparative analysis across simulation cases |

### ESO Output Analysis

Load EnergyPlus ESO outputs into Pandas DataFrames and visualize the simulation results.

```python
eso = read_eso('basecase.eso')

eso.plot(
    style="+",
    subplots=True
)

plt.show()
```

---

## 5. Parametric Study

Investigate building performance across different building parameters, IDF models, and climate zones.

The EPPD parametric workflow supports systematic parameter combinations and resumable simulation execution.

```python
# Define parameter ranges
wallins = pd.DataFrame({
    'insulation_thickness': np.linspace(0.5, 12, 4)
}).apply(Eidx.insulation_thickness.ip)

lpd = pd.DataFrame({
    'lpd': [1.5, 1.0, 0.6]
}).apply(Eidx.lpd.ip)

idffile = pd.DataFrame({
    'idffile': ['building_template.idf']
})

weather = pd.DataFrame({
    'weather': [
        'Chicago.epw',
        'Phoenix.epw',
        'Miami.epw'
    ]
})

# Stack measures and cross with locations
params = crosspar([
    joinpar([wallins, lpd]),
    idffile,
    weather
])

# Predefine output columns
# The default parser is get_standard_results.
# Its returned keys must exist as columns before execution.
for col in [
    'EUI',
    'InteriorLights_Electricity',
    'Cooling_Electricity',
    'Heating_NaturalGas'
]:
    params[col] = np.nan

# Map parameter columns to IDF fields
pardict = {
    'insulation_thickness':
        Eidx.insulation_thickness.get('wall insulation'),

    'lpd':
        Eidx.lpd.get()
}

# Set up the database
setup_param_db('study.db', params)

# Run parametric simulations
# Completed runs are preserved if execution is interrupted.
run_parametric('study.db', pardict)

# Export and analyse results
runs_to_parquet('study.db')

results = pd.read_parquet('study.parquet')

print(
    results.groupby('weather')['EUI'].mean()
)
```

**Parametric workflow advantages:**

- Explore multiple building configurations.
- Evaluate insulation and lighting parameters.
- Compare different weather conditions.
- Preserve completed runs when interrupted.
- Export structured results to Parquet.
- Perform comparative analysis using Pandas.

---

# 🤖 AI-Assisted Development

## Claude Integration – EPPD Modeler Skill

The `skills/` folder contains a Claude skill designed to generate EPPD scripts from natural-language descriptions.

This integration helps developers translate simulation objectives into Python-based EnergyPlus workflows.

### Installation

Copy the `skills/` folder into the `.claude/` directory of your working project.

**Expected directory structure:**

```text
your_project/
│
└── .claude/
    └── skills/
        └── eppd-modeler/
```

Once configured, Claude can use the EPPD API knowledge to generate complete simulation scripts based on descriptions of the intended workflow.

---

# ▶️ Running EnergyPlus Simulations

The following commands demonstrate how to execute the three main DAS_Project simulation scenarios.

## Step 1 – Activate the Project Environment

```bash
cd ~/Desktop/DAS_Project

# Activate virtual environment
source .venv/bin/activate

# Configure Python module path
export PYTHONPATH="$PWD"
```

## Step 2 – Verify EnergyPlus Installation

```bash
/Applications/EnergyPlus-26-1-0/energyplus --version
```

## Step 3 – Run All Three Simulation Scenarios

```bash
python skills/eppd-modeler/scripts/case_template.py
```

## Step 4 – Generate Reference Visualizations

```bash
cd ~/Desktop/DAS_Project

source .venv/bin/activate

export PYTHONPATH="$PWD"

python visualize_reference_plots.py \
    --data-dir results \
    --eso-dir . \
    --output-dir visualizations/reference_plots
```

---

# 🗺️ OpenStreetMap Building Modeler

## From Real-World Building Footprints to EnergyPlus Models

The **OSM Building Modeler** extends the DAS_Project by incorporating geospatial building data from OpenStreetMap (OSM).

It uses Python-based geospatial processing and building footprint information to generate EnergyPlus building models.

The workflow connects real-world geographical information with building energy simulation.

### Core workflow

```text
     🌍 OpenStreetMap
             │
             ▼
     📍 Geocoding & Location
             │
             ▼
     🏢 Building Footprint Extraction
             │
             ▼
     📐 Geospatial Processing
             │
             ▼
     🏗️ EnergyPlus IDF Generation
             │
             ▼
     ⚡ EnergyPlus Simulation
             │
             ▼
     📊 Results & Visualization
```

## 1. Generate an OSM Building Model

Navigate to the project directory and activate the virtual environment.

```bash
cd ~/Desktop/DAS_Project

source .venv/bin/activate
```

Run the OSM building generator:

```bash
PYTHONPATH="$PWD" python \
skills/osm-building-modeler/generate_osm_building.py
```

The generator creates an EnergyPlus building model using the available OSM building data and configured modeling assumptions.

## 2. Run OSM-Based EnergyPlus Simulations

Create the simulation output directory:

```bash
mkdir -p \
skills/osm-building-modeler/output/energyplus_visualization_run
```

Execute EnergyPlus:

```bash
/Applications/EnergyPlus-26-1-0/energyplus \
  -w skills/eppd-modeler/export/SWE_VG_Dalsjofors.025361_TMYx.2011-2025.epw \
  -d skills/osm-building-modeler/output/energyplus_visualization_run \
  skills/osm-building-modeler/output/Swedish_Apartment_Building.idf
```

This executes the generated building model using the configured Swedish weather file.

## 3. Generate Plots and Figures

After a successful simulation, generate visualizations from the EnergyPlus SQL results.

```bash
PYTHONPATH="$PWD" python \
skills/osm-building-modeler/scripts/visualize_energyplus_results.py \
  --sql skills/osm-building-modeler/output/energyplus_visualization_run/eplusout.sql \
  --metadata skills/osm-building-modeler/output/building_metadata.json \
  --output-dir visualizations/energyplus_results
```

---

# 📊 Results and Visualizations

The following figures illustrate the data analysis and visualization capabilities developed within the DAS_Project.

The visualizations provide different perspectives on simulated building energy performance, including temporal patterns, correlations, monthly energy consumption, and hourly variations.

## 1. 📅 Weekly and Daily Area Plot

Visualizes energy-related patterns across weekly and daily periods.

![Weekly and Daily Area Plot](https://github.com/user-attachments/assets/2937cdc1-0d27-43b2-82a0-a515b7d0f66f)

---

## 2. 🔥 Heatmap Correlations Plot

Provides a visual representation of correlations between analyzed variables.

![Heatmap Correlations Plot](https://github.com/user-attachments/assets/f22d55ba-9e93-4f7f-af7d-2e3c20e1f3ed)

---

## 3. ⚡ Monthly Energy by Meter

Displays monthly energy consumption grouped by EnergyPlus meter.

![Monthly Energy by Meter](https://github.com/user-attachments/assets/5274a09f-98b0-4159-8879-279dceca9d51)

---

## 4. 🕒 Hourly Heatmap Plot

Illustrates hourly patterns and variations in the simulated energy data.

![Hourly Heatmap Plot](https://github.com/user-attachments/assets/536e1533-bc6e-455f-8c80-305197c4424a)

---

# 🏢 Interactive 3D Building Model

One of the important extensions of the DAS_Project is the generation of an interactive 3D building model from OpenStreetMap-derived building information.

The model can be opened and rotated in a web browser, providing a spatial representation of the modeled building.

![Interactive 3D Building Model](https://github.com/user-attachments/assets/2148a9b4-a677-4fa1-a276-e38d266727b2)

---

# 🗺️ Geospatial Building Footprints

The OSM workflow also supports visualization of real-world building footprints, providing geographical context for building model generation.

## 1. Fjällgatan 32 – Building Footprints

![Fjällgatan 32 Building Footprints](https://github.com/user-attachments/assets/018d9a80-e727-4b0f-a101-d93e95b4d80f)

## 2. Borås – Building Footprints

![Borås Building Footprints](https://github.com/user-attachments/assets/6758c451-7ed6-4db7-b32b-dd83af7a30a7)

---

# 📁 Project Structure

The following is a simplified overview of the main project components and workflows.

```text
DAS_Project/
│
├── skills/
│   │
│   ├── eppd-modeler/
│   │   ├── scripts/
│   │   │   └── case_template.py
│   │   ├── export/
│   │   └── ...
│   │
│   └── osm-building-modeler/
│       ├── generate_osm_building.py
│       ├── scripts/
│       │   └── visualize_energyplus_results.py
│       ├── output/
│       │   ├── Swedish_Apartment_Building.idf
│       │   └── building_metadata.json
│       └── ...
│
├── visualizations/
│   ├── reference_plots/
│   └── energyplus_results/
│
├── results/
│
├── visualize_reference_plots.py
│
├── .venv/
│
└── README.md
```

*Note: This is a simplified documentation view, not an exhaustive listing of every repository file.*

---

# 🎯 Research and Development

The DAS_Project brings together several complementary areas of research and development:

| Research Area | Project Contribution |
|:---|:---|
| 🏢 Building Energy Modeling | Generate and manipulate EnergyPlus building models. |
| ⚡ District Heating | Investigate heating demand and building energy consumption. |
| 🌍 Geospatial Modeling | Integrate real-world OSM building footprint information. |
| 📊 Data Analytics | Process and visualize simulation outputs. |
| 🔬 Parametric Simulation | Evaluate different building parameters and scenarios. |
| 🤖 AI-Assisted Workflows | Explore natural-language-driven simulation script generation. |

The overall objective is to develop a reproducible and extensible environment for investigating building energy performance and supporting data-driven analysis of district heating networks.

---

<div align="center">

# 🌱 Turning Building Data into Energy Insights

**DAS_Project**

*Building Simulation · Geospatial Intelligence · Data Analytics · Energy Research*

<br/>

⭐ **If you find this project interesting, consider starring the repository and following its development.**

<br/>

[⬆️ Back to Top](#-data-analytics-for-peak-load-stabilization-in-district-heating-networks-das)

</div>
