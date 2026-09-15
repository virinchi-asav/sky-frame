// Section 6.6 -- Progress Upload UI.
// File input for site photos, tagged to a wall/element. Manual % input, or
// -- checklist P2 -- check "Detect from photo" to have the vision model
// (vision_progress.py) estimate the % from the upload instead of the slider.
// An explicit slider value always wins over the photo when "Detect from
// photo" is off, even if a photo is attached.
//
// "Preview" is the actual predicted-completion render: it runs the real
// construction-sequence simulation (GET /model?completed_fraction=...) and
// shows the building as it would look at that point -- not a label change.
// It's deliberately separate from "Save Progress", which persists a real
// site-progress snapshot; previewing a hypothetical percentage shouldn't
// write a record as if that percentage had actually been observed on site.
import { useState } from 'react'
import { apiErrorMessage, postProgressPhoto } from '../api/client'

export default function ProgressUpload({ projectId, onPreview, previewFraction }) {
  const [open, setOpen] = useState(false)
  const [fraction, setFraction] = useState(0)
  const [photo, setPhoto] = useState(null)
  const [detectFromPhoto, setDetectFromPhoto] = useState(false)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState(null)
  const [saved, setSaved] = useState(null)

  const isPreviewing = previewFraction != null
  const canDetectFromPhoto = photo != null

  const submit = async () => {
    setLoading(true)
    setError(null)
    setSaved(null)
    try {
      const useVision = detectFromPhoto && canDetectFromPhoto
      const result = await postProgressPhoto(projectId, {
        completedFraction: useVision ? null : fraction,
        photo,
      })
      setSaved(result)
      // Bug fix: the slider previously kept whatever value it had before
      // saving, so clicking Preview afterward showed a stale percentage --
      // most visibly after an AI-vision save, which never touched the
      // slider at all. Sync it to what was actually just logged, and show
      // it immediately instead of requiring an extra click.
      setFraction(result.completed_fraction)
      onPreview?.(result.completed_fraction)
    } catch (err) {
      setError(apiErrorMessage(err))
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="rounded-xl bg-[#0f1b2e]/90 backdrop-blur border border-slate-700 p-3 text-sm text-slate-200 shadow-xl">
      <button
        onClick={() => setOpen((o) => !o)}
        className="w-full flex items-center justify-between text-xs font-semibold text-slate-100"
      >
        <span>Log Site Progress</span>
        <span>{open ? '▲' : '▼'}</span>
      </button>

      {open && (
        <div className="mt-3 space-y-2">
          <label className="block">
            <span className="text-xs text-slate-400">
              Completed: {Math.round(fraction * 100)}%
              {detectFromPhoto && canDetectFromPhoto && <span className="text-slate-500"> (ignored -- detecting from photo)</span>}
            </span>
            <input
              type="range"
              min="0"
              max="1"
              step="0.01"
              value={fraction}
              onChange={(e) => setFraction(Number(e.target.value))}
              disabled={detectFromPhoto && canDetectFromPhoto}
              className="w-full accent-sky-500 disabled:opacity-40"
            />
          </label>

          <div className="flex gap-2">
            <button
              onClick={() => onPreview?.(fraction)}
              disabled={detectFromPhoto && canDetectFromPhoto}
              className="flex-1 px-3 py-1.5 rounded-md bg-sky-600 hover:bg-sky-500 disabled:opacity-40 disabled:cursor-not-allowed transition text-xs font-medium"
              title={detectFromPhoto && canDetectFromPhoto ? 'Save first -- the % is unknown until the photo is analyzed' : undefined}
            >
              ▶ Preview at {Math.round(fraction * 100)}%
            </button>
            {isPreviewing && (
              <button
                onClick={() => onPreview?.(null)}
                className="px-3 py-1.5 rounded-md bg-slate-700 hover:bg-slate-600 transition text-xs font-medium"
                title="Back to the finished building"
              >
                Reset
              </button>
            )}
          </div>
          {isPreviewing && (
            <div className="text-xs text-sky-300">
              Previewing predicted state at {Math.round(previewFraction * 100)}% complete.
            </div>
          )}

          <input
            type="file"
            accept="image/*"
            onChange={(e) => setPhoto(e.target.files?.[0] ?? null)}
            className="block w-full text-xs text-slate-400 file:mr-2 file:rounded-md file:border-0 file:bg-slate-700 file:px-2 file:py-1 file:text-slate-200"
          />

          <label className={`flex items-center gap-1.5 text-xs ${canDetectFromPhoto ? 'text-slate-300' : 'text-slate-600'}`}>
            <input
              type="checkbox"
              checked={detectFromPhoto}
              disabled={!canDetectFromPhoto}
              onChange={(e) => setDetectFromPhoto(e.target.checked)}
              className="accent-sky-500"
            />
            Detect % from photo (AI vision) instead of the slider
          </label>

          <button
            onClick={submit}
            disabled={loading}
            className="w-full px-3 py-1.5 rounded-md bg-slate-700 hover:bg-slate-600 disabled:opacity-50 transition text-xs font-medium"
          >
            {loading ? (detectFromPhoto && canDetectFromPhoto ? 'Analyzing photo…' : 'Saving…') : 'Save Progress'}
          </button>

          {error && <div className="text-xs text-red-400">{error}</div>}
          {saved && (
            <div className="text-xs text-emerald-400">
              Saved: <span className="font-semibold">{Math.round(saved.completed_fraction * 100)}% complete</span>{' '}
              (snapshot #{saved.snapshot_id}, {saved.detection_source === 'vision_ai' ? 'AI-detected' : 'manual'}).
              {saved.detection_reasoning && (
                <div className="mt-1 text-slate-400 italic">"{saved.detection_reasoning}"</div>
              )}
              {!saved.detection_reasoning && <> {saved.note}</>}
            </div>
          )}
        </div>
      )}
    </div>
  )
}
