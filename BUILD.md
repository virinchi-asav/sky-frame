# AI-Integrated 2D-to-3D BIM Construction Pace Predictor — Build Plan

Stack: **Python (FastAPI)** backend, **React** frontend, **Three.js** renderer, **Groq** (open-source LLM inference).

Input source: **vector PDFs** of an **industrial shed / godown structural drawing set** (plan + section/elevation + column & footing + earth beam sheets) — confirmed via real test files to contain extractable text (dimensions, level/opening tags) and vector line geometry. DXF/DWG support is secondary/deferred (see Section 8).

> **Scope pivot (2026-08-25):** this project originally targeted residential
> architectural floor plans (room-based). It has pivoted to industrial
> shed/godown structural drawing sets instead — a 4-sided rectangular
> envelope with no interior rooms. The old room-detection module and
> double-line wall-pair offset detection (tuned for room-plan PDFs) have
> been retired; PDF parsing core, dimension-string parsing, the Groq
> orchestrator, and the deterministic math pattern all carry over unchanged.
> The old sample (`Pavithra_LOFT.pdf`) has been removed from `samples/`.

---

## 1. Project Goal

Take an industrial shed/godown's 2D structural drawing set (4 PDFs: PLAN, SECTION/ELEVATION, Column & Footing details, Earth Beam details), extract the building's overall envelope dimensions and real levels directly from each sheet's vector data and embedded text, compute a 4-sided wall quantity takeoff (gross/net area, bricks required per side), generate an interactive 3D model (Three.js), and use an LLM (via Groq) to predict construction completion time and material requirements based on the extracted quantities plus user-provided construction metrics (brick size, cement:sand ratio, mason/helper count, working hours). A progress-tracking module later compares site photos against the plan to detect deviations and re-forecast.

---

## 2. Confirmed Input Data (from real test files)

Tested against a real project's drawing set (`PLAN-Model.pdf`, `SECTION -Model.pdf`, plus `STR-01-COLUMN & FOOTING DETAILS.pdf` and `STR-02-EARTH BEAM DETAIL.pdf`, all in `samples/`) — "PROPOSED GODOWN AT POTHUMBU". Findings:

- **PLAN sheet**: 1 page, vector PDF, 200 text words, 1109 vector drawing paths (7150 line items). States the overall building outline dimensions directly as printed text (no room labels to cross-check against, unlike the old scope) — a vertical-reading dimension chain gives building **length**, a horizontal-reading one gives building **width**. Door/window openings are tagged with a bare `D`/`W` letter along the perimeter (this drafting office's sheets carry no separate opening-size schedule). Also states FFL (`+4'-0"`) and a column grid (numbered 1-21, lettered A-P) matching the STR-01 sheet.
- **SECTION sheet** (elevation, section 'A-A'): 1 page, vector PDF, 240 text words, 9416 vector drawing paths (15184 line items). Carries a **vertical dimension chain** anchored near the `FFL` label giving, bottom-to-top: FFL height above datum, brick wall height, steel column extension above the wall — i.e. everything needed to compute wall-top and eaves levels without any elevation-view guessing. Wall thickness is stated separately as a general note, e.g. `9" TK BRICK WALL`.
- **Column & Footing / Earth Beam sheets**: parsed for later cross-checks (column grid spacing vs. PLAN) and BOQ (footing/beam concrete), not needed for the wall envelope takeoff itself.
- **No room polygons, no room labels** — this drawing type has none; the 4-sided rectangular envelope is fully described by the PLAN's two overall dimensions.

Validated end-to-end against this real file (see `tests/test_plan_analysis.py`, `tests/test_section_analysis.py`): building width **51'-6"**, length **130'-3"** (the PLAN sheet's own outer-face figure — a separate STR-01 column-grid centerline total of ~129'-6" exists but isn't the wall length; see the note in `plan_analysis.py`), FFL **+4'-0"**, wall top **+13'-0"**, eaves **+20'-0"**, wall thickness **9"**.

This confirms a **deterministic parsing pipeline is viable** for this PDF type too — no vision-AI guessing required, since the overall envelope dimensions and levels are all printed text, not something that has to be inferred from wall geometry.

Note: an earlier DXF conversion of a different drawing (via a generic PDF→DXF auto-tracer) destroyed all vector/text structure — it produced ~29,000 anonymous `LINE`/`SPLINE` entities on a single unnamed layer, with no text, no dimensions, and no layer separation. **Conclusion: parse the original PDF directly. Do not route through a PDF→DXF conversion step.**

---

## 3. Architecture Overview

```
+-----------------------------------------------------------+
|                        React Frontend                     |
|  +-------------------------------------------------+      |
|  |        Three.js Renderer (full-screen bg)         |     |
|  +-------------------------------------------------+      |
|  +---------------+                                        |
|  | Renderer       |  Floating panel (left side)            |
|  | Control Module |                                        |
|  +---------------+                                        |
|  | AI / LLM       |                                        |
|  | Pace Module    |                                        |
|  +---------------+                                        |
|  | Answer Popup   |  (animated, same width)                |
|  +---------------+                                        |
|  | AI Suggestions |  (compact strip)                       |
|  +---------------+                                        |
+---------------------------+-------------------------------+
                             | REST
+---------------------------v-------------------------------+
|                  Python Backend (FastAPI)                  |
|  +----------------+ +----------------+ +----------------+  |
|  | PDF Parser      | | Plan Analysis   | | Section         |  |
|  | (PyMuPDF)       | | (overall L/W,   | | Analysis        |  |
|  |                 | |  D/W tags)      | | (FFL/height/    |  |
|  |                 | |                 | |  eaves chain)   |  |
|  +----------------+ +----------------+ +----------------+  |
|  +----------------+ +----------------+ +----------------+  |
|  | Envelope Wall   | | 3D Extrusion    | | Progress        |  |
|  | & Opening       | | Module          | | Detection (CV)  |  |
|  | Takeoff         | |                 | |                 |  |
|  +----------------+ +----------------+ +----------------+  |
|  +----------------+ +----------------+                     |
|  | Groq LLM        | | Database        |                     |
|  | Tool-Calling    | | (SQLite/        |                     |
|  | Orchestrator    | |  Postgres)      |                     |
|  +----------------+ +----------------+                     |
+-------------------------------------------------------------+
```

---

## 4. Tech Stack

| Layer | Tool | Purpose |
|---|---|---|
| Frontend framework | React (Vite) | UI, state management |
| 3D renderer | Three.js + OrbitControls | Model rendering, camera, layers |
| Frontend styling | Tailwind CSS | Panel UI |
| Backend framework | FastAPI (Python) | REST API, orchestration |
| PDF parsing | PyMuPDF (fitz) | Extract vector paths + positioned text from PDF |
| Numeric | numpy | Coordinate transforms, area/volume math |
| LLM inference | Groq API (llama-3.3-70b-versatile, tool-calling) | Pace/material prediction orchestration, suggestions |
| Vision (progress + fallback) | Groq vision model (llama-3.2-90b-vision) | Site photo comparison; fallback quantity estimation for scanned/flat PDFs |
| Database | SQLite (dev) / PostgreSQL (prod) | Store project, extracted geometry, BOQ, progress history |
| File storage | Local disk (dev) / S3 or Supabase (prod) | Store uploaded PDFs and progress photos |
| Deployment | Vercel (frontend), Render/Railway (backend) | Hosting |

---

## 5. Backend Modules (Python / FastAPI)

### 5.1 PDF Parsing Service
- Endpoint: `POST /api/import-pdf` (now accepts the PLAN + SECTION sheets of a 4-PDF shed drawing set; Column & Footing / Earth Beam sheets are stored for later BOQ but not parsed by the wall-envelope pipeline yet)
- Uses PyMuPDF: `page.get_text("words")` for text+coordinates, `page.get_drawings()` for vector paths (lines, curves, quads) with stroke color/width
- Detects whether the PDF is vector (has drawings/text) or scanned (no extractable text, or drawings count near zero) — routes accordingly:
  - Vector -> deterministic pipeline (5.2-5.4)
  - Scanned/flat -> vision-based fallback (5.6)

### 5.2 Plan Sheet Analysis (`plan_analysis.py`)
- Input: text words from the PLAN sheet (5.1)
- Parses dimension strings (reusing 5.3's generic parser) and picks the overall building **length** and **width** as the max value among vertical-reading (portrait) vs. horizontal-reading (landscape) dimension text respectively — the outer-face figure in a normal dimension chain is always the largest value in its own orientation
- Extracts door (`D`) / window (`W`) opening tags along the perimeter (position only — this drawing type's sheets carry no separate opening-size schedule, so sizes come from a user-overridable default, see 5.4)
- Output: `PlanAnalysis` — length, width, opening tag list

### 5.3 Dimension String Parsing (`dimension_matching.py`)
- Input: text words with coordinates (5.1)
- Parses dimension strings (e.g. `22'-3"`, `4'-3"`) into `DimensionText` objects (value in inches + bbox), merging the stacked half-inch-fraction glyph PyMuPDF sometimes splits across two words
- Generic and reused by both 5.2 (PLAN overall dimensions) and 5.4 (SECTION vertical chain) — not coupled to wall geometry
- (Legacy) also still provides wall<->dimension matching/scale-calibration helpers from the room-plan era, kept since they're still valid generic utilities, just unused by the current pipeline

### 5.4 Wall Envelope & Opening Takeoff Module
- **Section sheet parsing** (`section_analysis.py`): finds the vertical dimension chain anchored near the sheet's `FFL` label and reads it bottom-to-top as FFL height, brick wall height, steel column extension above the wall — giving wall-top level (`FFL + wall height`) and eaves level (`wall-top + steel extension`) without any elevation guessing. Also extracts wall thickness from a `<N>" TK ... WALL` general note.
- **Envelope takeoff** (`envelope_takeoff.py`): combines PLAN's overall length/width (5.2) + SECTION's wall height (above) into 4 wall sides — two long walls (length = building length) + two gable walls (length = building width), all at wall-top height (NOT eaves height — the steel-frame portion above the wall is cladding, a different trade). Computes gross area (length x height) and net area (gross minus door/window opening area, split evenly across the two long walls per the PLAN's D/W tag counts)
- Output: `EnvelopeTakeoff` — 4 `WallSide` entries with gross/net area, plus building length/width/thickness and FFL/wall-top/eaves levels
- Replaces the retired Room Detection module — this drawing type has no rooms; the building's footprint is fully described by its two overall PLAN dimensions

### 5.5 3D Extrusion Module
- **Pending rework** for the new envelope geometry (was built against per-wall room-plan segments; not yet rewired — see BUILD.md's pivot note). Will extrude the 4 `WallSide` entries from 5.4 into 3D boxes the same way the old module extruded arbitrary wall segments.
- Output (once rewired): structured JSON (list of wall/element objects: position, rotation, dimensions, type) for the frontend renderer to consume

### 5.6 Vision-Based Fallback (for scanned/flat PDFs or unresolved geometry)
- Endpoint: `POST /api/estimate-from-image`
- Renders the PDF page to an image and sends it to a Groq vision model, asking it to identify wall lines and read dimension/level text directly from the image
- Used only when 5.1 detects no extractable vector/text data, or when 5.2/5.4 fail to resolve ambiguous sheets
- Results are flagged in the UI as "AI-estimated" (lower confidence) vs. "extracted" (from real vector data)

### 5.7 Quantity Takeoff Engine (`material_takeoff.py`, `envelope_report.py`)
- Endpoint: `GET /api/project/{id}/boq` (to be updated to serve the new report shape — currently the underlying modules are built and tested, main.py wiring pending)
- **Brick count**: net wall area (5.4) ÷ brick-face coverage area (brick length x height + a mortar-joint allowance, user-input brick size) — an elevation/area-based calc, not the old volume-based one, per the new scope's explicit spec
- **Cement/sand**: total wall volume (net area x thickness) minus the placed bricks' own volume gives mortar volume, split into cement/sand by the user-input mix ratio (e.g. 1:5) and converted to standard 50kg cement bags
- **Working days**: net area ÷ (a tunable sqft-per-mason-per-day productivity rate x effective team size, where each helper counts as a fraction of a mason)
- All deterministic math, not LLM-guessed, matching the reference report structure (Dimension Analysis / 4-Sided Wall Quantities & Schedule / Total Material Required)

### 5.8 Progress Detection Service
- Endpoint: `POST /api/project/{id}/progress-photo`
- Accepts a site photo tagged to a specific wall/element
- Sends image + reference plan data to a vision model to detect current built height/extent and compare against the planned target
- Flags on-track vs. deviating (wrong height, misaligned position, missing element)
- Stores progress snapshot with timestamp; recalculates remaining quantity from actual vs. planned progress

### 5.9 Groq LLM Tool-Calling Orchestrator
- Endpoint: `POST /api/project/{id}/predict-pace`
- Input: BOQ (5.7, adjusted for any recorded progress from 5.8) + user metrics (brick size, cement ratio, water requirement, team size, working hours/day)
- Defines callable tools: `calculate_material_needed()`, `calculate_days_required()`, `get_remaining_quantity()` — the LLM orchestrates these rather than free-hand computing, so arithmetic stays accurate while the LLM handles interpretation of ambiguous/missing inputs and produces the narrative summary
- Output: `{ completion_date, material_needed, narrative_summary }`

### 5.10 AI Suggestions Generator
- Endpoint: `POST /api/project/{id}/suggestions`
- Given current pace + constraints, asks Groq LLM to reason over trade-offs (team size vs. deadline vs. budget)
- Returns 2-4 short suggestion strings

### 5.11 Database Models
- `Project` (id, name, pdf_file_path, created_at)
- `Element` (id, project_id, type [wall/room/etc.], geometry_json, source [extracted/ai_estimated], dimensions)
- `ProgressSnapshot` (id, project_id, element_id, photo_path, detected_value, on_track boolean, timestamp)
- `PaceEstimate` (id, project_id, computed_at, completion_date, material_needed_json, narrative)

---

## 6. Frontend Modules (React + Three.js)

### 6.1 Renderer (background layer)
- Full-viewport Three.js canvas mounted behind all UI panels
- Fetches element geometry from `/api/project/{id}/model` and builds meshes dynamically
- Orbit controls, camera presets, layer visibility toggles (per element type)

### 6.2 Renderer Control Module (panel, top)
- Orbit play/pause/reverse, speed slider, camera presets, layer toggles, video export (unchanged from prototype)

### 6.3 AI / LLM Pace Module (panel, middle)
- Inputs: brick size (l x b x h), cement:sand ratio, water requirement, team size, working hours/day
- "Predict pace" button -> calls `POST /api/project/{id}/predict-pace`
- Quantities come from the extracted BOQ automatically; only construction metrics are user-entered

### 6.4 Answer Popup (animated card)
- Slide/fade transition, appears directly under the LLM module, same panel width
- Displays: completion date, material needed, narrative summary

### 6.5 AI Suggestions Strip (compact, bottom)
- 2-4 suggestion bullets, refreshable

### 6.6 Progress Upload UI
- File input for site photos, tagged to a wall/element
- Displays detected completion % and on-track/deviation flag after backend processing

---

## 7. Build Order (Phased)

| Phase | Deliverable | Notes |
|---|---|---|
| 1 | PDF parsing: extract text + vector paths, confirm on real files | Validated against both PLAN-Model.pdf and SECTION -Model.pdf |
| 2 | PLAN sheet analysis -> overall length/width + D/W tags | Validated against real file: 130'-3" x 51'-6", matches given ground truth |
| 3 | Dimension string parsing (generic, reused by 2 and 4) | Carried over unchanged from the room-plan era |
| 4 | Section sheet analysis + envelope/opening takeoff | Validated against real file: FFL +4'-0", wall top +13'-0", eaves +20'-0", thickness 9" |
| 5 | 3D extrusion -> Three.js renderer consumes real geometry | **Pending** — rework for the new 4-side envelope geometry, not yet started |
| 6 | Material takeoff engine (BOQ) | Deterministic math from envelope takeoff (4); brick/cement/sand/working-days all built + unit tested |
| 7 | Groq tool-calling pace module + popup UI | Core "AI system" deliverable; carries over from the old scope with new BOQ inputs |
| 8 | AI suggestions module | Small addition once pace module works |
| 9 | Vision-based fallback for scanned/flat PDFs | Only needed if such files arise |
| 10 | Progress photo upload (start with manual % input) | Upgrade to real vision detection after |
| 11 | Vision-based plan-compliance / deviation detection | Upgrade of Phase 10 |
| 12 | DXF/DWG support (deferred, optional) | Only pursue if properly layered files become available |
| 13 | Column & Footing / Earth Beam sheet parsing (deferred, optional) | Only needed for BOQ scope beyond wall envelope (footing/beam concrete) |
| 14 | Deployment | Vercel + Render/Railway + Postgres |

---

## 8. Deferred: DXF/DWG Support

Tested DXF path against a real converted file and found it unusable for structured parsing: no layers, no text/dimensions, ~29,000 anonymous line/spline entities from auto-tracing. DXF/DWG support is deferred until a properly layered, dimensioned source file (native CAD export, not PDF-traced) becomes available. Until then, all input is treated as vector PDF via the pipeline in Section 5.

---

## 9. Environment Variables

```
GROQ_API_KEY=your_key_here
DATABASE_URL=sqlite:///./app.db
UPLOAD_DIR=./uploads
```

---

## 10. Key Open-Source Dependencies

**Backend (Python)**
```
fastapi
uvicorn
pymupdf
numpy
groq
sqlalchemy
python-multipart
pillow
```

**Frontend (React)**
```
three
axios
tailwindcss
```

---

## 11. Notes / Open Decisions

- Wall height now comes directly from the SECTION sheet's own vertical dimension chain (no default/guess needed) — a real improvement over the old room-plan scope, which had no elevation data at all.
- Door/window opening **sizes** have no source on this drafting office's sheets (tags are a bare `D`/`W`, no schedule) — `envelope_takeoff.py`'s `DEFAULT_DOOR_*`/`DEFAULT_WINDOW_*` constants are a stated assumption, not a measurement; override them once a real schedule or user-provided sizes are available.
- Building length has two candidate values on this drawing set — the PLAN sheet's own outer-face dimension (130'-3") vs. the STR-01 column-grid centerline total (~129'-6"). `plan_analysis.py` uses the PLAN sheet's outer-face figure for wall takeoff purposes (brickwork is built to the outer face, not the column centerline); the grid figure remains useful for column-count cross-checks, not wall length.
- Every extracted element should carry a `source` flag (extracted vs. ai_estimated) so the UI can visually distinguish confidence levels.
- Keep all material/date arithmetic in deterministic tool functions called by the LLM — never let the LLM compute final numbers freehand.
