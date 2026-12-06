# Sardoba Flood Impact Analysis — Uzspace Hackathon 2026

> **Challenge 1: Flood Impact Analysis — Flood Extent and Exposed Assets**
> Event: Sardoba Dam breach, Syrdarya Region, Uzbekistan (breach 2020-05-01)

**Live demo: https://flood.thrasherzone.uk** (static map app, `frontend/`), deployed automatically
from `main` by GitHub Actions; see [Deployment](#10-deployment).

## 1. Team

**Team name:** Aurora

**Selected challenge:** Challenge 1, Flood Impact Analysis (Flood Extent and Exposed Assets)

| Member | Role |
|---|---|
| Daniil Pulatov | Team captain; demo video |
| Shoxijaxon Raxmatov | Flood detection pipeline, validation, ML experiment, web map, deployment |
| Shoxrux Maxkamov | Presentation (slides) and pitch |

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

### Error analysis: misses against optical evidence (`outputs/error_analysis.csv`)

The reference labels come from Sentinel-2 MNDWI (water index, > 0 = water). Our detected points have a
post-event MNDWI of **0.58 to 0.82** (clear open water). The 4 misses are all weaker:

| Point | ΔVV (dB) | ΔVH (dB) | VV post (dB) | Votes | MNDWI pre → post | Likely cause |
|---|---|---|---|---|---|---|
| VAL-04 | +5.38 | +1.06 | −6.18 | 0/5 | −0.26 → 0.27 | radar got brighter: water among crops (double bounce) |
| VAL-06 | +1.03 | +3.52 | −8.69 | 0/5 | −0.21 → 0.36 | same signature |
| VAL-07 | −2.16 | +0.44 | −12.38 | 2/5 | −0.24 → 0.19 | weak, shallow or receding water; inside the *possible* layer |
| VAL-13 | −1.18 | −3.79 | −12.74 | 2/5 | −0.46 → 0.50 | weak darkening; inside the *possible* layer |

These are hypotheses consistent with the signal, not confirmed causes. The optical image is from 4 May and the
radar from 5 May, so water may also have receded in between.

### Sensitivity to parameter choices (`outputs/sensitivity_analysis.csv`, `scripts/sensitivity_analysis.py`)

One parameter changed at a time; all 5 methods and the 3-of-5 vote are re-run. The headline numbers are not replaced.

| Parameter | Value | Likely flood (ha) | Change | Cropland (ha) | Drivable km | Sample TP / FP / FN / TN |
|---|---|---|---|---|---|---|
| **Baseline** | | **11,050** | 0 | **5,945** | **39.5** | **10 / 0 / 4 / 14** |
| Change threshold VV/VH | −2.5 dB | 11,666 | +5.6 % | 6,260 | 41.8 | 10 / 0 / 4 / 14 |
| | −3.5 dB | 10,380 | −6.1 % | 5,621 | 36.5 | 10 / 0 / 4 / 14 |
| | −4.0 dB | 9,665 | −12.5 % | 5,290 | 33.8 | 9 / 0 / 5 / 14 |
| Open-water limit VV after | −14 dB | 11,548 | +4.5 % | 6,307 | 41.7 | 10 / 0 / 4 / 14 |
| | −16 dB | 10,527 | −4.7 % | 5,587 | 37.6 | 9 / 0 / 5 / 14 |
| Speckle filter window | 3 px | 10,458 | −5.4 % | 5,699 | 37.2 | 9 / 0 / 5 / 14 |
| | 7 px | 11,287 | +2.1 % | 6,007 | 40.8 | 11 / 0 / 3 / 14 |
| Minimum patch | 25 px | 11,207 | +1.4 % | 6,052 | 40.0 | 10 / 0 / 4 / 14 |
| | 100 px | 10,835 | −1.9 % | 5,796 | 38.6 | 10 / 0 / 4 / 14 |

The likely flood area stays within **9,665 to 11,666 ha (−12.5 % to +5.6 %)**, and **no variant produces a false
positive** on the sample. The change threshold matters most. The voting makes the result stable: the Otsu-based
methods do not depend on the fixed thresholds, so one choice can move at most some of the 5 votes.

### Land cover inside the flood (`outputs/flood_landcover.csv`)

| ESA WorldCover 2020 | Likely (ha) | Share | Possible (ha) |
|---|---|---|---|
| Cropland | 5,944.5 | 53.8 % | 8,588.0 |
| Bare / sparse vegetation | 3,784.4 | 34.2 % | 4,873.0 |
| Grassland | 1,240.3 | 11.2 % | 1,633.3 |
| Built-up | 61.6 | 0.6 % | 107.4 |
| Herbaceous wetland, tree cover | 19.0 | 0.2 % | 22.6 |

Bare soil and irrigated cropland (88 % together) are where wet-soil false alarms are most likely. Only 18.9 ha
(0.2 %) of the likely flood was already dark before the breach (filtered pre VV < −15 dB; 351.8 ha, 3.2 %, unfiltered),
so almost all of it is a real change rather than pre-existing water or smooth soil.

### Precision, recall and F1 on the sample (`outputs/validation_metrics.csv`)

Computed on the 28 points with a decided reference label (14 flooded, 14 non-flooded; the 8 uncertain
points are excluded).

| Map | Precision | Recall | F1 | Accuracy |
|---|---|---|---|---|
| **Ensemble ≥3 (likely, headline)** | **1.00** | **0.71** | **0.83** | 0.86 |
| Ensemble ≥1 (possible) | 1.00 | 0.86 | 0.92 | 0.93 |
| Ensemble ≥5 (all agree) | 1.00 | 0.50 | 0.67 | 0.75 |
| Random Forest, self-training (experimental) | 1.00 | 0.64 | 0.78 | 0.82 |

With 28 points one point changes a score by 7–10 %: these numbers describe the sample, **not** area-wide accuracy.

### Optional ML experiment: Random Forest with self-training (`scripts/ml_selftrain.py`)

The rule ensemble is our **baseline**. We also tested whether machine learning adds anything on top of it.
There is no labelled flood map to train on (10 development points are far too few), so we used
**self-training**: the pixels where all 5 methods agree are labelled "flood", the pixels where none fires
are labelled "not flood" (40,000 of each). A Random Forest (150 trees) learns from 8 radar features
(VV/VH before, after and change, VV−VH, local texture) and gives every pixel a flood probability
(`outputs/ml_rf_flood_probability.tif`, 0–100 %).

| | Rule ensemble ≥3 | Random Forest (p ≥ 0.5) |
|---|---|---|
| Flood area | 11,050 ha | 8,760 ha |
| Cropland | 5,945 ha | 4,394 ha |
| Sample TP / FP / FN | 10 / 0 / 4 | 9 / 0 / 5 |
| Overlap with headline map (IoU) | — | 0.79 |

Most important features: ΔVH (0.30), post VV (0.29), ΔVV (0.22), post VH (0.18), which supports the
physics behind the rules. The RF behaves like a **strict 4-of-5 vote**: it accepts 97 % of 4-vote pixels and
under 5 % of 1–3-vote pixels. Because it learns only from our own rules it cannot find flood types the rules
never label as flood (double bounce in crops and buildings), and with no independent training data we
cannot show it is better. **We therefore keep the transparent ensemble for all headline numbers.** The
RF pipeline is ready to retrain if real labels become available (field reports, drone or high-resolution
imagery), and can then be compared against this baseline.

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
python scripts/sample_metrics.py     # precision / recall / F1 on the sample -> outputs/validation_metrics.csv
python scripts/ml_selftrain.py       # optional ML experiment (needs scikit-learn), then re-run sample_metrics.py
python scripts/sensitivity_analysis.py  # one-at-a-time sensitivity (~1 min) -> outputs/sensitivity_analysis.csv
python scripts/extra_analysis.py     # land cover, error analysis, provenance, field pack -> outputs/
python scripts/build_app_assets.py   # renders radar overlays + evidence chips to work/web_assets/
python scripts/build_frontend_data.py  # exports everything the web map needs to frontend/data/
python -m http.server 8765 --directory frontend   # interactive map at http://localhost:8765/
```

`frontend/data/` is committed, so the map runs from a fresh clone with only the last command
(no data pack, no Python packages).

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
| `outputs/validation_metrics.csv` | Precision, recall, F1, accuracy on the sample |
| `outputs/ml_rf_flood_probability.tif` | Experimental: Random Forest flood probability 0–100 %, 255 = no data |
| `outputs/ml_rf_comparison.csv` | Experimental: Random Forest area, exposure and sample counts |
| `outputs/sensitivity_analysis.csv` | Headline numbers and sample counts when one parameter changes |
| `outputs/flood_landcover.csv` | Likely / possible flood area per WorldCover class |
| `outputs/error_analysis.csv` | The 36 points with radar values and Sentinel-2 MNDWI |
| `outputs/run_provenance.json` | Scene IDs, dates, CRS, all parameters and thresholds, software versions, git commit |
| `outputs/field_verification_pack.geojson` | The 15 priority locations as field tasks, with fields for the observation and a Galileo-based position |

**Interactive map** (`frontend/`, plain HTML/JS + Leaflet, no build step; details in `frontend/README.md`):
- Agreement threshold 1–5: flood layer, area, cropland and road totals update for every level.
- Before / swipe / after radar comparison, radar change image, permanent water, exposed roads,
  priority markers and the 36 validation points coloured by result.
- "Inspect first" list: priority locations grouped per named road, type filters, radar evidence per
  location, "checked" marks, GeoJSON export. Hover a pixel to see method agreement, AI probability
  and land cover. The whole view is kept in the URL ("Copy link to this view").
- **AI flood probability layer** (experimental): the Random Forest probability (≥ 50 %, violet).
- **Check your own points** (Sample check tab): upload a CSV (`lat`, `lon`, optional `label` =
  flooded / non_flooded / uncertain) or a GeoJSON of points. Each point is looked up in the browser on the
  original 10 m UTM grid (`frontend/data/pointinfo.png`), so the result is identical to the pipeline
  (the 36 check points reproduce 10 / 0 / 4 / 14 / 8). With labels it reports the 5 categories and
  precision / recall / F1, at any agreement level 1–5; results can be downloaded as CSV and shown on the map.
  Template: `frontend/data/downloads/example_points.csv`.
- Method, Sample check (precision / recall / F1 table) and Downloads tabs.

## 8. AI-assisted components (disclosure)

We used AI tools during the hackathon and disclose them here, as the rules require.

**AI-assisted (Claude by Anthropic, via Claude Code):**
- Python pipeline code drafts: `src/flood_impact/` (detection, 5-method ensemble, exposure,
  validation, priority list) and `scripts/`.
- The web map (`frontend/`), implemented from our team's written design spec (the redesign brief
  was written by our team). An earlier Streamlit prototype was replaced by it.
- Deployment files (`deploy/`, `.github/workflows/deploy.yml`) and first drafts of this README.

**Decided, run and checked by the team:**
- Choice of challenge, pilot data and the overall approach: transparent SAR change detection
  instead of a trained model, because there were only 10 labelled development points.
- The recall-oriented design: several methods voting, with a "likely" (≥3 of 5) headline and a
  "possible" (≥1 of 5) search layer.
- The optional ML experiment design (self-training from the 5/5 and 0/5 pixels) and the decision
  to keep the rule ensemble as the baseline for the headline numbers.
- Threshold selection on the 10 development points only, and the no-tuning rule for the 36
  validation points.
- Running the pipeline on the real data, reviewing every output number, the sample-check
  results and the stated limitations.
- UI direction and redesign requirements, deployment target and server setup approval.

AI-generated outputs were not accepted as evidence on their own: every reported number comes from
running `scripts/run_pipeline.py` on the supplied data pack.

## 9. Repository structure

Technical walkthrough of every algorithm, module and function: **[OVERVIEW.md](OVERVIEW.md)**.

```
src/flood_impact/   config, detection, methods (ensemble), exposure, validation, priority
scripts/            tune_on_dev.py, run_pipeline.py, sample_metrics.py, ml_selftrain.py,
                    sensitivity_analysis.py, extra_analysis.py,
                    build_app_assets.py, build_frontend_data.py
frontend/           web map (HTML/CSS/JS + Leaflet); data/ generated by build_frontend_data.py
deploy/             nginx config + post-deploy check; .github/workflows/deploy.yml = CI/CD
outputs/            final deliverables (committed)
data/               data pack (git-ignored)
work/               intermediate rasters + web_assets/ (git-ignored)
```

## 10. Deployment

The site is served at **https://flood.thrasherzone.uk** (old `/v2/` links redirect to it).

Every push to `main` that changes `frontend/`, `outputs/` or `deploy/` triggers the `Deploy app` workflow:

1. rsync `frontend/`, `outputs/` and `deploy/` to `/opt/flood-app` on the server, as the
   unprivileged user `flood`;
2. `deploy/remote_deploy.sh` checks that the files arrived (nothing is installed or restarted);
3. nginx (`deploy/nginx-flood.conf`, HTTPS via certbot) serves `frontend/` as static files.

Required repository secrets: `DEPLOY_HOST`, `DEPLOY_SSH_KEY`, `DEPLOY_KNOWN_HOSTS`.
