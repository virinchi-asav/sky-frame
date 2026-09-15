# CHECKLIST.md — Priority Backlog

Ordered by value-for-effort, not by when the idea came up. "Done" items link
to the piece of the codebase that implements them.

## P0 — small, high-value, no new dependencies

- [x] **Procurement CSV export** — a CSV download of the wall schedule +
      material totals, separate from the printable narrative report.
      `frontend/src/components/ProjectReportPanel.jsx`.
- [x] **Planned-vs-actual variance** — each logged `ProgressSnapshot` is
      compared against an "expected % by now" derived from the real
      `STAGE_WEIGHTS` timeline (anchored at the project's creation date, not
      a single AI call's completion date), flagged Ahead/On track/Behind.
      `backend/app/services/construction_progress.py`
      (`estimate_stage_days`, `expected_fraction_from_elapsed_days`) +
      `backend/app/main.py`'s `/report` endpoint +
      `frontend/src/components/ProjectReportPanel.jsx`.

## P1 — bigger features, need a real design pass

- [x] **Worker-capacity-aware crew scheduling** — each wall side is now a
      real physical work front with its own capacity limit (linear ft of
      wall face per mason); a total crew is allocated across fronts to
      minimize the slowest one, and workers beyond every front's combined
      capacity are explicitly flagged as wasted rather than silently
      assumed to help. Originally framed as: (1) remaining-work forecast
      [done, stage-aware], (2) crew-saturation / parallel-front scheduling
      [done, this]. `backend/app/services/crew_scheduling.py` (9 unit
      tests) + `GET /api/project/{id}/crew-plan` +
      `frontend/src/components/CrewPlanPanel.jsx`.
- [ ] **Dedicated progress-timeline / forecast-drift panels** — split out of
      the consolidated report into their own views, now that the underlying
      data (pace_history, progress_history) is proven out in `/report`.

## P2 — bigger lift, real infrastructure

- [x] **Vision-based automatic progress %** — BUILD.md's planned model
      (`llama-3.2-90b-vision`) turned out to be decommissioned by Groq with
      no vision-capable replacement in Groq's official lineup (confirmed
      live); `qwen/qwen3.6-27b` — undocumented as vision-capable by Groq,
      confirmed live instead — does real image understanding and supports
      forced tool-calling with an image input. Manual slider still works
      as before; a "Detect from photo" checkbox routes to vision instead,
      with the model's reasoning surfaced verbatim in the UI and the report.
      `backend/app/services/vision_progress.py` (5 unit tests) +
      `POST /progress-photo` + `frontend/src/components/ProgressUpload.jsx`.
- [ ] **Drone integration** — documented in `exp.md` (pipeline, Python
      libraries, hardware) but no code. Needs real hardware to test against.

## Already shipped (for context, not re-litigating)

- 2D PDF parsing → envelope takeoff → 3D render with real steel frame +
  annotations.
- Construction-progress simulation (stage-by-stage growth).
- Stage-aware remaining-work pace prediction (full-build vs. "what's left").
- Groq tool-calling orchestrator (deterministic math, LLM narrates).
- Consolidated Project Report (dimension/material takeoff + pace history +
  progress log), printable to PDF.
- Email reporting — sends the same consolidated report (HTML + CSV
  attachment) via SMTP, confirmed live end-to-end.
  `backend/app/services/mailer.py` (8 unit tests) +
  `POST /report/email` + the "Email Report" control in
  `ProjectReportPanel.jsx`.

## Bugs found and fixed (surfaced during a project-wide audit, not on the original backlog)

- **Construction-start-date anchor** — the schedule-variance calculation
  anchored "day 0" to when drawings were uploaded rather than when
  construction actually started, so any logged progress trivially read
  "Ahead." Fixed with an explicit, optional construction-start-date field.
- **Progress preview not syncing** — the 3D preview kept showing a stale
  percentage after saving progress (worst after AI-vision detection, which
  never touched the slider at all). Fixed: saving now syncs the slider and
  auto-previews immediately.
- **Brick/cement/mason inputs not shared across panels** — Envelope Report,
  Project Report (+ its email/CSV export), Crew Plan, and AI Pace Prediction
  each owned an independent copy of brick size/cement ratio/mason count,
  with two different hardcoded defaults (4.0" vs 4.5" brick width) across
  them. Tuning a value in one panel had no effect on the others -- confirmed
  live: setting brick length to 20" in the Envelope panel left the Project
  Report showing a completely different brick count (12,760 vs. the correct
  5,871) for the same project. Fixed by lifting this state to `App.jsx` and
  sharing it across all four consumers.
