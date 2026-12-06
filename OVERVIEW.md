# Overview: how the Sardoba flood analysis works

This document is a technical guide to the project: which algorithms we use, why, and where each step lives in
the code. For installation and results, see `README.md`. For the web map, see `frontend/README.md`.

---

## 1. The problem in one paragraph

On 1 May 2020 the Sardoba Dam in Syrdarya Region broke. We have two Sentinel-1 radar images of the area:
**before** (23 April 2020) and **after** (5 May 2020). We must map the **new** water (not rivers or the
reservoir), estimate the **potentially exposed** cropland (ha) and roads (km), check the map against
**36 reference points**, and list **at least 10 places to inspect first**.

---

## 2. Data flow at a glance

```
 data pack (data/uzspace_ch1_sardoba_flood_pack/, git-ignored)
   02_sar/   Sentinel-1A VV + VH, before and after, dB, 10 m, EPSG:32642
   03_water/ permanent water mask
   04_exposure/ cropland mask, WorldCover 2020, OSM roads
   05_validation/ 10 dev points (for tuning), 36 validation points (for reporting only)
        │
        ▼
 scripts/run_pipeline.py ───────────────────────────────────────────────────────────────┐
   1. load + speckle filter           src/flood_impact/detection.py  load_inputs()      │
   2. five detection methods + vote   src/flood_impact/methods.py    run_methods(), vote()
   3. exposure (cropland, roads)      src/flood_impact/exposure.py                      │
   4. 36-point sample check           src/flood_impact/validation.py                    │
   5. method comparison                                                                 │
   6. priority list                   src/flood_impact/priority.py                      │
        │                                                                               │
        ▼                                                                               │
 outputs/  (deliverables, committed)  ◄─────────────────────────────────────────────────┘
        │
        ├─ scripts/sample_metrics.py   → outputs/validation_metrics.csv (precision / recall / F1)
        ├─ scripts/ml_selftrain.py     → outputs/ml_rf_*  (optional Random Forest experiment)
        ├─ scripts/build_app_assets.py → work/web_assets/ (PNG overlays, evidence chips, GeoJSON)
        └─ scripts/build_frontend_data.py → frontend/data/ (everything the web map loads)
                                                │
                                                ▼
                               frontend/ (HTML + JS + Leaflet) → https://flood.thrasherzone.uk
```

---

## 3. The algorithms

### 3.1 Physical idea: why radar sees floods

Sentinel-1 is a radar satellite. It sends microwaves down and measures how much comes back (backscatter, in dB).

- **Calm water** behaves like a mirror. The signal reflects away from the satellite, so water looks **dark**
  (low dB, around −15 to −25 dB in VV).
- **Fields, soil and buildings** scatter the signal in all directions, so some comes back and they look
  **bright**.
- Radar sees **through clouds and at night**, which matters in a disaster.

**Core rule: a pixel that was bright before and is dark after is probably new water.**

Two polarisations are used:
- **VV**: sent vertically, received vertically. Best contrast between water and land.
- **VH**: sent vertically, received horizontally. An independent second channel, less affected by wind ripples.

### 3.2 Speckle filter (noise removal)

Radar images contain "speckle", a salt-and-pepper noise caused by interference. We apply a **5×5 median filter**
in dB: each pixel becomes the median of its 25 neighbours. The median removes isolated noisy pixels but keeps
edges sharp, unlike a mean filter. Code: `detection.speckle_filter()`.

### 3.3 Change images

For every pixel: `ΔVV = VV_after − VV_before` and `ΔVH = VH_after − VH_before`.
**Negative Δ means the pixel got darker**, which is what water does.

**Only decreases count, never the absolute change.** When the reservoir drained, its banks became *brighter*
(wet mud and dry ground instead of water). A rule using |Δ| would wrongly call that flood. All our rules require a
**decrease** or a **land → water transition**.

### 3.4 Otsu's method (automatic thresholds)

Otsu's method chooses a threshold from the image histogram alone, with no labels. It tries every possible cut-off
and picks the one that best separates the pixel values into two groups (it maximises the variance *between* the
groups). Water and land form two humps in the histogram, and Otsu finds the valley between them.

We run it on the valid land pixels of the area of interest (AOI):

| Image | Otsu threshold |
|---|---|
| VV after | −12.33 dB |
| ΔVV | −1.60 dB |
| VH after | −18.81 dB |

