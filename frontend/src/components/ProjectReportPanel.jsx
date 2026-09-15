// Reporting module -- the consolidated Project Report. Pulls together what
// used to only ever be shown one at a time in the live UI: the dimension/
// material takeoff, every AI pace prediction ever run for this project, and
// the full site-progress log. The latter two were already being written to
// the database on every /predict-pace and /progress-photo call -- this is
// the first thing that ever reads them back.
import { useState } from 'react'
import { createPortal } from 'react-dom'
import { apiErrorMessage, emailProjectReport, getProjectReport } from '../api/client'

function fmt(n, digits = 1) {
  return n == null ? '—' : Number(n).toLocaleString(undefined, { maximumFractionDigits: digits })
}

const VARIANCE_STYLE = {
  ahead: { label: 'Ahead', className: 'bg-emerald-100 text-emerald-800' },
  behind: { label: 'Behind', className: 'bg-red-100 text-red-800' },
  on_track: { label: 'On track', className: 'bg-slate-100 text-slate-700' },
}

function fmtDate(iso) {
  if (!iso) return '—'
  return new Date(iso).toLocaleString(undefined, {
    year: 'numeric', month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit',
  })
}

// A cell that itself contains a comma, quote, or newline needs quoting --
// plain material-takeoff numbers never do, but a project name someone typed
// with a comma in it (an uploaded filename, e.g. "Shed, Plot 4.pdf") would
// otherwise silently split into the wrong number of columns when opened in
// a spreadsheet.
function csvCell(value) {
  if (value == null) return ''
  const s = String(value)
  return /[",\r\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s
}

// Rounds for a CSV cell -- deliberately not `fmt()`'s toLocaleString, which
// inserts thousand-separator commas that would split a numeric cell into two
// spreadsheet columns unless quoted.
function csvNum(n, digits = 1) {
  return n == null ? '' : Number(n.toFixed(digits))
}

function reportToCsv(report) {
  const totalNetArea = report.wall_schedule.reduce((sum, s) => sum + s.net_area_sqft, 0)
  const m = report.total_material_required
  const rows = [
    ['Project', report.project_name],
    ['Generated', report.generated_at],
    [],
    ['Wall Schedule'],
    ['Side', 'Net sqft', 'Bricks'],
    ...report.wall_schedule.map((s) => [s.side, csvNum(s.net_area_sqft), s.bricks_required]),
    ['Total', csvNum(totalNetArea), m.bricks],
    [],
    ['Total Material Required'],
    ['Bricks (Nos)', m.bricks],
    ['Cement (bags)', csvNum(m.cement_bags)],
    ['Sand (cu.ft)', csvNum(m.sand_volume_cuft)],
    ['Cladding area (sqft)', csvNum(m.cladding_area_sqft, 0)],
    ['Brickwork (working days)', csvNum(m.brick_working_days)],
    ['Cladding (working days)', csvNum(m.cladding_working_days)],
    ['Total (working days)', csvNum(m.working_days)],
  ]
  return rows.map((row) => row.map(csvCell).join(',')).join('\r\n')
}

function downloadCsv(filename, csvText) {
  // A BOM so Excel (which guesses encoding from the first bytes, not just
  // the declared charset) doesn't mangle the '×'/'—' punctuation this report
  // uses elsewhere -- harmless if the viewer is a plain-text/CSV parser.
  const blob = new Blob(['﻿' + csvText], { type: 'text/csv;charset=utf-8;' })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  document.body.appendChild(link)
  link.click()
  document.body.removeChild(link)
  URL.revokeObjectURL(url)
}

export default function ProjectReportPanel({ projectId, takeoffParams }) {
  const [open, setOpen] = useState(false)
  const [report, setReport] = useState(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState(null)
  const [emailRecipient, setEmailRecipient] = useState('')
  const [emailing, setEmailing] = useState(false)
  const [emailError, setEmailError] = useState(null)
  const [emailSentTo, setEmailSentTo] = useState(null)

  const generate = async () => {
    setLoading(true)
    setError(null)
    try {
      const data = await getProjectReport(projectId, takeoffParams)
      setReport(data)
      setOpen(true)
    } catch (err) {
      setError(apiErrorMessage(err))
    } finally {
      setLoading(false)
    }
  }

  const sendEmail = async () => {
    setEmailing(true)
    setEmailError(null)
    setEmailSentTo(null)
    try {
      const recipients = emailRecipient.trim()
        ? emailRecipient.split(',').map((s) => s.trim()).filter(Boolean)
        : undefined
      const result = await emailProjectReport(projectId, { recipients, takeoffParams })
      setEmailSentTo(result.sent_to)
    } catch (err) {
      setEmailError(apiErrorMessage(err))
    } finally {
      setEmailing(false)
    }
  }

  const totalNetArea = report?.wall_schedule.reduce((sum, s) => sum + s.net_area_sqft, 0) ?? 0
  const latestPace = report?.pace_history?.[0] ?? null
  const olderPace = report?.pace_history?.slice(1) ?? []

  return (
    <div className="rounded-xl bg-[#0f1b2e]/90 backdrop-blur border border-slate-700 p-4 text-sm text-slate-200 shadow-xl">
      <div className="font-semibold mb-1 text-slate-100">Project Report</div>
      <p className="text-xs text-slate-400 mb-3">
        One document combining the material takeoff, every pace prediction run so far, and the site-progress log.
      </p>

      <button
        onClick={generate}
        disabled={loading}
        className="w-full px-3 py-2 rounded-md bg-emerald-600 hover:bg-emerald-500 disabled:opacity-50 disabled:cursor-not-allowed transition font-medium"
      >
        {loading ? 'Generating…' : 'Generate Report'}
      </button>

      {error && <div className="mt-2 text-xs text-red-400">{error}</div>}

      {open && report && createPortal(
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-6">
          <div className="print-report w-full max-w-3xl max-h-full overflow-y-auto rounded-lg bg-white text-slate-900 shadow-2xl">
            <div className="px-8 py-6">
              <div className="flex items-start justify-between border-b border-slate-300 pb-4 mb-6">
                <div>
                  <div className="text-xs uppercase tracking-wide text-slate-500">Project Report</div>
                  <h1 className="text-xl font-bold">{report.project_name}</h1>
                  <div className="text-xs text-slate-500 mt-1">Generated {fmtDate(report.generated_at)}</div>
                </div>
                <div className="text-right text-xs text-slate-500">Project #{report.project_id}</div>
              </div>

              {report.assumptions?.length > 0 && (
                <div className="mb-6 rounded-md border border-amber-400 bg-amber-50 px-3 py-2 text-amber-800 text-xs">
                  <div className="font-semibold mb-1">Assumed, not extracted</div>
                  <ul className="list-disc list-inside space-y-0.5">
                    {report.assumptions.map((a) => <li key={a}>{a}</li>)}
                  </ul>
                </div>
              )}

              <section className="mb-6">
                <h2 className="text-sm font-bold uppercase tracking-wide text-slate-700 mb-2">1. Dimension Analysis</h2>
                <div className="grid grid-cols-2 gap-x-6 gap-y-1 text-sm">
                  <div className="flex justify-between border-b border-slate-200 py-1">
                    <span className="text-slate-500">Building</span>
                    <span className="font-medium">{fmt(report.dimension_analysis.building_length_ft)} × {fmt(report.dimension_analysis.building_width_ft)} ft</span>
                  </div>
                  <div className="flex justify-between border-b border-slate-200 py-1">
                    <span className="text-slate-500">Wall thickness</span>
                    <span className="font-medium">{report.dimension_analysis.wall_thickness_in}"</span>
                  </div>
                  <div className="flex justify-between border-b border-slate-200 py-1">
                    <span className="text-slate-500">Wall top level</span>
                    <span className="font-medium">+{fmt(report.dimension_analysis.wall_top_level_ft)} ft</span>
                  </div>
                  <div className="flex justify-between border-b border-slate-200 py-1">
                    <span className="text-slate-500">Eaves level</span>
                    <span className="font-medium">+{fmt(report.dimension_analysis.eaves_level_ft)} ft</span>
                  </div>
                </div>
              </section>

              <section className="mb-6">
                <h2 className="text-sm font-bold uppercase tracking-wide text-slate-700 mb-2">2. Wall Schedule</h2>
                <table className="w-full text-sm">
                  <thead>
                    <tr className="text-left text-slate-500 border-b border-slate-300">
                      <th className="font-normal pb-1">Side</th>
                      <th className="font-normal pb-1 text-right">Net sqft</th>
                      <th className="font-normal pb-1 text-right">Bricks</th>
                    </tr>
                  </thead>
                  <tbody>
                    {report.wall_schedule.map((s) => (
                      <tr key={s.side} className="border-b border-slate-100">
                        <td className="py-1">{s.side}</td>
                        <td className="py-1 text-right">{fmt(s.net_area_sqft)}</td>
                        <td className="py-1 text-right">{fmt(s.bricks_required, 0)}</td>
                      </tr>
                    ))}
                    <tr className="font-semibold border-t border-slate-300">
                      <td className="py-1">Total</td>
                      <td className="py-1 text-right">{fmt(totalNetArea)}</td>
                      <td className="py-1 text-right">{fmt(report.total_material_required.bricks, 0)}</td>
                    </tr>
                  </tbody>
                </table>
              </section>

              <section className="mb-6">
                <h2 className="text-sm font-bold uppercase tracking-wide text-slate-700 mb-2">3. Total Material Required</h2>
                <div className="grid grid-cols-2 gap-x-6 gap-y-1 text-sm">
                  <div className="flex justify-between border-b border-slate-200 py-1"><span className="text-slate-500">Bricks</span><span className="font-medium">{fmt(report.total_material_required.bricks, 0)} Nos</span></div>
                  <div className="flex justify-between border-b border-slate-200 py-1"><span className="text-slate-500">Cement</span><span className="font-medium">{fmt(report.total_material_required.cement_bags)} bags</span></div>
                  <div className="flex justify-between border-b border-slate-200 py-1"><span className="text-slate-500">Sand</span><span className="font-medium">{fmt(report.total_material_required.sand_volume_cuft)} cu.ft</span></div>
                  <div className="flex justify-between border-b border-slate-200 py-1"><span className="text-slate-500">Cladding area</span><span className="font-medium">{fmt(report.total_material_required.cladding_area_sqft, 0)} sqft</span></div>
                  <div className="flex justify-between border-b border-slate-200 py-1 col-span-2"><span className="text-slate-500">Total working days</span><span className="font-semibold">{fmt(report.total_material_required.working_days)} days</span></div>
                </div>
              </section>

              <section className="mb-6">
                <h2 className="text-sm font-bold uppercase tracking-wide text-slate-700 mb-2">4. AI Pace Prediction</h2>
                {latestPace ? (
                  <div className="rounded-md border border-slate-200 p-3">
                    <div className="flex justify-between text-sm mb-2">
                      <span className="text-slate-500">Latest run — {fmtDate(latestPace.computed_at)}</span>
                      <span className="font-semibold">Est. completion: {latestPace.completion_date?.slice(0, 10) ?? '—'}</span>
                    </div>
                    <p className="text-sm text-slate-700 leading-relaxed">{latestPace.narrative}</p>
                  </div>
                ) : (
                  <p className="text-sm text-slate-500">No pace prediction has been run yet for this project.</p>
                )}

                {olderPace.length > 0 && (
                  <details className="mt-2 text-sm">
                    <summary className="cursor-pointer text-slate-500">
                      {olderPace.length} earlier prediction{olderPace.length > 1 ? 's' : ''} (forecast history)
                    </summary>
                    <ul className="mt-2 space-y-2">
                      {olderPace.map((p, i) => (
                        <li key={i} className="border-l-2 border-slate-200 pl-3">
                          <div className="text-xs text-slate-500">{fmtDate(p.computed_at)} → predicted {p.completion_date?.slice(0, 10) ?? '—'}</div>
                          <div className="text-xs text-slate-600">{p.narrative}</div>
                        </li>
                      ))}
                    </ul>
                  </details>
                )}
              </section>

              <section className="mb-2">
                <h2 className="text-sm font-bold uppercase tracking-wide text-slate-700 mb-2">5. Site Progress Log</h2>
                {report.variance_anchor_is_upload_date && report.progress_history?.length > 0 && (
                  <div className="mb-3 rounded-md border border-amber-400 bg-amber-50 px-3 py-2 text-amber-800 text-xs">
                    <span className="font-semibold">No construction start date was set for this project</span> — the
                    "Expected by now" / status columns below are measured from{' '}
                    {fmtDate(report.variance_anchor_date)} (when these drawings were uploaded), not from when
                    work actually began on site. Re-import with a start date for an accurate comparison.
                  </div>
                )}
                {report.progress_history?.length > 0 ? (
                  <table className="w-full text-sm">
                    <thead>
                      <tr className="text-left text-slate-500 border-b border-slate-300">
                        <th className="font-normal pb-1">Logged</th>
                        <th className="font-normal pb-1 text-right">Completed</th>
                        <th className="font-normal pb-1 text-right">Expected by now</th>
                        <th className="font-normal pb-1 text-right">Status</th>
                        <th className="font-normal pb-1 text-right">Source</th>
                      </tr>
                    </thead>
                    <tbody>
                      {report.progress_history.map((s) => {
                        const variance = VARIANCE_STYLE[s.variance_status] ?? VARIANCE_STYLE.on_track
                        return (
                          <tr key={s.id} className="border-b border-slate-100">
                            <td className="py-1">{fmtDate(s.timestamp)}</td>
                            <td className="py-1 text-right">{Math.round(s.completed_fraction * 100)}%</td>
                            <td className="py-1 text-right text-slate-500">{Math.round(s.expected_fraction * 100)}%</td>
                            <td className="py-1 text-right">
                              <span className={`inline-block px-2 py-0.5 rounded-full text-xs font-medium ${variance.className}`}>
                                {variance.label}
                              </span>
                            </td>
                            <td className="py-1 text-right" title={s.detection_reasoning ?? undefined}>
                              {s.detection_source === 'vision_ai' ? 'AI vision' : 'Manual'}
                            </td>
                          </tr>
                        )
                      })}
                    </tbody>
                  </table>
                ) : (
                  <p className="text-sm text-slate-500">No site progress has been logged yet.</p>
                )}
                {report.progress_history?.length > 0 && (
                  <p className="text-xs text-slate-400 mt-2">
                    "Expected by now" comes from the real construction-stage timeline (foundation → steel
                    frame → walls → cladding → roof), not a flat daily rate — see the assumption note above
                    for what's a real trade estimate vs. extrapolated.
                  </p>
                )}
              </section>
            </div>

            <div className="sticky bottom-0 border-t border-slate-200 bg-white px-8 py-3 print:hidden">
              <div className="flex items-center gap-2 mb-2">
                <input
                  type="email"
                  multiple
                  value={emailRecipient}
                  onChange={(e) => setEmailRecipient(e.target.value)}
                  placeholder="Recipient email(s), comma-separated -- leave blank for the default list"
                  className="flex-1 rounded-md border border-slate-300 px-2 py-1.5 text-sm text-slate-800 focus:outline-none focus:ring-1 focus:ring-sky-500"
                />
                <button
                  onClick={sendEmail}
                  disabled={emailing}
                  className="px-3 py-1.5 rounded-md bg-sky-600 hover:bg-sky-500 disabled:opacity-50 text-white text-sm font-medium whitespace-nowrap"
                >
                  {emailing ? 'Sending…' : 'Email Report'}
                </button>
              </div>
              {emailError && <div className="mb-2 text-xs text-red-600">{emailError}</div>}
              {emailSentTo && (
                <div className="mb-2 text-xs text-emerald-700">Sent to {emailSentTo.join(', ')}.</div>
              )}

              <div className="flex justify-end gap-2">
                <button
                  onClick={() => setOpen(false)}
                  className="px-3 py-1.5 rounded-md border border-slate-300 text-slate-700 hover:bg-slate-50 text-sm"
                >
                  Close
                </button>
                <button
                  onClick={() => downloadCsv(`${report.project_name.replace(/\.pdf$/i, '')}-materials.csv`, reportToCsv(report))}
                  className="px-3 py-1.5 rounded-md border border-slate-300 text-slate-700 hover:bg-slate-50 text-sm font-medium"
                >
                  Export Materials (CSV)
                </button>
                <button
                  onClick={() => window.print()}
                  className="px-3 py-1.5 rounded-md bg-emerald-600 hover:bg-emerald-500 text-white text-sm font-medium"
                >
                  Print / Save as PDF
                </button>
              </div>
            </div>
          </div>
        </div>,
        document.body
      )}
    </div>
  )
}
