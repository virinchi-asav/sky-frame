# Frontend — AI-Integrated 2D-to-3D BIM Construction Pace Predictor

React (Vite) + Three.js. See `../BUILD.md` Section 6 for the original spec, `../backend/README.md` for the API this talks to.

## Setup

```
npm install
```

## Run

```
npm run dev
```

Vite proxies `/api` to `http://127.0.0.1:8000` (see `vite.config.js`) — start the backend first (`../backend`, `venv\Scripts\python.exe -m uvicorn app.main:app`).

## Verify end-to-end (Playwright)

```
node drive.mjs
```

Drives a headless Chromium against the dev server: uploads the sample PDF, checks the 3D model loads, exercises camera presets/layer toggles, and calls Predict Pace + Suggestions against the real backend (needs `GROQ_API_KEY` set in `../backend/.env` for those two to succeed). Screenshots land in `screenshots/`. Adjust the port at the top of the script if Vite picks something other than 5174 (it increments past 5173 if that port's already in use by another project).

## Status (BUILD.md Section 6)

All six panels are built and wired to the real backend — verified live via Playwright, not just eyeballed:

- [x] 6.1 `ThreeRenderer.jsx` — fetches `/api/project/{id}/model`, builds wall box meshes, orbit controls. **Confirmed real wall geometry renders from the actual pipeline output.**
- [x] 6.2 `RendererControls.jsx` — orbit play/pause/reverse, speed, camera presets, per-floor layer toggles, video export (MediaRecorder).
- [x] 6.3 `PaceModule.jsx` — brick size / cement:sand ratio / team size / hours-per-day inputs, calls `predict-pace`. **Confirmed live: real Groq response rendered (42,049 bricks, completion date, narrative).**
- [x] 6.4 `AnswerPopup.jsx` — completion date, material breakdown, narrative.
- [x] 6.5 `SuggestionsStrip.jsx` — calls `suggestions`, renders the list. **Confirmed live: real Groq suggestions rendered.**
- [x] 6.6 `ProgressUpload.jsx` — manual % + optional photo, calls `progress-photo`. Built; not yet driven in the Playwright script.
- [x] `UploadScreen.jsx` — not in BUILD.md's panel list, but a real prerequisite: something has to call `POST /api/import-pdf` to get a `project_id` before anything else has data to show.

### Fixed since first driven (both found and closed by actually running the app)

- **Camera framing.** `Top`/`Front` presets used to target a hardcoded world origin `(0,0,0)`; real wall coordinates come straight from calibrated PDF positions and are rarely anywhere near it (this sample sits at x:7-47, z:9-77), so those presets showed an empty corner or an extreme close-up. Fixed in `ThreeRenderer.jsx`: presets are now *directions*, and after `/model` loads, the code computes the actual bounding-box center + radius (`THREE.Box3`) and frames every preset (and the initial view) around that, scaled to the model's real size. Verified visually — `Top` view now shows both floor-plans centered and fully in frame.
- **Layer toggle did nothing, silently.** Root cause wasn't the toggle logic (it was always correctly setting `mesh.visible`) — it was a runaway effect: `App.jsx` passed `ThreeRenderer` an inline `onError` arrow function, a new identity every render. `ThreeRenderer`'s model-loading effect depends on `onError`, so it re-fired on every `App` re-render (confirmed by instrumentation: **17 unwanted re-fires** in one test session), continuously refetching and rebuilding every wall mesh from scratch with default `visible: true` — wiping out any toggle within about one render cycle. Fixed by wrapping it in `useCallback`, same as `onLoaded` already was. Verified with a pixel-diff of before/after screenshots (was: zero pixels changed outside the checkbox itself; now: the untoggled floor visibly disappears) and a direct mesh-count check (`visibleCount: 61 → 34`).

### Still-open gaps

- **The two floors aren't stacked.** Ground Floor and First Floor extrude at their raw 2D sheet coordinates directly — on this sample sheet the two drawings sit side by side (Ground Floor z:9-38, First Floor z:54-77), so in the 3D scene they render as two separate floor-plans next to each other in space, not as one building with First Floor sitting on top of Ground Floor. A real "2-story building" view needs each floor's footprint re-based to a shared origin and offset vertically by floor height.
- **Video export (`Record Orbit Video`) was never actually clicked in the driven test** — button renders, but the MediaRecorder → download flow is unverified.
- **"Water requirement" input is missing from `PaceModule`.** BUILD.md Section 6.3 lists it as a user input; the backend instead *computes* water from a default water:cement ratio (0.5) inside `calculate_water_required` rather than accepting a user-supplied one. Minor spec deviation, not wired through on either side.
- **No door/window openings in the 3D model.** Walls extrude as solid boxes; the door-swing curve data used for gap-bridging on the backend isn't carried through to cut openings in the 3D geometry.
- **No room/floor-slab elements.** Only `type: "wall"` elements exist and render; `room_detection.py`'s computed room polygons (areas, labels) aren't exposed through `/model` or drawn as floor slabs.
- **No project picker.** Every upload creates a new `project_id`; there's no UI to list or revisit previous ones (would need a new backend list endpoint too).
- **Only the happy path is driven.** No test yet for a failed upload, a `predict-pace` 502 (missing API key), or a large/slow file.

### A note on how the layer-toggle bug was actually found

Screenshots alone said "nothing changed" but couldn't say *why*. The sequence that got to the real cause: instrument `setLayerVisible` to log match counts (confirmed the right meshes were targeted) → pixel-diff two screenshots with PIL (confirmed the canvas was 100% identical, not just visually similar) → expose renderer state on `window` and check `mesh.visible` + `wallGroup.children.includes(mesh)` from outside React entirely (confirmed the toggled mesh had *left the scene graph* moments later) → log a counter in the suspect effect (confirmed 17 re-fires) → trace the dependency array to the unmemoized prop. Each step ruled out one layer (StrictMode double-mounting, duplicate canvases, async reset) before finding the real one.
