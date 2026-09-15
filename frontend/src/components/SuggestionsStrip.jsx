// Section 6.5 -- AI Suggestions Strip (compact, bottom).
// 2-4 suggestion bullets, refreshable. Needs a completed pace prediction to
// have something to reason over (days_required, team_size, completion_date,
// narrative_summary), so this stays hidden until `paceResult` exists.
import { useState } from 'react'
import { apiErrorMessage, getSuggestions } from '../api/client'

export default function SuggestionsStrip({ projectId, paceResult, teamSize, daysRequired }) {
  const [suggestions, setSuggestions] = useState(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState(null)

  if (!paceResult) return null

  const refresh = async () => {
    setLoading(true)
    setError(null)
    try {
      const { suggestions } = await getSuggestions(projectId, {
        days_required: daysRequired ?? 0,
        team_size: teamSize ?? 1,
        completion_date: paceResult.completion_date,
        narrative_summary: paceResult.narrative_summary ?? '',
      })
      setSuggestions(suggestions)
    } catch (err) {
      setError(apiErrorMessage(err))
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="rounded-xl bg-[#0f1b2e]/90 backdrop-blur border border-slate-700 p-3 text-sm text-slate-200 shadow-xl">
      <div className="flex items-center justify-between mb-2">
        <span className="font-semibold text-slate-100 text-xs">Suggestions</span>
        <button
          onClick={refresh}
          disabled={loading}
          className="text-xs px-2 py-0.5 rounded bg-slate-700 hover:bg-slate-600 disabled:opacity-50 transition"
        >
          {loading ? '…' : suggestions ? '↻ Refresh' : 'Get suggestions'}
        </button>
      </div>

      {error && <div className="text-xs text-red-400 mb-1">{error}</div>}

      {suggestions && (
        <ul className="space-y-1 text-xs text-slate-300 list-disc list-inside">
          {suggestions.map((s, i) => (
            <li key={i}>{s}</li>
          ))}
        </ul>
      )}
    </div>
  )
}