Code: `methods.compute_thresholds()`, using `skimage.filters.threshold_otsu`.

### 3.5 Five detection methods

Each method gives a yes/no flood mask for every pixel:

| # | Name in code | A pixel is flood when | Idea |
|---|---|---|---|
| M1 | `M1_rule_vv_vh` | ΔVV < −3 dB **and** VV_after < −15 dB **and** ΔVH < −3 dB | Strictest: both channels must darken |
| M2 | `M2_rule_vv` | ΔVV < −3 dB **and** VV_after < −15 dB | Classic fixed rule, VV only |
| M3 | `M3_otsu_change` | ΔVV < −1.60 **and** VV_after < −12.33 (Otsu) | Fully data-driven thresholds |
| M4 | `M4_new_dark_water` | VV_after < −12.33 **and** VV_before ≥ −12.33 | Water-mask differencing: dark now, not dark before |
| M5 | `M5_vh_change` | ΔVH < −3 dB **and** VH_after < −18.81 | Second channel only |

The fixed values (−3 dB, −15 dB) were chosen on the 10 development points (§3.10). Code: `methods.run_methods()`.

Every method also requires: inside the AOI, valid data, **not permanent water**, and patch size ≥ 50 pixels
(0.5 ha, 8-connected), so smaller patches count as noise (`detection.remove_small_patches()`).

### 3.6 Voting (ensemble)

For every pixel we count how many of the 5 methods say flood: **votes = 0…5**
(`methods.vote()`, saved as `outputs/flood_votes.tif`).

- **≥ 3 votes = "likely flood"**: majority vote, used for all **headline numbers**.
- **≥ 1 vote = "possible flood"**: high-recall layer for search and rescue.
- The vote count is also a **per-pixel confidence**: 5/5 means sure, 1/5 means maybe.

Why vote instead of choosing one method:
1. No single threshold is right everywhere. If one method fails in some area, the others outvote it.
2. It gives a confidence for every pixel, which a single method cannot.
3. The rule (majority of 5) was fixed **before** looking at the 36 validation points, so the validation stays honest.

### 3.7 Permanent water removal

`permanent_water_mask.tif == 1` (JRC Global Surface Water occurrence ≥ 80 % or ESA WorldCover 2020 water). These
pixels are excluded from every method, so rivers, canals and the reservoir are never counted as new flood.

### 3.8 Exposure

All areas and lengths are computed in **EPSG:32642** (UTM zone 42N, metres).

- **Cropland** = likely flood ∩ cropland mask (ESA WorldCover 2020 class 40). Area = pixels × 100 m² → ha.
  Code: `exposure.cropland_exposure()`.
- **Roads**: the flood mask is turned into polygons (`detection.polygonize()`) and the OSM roads are **clipped**
  to them, so only the length *inside* the flood counts. Totals are drivable km (`is_drivable == True`), all km, and
  km per OSM class. Code: `exposure.road_exposure()`.
- Roads are labelled **indicative** because OSM data is current, not from May 2020.
- An asset inside the flood is **potentially exposed**. This does not mean damage, closure or affected people.

### 3.9 Priority list (where to inspect first)

The challenge asks for at least 10 locations "with clear reasoning" and suggests main roads, settlements near the
flood edge and large flooded fields. We turned that into a transparent **tier rule** (`priority.build_priority()`):

| Tier | What | Why first |
|---|---|---|
| 1 | Main roads (motorway, trunk, primary, secondary) inside the flood | access for rescue and supplies |
| 2 | Built-up areas (WorldCover 50) within 100 m of the flood | people may be affected |
| 3 | Largest contiguous flooded cropland blocks (≥ 5 ha) | crop losses |
| 4 | Minor drivable roads | local access |

- Within a tier, locations are sorted by **size** (km in the flood, or ha).
- **Cap per tier** `{1: 6, 2: 4, 3: 4, 4: 2}`, so the list mixes asset types. Result: 15 locations.
- Road pieces of the same class closer than 500 m are merged, and slivers under 50 m are ignored.
- **Confidence** = the highest vote count within about 25 m (a 5×5 pixel window): 5/5 = high, ≥ 3 = medium.
  Settlement edges are always **uncertain**, because radar double bounce near buildings can hide water.

