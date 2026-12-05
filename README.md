

# **_Data analytics for peak load stabilization in district heating networks (DAS)_.**

# **_EnergyPlus(E+) Using Python_.**
 
                         

# EPPD : stands for EnergyPlus Post-Processing and Data analysis.

An open-source Python library for programmatic manipulation of EnergyPlus IDF files, concurrent execution of multiple EnergyPlus simulations, and processing simulation outputs.

The library loads EnergyPlus IDF models into a pandas MultiIndex Series and returns EnergyPlus outputs as pandas DataFrames.

## Features

- Vectorized parameter manipulation
- Queryable IDF data using pandas indexing
- Template-driven HVAC system generation
- Parallel batch simulations
- Data-centric post-processing workflows
- Transparent and repeatable analysis
- LLM-assisted workflow generation

---

## Installation

```bash
pip install eppd
```

Requires a separate installation of EnergyPlus.

**Configure EnergyPlus location:**

1. Copy [`eppd/eppd.toml`] to your project directory.
2. Update `energyplus_location` in `eppd.toml` to the full path of EnergyPlus executable. Examples:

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

## Overview

```python
from eppd import *
```

A single import exposes everything needed for a full simulation workflow:

| Category | Functions |
|---|---|
| **Core** | `read_idf`, `Eidx`, `Sobj`, `apnd` |
| **Systems** | `createsys`, `PlantConfig`, `pltsys`, `dhwsys` |
| **Simulation** | `run_batch`, `setup_param_db`, `run_parametric`, `runs_to_parquet` |
| **Post-processing** | `read_xml`, `read_eso`, `get_batch_xml`, `get_batch_eso` |


##     Name	Full text /     meaning	Purpose

Eidx	Energy Index : 	      Used to identify and access EnergyPlus model parameters, such as lighting power density (LPD) and equipment power density (EPD).

Sobj	Simulation Object :   Refers to an object representing simulation data or settings.

read_eso : 	                  Read EnergyPlus ESO (EnergyPlus Simulation Output) file	Reads and parses EnergyPlus simulation output into a Pandas DataFrame.


---

## Workflows

### 1. IDF Manipulation

Load an IDF file and modify parameters:

```python
model = read_idf('building.idf')

# Modify parameters (Including converting from IP to SI units)
model[Eidx.lpd.get()] = Eidx.lpd.ip(1.0)          # set lighting power density to 1.0 W/sqft
model[Eidx.economizer.get()] = 'differentialenthalpy' # Modify economizer type
model[Eidx.blddir.get()] = 90                       # Rotate 90 degrees

# Regex based search of IDF objects.
model[Eidx.fanstatic.get('supply.*')] = Eidx.fanstatic.ip(3.5)  # set fan static of all fans with "supply" in its name

# Write updated IDF and append desired output objects
model.write_idf('modified.idf', apnd([Sobj.allsummary, Sobj.sysoa]))
```

---

### 2. HVAC System Creation

HVAC systems are defined through a zone-assignment DataFrame,
allowing entire system layouts to be generated programmatically.

```python
model = read_idf('building.idf')

# Build zone-system assignment table
sysdf = pd.DataFrame(index=model[Eidx.znames.get()].index)
sysdf['sname']   = 'vav_ahu'          # zones assigned to same system name share the air loop
sysdf['airloop'] = 'chw_hw_vav'       # VAV air loop with chilled water and hot water coils
sysdf['zonesys'] = 'vavhw'            # VAV with hot water reheat
sysdf['fan']     = 'hvacoperationschd' # assign system fan schedule.

# Create system with central plant
cp = PlantConfig(hw=pltsys.boiler, chw=pltsys.aircooledchiller) # central plant with hot water boiler and air cooled chiller
new_model = createsys(model, sysdf, cp=cp)
new_model.write_idf('modified_hvac.idf', apnd([Sobj.allsummary, Sobj.sysoa]))
```

**Air loop format:**

Air loop is defined with a simple set of strings.

`[cooling coil]_[heating coil]_[system type]`

