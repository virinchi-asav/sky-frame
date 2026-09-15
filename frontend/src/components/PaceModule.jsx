// Section 6.3 -- AI / LLM Pace Module (panel, middle).
// Inputs: brick size (l x b x h), cement:sand ratio, team size, working
// hours/day. Quantities come from the extracted BOQ automatically (the
// backend pulls wall volume from stored Elements) -- only construction
// metrics are user-entered here, per BUILD.md's design.
//
// Brick/cement fields (`inputs`/`onInputsChange`) are the same shared state
// as EnvelopeReportPanel/ProjectReportPanel/CrewPlanPanel (lifted to
// App.jsx) -- this used to own an independent copy defaulting brick width
// to 4.5" while every other panel defaulted to 4.0", so the AI prediction's
// material_needed breakdown could silently disagree with the Envelope/
// Project Report for the exact same project. team_size/workingHoursPerDay
// stay local: those are genuinely specific to this prediction, not a
// physical property of the building.
import { useState } from 'react'
import { apiErrorMessage, predictPace } from '../api/client'

const PREDICTION_DEFAULTS = {
  teamSize: 4,
  workingHoursPerDay: 8,
}

export default function PaceModule({ projectId, onResult, completedFraction = null, inputs, onInputsChange }) {
  const [predictionForm, setPredictionForm] = useState(PREDICTION_DEFAULTS)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState(null)

  const updateTakeoff = (key) => (e) => onInputsChange((f) => ({ ...f, [key]: e.target.value }))
  const updatePrediction = (key) => (e) => setPredictionForm((f) => ({ ...f, [key]: e.target.value }))

  const submit = async () => {
    setLoading(true)
    setError(null)
    try {
      const result = await predictPace(projectId, {
        brick_length_in: Number(inputs.brickLength),
        brick_width_in: Number(inputs.brickWidth),
        brick_height_in: Number(inputs.brickHeight),
        cement_parts: Number(inputs.cementParts),
        sand_parts: Number(inputs.sandParts),
        team_size: Number(predictionForm.teamSize),
        working_hours_per_day: Number(predictionForm.workingHoursPerDay),
        completed_fraction: completedFraction,
      })
      onResult(result, { teamSize: Number(predictionForm.teamSize) })
    } catch (err) {
      setError(apiErrorMessage(err))
    } finally {
      setLoading(false)
    }
  }

  const TakeoffField = ({ label, k, step = '1', min = '0' }) => (
    <label className="flex flex-col gap-0.5">
      <span className="text-xs text-slate-400">{label}</span>
      <input
        type="number"
        step={step}
        min={min}
        value={inputs[k]}
        onChange={updateTakeoff(k)}
        className="rounded-md bg-slate-800 border border-slate-600 px-2 py-1 text-sm text-slate-100 focus:outline-none focus:ring-1 focus:ring-sky-500"
      />
    </label>
  )

  const PredictionField = ({ label, k, step = '1', min = '0' }) => (
    <label className="flex flex-col gap-0.5">
      <span className="text-xs text-slate-400">{label}</span>
      <input
        type="number"
        step={step}
        min={min}
        value={predictionForm[k]}
        onChange={updatePrediction(k)}
        className="rounded-md bg-slate-800 border border-slate-600 px-2 py-1 text-sm text-slate-100 focus:outline-none focus:ring-1 focus:ring-sky-500"
      />
    </label>
  )

  return (
    <div className="rounded-xl bg-[#0f1b2e]/90 backdrop-blur border border-slate-700 p-4 text-sm text-slate-200 shadow-xl">
      <div className="font-semibold mb-1 text-slate-100">AI Pace Prediction</div>
      <div className="text-xs mb-3">
        {completedFraction != null ? (
          <span className="text-sky-300">
            Predicting REMAINING work from {Math.round(completedFraction * 100)}% complete (set via the progress
            slider below).
          </span>
        ) : (
          <span className="text-slate-500">
            Predicting the full build from scratch. Use the progress slider below to predict remaining work instead.
          </span>
        )}
      </div>

      <div className="grid grid-cols-3 gap-2 mb-2">
        <TakeoffField label="Brick L (in)" k="brickLength" step="0.1" />
        <TakeoffField label="Brick W (in)" k="brickWidth" step="0.1" />
        <TakeoffField label="Brick H (in)" k="brickHeight" step="0.1" />
      </div>
      <div className="grid grid-cols-2 gap-2 mb-2">
        <TakeoffField label="Cement parts" k="cementParts" step="0.5" />
        <TakeoffField label="Sand parts" k="sandParts" step="0.5" />
      </div>
      <div className="grid grid-cols-2 gap-2 mb-3">
        <PredictionField label="Team size" k="teamSize" />
        <PredictionField label="Hours/day" k="workingHoursPerDay" step="0.5" />
      </div>

      <button
        onClick={submit}
        disabled={loading}
        className="w-full px-3 py-2 rounded-md bg-sky-600 hover:bg-sky-500 disabled:opacity-50 disabled:cursor-not-allowed transition font-medium"
      >
        {loading ? 'Predicting…' : completedFraction != null ? 'Predict Remaining Pace' : 'Predict Pace'}
      </button>

      {error && <div className="mt-2 text-xs text-red-400">{error}</div>}
    </div>
  )
}