### 3.10 Parameter choice: the no-tuning rule

- `scripts/tune_on_dev.py` tests a **40-combination grid** of thresholds on the **10 development points only**.
  Several combinations tied, and we took the most conservative one (smallest flood area): ΔVV < −3 dB,
  VV_after < −15 dB.
- The dev points could not separate vote levels 1–4, so **majority (≥ 3)** was chosen on principle.
- The speckle window (5×5) and minimum patch (0.5 ha) are standard values for 10 m Sentinel-1. They were not tuned.
- The **36 validation points are never used for tuning**, only for the final report.

### 3.11 Sample check: 36 points, 5 categories

Reference labels come from **Sentinel-2** (optical, 19 Apr vs 4 May), a different sensor from ours. Each point is
compared with the likely-flood map (`validation.categorize()`):

| Reference \ our map | flooded | not flooded |
|---|---|---|
| flooded | correctly detected flooding | missed flooding |
| non_flooded | false positive | correctly non-flooded |
| uncertain | uncertain (not scored) | uncertain (not scored) |

Result: **10 / 0 / 4 / 14 / 8** (sum 36). "Uncertain" depends only on the reference label, so the 5 categories are
mutually exclusive.

### 3.12 Precision, recall, F1 (`scripts/sample_metrics.py`)

Computed on the 28 points with a decided label (TP = correctly detected, FP = false positive, FN = missed,
TN = correctly non-flooded):

- **Precision** = TP / (TP + FP): of the points we call flooded, how many really are. Ours: 10/10 = **100 %**.
- **Recall** = TP / (TP + FN): of the truly flooded points, how many we found. Ours: 10/14 = **71 %**.
- **F1** = 2·P·R / (P + R): balance of both. Ours: **0.83**.
- **Accuracy** = (TP + TN) / all decided. Ours: 24/28 = **86 %**.

With 28 points, one point changes a score by 7–10 %. These numbers describe the sample, not the whole area.

### 3.13 Optional ML: Random Forest with self-training (`scripts/ml_selftrain.py`)

There is no labelled flood map to train on (10 dev points are far too few), so we use **self-training**:

1. **Pseudo-labels from the rules**: pixels where **all 5** methods agree are labelled flood, pixels where **none**
   fires are labelled not flood. We sample 40,000 of each.
2. **Features per pixel (8)**: VV and VH before and after, ΔVV, ΔVH, VV−VH after, and local texture
   (5×5 standard deviation of VV after).
3. **Random Forest**: 150 decision trees, max depth 14, at least 20 samples per leaf. Each tree learns yes/no
   splits on the features, and the forest averages their votes into a **flood probability 0–100 %**
   (`outputs/ml_rf_flood_probability.tif`).
4. Flood = probability ≥ 50 %, minus small patches.

**Result**: 8,760 ha (rules: 11,050), sample 9/0/5, IoU 0.79 with the rules map. Most important features: ΔVH,
VV_after, ΔVV, VH_after, the same physics as the rules. The RF behaves like a strict 4-of-5 vote, and its
probabilities are mostly 0 or 100 % because it only saw the easiest pixels during training.

**Conclusion**: it learns from our rules, so it cannot find flood types the rules never label (double bounce), and
without independent labels we cannot show it is better. The **rules stay as the baseline**, and the RF is ready to
retrain when real labels exist (field reports, drone or high-resolution imagery).

### 3.14 Known limitations

- **Double bounce**: flooded crops and buildings make radar *brighter* (signal bounces water → stem/wall →
  satellite), so every darkening rule misses them (VAL-04, VAL-06, DEV-02).
- **Timing**: the after image is 4 days after the breach, so some water may already have drained.
- **Wet irrigated fields** and **smooth asphalt** can look like water (possible false alarms).
- **Roads** are current OSM, so road totals are indicative.
- **Small sample**: 28 decided points.

---

## 4. Repository structure

