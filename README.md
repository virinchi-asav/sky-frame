# Sky-Frame

AI-integrated 2D-to-3D BIM construction pace predictor for industrial
shed/godown structures. Upload a drawing set (PLAN + SECTION/ELEVATION, plus
an optional Column & Footing sheet), get a real 4-sided material takeoff, an
interactive 3D model with a construction-progress simulation, and an
AI-orchestrated pace prediction — grounded in the actual extracted geometry,
not a generic estimate.

## What it does

- **Parses real 2D drawings** — PLAN, SECTION/ELEVATION, and Column &
  Footing sheets (vector PDFs) — extracting real dimensions, levels, wall
  thickness, and foundation sizes, no manual re-entry.
- **Computes a real material takeoff** — brick count, cement/sand volume,
  and per-side wall schedule, from the extracted geometry and user-tunable
  brick size / mortar ratio / crew size.
- **Renders an interactive 3D model** (Three.js) — walls, steel frame,
  footings, roof, and the real cladding "gap" areas, with floating
  dimension annotations.
- **Simulates construction progress** — given a completion percentage,
  grows the building stage-by-stage (foundation → steel frame → walls →
  cladding → roof) in the real order a shed actually goes up, instead of
  scaling everything uniformly.
- **Predicts pace with an LLM (Groq)** that orchestrates deterministic
  calculation tools rather than computing numbers itself — arithmetic stays
  exact, the model handles interpretation and narrative. Supports both a
  full-build forecast and a stage-aware "what's left" forecast from a
  logged completion percentage.
- **Plans worker allocation** — treats each wall side as its own physical
  work front with a real capacity limit, and allocates a crew across fronts
  to minimize the slowest one, flagging workers beyond total capacity as
  wasted rather than silently assumed to help.
- **Detects progress from a photo** — an uploaded site photo can be
  analyzed by a vision-capable model instead of manually setting a slider,
  with the model's reasoning surfaced back to the user.
- **Tracks planned-vs-actual schedule variance** — compares logged progress
  against an expected-progress timeline anchored to a real construction
  start date, flagging Ahead / On track / Behind.
- **Generates and emails a consolidated project report** — dimension
  analysis, material takeoff, pace history, and the site progress log, as a
  printable page, a CSV export, or an emailed HTML report with the CSV
  attached.

## Tech stack

| Layer | Technology |
|---|---|
| Backend | Python, FastAPI, SQLAlchemy (SQLite in dev) |
| PDF parsing | PyMuPDF |
| 3D renderer | React 19, Three.js |
| AI / LLM | Groq (tool-calling orchestration + vision) |
| Email | SMTP (`smtplib`) |

## Project structure

```
backend/
  app/
    main.py                 # FastAPI routes
    models.py                # SQLAlchemy models (Project, Element, ProgressSnapshot, PaceEstimate)
    services/                 # All business logic — one concern per file
      pdf_parser.py            # PDF text/vector extraction
      plan_analysis.py         # PLAN sheet parsing
      section_analysis.py      # SECTION sheet parsing
      foundation_analysis.py   # Column & Footing sheet parsing
      envelope_takeoff.py      # 4-sided wall envelope quantities
      extrusion.py              # 3D geometry generation
      quantity_takeoff.py      # Brick/cement/sand math
      material_takeoff.py      # Labor-time math
      construction_progress.py # Stage-by-stage progress simulation + variance timeline
      crew_scheduling.py       # Worker-capacity-aware crew allocation
      pace_prediction.py       # Groq tool-calling orchestrator
      suggestions.py           # Groq trade-off suggestions
      vision_progress.py       # Vision-based progress detection
      mailer.py                 # Report email delivery
      envelope_report.py        # Assembles the consolidated report
  tests/                       # pytest suite, one file per service
frontend/
  src/
    App.jsx                   # Top-level layout and shared state
    components/                 # One panel/concern per file
    api/client.js               # Backend API wrapper
BUILD.md         # Original architecture/build plan
exp.md           # Technical explainer (LLM choice, formulas, drone-integration path)
CHECKLIST.md     # Feature backlog and bugs found/fixed
```

## Setup

### Backend

```bash
cd backend
python -m venv venv
./venv/Scripts/python.exe -m pip install -r requirements.txt
```

Create `backend/.env`:

```
GROQ_API_KEY=your_groq_key
DATABASE_URL=sqlite:///./app.db
UPLOAD_DIR=./uploads

# Optional — only needed for the email-report feature
SMTP_HOST=smtp.office365.com
SMTP_PORT=587
SMTP_USERNAME=your_email@example.com
SMTP_PASSWORD=your_password_or_app_key
REPORT_RECIPIENTS=someone@example.com
```

Run:

```bash
./venv/Scripts/python.exe -m uvicorn app.main:app --reload
```

Test:

```bash
./venv/Scripts/python.exe -m pytest -q
```

### Frontend

```bash
cd frontend
npm install
npm run dev
```

Vite proxies `/api` to `http://127.0.0.1:8000` — start the backend first.

## API overview

| Method | Path | Purpose |
|---|---|---|
| POST | `/api/import-shed-drawings` | Upload PLAN + SECTION (+ optional Column & Footing) sheets |
| GET | `/api/project/{id}/model` | 3D element geometry; `?completed_fraction=` for the progress simulation |
| GET | `/api/project/{id}/envelope-report` | Dimension analysis + material takeoff |
| POST | `/api/project/{id}/predict-pace` | Groq-orchestrated pace prediction (full build or remaining work) |
| POST | `/api/project/{id}/suggestions` | Groq trade-off suggestions |
| POST | `/api/project/{id}/progress-photo` | Log site progress (manual % or vision-detected from a photo) |
| GET | `/api/project/{id}/report` | Consolidated report: takeoff + pace history + progress log with variance |
| GET | `/api/project/{id}/crew-plan` | Worker-capacity-aware crew allocation across wall fronts |
| POST | `/api/project/{id}/report/email` | Emails the consolidated report (HTML + CSV attachment) |

## Further reading

- [`BUILD.md`](BUILD.md) — the original architecture and build plan
- [`exp.md`](exp.md) — technical explainer: why Groq, how the AI/formula
  split works, and a drone-integration path
- [`CHECKLIST.md`](CHECKLIST.md) — feature backlog, and a log of real bugs
  found and fixed during development