| Cooling | Heating | System type |
|---|---|---|
| `chw` chilled water | `hw` hot water | `vav` variable air volume |
| `dx` direct expansion | `ng` natural gas | `cv` constant volume |
| | `el` electric | `doas` dedicated OA system |
| | `hp` heat pump | `vrfdoas` VRF with DOAS |

**Zone systems:**

Zone systems are defined using a separate system string:

`[Air distribution type]_[Optional baseboard type]`

Air distribution options: `cv`, `vavhw`, `vavel`, `fcu`, `cb`, `ahp`, `whp`, `vrf`, `ptac`, `pthp`, `uhel`, `uhhw`
Baseboard options: `_bhw` or `_bel` to add a hot water or electric baseboard.

---
## Simulation Scenarios

DAS_Project EnergyPlus simulations, the scenario names mean:

1. Baseline – Reference Building Scenario. The original building model with its standard lighting and electrical equipment settings.

2. LPD_reduced – Lighting Power Density Reduced by 20%. The original lighting power density is multiplied by 0.8 (an 80% remaining level).

3. EPD_1WSF – Equipment Power Density set to 1 Watt per Square Foot (W/ft²). This converts to approximately 10.764 W/m².

Abbreviations:
- LPD = Lighting Power Density.
- EPD = Equipment Power Density.
- WSF = Watt per Square Foot (W/ft²).


### 3. Batch Simulation

Define simulation cases to run using a dictionary with idf file and weather file.

```python
cases = {
    'baseline': ('baseline.idf', 'Chicago.epw'),
    'eem1':     ('eem1.idf',     'Chicago.epw'),
    'eem2':     ('eem2.idf',     'Chicago.epw'),
}


run_batch(cases)

```

---

### 4. Post-processing

Parse EnergyPlus XML outputs and return as Pandas dataframe:

```python
# after run_batch library copies the xml output to <case_name>.xml)
xml = read_xml('baseline.xml')
eui     = xml.get_eui()               # Site EUI kBtu/sqft
energy  = xml.get_end_use_energy()    # DataFrame by end use and fuel
unmet   = xml.get_unmet_hours()       # Unmet heating and cooling hours

# Loads all xml outputs from batch simulation to compare results (operates on the case names)
res = get_batch_xml(cases)
print(res.eui)          # EUI by case
print(res.eui_dist)     # EUI breakdown by end use
print(res.unmet_hours)  # Unmet hours by case
```

Load ESO outputs into a Pandas DataFrame and create plots.

```python
eso = read_eso('basecase.eso')
eso.plot(style="+", subplots=True)
plt.show()
```

---

### 5. Parametric Study

Run large parameter studies across building parameters, multiple idf files and climate zones:

```python
# Define parameter ranges
wallins  = pd.DataFrame({'insulation_thickness': np.linspace(0.5, 12, 4)}).apply(Eidx.insulation_thickness.ip)
lpd      = pd.DataFrame({'lpd': [1.5, 1.0, 0.6]}).apply(Eidx.lpd.ip)
idffile  = pd.DataFrame({'idffile': ['building_template.idf']})
weather  = pd.DataFrame({'weather': ['Chicago.epw', 'Phoenix.epw', 'Miami.epw']})

# Stack measures and cross with locations
params = crosspar([joinpar([wallins, lpd]), idffile, weather])

# Pre-define output columns (the default parser is get_standard_results;
# any keys it returns must exist as columns before run_parametric writes to them)
for col in ['EUI', 'InteriorLights_Electricity', 'Cooling_Electricity', 'Heating_NaturalGas']:
    params[col] = np.nan

# Map parameter columns to IDF fields
pardict = {
    'insulation_thickness': Eidx.insulation_thickness.get('wall insulation'),
    'lpd':                  Eidx.lpd.get(),
}

# Run — preserves completed runs if interrupted, resumes where it left off
setup_param_db('study.db', params)
run_parametric('study.db', pardict)

# Export and analyse
runs_to_parquet('study.db')
results = pd.read_parquet('study.parquet')
print(results.groupby('weather')['EUI'].mean())
```

---

## AI Skill (Claude Integration)