```
uzspace-flood_impact/
├── README.md                  submission README (results, install, run, AI disclosure)
├── OVERVIEW.md                this file
├── requirements.txt           Python dependencies
├── src/flood_impact/          the analysis library
│   ├── config.py              paths, dates, CRS, all thresholds and parameters
│   ├── detection.py           reading rasters, speckle filter, masks, polygons, point sampling
│   ├── methods.py             Otsu thresholds, the 5 methods, voting
│   ├── exposure.py            cropland and road exposure
│   ├── validation.py          36-point sample check (5 categories)
│   └── priority.py            ranked inspect-first list
├── scripts/                   runnable steps (see §6)
├── outputs/                   final deliverables (committed)
├── frontend/                  web map (static HTML/CSS/JS + Leaflet)
│   ├── index.html             page markup
│   ├── js/app.js              all map logic (see §7)
│   ├── css/                   tokens.css (colours, fonts), app.css (layout), fonts.css
│   ├── vendor/leaflet/        Leaflet 1.9.4 (vendored)
│   ├── assets/fonts/          Inter, JetBrains Mono (self-hosted, OFL licences)
│   └── data/                  generated by build_frontend_data.py (overlays, JSON, downloads)
├── deploy/                    nginx config + post-deploy check
├── .github/workflows/deploy.yml  CI/CD: push to main → rsync to the server
├── data/                      data pack (git-ignored)
└── work/                      intermediate files (git-ignored)
```

---

## 5. Library reference (`src/flood_impact/`)

### `config.py`
Constants only. Key values:

| Name | Value | Meaning |
|---|---|---|
| `CRS` | EPSG:32642 | metric grid for all areas and lengths |
| `PRE_DATE`, `POST_DATE`, `BREACH_DATE` | 2020-04-23, 2020-05-05, 2020-05-01 | image and event dates |
| `SPECKLE_FILTER_SIZE` | 5 | median filter window (pixels) |
| `DIFF_VV_THRESHOLD`, `POST_VV_THRESHOLD` | −3.0, −15.0 dB | fixed rules (M1, M2) |
| `DIFF_VH_THRESHOLD` | −3.0 dB | VH change (M1, M5) |
| `MIN_PATCH_PIXELS` | 50 | 0.5 ha minimum flood patch |
| `N_METHODS`, `LIKELY_MIN_VOTES`, `POSSIBLE_MIN_VOTES` | 5, 3, 1 | voting levels |
| `WC_CROPLAND`, `WC_BUILTUP`, `WC_WATER` | 40, 50, 80 | WorldCover classes |

### `detection.py`
| Function | What it does |
|---|---|
| `read_band(path)` | Read band 1 as float32, NoData → NaN. Returns `(array, profile)`. |
| `aoi_mask(profile)` | Boolean mask, True inside the pilot boundary. |
| `speckle_filter(db, size)` | Median filter in dB. NaNs are filled for filtering and restored afterwards. |
| `load_inputs()` | Loads the 4 SAR bands, filters them, computes ΔVV and ΔVH. Returns `(sar dict, perm, aoi, profile)`. |
| `detect_flood(sar, perm, aoi, params)` | Single-rule flood mask (used by the dev-point grid search). |
| `remove_small_patches(mask, min_pixels)` | Drops connected patches smaller than `min_pixels` (8-connectivity). |
| `write_mask(mask, profile, path)` | Writes a mask or vote raster as a compressed GeoTIFF. |
| `polygonize(mask, profile)` | True pixels → polygons in EPSG:32642, with `area_ha`. |
| `sample_points(points, arrays, profile)` | Adds the pixel value of each array at each point. |

### `methods.py`
| Function | What it does |
|---|---|
| `_otsu(arr, region)` | Otsu threshold of `arr` over the pixels in `region`. |
| `compute_thresholds(sar, region)` | Otsu thresholds for VV after, ΔVV and VH after. |
| `run_methods(sar, perm, aoi)` | Runs M1–M5 (§3.5). Returns `({name: mask}, thresholds)`. |
| `vote(masks)` | Per-pixel count of methods saying flood (0–5), as uint8. |

### `exposure.py`
| Function | What it does |
|---|---|
| `cropland_exposure(flood)` | Flood ∩ cropland. Returns `(mask, hectares)`. |
| `road_exposure(flood_polys)` | Clips OSM roads to the flood. Returns `(exposed roads, km per class, drivable km, all km)`. |

### `validation.py`
| Function | What it does |
|---|---|
| `categorize(label, model_flooded)` | One of the 5 categories (§3.11). |
| `load_val_points()` | Reads the 36 validation points. |
| `counts_for(mask, pts, profile)` | Category counts for any mask (used for every method in the comparison). |
| `validate(flood, sar, profile, votes)` | Per-point table (label, our result, ΔVV, VV after, ΔVH, votes) plus counts. |

