# Product context

## What it is
Sardoba Flood Impact Explorer: a Streamlit app that shows where the 1 May 2020 Sardoba Dam breach
flooded (Sentinel-1 SAR, 23 Apr vs 5 May 2020), which cropland and roads were potentially exposed,
and which locations to inspect first.

## Who uses it
Primary: emergency-management operators and regional authorities planning field checks.
Secondary: hackathon jury and remote-sensing reviewers checking evidence and method.
Used on laptops and projected in a bright jury room.

## Primary jobs
1. See the likely flood extent and how confident it is (how many of 5 methods agree).
2. Read the headline exposure numbers (ha flooded, ha cropland, km roads) with their caveats.
3. Pick a priority location and see the before/after radar evidence for it.
4. Understand how the flood boundary was drawn and how it was checked (36-point sample).

## Mode
Operate (tool / dashboard). Clarity, scanability and honest uncertainty over expression.

## Decisions (2026-12-05)
- Keep Streamlit; restyle with theme + CSS (deadline 2026-12-06 12:00).
- Light theme (projector-friendly).
- Tone: calm operations console; never claims damage — assets are "potentially exposed".

## Constraints
- Runs locally from `app/assets/` + `outputs/`; no data pack needed.
- Live demo path must fit in ≤ 60 s.
