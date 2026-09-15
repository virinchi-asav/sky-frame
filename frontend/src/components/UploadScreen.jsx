// Not in BUILD.md Section 6's panel list, but a real prerequisite: something
// has to call POST /api/import-shed-drawings to get a project_id before the
// renderer or any panel has anything to show. Shed-envelope scope needs two
// sheets (PLAN + SECTION), not one floor-plan PDF.
import { useState } from 'react'
import { apiErrorMessage, importShedDrawings } from '../api/client'

export default function UploadScreen({ onImported }) {
  const [planFile, setPlanFile] = useState(null)
  const [sectionFile, setSectionFile] = useState(null)
  const [foundationFile, setFoundationFile] = useState(null)
  const [constructionStartDate, setConstructionStartDate] = useState('')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState(null)

  const canSubmit = planFile && sectionFile && !loading

  const submit = async () => {
    if (!canSubmit) return
    setLoading(true)
    setError(null)
    try {
      const result = await importShedDrawings(planFile, sectionFile, foundationFile, constructionStartDate || null)
      onImported(result)
    } catch (err) {
      setError(apiErrorMessage(err))
    } finally {
      setLoading(false)
    }
  }

  const FilePicker = ({ label, file, onPick }) => (
    <label className="block text-left mb-3">
      <span className="text-xs text-slate-400 block mb-1">{label}</span>
      <div className="flex items-center gap-2">
        <span className="flex-1 truncate text-xs text-slate-300 rounded-md bg-slate-800 border border-slate-600 px-2 py-1.5">
          {file ? file.name : 'No file chosen'}
        </span>
        <label className="shrink-0 px-3 py-1.5 rounded-md bg-slate-700 hover:bg-slate-600 transition cursor-pointer text-xs font-medium">
          Browse
          <input
            type="file"
            accept="application/pdf"
            className="hidden"
            disabled={loading}
            onChange={(e) => onPick(e.target.files?.[0] ?? null)}
          />
        </label>
      </div>
    </label>
  )

  return (
    <div className="absolute inset-0 flex items-center justify-center bg-[#090c14]">
      <div className="w-full max-w-md rounded-2xl border-2 border-dashed border-slate-700 bg-[#0f1b2e]/60 p-10 text-center">
        <div className="text-lg font-semibold text-slate-100 mb-2">
          Site Progress <span className="text-orange-400">Monitoring</span>
        </div>
        <p className="text-sm text-slate-400 mb-6">
          Upload the PLAN and SECTION/ELEVATION sheets of a shed drawing set to extract the
          building envelope, compute a 4-sided wall takeoff, and build a 3D model. Add the
          Column & Footing sheet too for foundation geometry in the render.
        </p>

        <FilePicker label="PLAN sheet" file={planFile} onPick={setPlanFile} />
        <FilePicker label="SECTION / ELEVATION sheet" file={sectionFile} onPick={setSectionFile} />
        <FilePicker
          label="Column & Footing sheet (optional -- adds foundation)"
          file={foundationFile}
          onPick={setFoundationFile}
        />

        <label className="block text-left mb-3">
          <span className="text-xs text-slate-400 block mb-1">
            Construction start date (optional -- when work actually began on site)
          </span>
          <input
            type="date"
            value={constructionStartDate}
            onChange={(e) => setConstructionStartDate(e.target.value)}
            disabled={loading}
            className="w-full rounded-md bg-slate-800 border border-slate-600 px-2 py-1.5 text-xs text-slate-200 focus:outline-none focus:ring-1 focus:ring-sky-500"
          />
          <span className="text-xs text-slate-500 block mt-1">
            Used to judge whether logged progress is ahead or behind schedule. Leave blank to use today's
            date -- only accurate if construction started the same day you're uploading these drawings.
          </span>
        </label>

        <button
          onClick={submit}
          disabled={!canSubmit}
          className="w-full mt-2 px-4 py-2 rounded-md bg-sky-600 hover:bg-sky-500 disabled:opacity-50 disabled:cursor-not-allowed transition cursor-pointer font-medium text-sm"
        >
          {loading ? 'Uploading…' : 'Import Drawings'}
        </button>

        {error && <div className="mt-4 text-sm text-red-400">{error}</div>}
      </div>
    </div>
  )
}
