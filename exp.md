# exp.md — Technical Explainer: AI-Integrated 2D-to-3D BIM Construction Pace Predictor

This document explains what the project does, how the files fit together, why
Groq was chosen as the LLM provider, how the AI and the deterministic math
divide the work, and how the system could be extended to take input from a
drone. It's written to be defensible in a walkthrough or viva — enough depth
to answer "why did you do it this way" follow-ups, without drowning in code.

---

## 1. What the project actually does

Input: a set of 2D CAD drawings (PDF) for an industrial shed/godown —
a PLAN sheet, a SECTION/ELEVATION sheet, and optionally a Column & Footing
detail sheet.

The system:
1. **Parses** those PDFs directly (no OCR needed — the PDFs carry real vector
   text/coordinates) to pull out the building's real dimensions: overall
   length/width, wall height, wall-top/eaves/ridge levels, wall thickness,
   footing/column sizes, steel member sizes.
2. **Computes a Bill of Quantities (BOQ)** from those real dimensions — brick
   count, cement bags, sand volume, water — using plain construction-estimation
   formulas (no AI here; see Section 5).
3. **Builds a 3D model** of the building (Three.js) from the same extracted
   dimensions — walls, steel columns, footings, roof, and the "gap" areas that
   still need cladding.
4. **Simulates construction progress** — given a completion percentage, it
   shows what the building would actually look like at that point, growing
   each part of the structure (foundation → steel frame → walls → cladding →
   roof) in the real order a shed goes up.
5. **Predicts pace** — using an LLM (Groq) to orchestrate the BOQ + a
   productivity rate into a "how many days left, what materials are still
   needed, and why" answer, in plain English.

It's a "give me the drawings, tell me what to buy and how long it'll take"
tool, with an added twist: it also answers "we're 65% done — what's left?"
instead of only ever re-predicting the whole build from zero.

---

## 2. Architecture overview

```
 PDF uploads                 FastAPI backend                  React frontend
 ┌───────────┐   parse    ┌───────────────────┐   JSON     ┌───────────────────┐
 │ PLAN.pdf  │ ─────────► │ plan/section/      │ ─────────► │ Three.js renderer │
 │ SECTION   │            │ foundation_analysis│            │ (3D model + tags) │
 │ STR-01    │            └─────────┬──────────┘            └───────────────────┘
 └───────────┘                      │ envelope + BOQ                  ▲
                                     ▼                                 │
                          ┌───────────────────┐          GET /model?completed_fraction=..
                          │ envelope_takeoff / │◄────── construction_progress.py
                          │ material_takeoff   │        (stage-by-stage growth sim)
                          └─────────┬──────────┘
                                    │ quantities + dimensions
                                    ▼
                          ┌───────────────────┐   tool calls   ┌────────────┐
                          │ pace_prediction.py │ ─────────────► │ Groq LLM   │
                          │ (orchestrator)     │ ◄───────────── │ (tool use) │
                          └─────────┬──────────┘   results      └────────────┘
                                    │ completion date + narrative
                                    ▼
                          React "AI Pace Prediction" panel
```

Backend: **Python / FastAPI**, SQLite (via SQLAlchemy) for persistence,
PyMuPDF for PDF parsing.
Frontend: **React 19 + Three.js**, Tailwind for styling, Axios for API calls.
AI: **Groq** — an inference provider, not a model itself (explained in
Section 4).

---

## 3. File-by-file breakdown

### Backend (`backend/app/`)