### `priority.py`
| Function | What it does |
|---|---|
| `_component_centroids(mask, profile, min_px)` | Centroid and area of each connected block (flooded cropland, settlement edges). |
| `_road_candidates(exposed_roads)` | Groups clipped road pieces by class and name, merges pieces < 500 m apart, assigns tier 1 or 4. |
| `build_priority(flood, exposed_crop, exposed_roads, profile, votes, top_n=15)` | Applies the tier rule, caps and confidence (§3.9). Returns the table in the template format (EPSG:4326). |

---

## 6. Scripts (`scripts/`)

Run them in this order, from the repository root, with the virtual environment active.

| Script | Needs data pack | What it does | Writes |
|---|---|---|---|
| `tune_on_dev.py` | yes | Prints SAR values at the 10 dev points and runs the 40-combination threshold grid. Never reads the 36 points. | console only |
| `run_pipeline.py` | yes | The full analysis (§2, steps 1–6), about 40 s. | `outputs/` deliverables |
| `sample_metrics.py` | no | Precision, recall, F1 and accuracy per method and vote level (plus RF if present). | `outputs/validation_metrics.csv` |
| `ml_selftrain.py` | yes | Optional Random Forest self-training (§3.13), needs scikit-learn. Re-run `sample_metrics.py` afterwards. | `outputs/ml_rf_flood_probability.tif`, `outputs/ml_rf_comparison.csv` |
| `sensitivity_analysis.py` | yes | One-at-a-time sensitivity: change threshold, open-water limit, speckle window, minimum patch; re-runs the 5 methods and vote. Area stays within −12.5 % to +5.6 % and no variant gives a false positive. | `outputs/sensitivity_analysis.csv` |
| `extra_analysis.py` | yes | Land cover inside the flood, share already dark before the breach, error analysis with Sentinel-2 MNDWI, provenance (scene IDs, parameters, versions, git commit), field verification pack with Galileo position fields. | `outputs/flood_landcover.csv`, `error_analysis.csv`, `run_provenance.json`, `field_verification_pack.geojson` |
| `build_app_assets.py` | yes | Reprojects radar images to EPSG:4326 PNGs (20 m), evidence chips per priority location, GeoJSON layers. | `work/web_assets/` |
| `build_frontend_data.py` | yes | Packs everything for the web map (see below) and stamps a build version for cache-busting. | `frontend/data/`, the `?v=` stamps in `frontend/index.html` |

Main helpers in `build_frontend_data.py`:
- `road_key()` and `build_priority()`: group the road segments of one named road (for example the 5 Toshkent–Jizzax
  segments) into a single card.
- `pixelinfo()`: a 20 m RGBA PNG used for hover. R = votes, G = WorldCover class, B = 255 for permanent water,
  otherwise the RF probability 0–100, A = inside the AOI. It also draws the flood overlays per vote level and the
  violet AI overlay.
- `pointinfo()`: the same channels on the **original 10 m UTM grid**, used by the upload checker so its results are
  identical to the pipeline.

---

## 7. Web map (`frontend/js/app.js`)

A single file with no build step. One `state` object (threshold, image mode, swipe position, layers, selection,
view, zoom) is mirrored to the URL, so "Copy link to this view" reproduces exactly what you see.