The `skills/` folder contains a Claude skill that helps generate eppd scripts
from natural-language descriptions.


**Setup:** Copy the `skills/` folder into the `.claude/` directory of your working folder:

```
your_project/
  .claude/
    skills/
      eppd-modeler/    ← drop this here
```

Once set up, Claude will understand eppd's API and can generate complete simulation scripts from a description of your goal.

---

## Run all three EnergyPlus simulations 

1. ## Activate your project environment

cd ~/Desktop/DAS_Project

source .venv/bin/activate

export PYTHONPATH="$PWD"


Check that EnergyPlus is available:

/Applications/EnergyPlus-26-1-0/energyplus --version


2. ## Run all three simulations

python skills/eppd-modeler/scripts/case_template.py


## Visualzations


cd ~/Desktop/DAS_Project

source .venv/bin/activate
export PYTHONPATH="$PWD"

python visualize_reference_plots.py \
    --data-dir results \
    --eso-dir . \
    --output-dir visualizations/reference_plots


# **OSM-Building-Modeler**

-----------------------------------------------------------------------
-----------------------------------------------------------------------
# **Run OSM Simulations**

mkdir -p skills/osm-building-modeler/output/energyplus_visualization_run

/Applications/EnergyPlus-26-1-0/energyplus \
  -w skills/eppd-modeler/export/SWE_VG_Dalsjofors.025361_TMYx.2011-2025.epw \
  -d skills/osm-building-modeler/output/energyplus_visualization_run \
  skills/osm-building-modeler/output/Swedish_Apartment_Building.idf

------------------------------------------------------------------------

## Running OSM Generator


cd ~/Desktop/DAS_Project
source .venv/bin/activate

PYTHONPATH="$PWD" python \
skills/osm-building-modeler/generate_osm_building.py

------------------------------------------------------------------------

# **Generating Plots & Figures**

PYTHONPATH="$PWD" python \
skills/osm-building-modeler/scripts/visualize_energyplus_results.py \
  --sql skills/osm-building-modeler/output/energyplus_visualization_run/eplusout.sql \
  --metadata skills/osm-building-modeler/output/building_metadata.json \
  --output-dir visualizations/energyplus_results

# **Week and Day Area Plot**

<img width="1078" height="547" alt="Screenshot 2026-12-04 at 21 54 59" src="https://github.com/user-attachments/assets/2937cdc1-0d27-43b2-82a0-a515b7d0f66f" />

## Heatmap Correlations Plot

<img width="935" height="776" alt="Screenshot 2026-12-04 at 21 53 54" src="https://github.com/user-attachments/assets/f22d55ba-9e93-4f7f-af7d-2e3c20e1f3ed" />

## Monthly Energy by Meter

<img width="1082" height="507" alt="Screenshot 2026-12-04 at 21 54 28" src="https://github.com/user-attachments/assets/5274a09f-98b0-4159-8879-279dceca9d51" />

## Hourly Heatmap Plot

<img width="1074" height="652" alt="Screenshot 2026-12-04 at 21 53 09" src="https://github.com/user-attachments/assets/536e1533-bc6e-455f-8c80-305197c4424a" />

## Local Building Interactive 3D Model(Opened and rotated using a browser)

<img width="1429" height="774" alt="Screenshot 2026-12-04 at 21 51 38" src="https://github.com/user-attachments/assets/2148a9b4-a677-4fa1-a276-e38d266727b2" />

## Fjallgatan 32 building footprints


<img width="1423" height="506" alt="Screenshot 2026-12-05 at 15 17 33" src="https://github.com/user-attachments/assets/018d9a80-e727-4b0f-a101-d93e95b4d80f" />

## Boras buildings footprints

<img width="1413" height="515" alt="Screenshot 2026-12-05 at 15 22 10" src="https://github.com/user-attachments/assets/6758c451-7ed6-4db7-b32b-dd83af7a30a7" />


-------------------------------------------------------------------------

## Edited and Improved by

   Joseph NISHIMWE
   Email: joseph.nishimwe20@gmail.com
   M.Sc in informatics / Assistant Researcher Department of Information Technology
   University of Borås / Sweden
