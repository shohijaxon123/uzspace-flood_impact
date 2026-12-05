# Sardoba Flood Impact Analysis — Uzspace Hackathon 2026

> **Challenge 1: Flood Impact Analysis — Flood Extent and Exposed Assets**
> Event: Sardoba Dam breach, Syrdarya Region, Uzbekistan (breach 2020-05-01)

## 1. Team

**Team name:** _TODO_

| Member | Role |
|---|---|
| _TODO_ | _TODO_ |

## 2. Problem & proposed solution

After the Sardoba Dam breach, responders needed to know where water spread and which
cropland and roads were affected. We map **likely new flooding** from a Sentinel-1 SAR
pre/post pair, separate it from permanent water, and estimate **potentially exposed**
cropland (ha) and roads (km) inside the pilot boundary. Results are delivered as
exportable layers, a ranked list of locations to inspect first, and an interactive map.

> **Interpretation rule:** an asset inside the mapped flood footprint is *potentially exposed*.
> This does not establish damage, road closure, or the presence of people.

## 3. Results

_Filled from `outputs/summary_metrics.csv` after the final run._

| Metric | Value | Unit | Note |
|---|---|---|---|
| Likely newly flooded area | _TODO_ | ha | |
| Potentially exposed cropland | _TODO_ | ha | WorldCover 2020 (event year) |
| Potentially exposed drivable roads | _TODO_ | km | **indicative** (OSM postdates 2020) |
| Potentially exposed roads, all classes | _TODO_ | km | **indicative**; per-class in `outputs/exposed_roads_by_class.csv` |

### Diagnostic sample check (36 validation points)

| Category | Count | Example |
|---|---|---|
| Correctly detected flooding | _TODO_ | |
| False positives | _TODO_ | |
| Missed flooding | _TODO_ | |
| Correctly non-flooded | _TODO_ | |
| Uncertain cases (reference label = uncertain) | _TODO_ | |

Sample counts describe the checked sample only and are **not** area-wide accuracy estimates.

## 4. Methodology

1. **Inputs**: Sentinel-1A IW GRD, gamma0 RTC in dB, relative orbit 151 descending,
   pre **2020-04-23** and post **2020-05-05**, VV + VH, 10 m grid in EPSG:32642.
2. **Speckle filter**: median filter, 5×5 px, in dB.
3. **Change rule (directional decrease)** — flooded where
   `post_VV − pre_VV < −3 dB` **and** `post_VV < −15 dB` **and** `post_VH − pre_VH < −3 dB`.
   A *decrease* is required, not an absolute difference: reservoir drawdown increases
   backscatter on drained margins and so is never counted as flood.
4. **Permanent water removed**: `permanent_water_mask.tif == 1`
   (JRC GSW occurrence ≥ 80 % or WorldCover 2020 class 80).
5. **Minimum patch**: 50 px (0.5 ha); smaller patches are removed as noise.
6. **Exposure** (all in EPSG:32642):
   - cropland = flood ∩ `cropland_mask_2020.tif == 1` → ha
   - roads = road geometry **clipped** to flood polygons → km (drivable / all / per class)
7. **Priority list**: exposed drivable roads weighted by OSM class, largest
   flooded cropland blocks, built-up clusters within 100 m of the flood margin.

### Parameter choice (no-tuning rule)

Thresholds were explored on the **10 development points only**
(`scripts/tune_on_dev.py`). The 36 validation points were used once, for reporting.
_TODO: final values, rationale, histogram figure._

### Uncertainty & limitations

- **Timing**: the SAR image (2020-05-05) is 4 days after the breach, so it may not show the flood peak.
- **Reference timing**: validation labels come from Sentinel-2 on 2020-05-04, 1 day before the SAR pass.
- **Wet irrigated soil** (May cotton/wheat) lowers backscatter → possible false positives.
- **Flooded vegetation / buildings** (double bounce) → possible missed flooding.
- **Smooth surfaces** (asphalt, bare smooth soil) look water-like → possible false positives.
- **Roads**: OSM geometry is current, not May 2020 → road totals are **indicative**.

## 5. Data sources

Data pack `uzspace_ch1_sardoba_flood_pack.zip` (~88 MB), supplied by the organizers.
It is **not committed** to this repository.

| Layer | Source | License |
|---|---|---|
| Sentinel-1A RTC (pre/post) | Copernicus, processed via Microsoft Planetary Computer | Copernicus Data Policy |
| Permanent water | EC JRC Global Surface Water (Pekel et al., 2016) + ESA WorldCover 2020 | Open, attribution |
| Land cover / cropland | ESA WorldCover 2020 v100 | CC BY 4.0 |
| Roads | © OpenStreetMap contributors | ODbL |
| Validation reference | Copernicus Sentinel-2 L2A (2020-04-19 vs 2020-05-04) | Copernicus Data Policy |

## 6. Installation

Requires Python 3.10+.

```bash
git clone <this-repo-url> && cd uzspace-flood_impact
python -m venv .venv && source .venv/bin/activate   # or: uv venv .venv
pip install -r requirements.txt
```

Download the data pack from the Challenge 1 Google Drive folder or hackathon.uzspace.uz, then:

```bash
mkdir -p data && unzip uzspace_ch1_sardoba_flood_pack.zip -d data
# expected: data/uzspace_ch1_sardoba_flood_pack/{01_aoi,02_sar,...}
```

## 7. Running & reproducing

```bash
python scripts/tune_on_dev.py     # optional: inspect dev points + threshold grid
python scripts/run_pipeline.py    # writes all deliverables to outputs/
```

| Output | Description |
|---|---|
| `outputs/summary_metrics.csv` | Headline numbers + diagnostic counts |
| `outputs/exposed_roads_by_class.csv` | Clipped exposed km per OSM highway class |
| `outputs/validation_results.csv` | Per-point result for the 36 validation points |
| `outputs/priority_locations.csv` | Ranked inspection locations (EPSG:4326) |
| `outputs/new_flood_extent.gpkg` | New flood polygons (EPSG:32642) |
| `outputs/exposed_roads.gpkg` | Clipped exposed road pieces (EPSG:32642) |
| `outputs/exposed_cropland.tif` | Binary exposed cropland raster (EPSG:32642) |

Interactive map: _TODO_ (`streamlit run app/app.py`)

## 8. AI-assisted components (disclosure)

_TODO: list honestly, e.g. "Initial project scaffold and pipeline code drafted with
Claude (Anthropic); thresholds, validation, and interpretation reviewed and decided by the team."_

## 9. Repository structure

```
src/flood_impact/   config, detection, exposure, validation, priority
scripts/            tune_on_dev.py, run_pipeline.py
outputs/            final deliverables (committed)
data/               data pack (git-ignored)
work/               intermediate rasters (git-ignored)
```
