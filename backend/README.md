# Backend — AI-Integrated 2D-to-3D BIM Construction Pace Predictor

FastAPI backend. See `../BUILD.md` (copied from the original build plan) for full architecture.

## Setup

```
python -m venv venv
./venv/Scripts/python.exe -m pip install -r requirements.txt
```

## Run

```
./venv/Scripts/python.exe -m uvicorn app.main:app --reload
```

## Test

```
./venv/Scripts/python.exe -m pytest tests/ -v
```

## Status (BUILD.md Section 7)

- [x] `app/services/pdf_parser.py` — Section 5.1: extract words + vector paths from PDF, classify vector vs. scanned. Solid — matches the file's confirmed counts exactly.
- [x] `app/services/wall_detection.py` — Section 5.2: angle clustering + parallel-line-pair wall detection. Four real bugs found and fixed against the real file, each with a regression test:
  - Cross-hatch fill (thousands of short same-color strokes) misread as ~100 fake diagonal "walls" — fixed via `detect_hatch_colors`.
  - Two walls sharing a gridline but far apart (e.g. from two separate floor-plan drawings on one page) were bridged into one impossibly long wall — fixed via `MAX_COLLINEAR_GAP` in `build_lanes`.
  - `pair_walls`' overlap check divided by the *shorter* lane's span, letting a short spurious line steal a pairing from the true long wall face — first fixed by requiring overlap against the *longer* span, which stopped that bug but also rejected legitimate partial (T-junction) matches with similar overlap ratios.
  - **T-junction fix**: `pair_walls` used to lock each lane into exactly one partner for its whole length, which can't represent a wall face interrupted partway along its run by a perpendicular partition (needs a *different* partner on each side of the junction). Reworked into interval-based multi-partner matching — each accepted pairing only claims the specific sub-interval it covers, so a later pairing can still claim the rest of the same lane. This also superseded the "longer span" patch above (reverted `_overlap_fraction` to the shorter-span denominator; the interval-subtraction now provides the real protection). Result on the real file: wall count 36 → 61, room polygons 8 → 19.
- [x] `app/services/dimension_matching.py` — Section 5.3: parses "22'-3\"" style dimension strings (incl. the half-inch fraction glyph PyMuPDF splits into two words) and matches them to walls by proximity/orientation. Built and tested, but empirically unreliable on this drawing's chain-dimensioning convention — `confidence` correctly reports "low" rather than a misleadingly high count-only score.
- [x] `app/services/room_detection.py` — Section 5.4: room polygons via shapely polygonize + door-jamb-confirmed gap bridging (using door-swing curve endpoints), scale calibration from the printed BUILT-UP AREA against computed footprint area, and `calibrate_floors`/`split_floors` to handle a sheet holding multiple floor plans. **Both floors now calibrate consistently**: Ground Floor ~1.21 pt/in, First Floor ~1.12 pt/in (ratio ~1.08x) — matching the independent ~1.1–1.3 estimate from the drawing's own dimension text. Got here via two fixes: the T-junction fix above (ratio 2.4x → 1.65x), then raising `SNAP_TOLERANCE` from 6pt to 20pt (ratio 1.65x → 1.08x) after finding that many genuine wall corners on First Floor land 10–20pt apart — detection noise, not a real gap — which was blocking whole rooms from closing into polygons at all. Swept 6–40pt against both floors first: Ground Floor's footprint is provably unchanged across 6–24pt and only starts drifting (over-merging) above ~25pt, so 20pt is confirmed safe headroom, not a blind loosening. The former `xfail` cross-validation test now genuinely passes (bound tightened to 1.2, not left at the old loose 1.5).
- [x] `app/services/extrusion.py` — Section 5.5: calibrated walls -> 3D box elements (position/rotation/dimensions in feet, Y-up), ready for a Three.js renderer. Default wall height 10ft (no elevation data in a plan-view PDF).
- [x] `app/services/quantity_takeoff.py` — Section 5.7: deterministic wall volume -> brick count + cement/sand volume from user-supplied brick size and cement:sand ratio. Pure math, no LLM.
- [x] `app/models.py` / `app/db.py` — Section 5.11: SQLAlchemy models (Project, Element, ProgressSnapshot, PaceEstimate) + SQLite (dev) session setup.
- [x] `app/services/pace_prediction.py` — Section 5.9: Groq tool-calling orchestrator (`calculate_material_needed`, `calculate_water_required`, `calculate_days_required`, `get_remaining_quantity`, forced `submit_prediction` for structured output). Arithmetic stays in the tools, never freehand LLM math, per Section 11. Unit-tested against a fake client, **and verified live end-to-end against the real Groq API** (see model note below).
- [x] `app/services/suggestions.py` — Section 5.10: 2-4 short trade-off suggestions via a forced tool call. Same: unit-tested and live-verified.
- **Model note**: BUILD.md's original pick, `llama-3.3-70b-versatile`, has been retired from Groq's hosted lineup (confirmed live — returns a 404 `model_not_found`). Switched `GROQ_MODEL` in both modules to `openai/gpt-oss-120b`, the largest model confirmed (against this account's live model list) to support tool calling. `main.py` now also catches `groq.GroqError` alongside `RuntimeError` so a live API/model error surfaces as a clean 502, not an unhandled 500 — this bug was only caught by the live test, not the mocked ones.
- [x] `POST /api/project/{id}/progress-photo` — Section 5.8, phase 1 (BUILD.md's own recommended order: manual first, vision detection later): manual `completed_fraction` + optional photo upload, no vision analysis yet.
- [ ] Section 5.6 — vision-based fallback for scanned/flat PDFs (deferred — BUILD.md marks it "only needed if such files arise"; this project's test file is vector, not scanned).
- [ ] Section 5.8/5.11 vision upgrade — real photo-vs-plan deviation detection (deferred until manual-entry phase above is validated).
- [ ] Section 6 — the entire frontend (React + Three.js). Nothing built yet; no visual output exists.

**To actually test the Groq-backed endpoints (`predict-pace`, `suggestions`) live**, set `GROQ_API_KEY` in the environment before starting the server.

Sample test file: `../samples/Pavithra_LOFT.pdf` (confirmed vector PDF per BUILD.md Section 2) — turns out to contain **two separate floor plans** (GROUND FLOOR + FIRST FLOOR) side by side on one page, each with its own printed built-up area figure.

## Endpoints

| Method | Path | Section | Notes |
|---|---|---|---|
| GET | `/health` | — | |
| POST | `/api/import-pdf` | 5.1-5.5 | multipart PDF upload; parses, detects walls, calibrates, extrudes, persists |
| GET | `/api/project/{id}/model` | 6.1 | element geometry for the renderer |
| GET | `/api/project/{id}/boq` | 5.7 | query params: brick_length_in, brick_width_in, brick_height_in, cement_parts, sand_parts |
| POST | `/api/project/{id}/predict-pace` | 5.9 | JSON body; needs `GROQ_API_KEY` |
| POST | `/api/project/{id}/suggestions` | 5.10 | JSON body; needs `GROQ_API_KEY` |
| POST | `/api/project/{id}/progress-photo` | 5.8 | multipart form: `completed_fraction` + optional `photo` |