| File | What it does |
|---|---|
| `main.py` | FastAPI entrypoint — defines every HTTP endpoint and wires the services below together in the right order per request. |
| `db.py` | SQLAlchemy engine/session setup; points at a local SQLite file in dev. |
| `models.py` | The 4 database tables: `Project`, `Element` (a wall/column/etc. with its geometry), `PaceEstimate`, `ProgressSnapshot`. |
| `services/pdf_parser.py` | Opens a PDF with PyMuPDF and extracts positioned text + vector line drawings; flags whether a page is vector (parseable) or scanned (would need a vision fallback). |
| `services/plan_analysis.py` | Reads the PLAN sheet: overall building length/width and door/window opening tags, straight from the sheet's own printed dimension text. |
| `services/section_analysis.py` | Reads the SECTION sheet: FFL, wall height, eaves/ridge levels, wall thickness, and the steel column cross-section size. |
| `services/foundation_analysis.py` | Reads the Column & Footing sheet: footing/pedestal sizes and real column count. |
| `services/dimension_matching.py` | Matches raw dimension text to the wall geometry it's labelling (older, floor-plan-era module, still used for text-to-geometry association). |
| `services/geometry.py` | Small shared primitives — a line-segment type and a point-to-segment projection helper. |
| `services/envelope_takeoff.py` | Combines plan + section data into the "4-sided envelope": 2 long walls + 2 gable walls, each with real area, plus derived cladding area. |
| `services/extrusion.py` | Turns the envelope + foundation data into actual 3D geometry — wall boxes, the triangular gable infill, steel columns positioned at the wall face, roof panels. |
| `services/quantity_takeoff.py` | Pure arithmetic: wall volume → brick count → cement/sand volume, from brick size and cement:sand ratio. No LLM involved. |
| `services/material_takeoff.py` | Adds labour-time math on top of quantities — working days for bricklaying and for cladding installation, from team size and productivity rates. |
| `services/envelope_report.py` | Assembles everything above into the report the UI displays (Dimension Analysis / Wall Schedule / Total Material Required) and a flattened dict for the LLM's context. |
| `services/construction_progress.py` | The progress simulator — given a 0–1 completion fraction, grows each element (footing → steel → wall → cladding → roof) to the right partial size for that stage. |
| `services/pace_prediction.py` | The Groq tool-calling orchestrator — the "AI" part. Explained fully in Sections 4–5. |
| `services/suggestions.py` | A second, smaller Groq call — given a pace prediction and constraints (deadline, budget), returns 2-4 short trade-off suggestions. |

### Frontend (`frontend/src/`)

| File | What it does |
|---|---|
| `App.jsx` | Top-level layout and state — holds the current project ID, the progress-preview fraction, and wires all panels together. |
| `api/client.js` | Thin Axios wrapper — one function per backend endpoint. |
| `components/UploadScreen.jsx` | The initial "upload your PDFs" screen, before a project exists. |
| `components/ThreeRenderer.jsx` | Owns the Three.js scene — builds meshes from the `/model` JSON, colors real vs. gap elements differently, places floating 3D annotations. |
| `components/RendererControls.jsx` | Camera presets, orbit toggle, layer visibility checkboxes. |
| `components/EnvelopeReportPanel.jsx` | Renders the BOQ report (dimensions, wall schedule, material totals) and lets the user tune brick size / mason count. |
| `components/PaceModule.jsx` | The "AI Pace Prediction" form — construction metrics in, calls `predictPace`, and (new) forwards the current progress fraction so it predicts *remaining* work when one is set. |
| `components/AnswerPopup.jsx` | Displays the LLM's structured answer — completion date, material breakdown, narrative. |
| `components/SuggestionsStrip.jsx` | Displays the second LLM call's trade-off suggestions. |
| `components/ProgressUpload.jsx` | The progress slider — drives both the 3D "preview at X%" render and (via `App.jsx`) the pace module's remaining-work prediction. |

### How they connect, end to end

1. `UploadScreen` → `POST /api/import-shed-drawings` → `main.py` calls
   `pdf_parser` → `plan_analysis` / `section_analysis` / `foundation_analysis`
   → `envelope_takeoff` → `extrusion`, and persists the result as `Element`
   rows tied to a new `Project`.
2. `ThreeRenderer` → `GET /api/project/{id}/model` → reads those `Element`
   rows back as JSON. If `completed_fraction` is passed, `construction_progress.py`
   resizes/repositions each element before returning it.
3. `EnvelopeReportPanel` → `GET /api/project/{id}/envelope-report` →
   re-runs `envelope_takeoff` + `material_takeoff` with the user's current
   brick/mason inputs (cheap enough to recompute on every change rather than
   cache).
4. `PaceModule` → `POST /api/project/{id}/predict-pace` → `main.py` builds
   the AI context (`envelope_report.report_to_ai_context`) and calls
   `pace_prediction.predict_pace`, which talks to Groq.
5. `ProgressUpload`'s slider fraction is lifted to `App.jsx` state
   (`previewFraction`) and passed down to *both* `ThreeRenderer` (for the 3D
   preview) and `PaceModule` (for the remaining-work prediction) — one slider,
   two consumers.

---

## 4. The LLM part

**Provider: Groq. Model: `openai/gpt-oss-120b`.**

### What Groq actually is

