// Thin wrapper around the FastAPI backend (BUILD.md Section 5 endpoints).
// Vite's dev server proxies /api -> http://127.0.0.1:8000 (see vite.config.js),
// so these calls just use relative paths.
import axios from 'axios'

const client = axios.create({ baseURL: '/' })

/** POST /api/import-shed-drawings -- upload the PLAN + SECTION sheets of a shed/godown
 * drawing set (plus an optional STR-01 Column & Footing sheet, for foundation geometry),
 * get back a project_id + the raw dimension/level extraction. */
export async function importShedDrawings(planFile, sectionFile, foundationFile, constructionStartDate) {
  const form = new FormData()
  form.append('plan_pdf', planFile)
  form.append('section_pdf', sectionFile)
  if (foundationFile) form.append('foundation_pdf', foundationFile)
  if (constructionStartDate) form.append('construction_start_date', constructionStartDate)
  const { data } = await client.post('/api/import-shed-drawings', form, {
    headers: { 'Content-Type': 'multipart/form-data' },
  })
  return data
}

/** GET /api/project/{id}/model -- element geometry for the renderer (Section 6.1).
 * Pass completedFraction (0-1) to get the real construction-sequence simulation
 * (Section 5.8) instead of the finished building -- earlier stages grown from
 * their real base, later stages not rendered yet. */
export async function getProjectModel(projectId, completedFraction) {
  const params = completedFraction != null ? { completed_fraction: completedFraction } : undefined
  const { data } = await client.get(`/api/project/${projectId}/model`, { params })
  return data
}

/** GET /api/project/{id}/envelope-report -- full 4-sided wall quantity + material
 * takeoff (Section 5.4/5.7): Dimension Analysis / Wall Schedule / Total Material Required. */
export async function getEnvelopeReport(projectId, params) {
  const { data } = await client.get(`/api/project/${projectId}/envelope-report`, { params })
  return data
}

/** POST /api/project/{id}/predict-pace -- Groq tool-calling pace prediction (Section 5.9). */
export async function predictPace(projectId, body) {
  const { data } = await client.post(`/api/project/${projectId}/predict-pace`, body)
  return data
}

/** POST /api/project/{id}/suggestions -- Groq trade-off suggestions (Section 5.10). */
export async function getSuggestions(projectId, body) {
  const { data } = await client.post(`/api/project/${projectId}/suggestions`, body)
  return data
}

/** GET /api/project/{id}/report -- consolidated project report: the envelope
 * takeoff, every AI pace prediction ever run, and the full site-progress log
 * (reporting module). */
export async function getProjectReport(projectId, params) {
  const { data } = await client.get(`/api/project/${projectId}/report`, { params })
  return data
}

/** GET /api/project/{id}/crew-plan -- worker-capacity-aware crew allocation
 * across wall-side work fronts (checklist P1: crew scheduling). */
export async function getCrewPlan(projectId, params) {
  const { data } = await client.get(`/api/project/${projectId}/crew-plan`, { params })
  return data
}

/** POST /api/project/{id}/report/email -- emails the consolidated project report
 * (HTML body + CSV attachment) via SMTP. `recipients` omitted falls back to
 * REPORT_RECIPIENTS configured in backend/.env. `takeoffParams` should be the
 * same brick/mortar/mason values used to generate the on-screen report --
 * otherwise the email silently reverts to the backend's own defaults instead
 * of matching what's shown in the app. */
export async function emailProjectReport(projectId, { recipients, takeoffParams } = {}) {
  const { data } = await client.post(`/api/project/${projectId}/report/email`, {
    recipients: recipients?.length ? recipients : null,
    ...takeoffParams,
  })
  return data
}

/** POST /api/project/{id}/progress-photo -- manual % and/or a photo (Section 5.8).
 * Omit completedFraction (pass null/undefined) with a photo attached to have the
 * vision model estimate it instead (checklist P2) -- an explicit completedFraction
 * always wins over the photo when both are given. */
export async function postProgressPhoto(projectId, { completedFraction, elementId, photo }) {
  const form = new FormData()
  if (completedFraction != null) form.append('completed_fraction', String(completedFraction))
  if (elementId != null) form.append('element_id', String(elementId))
  if (photo) form.append('photo', photo)
  const { data } = await client.post(`/api/project/${projectId}/progress-photo`, form, {
    headers: { 'Content-Type': 'multipart/form-data' },
  })
  return data
}

/** Extracts a readable message from an axios error, falling back to a generic one. */
export function apiErrorMessage(err) {
  return err?.response?.data?.detail || err?.message || 'Something went wrong talking to the backend.'
}