| Group | Functions | What they do |
|---|---|---|
| State and URL | `readUrl`, `writeUrl` | URL query ↔ `state` |
| Storage | `loadChecked`, `saveChecked` | "Checked" marks in `localStorage` (`sardoba:checked`) |
| Data | `getJSON`, `dv` | Load JSON; add the build version to image URLs (cache-busting) |
| Pixel info | `loadPixelInfo`, `pixelAt`, `pixelText` | Read `pixelinfo.png` into a canvas; hover tooltip (votes, AI %, land cover) |
| Map | `initMap`, `fitPilot`, `applyLayers` | Leaflet map, panes and image overlays (radar, flood, AI, permanent water), roads, markers; show and hide layers |
| Swipe | `swipeActive`, `updateClip`, `initSwipe` | Before/after comparison by clipping the "after" panes at the handle |
| Threshold and numbers | `renderThreshold`, `setThreshold`, `renderKpi` | 1–5 buttons; area, cropland and roads for the chosen level |
| Inspect list | `visibleGroups`, `renderChips`, `renderCards`, `markerEls`, `select`, `exportGeoJSON` | Filtered priority cards, selection ↔ map markers, GeoJSON export |
| Map events | `onMapHover`, `onMapTap` | Pixel tooltip (desktop), tapped-pixel line (mobile) |
| Responsive panels | `openInspect`, `openSheet`, `openLayers`, `initSheet`, `placeInspect` | Tablet drawer, mobile bottom sheet and layers sheet |
| Pages | `showView`, `renderMethod`, `renderSample`, `metricsBlock`, `renderDownloads` | Method, Sample check (with precision/recall/F1 table) and Downloads tabs |
| Upload checker | `latLonToUtm`, `loadPointGrid`, `lookupPoint`, `normLabel`, `parseUpload`, `categorize`, `checkerBlock`, `runChecker`, `onUpload`, `downloadChecker`, `bindChecker` | "Check your own points": parse CSV/GeoJSON, convert lat/lon to UTM 42N with the standard transverse Mercator formulas, read votes, AI and land cover from `pointinfo.png`, compute the 5 categories and P/R/F1, show on the map, download the CSV |
| Start | `bindEvents`, `boot` | Wire up controls, load data, first render |

The upload checker runs entirely in the browser (nothing is sent to a server). We tested it on the 36 validation
points: the coordinate conversion matches pyproj within 1 mm, and the result reproduces 10 / 0 / 4 / 14 / 8.

---

## 8. Outputs (`outputs/`)

| File | Content |
|---|---|
| `summary_metrics.csv` | Headline numbers and the 5 category counts |
| `new_flood_extent.gpkg` | Likely flood polygons (≥ 3 votes), EPSG:32642 |
| `possible_flood_extent.gpkg` | Possible flood polygons (≥ 1 vote) |
| `flood_votes.tif` | Votes 0–5 per pixel |
| `exposed_cropland.tif` | Flooded cropland mask |
| `exposed_roads.gpkg`, `exposed_roads_by_class.csv` | Clipped road pieces, km per OSM class |
| `validation_results.csv` | All 36 points: label, our result, category, ΔVV, VV after, ΔVH, votes |
| `priority_locations.csv` | 15 ranked locations (template format, EPSG:4326) |
| `method_comparison.csv` | Area, exposure and sample counts per method and vote level |
| `validation_metrics.csv` | Precision, recall, F1, accuracy |
| `ml_rf_flood_probability.tif`, `ml_rf_comparison.csv` | Optional Random Forest experiment |

---

## 9. Deployment

Pushing to `main` (changes in `frontend/`, `outputs/` or `deploy/`) runs `.github/workflows/deploy.yml`:
1. rsync `frontend/`, `outputs/` and `deploy/` to `/opt/flood-app` on the server, as the unprivileged user `flood`;
2. `deploy/remote_deploy.sh` checks that the key files arrived;
3. nginx (`deploy/nginx-flood.conf`, HTTPS via certbot) serves `frontend/` as static files. Old `/v2/` links
   redirect to `/`.

Nothing runs on the server except nginx: no Python and no database.

---

## 10. Quick answers for Q&A

- **Why not deep learning?** No training labels (10 dev points), one event, and the challenge values
  explainability. We still tested ML (Random Forest self-training): it agrees with the rules but cannot be shown
  to be better without real labels.
- **Why five methods if M3 alone scores slightly higher?** The difference is one point out of 28. Choosing a
  method by its validation score would be tuning on the test set. M3 also maps about 3,000 ha more (likely false
  alarms the small sample cannot reveal). Voting gives a per-pixel confidence.
- **How were false positives and misses counted?** Each of the 36 points was compared with the ≥ 3-vote map
  (§3.11). "Uncertain" depends only on the reference label.
- **What breaks the method?** Double bounce (flooded crops and buildings get brighter), late imagery, wet fields,
  smooth asphalt.
- **Can it run on new input?** New points: upload them on the Sample check tab. A new area or date: replace the
  data pack and run `python scripts/run_pipeline.py`.
- **Which parts were AI-assisted?** See `README.md` §8. Claude was used as a coding assistant. The approach,
  parameter choices, checks and conclusions are the team's.
