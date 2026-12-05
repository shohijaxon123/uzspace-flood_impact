# Sardoba Flood Impact Analysis — Uzspace Hackathon 2026

> **Challenge 1: Flood Impact Analysis — Flood Extent and Exposed Assets**
> Event: Sardoba Dam breach, Syrdarya Region, Uzbekistan (breach 2020-05-01)

**Live demo: https://flood.thrasherzone.uk** (Streamlit app) and **https://flood.thrasherzone.uk/v2/**
(static map-first frontend, see `frontend/README.md`). Both are deployed automatically from `main` by GitHub Actions;
see [Deployment](#10-deployment).

## 1. Team

**Team name:** Aurora

**Selected challenge:** Challenge 1, Flood Impact Analysis (Flood Extent and Exposed Assets)

## 2. Problem & proposed solution

After the Sardoba Dam breach, responders needed to know where water spread and which
cropland and roads were affected. We map **likely new flooding** from a Sentinel-1 SAR
pre/post pair, separate it from permanent water, and estimate **potentially exposed**
cropland (ha) and roads (km) inside the pilot boundary. Results are delivered as
exportable layers, a ranked list of locations to inspect first, and an interactive map.

> **Interpretation rule:** an asset inside the mapped flood footprint is *potentially exposed*.
> This does not establish damage, road closure, or the presence of people.

## 3. Results

From `outputs/summary_metrics.csv` (all values computed inside `pilot_boundary.gpkg`, EPSG:32642).

| Metric | Value | Unit | Note |
|---|---|---|---|
| Likely newly flooded area (≥3 of 5 methods) | **11,049.9** | ha | headline |
| Possible newly flooded area (≥1 of 5 methods) | 15,224.3 | ha | high-recall search layer (upper estimate) |
| Potentially exposed cropland | **5,944.5** | ha | ESA WorldCover 2020 (event year) |
| Potentially exposed drivable roads | **39.45** | km | **indicative** (OSM postdates 2020) |
| Potentially exposed roads, all classes | **91.03** | km | **indicative**; per class in `outputs/exposed_roads_by_class.csv` |

Exposed road length by class (km, indicative): track 46.0 · unclassified 26.5 · residential 5.8 ·
service 5.4 · **trunk (Toshkent–Jizzax road) 4.6** · secondary 1.6 · living_street 0.6 · tertiary 0.3 · other < 0.3.
Tracks, service roads, paths and footways are excluded from the drivable total.

### Diagnostic sample check (36 validation points)

| Category | Count | Example |
|---|---|---|
| Correctly detected flooding | 10 | VAL-01: ΔVV −9.9 dB, post VV −17.8 dB, 5/5 methods agree |
| False positives | 0 | — |
| Missed flooding | 4 | VAL-04: VV *increased* +5.4 dB (likely flooded crops / double bounce), 0/5 methods |
| Correctly non-flooded | 14 | VAL-17: ΔVV +4.2 dB, post VV −8.0 dB |
| Uncertain cases (reference label = uncertain) | 8 | VAL-29 … VAL-36 (reported, not scored) |

Missed points: VAL-04 and VAL-06 brightened (water among crops/structures); VAL-07 and VAL-13
darkened only weakly (−2.2 / −1.2 dB, 2/5 methods → inside the *possible* layer).
Per-point results: `outputs/validation_results.csv`.

Sample counts describe the checked sample only and are **not** area-wide accuracy estimates.
On this sample the map is conservative: no false alarms, but some flooding is missed, so the
true flooded area is probably **larger** than the headline value.

### Method comparison (`outputs/method_comparison.csv`)

| Method | Flood ha | Sample TP / FP / FN |
|---|---|---|
| M1 fixed rule VV+VH | 8,597 | 9 / 0 / 5 |
| M2 fixed rule VV | 10,734 | 10 / 0 / 4 |
| M3 Otsu change | 14,127 | 11 / 0 / 3 |
| M4 new dark water | 11,496 | 10 / 0 / 4 |
| M5 cross-pol VH | 10,488 | 10 / 0 / 4 |
| **Ensemble ≥3 (likely)** | **11,050** | **10 / 0 / 4** |
| Ensemble ≥1 (possible) | 15,224 | 12 / 0 / 2 |

Shown for transparency. The headline level (majority vote) was fixed **before** looking at these
validation counts.

## 4. Methodology

**Idea:** calm water reflects radar away from the satellite (specular reflection) and appears
**dark**. Pixels that were bright before the breach and dark after it are new water.

1. **Inputs**: Sentinel-1A IW GRD, gamma0 RTC in dB, relative orbit 151 descending,
   pre **2020-04-23** and post **2020-05-05**, VV + VH, aligned 10 m grid in EPSG:32642.
2. **Speckle filter**: 5×5 median filter in dB.
3. **Five independent change rules** (Δ = post − pre):

   | # | Rule |
   |---|---|
   | M1 | ΔVV < −3 dB **and** post VV < −15 dB **and** ΔVH < −3 dB |
   | M2 | ΔVV < −3 dB **and** post VV < −15 dB |
   | M3 | ΔVV < Otsu(ΔVV) = −1.60 dB **and** post VV < Otsu(post VV) = −12.33 dB |
   | M4 | post VV < −12.33 dB **and** pre VV ≥ −12.33 dB (land → water) |
   | M5 | ΔVH < −3 dB **and** post VH < Otsu(post VH) = −18.81 dB |

   Otsu thresholds are computed automatically from the image histograms over valid
   land pixels in the AOI (no labels used).
4. **Voting (ensemble)**: each pixel gets 0–5 votes (`outputs/flood_votes.tif`).
   **Likely** = ≥3 (majority) → headline; **possible** = ≥1 → high-recall layer.
   The vote count is also the per-pixel confidence.
5. **Directional decrease only**: every rule needs the signal to go *down* (or land → water).
   Reservoir drawdown *brightens* drained margins, so it is never counted as flood.
6. **Permanent water removed**: `permanent_water_mask.tif == 1`
   (JRC GSW occurrence ≥ 80 % or WorldCover 2020 class 80).
7. **Minimum patch**: 50 px (0.5 ha, 8-connected) per method; smaller patches are treated as noise.
8. **Exposure** (EPSG:32642):
   - cropland = likely flood ∩ `cropland_mask_2020.tif == 1` → ha
   - roads = road geometry **clipped** to likely-flood polygons → km (drivable / all / per class)
9. **Priority list** (`outputs/priority_locations.csv`, 15 locations): tiered rule.
   1. Main roads (trunk/primary/secondary) inside the flood.
   2. Built-up clusters within 100 m of the flood margin.
   3. Largest flooded cropland blocks.
   4. Minor roads.

   Within each tier, locations are ranked by size, with a cap per tier so the list mixes asset types.
   Confidence = method agreement (5/5 high, ≥3 medium); settlement edges are marked uncertain.

### Parameter choice (no-tuning rule)

* Fixed thresholds (−3 dB change, −15 dB post) were chosen from a 40-combination grid on the
  **10 development points only** (`scripts/tune_on_dev.py`). Several combinations tied (8/9
  correct), and we took the one with the smallest flood area (the most conservative).
* The development points could not separate ensemble levels ≥1 … ≥4 (all 8/9), so the
  **majority vote (≥3 of 5)** was chosen on principle.
* Speckle filter 5×5 and minimum patch 0.5 ha are standard choices for 10 m Sentinel-1;
  they were not tuned.
* The 36 validation points were used only for the final report.

### Uncertainty & limitations

- **Timing**: the SAR image (2020-05-05) is 4 days after the breach, so it may not show the flood peak.
- **Reference timing**: validation labels come from Sentinel-2 on 2020-05-04, 1 day before the SAR pass.
  Our detection does **not** use Sentinel-2, so the sample check is independent.
- **Flooded vegetation / buildings** (double bounce) *brighten* → missed by all rules (VAL-04, VAL-06, DEV-02).
  We did not add a "brightening" rule because non-flooded fields also brightened (DEV-06/08/09:
  +3.6 … +4.7 dB), so it would create many false alarms.
- **Wet irrigated soil** (May cotton/wheat) can darken without standing water → possible false positives.
- **Smooth surfaces** (asphalt, smooth bare soil) look water-like → possible false positives.
- **Roads**: OSM geometry is current, not May 2020 → road totals are **indicative**.
- **Small validation sample** (14 flooded / 14 non-flooded): recall and precision on it are rough indications only.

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
python scripts/tune_on_dev.py        # optional: dev points, threshold grid, per-method scores (~1 min)
python scripts/run_pipeline.py       # writes all deliverables to outputs/ (~40 s)
python scripts/build_app_assets.py   # renders map overlays + evidence chips to app/assets/
python scripts/build_frontend_data.py  # exports data for the static frontend to frontend/data/
streamlit run app/app.py             # interactive map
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
| `outputs/flood_votes.tif` | Per-pixel number of methods flagging flood, 0–5 (EPSG:32642) |
| `outputs/possible_flood_extent.gpkg` | High-recall flood polygons, ≥1 method (EPSG:32642) |
| `outputs/method_comparison.csv` | Area, exposure and sample counts per method / vote level |

**Interactive map** (`streamlit run app/app.py`). It runs from `app/assets/` + `outputs/` only; the data pack is not needed.
- Switch between the before / after / change radar images and an OSM or satellite basemap.
- Flood layer with a slider: show pixels flagged by at least 1–5 methods.
- Permanent water, exposed roads, and the 36 validation points coloured by result.
- Ranked priority list; selecting a location zooms the map and shows evidence chips (before / after / change / votes).
- Tabs for the method explanation, the sample check and downloads.

## 8. AI-assisted components (disclosure)

We used AI tools during the hackathon and disclose them here, as the rules require.

**AI-assisted (Claude by Anthropic, via Claude Code):**
- Python pipeline code drafts: `src/flood_impact/` (detection, 5-method ensemble, exposure,
  validation, priority list) and `scripts/`.
- Streamlit app (`app/`) and the static frontend (`frontend/`), implemented from our team's written
  design spec (the v2 redesign brief was written by our team).
- Deployment files (`deploy/`, `.github/workflows/deploy.yml`) and first drafts of this README.

**Decided, run and checked by the team:**
- Choice of challenge, pilot data and the overall approach: transparent SAR change detection
  instead of a trained model, because there were only 10 labelled development points.
- The recall-oriented design: several methods voting, with a "likely" (≥3 of 5) headline and a
  "possible" (≥1 of 5) search layer.
- Threshold selection on the 10 development points only, and the no-tuning rule for the 36
  validation points.
- Running the pipeline on the real data, reviewing every output number, the sample-check
  results and the stated limitations.
- UI direction and redesign requirements, deployment target and server setup approval.

AI-generated outputs were not accepted as evidence on their own: every reported number comes from
running `scripts/run_pipeline.py` on the supplied data pack.

## 9. Repository structure

```
src/flood_impact/   config, detection, methods (ensemble), exposure, validation, priority
scripts/            tune_on_dev.py, run_pipeline.py, build_app_assets.py
app/                Streamlit app; assets/ (chips, GeoJSON), static/ (map overlays, fonts)
frontend/           static HTML/JS/Leaflet frontend (v2), data/ generated by build_frontend_data.py
.streamlit/         theme (colours, Public Sans font)
outputs/            final deliverables (committed)
data/               data pack (git-ignored)
work/               intermediate rasters (git-ignored)
```

## 10. Deployment

The app is served at **https://flood.thrasherzone.uk**.

Every push to `main` that changes `app/`, `outputs/`, `.streamlit/` or `deploy/` triggers the
`Deploy app` workflow:

1. rsync the app files to `/opt/flood-app` on the server, as the unprivileged user `flood`;
2. `deploy/remote_deploy.sh` installs `requirements-app.txt` into a venv and restarts the
   `flood-app` systemd unit (`deploy/flood-app.service`, capped at 1 GB RAM and 1 CPU, listening
   only on 127.0.0.1:8501);
3. nginx (`deploy/nginx-flood.conf`, HTTPS via certbot) proxies the domain to Streamlit,
   including the websocket.

Required repository secrets: `DEPLOY_HOST`, `DEPLOY_SSH_KEY`, `DEPLOY_KNOWN_HOSTS`.
