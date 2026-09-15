// Section 5.4/5.7 report panel -- Dimension Analysis / 4-Sided Wall
// Quantities & Schedule / Total Material Required, matching the reference
// report structure. Inputs (brick size, mix ratio, mason/helper count)
// drive GET /api/project/{id}/envelope-report, which re-parses the stored
// PLAN/SECTION sheets server-side so these can be tuned without re-uploading.
//
// `inputs`/`onInputsChange` are lifted up to App.jsx (not owned locally)
// so Project Report and Crew Plan compute from the SAME tuned values
// instead of silently falling back to their own defaults -- see App.jsx's
// TAKEOFF_DEFAULTS comment for the bug this fixes.
import { useState } from 'react'
import { apiErrorMessage, getEnvelopeReport } from '../api/client'

function fmt(n, digits = 1) {
  return Number(n).toLocaleString(undefined, { maximumFractionDigits: digits })
}

export default function EnvelopeReportPanel({ projectId, inputs: form, onInputsChange: setForm }) {
  const [report, setReport] = useState(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState(null)

  const update = (key) => (e) => setForm((f) => ({ ...f, [key]: e.target.value }))

  const fetchReport = async () => {
    setLoading(true)
    setError(null)
    try {
      const data = await getEnvelopeReport(projectId, {
        brick_length_in: Number(form.brickLength),
        brick_width_in: Number(form.brickWidth),
        brick_height_in: Number(form.brickHeight),
        cement_parts: Number(form.cementParts),
        sand_parts: Number(form.sandParts),
        mason_count: Number(form.masonCount),
        helper_count: Number(form.helperCount),
      })
      setReport(data)
    } catch (err) {
      setError(apiErrorMessage(err))
    } finally {
      setLoading(false)
    }
  }

  const Field = ({ label, k, step = '1', min = '0' }) => (
    <label className="flex flex-col gap-0.5">
      <span className="text-xs text-slate-400">{label}</span>
      <input
        type="number"
        step={step}
        min={min}
        value={form[k]}
        onChange={update(k)}
        className="rounded-md bg-slate-800 border border-slate-600 px-2 py-1 text-sm text-slate-100 focus:outline-none focus:ring-1 focus:ring-sky-500"
      />
    </label>
  )

  const totalNetArea = report?.wall_schedule.reduce((sum, s) => sum + s.net_area_sqft, 0) ?? 0

  return (
    <div className="rounded-xl bg-[#0f1b2e]/90 backdrop-blur border border-slate-700 p-4 text-sm text-slate-200 shadow-xl">
      <div className="font-semibold mb-3 text-slate-100">4-Sided Envelope Quantity Takeoff</div>

      <div className="grid grid-cols-3 gap-2 mb-2">
        <Field label="Brick L (in)" k="brickLength" step="0.1" />
        <Field label="Brick W (in)" k="brickWidth" step="0.1" />
        <Field label="Brick H (in)" k="brickHeight" step="0.1" />
      </div>
      <div className="grid grid-cols-2 gap-2 mb-2">
        <Field label="Cement parts" k="cementParts" step="0.5" />
        <Field label="Sand parts" k="sandParts" step="0.5" />
      </div>
      <div className="grid grid-cols-2 gap-2 mb-3">
        <Field label="Masons" k="masonCount" />
        <Field label="Helpers" k="helperCount" />
      </div>

      <button
        onClick={fetchReport}
        disabled={loading}
        className="w-full px-3 py-2 rounded-md bg-sky-600 hover:bg-sky-500 disabled:opacity-50 disabled:cursor-not-allowed transition font-medium"
      >
        {loading ? 'Computing…' : 'Compute Takeoff'}
      </button>

      {error && <div className="mt-2 text-xs text-red-400">{error}</div>}

      {report && (
        <div className="mt-4 flex flex-col gap-4 text-xs">
          {report.assumptions?.length > 0 && (
            <div className="rounded-md border border-amber-600/40 bg-amber-500/10 px-2 py-1.5 text-amber-300">
              <div className="font-semibold mb-1">⚠ Assumed, not extracted</div>
              <ul className="list-disc list-inside space-y-0.5 text-amber-200/90">
                {report.assumptions.map((a) => (
                  <li key={a}>{a}</li>
                ))}
              </ul>
            </div>
          )}

          <section>
            <div className="text-orange-400 font-semibold mb-2 uppercase tracking-wide">
              1. Dimension Analysis
            </div>
            <div className="flex flex-col gap-1">
              <div className="flex items-center justify-between border-l-2 border-orange-500 bg-orange-500/5 pl-2 py-1 rounded-r">
                <span className="text-slate-400">Building</span>
                <span className="text-slate-100 font-medium">
                  {fmt(report.dimension_analysis.building_length_ft)} x {fmt(report.dimension_analysis.building_width_ft)} ft
                </span>
              </div>
              <div className="flex items-center justify-between border-l-2 border-orange-500 bg-orange-500/5 pl-2 py-1 rounded-r">
                <span className="text-slate-400">Wall Top (all 4 sides)</span>
                <span className="text-orange-300 font-medium">+{fmt(report.dimension_analysis.wall_top_level_ft)} ft</span>
              </div>
              <div className="flex items-center justify-between border-l-2 border-sky-400 bg-sky-400/5 pl-2 py-1 rounded-r">
                <span className="text-slate-400">Eaves Level (E/W sides)</span>
                <span className="text-sky-300 font-medium">+{fmt(report.dimension_analysis.eaves_level_ft)} ft</span>
              </div>
              <div className="flex items-center justify-between border-l-2 border-fuchsia-400 bg-fuchsia-400/5 pl-2 py-1 rounded-r">
                <span className="text-slate-400">Wall Thickness</span>
                <span className="text-fuchsia-300 font-medium">{report.dimension_analysis.wall_thickness_in}"</span>
              </div>
            </div>
          </section>

          <section>
            <div className="text-orange-400 font-semibold mb-2 uppercase tracking-wide">
              2. 4-Sided Wall Quantities & Schedule
            </div>
            <table className="w-full text-left">
              <thead>
                <tr className="text-sky-400">
                  <th className="font-normal pb-1">Side</th>
                  <th className="font-normal pb-1 text-right">Net sqft</th>
                  <th className="font-normal pb-1 text-right">Bricks</th>
                </tr>
              </thead>
              <tbody>
                {report.wall_schedule.map((s) => (
                  <tr key={s.side} className="border-t border-slate-800">
                    <td className="py-1 text-slate-200">{s.side}</td>
                    <td className="py-1 text-right text-slate-200">{fmt(s.net_area_sqft)}</td>
                    <td className="py-1 text-right text-slate-200">{fmt(s.bricks_required, 0)}</td>
                  </tr>
                ))}
                <tr className="border-t border-slate-600 font-semibold">
                  <td className="py-1 text-slate-100">Total</td>
                  <td className="py-1 text-right text-slate-100">{fmt(totalNetArea)}</td>
                  <td className="py-1 text-right text-slate-100">{fmt(report.total_material_required.bricks, 0)}</td>
                </tr>
              </tbody>
            </table>
          </section>

          <section>
            <div className="text-orange-400 font-semibold mb-2 uppercase tracking-wide">
              3. Total Material Required
            </div>
            <div className="flex flex-col gap-1">
              <div className="flex items-center justify-between border-l-2 border-orange-500 bg-orange-500/5 pl-2 py-1 rounded-r">
                <span className="text-slate-400">Bricks</span>
                <span className="text-orange-300 font-medium">{fmt(report.total_material_required.bricks, 0)} Nos</span>
              </div>
              <div className="flex items-center justify-between border-l-2 border-sky-400 bg-sky-400/5 pl-2 py-1 rounded-r">
                <span className="text-slate-400">Cement (1:{form.sandParts} Mortar Mix)</span>
                <span className="text-sky-300 font-medium">{fmt(report.total_material_required.cement_bags)} bags</span>
              </div>
              <div className="flex items-center justify-between border-l-2 border-fuchsia-400 bg-fuchsia-400/5 pl-2 py-1 rounded-r">
                <span className="text-slate-400">Sand (River/M-Sand)</span>
                <span className="text-fuchsia-300 font-medium">{fmt(report.total_material_required.sand_volume_cuft)} cu.ft</span>
              </div>
              <div className="flex items-center justify-between border-l-2 border-pink-400 bg-pink-400/5 pl-2 py-1 rounded-r">
                <span className="text-slate-400">Brickwork ({form.masonCount}M + {form.helperCount}H)</span>
                <span className="text-pink-300 font-medium">{fmt(report.total_material_required.brick_working_days)} days</span>
              </div>
              <div className="flex items-center justify-between border-l-2 border-cyan-400 bg-cyan-400/5 pl-2 py-1 rounded-r">
                <span className="text-slate-400">Cladding ({fmt(report.total_material_required.cladding_area_sqft, 0)} sqft)</span>
                <span className="text-cyan-300 font-medium">{fmt(report.total_material_required.cladding_working_days)} days</span>
              </div>
              <div className="flex items-center justify-between border-l-2 border-pink-500 bg-pink-500/10 pl-2 py-1.5 rounded-r font-semibold">
                <span className="text-slate-300">Total (sequential)</span>
                <span className="text-pink-200">{fmt(report.total_material_required.working_days)} Working Days</span>
              </div>
            </div>
          </section>
        </div>
      )}
    </div>
  )
}