Groq is not a model — it's an inference host that runs open-weight models
(Meta's Llama family, OpenAI's open-weight `gpt-oss` models, etc.) on custom
hardware (LPUs — "Language Processing Units") built specifically for fast,
low-latency token generation. The pitch is speed: Groq-hosted inference is
typically several times faster than equivalent calls to OpenAI/Anthropic's
own APIs, at a much lower cost per token (including a usable free tier),
which matters for this app because a prediction happens inline in an
interactive UI — the user is watching a spinner.

### Why this model specifically

The original design called for `llama-3.3-70b-versatile`. That model has
since been retired from Groq's hosted lineup, so the project moved to
`openai/gpt-oss-120b` — the largest model currently on Groq confirmed to
support **tool calling** (function calling), which is the one non-negotiable
requirement (see Section 5 — without tool calling, the whole
"LLM-orchestrates-deterministic-math" design doesn't work).

### Alternatives considered, and why not

| Option | Why not chosen |
|---|---|
| **OpenAI (GPT-4o / GPT-4o-mini)** | Excellent tool-calling support, but noticeably slower and paid-only per call — worse fit for an interactive tool with no revenue model behind it yet. |
| **Anthropic Claude** | Same story — strong reasoning and tool use, but higher latency/cost per call than Groq for a task that's mostly "call 6-8 small functions in order and narrate the result," which doesn't need frontier-model reasoning depth. |
| **Local model via Ollama** | No API cost or rate limits, and full data control, but requires a GPU on whatever machine serves the app, and tool-calling reliability on small local models is inconsistent — a real risk for a pipeline that depends on strict JSON-schema tool calls. |
| **Rule-based system, no LLM at all** | Actually the closest competitor — the deterministic math (Section 5) already does the heavy lifting. But then there's no natural-language narrative, and no simple way to have a component "interpret" a missing input (e.g. no `completed_fraction` given → just predict the whole build) without hand-coding every branch. |

Net: Groq was picked for **speed + tool-calling support + cost**, in that
order, given this is a prototype where "the AI feels instant" matters more
than raw reasoning power the task doesn't need anyway.

---

## 5. How the AI + formula combo actually predicts

This is the part worth being precise about, because it's easy to
undersell or oversell: **the LLM never does arithmetic.** Every number in
the final answer comes from a plain Python function; the LLM's only jobs are
(a) deciding which function to call, in what order, with what inputs, and
(b) writing the narrative sentence around the results.

### The formulas (deterministic, in `quantity_takeoff.py` / `material_takeoff.py`)

- **Brick count** = `(wall_volume × (1 − mortar_fraction)) / brick_volume`,
  where `mortar_fraction` (≈30%) is a standard construction-estimation rule
  of thumb for mortar joints.
- **Cement / sand volume** = `mortar_volume × ratio_share`, split by the
  user's cement:sand ratio (e.g. 1:5).
- **Cement bags** = `cement_volume / 1.25 cu.ft` (a standard 50 kg bag).
- **Working days** = `quantity / (team_size × hours_per_day × productivity_rate)`,
  computed once for bricklaying and once for cladding installation, then
  summed (they run sequentially — cladding needs the wall it sits on built
  first).

None of this is AI. It's the same math a site engineer would do with a
calculator and a rate book.

### The stage-aware progress model (`construction_progress.py`)

A shed doesn't get built as "35% of everything, uniformly." It goes up in a
real order: footings → steel frame → brick walls → cladding → roof. This
project encodes that order as five **stage weights** (documented estimation
defaults: foundation 15%, steel frame 15%, walls 35%, cladding 20%, roof
15%) that partition the 0–100% completion scale into windows. So "65%
overall complete" maps to "the wall stage (which owns the 30–65% window) is
exactly finished, and the cladding stage (65–85%) hasn't started." This is
also deterministic — no LLM — but it's the key piece that makes the
"remaining work" prediction correct instead of naively applying one flat
percentage to every material.

### Where the LLM actually comes in

`pace_prediction.py` gives the LLM a small, fixed toolbox — functions like
`calculate_material_needed`, `calculate_remaining_brick_count`,
`calculate_days_required`, `calculate_total_days_required` — and a system
prompt describing the required call order. The LLM:
1. Reads the request (today's date, BOQ inputs, extracted building context,
   optionally a completion fraction).
2. Calls the tools in sequence, feeding each tool's output into the next
   (e.g. remaining brick count → days required).
3. Once the last calculation tool has run, it's forced (via `tool_choice`)
   to call a final `submit_prediction` tool with the completion date, the
   material breakdown, and a written narrative that references the *actual*
   building (its real dimensions, not a generic paragraph).

The result: a fixed multiplication/division problem is guaranteed correct
because a human-reviewable Python function does it, while the "make sense of
a variable, sometimes-partial input and explain it back in plain English"
part — the part LLMs are actually good at — is what the LLM is asked to do.

---

## 6. Extending this to a drone

The current progress-input path is `POST /api/project/{id}/progress-photo`
— a manual percentage plus an optional photo. A drone would automate the
*capture* side of that (and eventually the percentage-estimation side too),
without changing the backend's contract at all.

### Proposed pipeline

```
 Drone flight            Ground/companion computer                 Existing backend
 ┌────────────┐  MAVLink  ┌───────────────────────────┐   HTTPS   ┌──────────────────────┐
 │ Autopilot  │◄─────────►│ Mission script (pymavlink/ │ ────────► │ POST /progress-photo │
 │ + camera   │  telemetry│ DroneKit) — flies a fixed  │  photo +  │ (already exists)     │
 └────────────┘           │ grid/orbit over the site   │  % or raw │                       │
                          └─────────────┬─────────────┘   image    └──────────┬───────────┘
                                        │ captured frames                       │
                                        ▼                                       ▼
                          ┌───────────────────────────┐             construction_progress.py
                          │ OpenCV / ffmpeg-python —   │             re-renders the 3D model
                          │ extract still frames from  │             at the estimated %
                          │ video, or use captured     │
                          │ stills directly            │
                          └─────────────┬─────────────┘
                                        │
                                        ▼
                          ┌───────────────────────────┐
                          │ Groq VISION model (already │
                          │ named in BUILD.md as the   │
                          │ planned upgrade path) or a │
                          │ lightweight CV/YOLO model  │
                          │ estimates % complete from  │
                          │ the image(s)               │
                          └───────────────────────────┘
```

### Python libraries needed

- **`pymavlink`** or **`dronekit`** — talk to the flight controller (PX4 /
  ArduPilot) over MAVLink: arm, take off, fly a pre-programmed
  grid/orbit path over the site, land. (DroneKit is the friendlier
  high-level API; `pymavlink` is lower-level and still maintained if
  DroneKit's older dependencies become a problem.)
- **`opencv-python`** — pull frames from a live video feed or a recorded
  flight video, basic image preprocessing (undistort, crop to the site).
- **`ffmpeg-python`** — if the drone records video rather than stills,
  extract frames at a fixed interval.
- **`Pillow`** — already a backend dependency; reused for any image resize/
  format conversion before upload.
- **`requests` / `httpx`** — POST the captured image straight to the
  existing `/api/project/{id}/progress-photo` endpoint; no new backend route
  needed for the manual-percentage path.
- **`groq`** — already a backend dependency. The same client used for pace
  prediction can call a Groq **vision** model (BUILD.md already names
  `llama-3.2-90b-vision` as the intended upgrade path for exactly this —
  "site photo comparison" — so no new provider decision is needed) to turn
  an aerial photo into an estimated completion percentage, replacing the
  manual slider input.
- **Optional, for a serious photogrammetry pipeline**: **OpenDroneMap
  (ODM)** or **Pix4D** to stitch multiple aerial photos into a georeferenced
  orthomosaic/point cloud, which could eventually be compared directly
  against the 3D BIM model's geometry instead of just eyeballing a
  percentage from a single photo. This is a meaningfully bigger lift (needs
  many overlapping photos per flight, GPU time to process) and would be a
  phase-2 upgrade, not a first cut.

### Hardware / operational requisites

- A drone with **RTK GPS** (or at least a good GPS + gimbal-stabilized
  camera) — accuracy matters if the goal is ever to compare captured
  geometry against the BIM model's real-world coordinates, not just
  "does it look more built than last week."
- A **companion computer or ground control laptop** running Mission
  Planner or QGroundControl (or a custom `pymavlink` script) to fly a
  repeatable, identical flight path every time — consistency between
  flights is what makes percentage comparisons meaningful.
- A stable **telemetry/Wi-Fi link** for live feed, or just recover the SD
  card / video file post-flight if live streaming isn't available.
- Site-side: consistent lighting/flight time-of-day if using raw photo
  brightness/color as any part of the estimation signal, since that's the
  kind of thing that quietly wrecks vision-model consistency between
  flights.

None of this requires changing the backend's API surface — the drone is
purely a smarter, automated way to produce the same
`(photo, completed_fraction)` pair a human currently uploads by hand.
